"""
معالج استيراد الهيكل الأكاديمي من Excel (.xlsx) وتنزيل النموذج الجاهز.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from config import Settings
from handlers.states import DeveloperStates
from keyboards.admin import developer_panel_kb, excel_menu_kb
from keyboards.common import cancel_kb, confirm_cancel_kb
from services.excel_service import ExcelImportService
from utils.excel_parser import generate_excel_template, parse_academic_excel
from utils.ui_helpers import delete_prompt_from_state
from utils.validators import escape_html


router = Router(name="excel")


@router.callback_query(F.data == "dev:excel")
async def cb_excel_menu(callback: CallbackQuery, is_developer: bool) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    if callback.message:
        await callback.message.edit_text(
            "📊 <b>استيراد الهيكل الأكاديمي عبر Excel</b>\n\n"
            "يمكنك تنزيل النموذج الجاهز وتعبئته بالمستويات والتخصصات والمجموعات ثم رفعه هنا.\n"
            "<i>التحديث آمن تماماً ولا يحذف المستخدمين أو المناصب أو المراسلات السابقة.</i>",
            reply_markup=excel_menu_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "xls:template")
async def cb_excel_template(
    callback: CallbackQuery,
    is_developer: bool,
    settings: Settings,
) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    tpl_path = settings.data_dir / "academic_structure_template.xlsx"
    generate_excel_template(tpl_path)
    if callback.message:
        await callback.message.answer_document(
            document=FSInputFile(str(tpl_path), filename="academic_structure_template.xlsx"),
            caption=(
                "📥 <b>نموذج Excel الجاهز</b>\n"
                "الأعمدة: <code>level, department_code, department_name, group_code, group_name, gender</code>"
            ),
            parse_mode="HTML",
        )
    await callback.answer("تم إرسال النموذج")


@router.callback_query(F.data == "xls:upload")
async def cb_excel_upload_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    is_developer: bool,
) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.waiting_excel_file)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "📤 <b>أرسل ملف Excel بصيغة .xlsx الآن:</b>\n"
            "سيقوم البوت بفحص الأعمدة والتكرارات وعرض ملخص قبل تأكيد الاستيراد.",
            reply_markup=cancel_kb("dev:excel"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(DeveloperStates.waiting_excel_file, F.chat.type == "private")
async def msg_excel_file(
    message: Message,
    state: FSMContext,
    bot: Bot,
    is_developer: bool,
    settings: Settings,
) -> None:
    if not is_developer:
        await state.clear()
        return

    if not message.document or not (message.document.file_name or "").lower().endswith(".xlsx"):
        await message.answer("⚠️ يرجى إرسال ملف Excel صالح بصيغة <code>.xlsx</code>.", parse_mode="HTML")
        return

    await delete_prompt_from_state(bot, state, message.chat.id)
    dest = settings.data_dir / f"upload_{message.from_user.id}_{message.message_id}.xlsx"
    await bot.download(message.document, destination=str(dest))

    parsed = parse_academic_excel(dest)
    lines = [
        "📊 <b>نتائج فحص ملف Excel:</b>",
        f"• إجمالي الصفوف المقروءة: <b>{parsed.total_rows}</b>",
        f"• السجلات الصحيحة الجاهزة للاستيراد: <b>{len(parsed.valid_rows)}</b>",
        f"• السجلات الخاطئة: <b>{len(parsed.errors)}</b>",
    ]
    if parsed.errors:
        lines.append("\n⚠️ <b>تفاصيل الأخطاء (أول 10):</b>")
        for err in parsed.errors[:10]:
            lines.append(f"• {escape_html(err)}")

    if not parsed.is_valid_to_import:
        if dest.exists():
            dest.unlink()
        await state.clear()
        await message.answer(
            "\n".join(lines) + "\n\n❌ لا توجد سجلات صالحة للاستيراد.",
            reply_markup=excel_menu_kb(),
            parse_mode="HTML",
        )
        return

    await state.set_state(DeveloperStates.confirming_excel_import)
    await state.update_data(excel_file_path=str(dest))
    lines.append("\nهل تؤكد استيراد السجلات الصحيحة إلى قاعدة البيانات؟")
    await message.answer(
        "\n".join(lines),
        reply_markup=confirm_cancel_kb("xls:confirm", "xls:cancel", "✅ تأكيد الاستيراد"),
        parse_mode="HTML",
    )


@router.callback_query(DeveloperStates.confirming_excel_import, F.data == "xls:cancel")
async def cb_excel_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    p = data.get("excel_file_path")
    if p and Path(p).exists():
        Path(p).unlink()
    await state.clear()
    if callback.message:
        await callback.message.edit_text("تم إلغاء الاستيراد.", reply_markup=developer_panel_kb())
    await callback.answer()


@router.callback_query(DeveloperStates.confirming_excel_import, F.data == "xls:confirm")
async def cb_excel_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    is_developer: bool,
    excel_service: ExcelImportService,
) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return

    data = await state.get_data()
    file_path = Path(str(data.get("excel_file_path", "")))
    await state.clear()

    if not file_path.exists():
        await callback.answer("انتهت صلاحية الملف المرفوع. أعد رفعه مجدداً.", show_alert=True)
        return

    parsed = parse_academic_excel(file_path)
    summary = await excel_service.apply_import(
        rows=parsed.valid_rows,
        actor_telegram_id=callback.from_user.id,
        actor_name=callback.from_user.full_name or str(callback.from_user.id),
    )
    try:
        file_path.unlink()
    except OSError:
        pass

    if callback.message:
        await callback.message.edit_text(
            "✅ <b>اكتمل استيراد الهيكل الأكاديمي بنجاح!</b>\n\n"
            f"• مستويات مضافة: <b>{summary.levels_added}</b>\n"
            f"• تخصصات مضافة: <b>{summary.departments_added}</b>\n"
            f"• مجموعات جديدة: <b>{summary.groups_added}</b>\n"
            f"• مجموعات محدثة: <b>{summary.groups_updated}</b>",
            reply_markup=developer_panel_kb(),
            parse_mode="HTML",
        )
    await callback.answer("تم الاستيراد بنجاح ✅")
