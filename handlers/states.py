"""
تعريف حالات FSM لجميع التدفقات التفاعلية في البوت.
تُخزَّن تلقائياً في SQLite عبر SQLiteFSMStorage لبقاء الجلسات بعد إعادة التشغيل.
"""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class RegistrationStates(StatesGroup):
    choosing_level = State()
    choosing_department = State()
    choosing_role = State()
    choosing_gender = State()
    choosing_group = State()
    entering_full_name = State()
    entering_academic_id = State()
    confirming = State()


class RejectReasonStates(StatesGroup):
    entering_reason = State()


class MessagingStates(StatesGroup):
    waiting_message = State()
    waiting_reply = State()


class DeveloperStates(StatesGroup):
    editing_college_name = State()
    adding_level_number = State()
    adding_level_name = State()
    adding_dept_code = State()
    adding_dept_name = State()
    adding_group_level = State()
    adding_group_dept = State()
    adding_group_code = State()
    adding_group_name = State()
    adding_group_gender = State()
    adding_org_code = State()
    adding_org_name = State()
    adding_orole_name = State()
    adding_orole_multi = State()
    assigning_orole_tg_id = State()
    searching_student = State()
    waiting_excel_file = State()
    confirming_excel_import = State()
    waiting_backup_file = State()
    confirming_backup_restore = State()
