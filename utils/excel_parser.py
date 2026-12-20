"""
محلل ومنشئ ملفات Excel باستخدام openpyxl لاستيراد الهيكل الأكاديمي بأمان.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from utils.validators import normalize_gender, validate_code


REQUIRED_COLUMNS = [
    "level",
    "department_code",
    "department_name",
    "group_code",
    "group_name",
    "gender",
]

LEVEL_NAMES_AR = {
    1: "المستوى الأول",
    2: "المستوى الثاني",
    3: "المستوى الثالث",
    4: "المستوى الرابع",
    5: "المستوى الخامس",
    6: "المستوى السادس",
}


@dataclass
class ParsedRow:
    row_number: int
    level_number: int
    level_name: str
    department_code: str
    department_name: str
    group_code: str
    group_name: str
    gender: str  # 'male' | 'female'


@dataclass
class ExcelValidationResult:
    valid_rows: List[ParsedRow] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    total_rows: int = 0

    @property
    def is_valid_to_import(self) -> bool:
        return len(self.valid_rows) > 0


def generate_excel_template(output_path: Path) -> Path:
    """إنشاء ملف نموذج Excel جاهز للتنزيل والتعبئة من قبل المطور."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Academic_Structure"
    ws.sheet_view.rightToLeft = False

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    ws.append(REQUIRED_COLUMNS)
    for col_idx in range(1, len(REQUIRED_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    sample_rows = [
        [1, "CS", "علوم الحاسوب", "CS1_G1", "المجموعة الأولى", "male"],
        [1, "CS", "علوم الحاسوب", "CS1_G2", "المجموعة الثانية", "male"],
        [1, "CS", "علوم الحاسوب", "CS1F_G3", "المجموعة الثالثة - طالبات", "female"],
        [2, "IT", "تقنية المعلومات", "IT2_G1", "المجموعة الأولى", "male"],
        [2, "IT", "تقنية المعلومات", "IT2F_G2", "المجموعة الثانية - طالبات", "female"],
    ]
    for row in sample_rows:
        ws.append(row)

    widths = [10, 18, 26, 18, 28, 12]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width

    wb.save(str(output_path))
    return output_path


def parse_academic_excel(file_path: Path) -> ExcelValidationResult:
    """قراءة ملف Excel والتحقق من الأعمدة والتكرارات وصحة القيم."""
    result = ExcelValidationResult()
    try:
        wb = load_workbook(filename=str(file_path), read_only=True, data_only=True)
    except Exception as exc:
        result.errors.append(f"تعذر فتح ملف Excel. تأكد أنه بصيغة .xlsx صالحة ({exc}).")
        return result

    try:
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(rows_iter)
        except StopIteration:
            result.errors.append("الملف فارغ ولا يحتوي على صف عناوين.")
            return result

        header_map: Dict[str, int] = {}
        for idx, h in enumerate(raw_headers):
            if h is not None:
                key = str(h).strip().lower()
                if key:
                    header_map[key] = idx

        # department_name و group_name يمكن اشتقاقهما إذا تركتا فارغتين، لكن الأعمدة الأساسية إلزامية
        mandatory = ["level", "department_code", "group_code", "gender"]
        missing = [c for c in mandatory if c not in header_map]
        if missing:
            result.errors.append(
                "الأعمدة الأساسية الناقصة في الصف الأول: " + ", ".join(missing)
            )
            return result

        seen_group_codes: Set[str] = set()
        seen_dept_names: Dict[str, str] = {}

        for row_num, row_vals in enumerate(rows_iter, start=2):
            if row_vals is None or all(v is None or str(v).strip() == "" for v in row_vals):
                continue

            result.total_rows += 1

            def _cell(col_name: str) -> str:
                idx = header_map.get(col_name)
                if idx is None or idx >= len(row_vals) or row_vals[idx] is None:
                    return ""
                return str(row_vals[idx]).strip()

            raw_level = _cell("level")
            raw_dept_code = _cell("department_code")
            raw_dept_name = _cell("department_name")
            raw_group_code = _cell("group_code")
            raw_group_name = _cell("group_name")
            raw_gender = _cell("gender")

            row_errors: List[str] = []

            # التحقق من المستوى
            level_num: int = 0
            try:
                level_num = int(float(raw_level))
                if level_num < 1 or level_num > 10:
                    row_errors.append("المستوى يجب أن يكون رقماً بين 1 و 10")
            except ValueError:
                row_errors.append(f"قيمة المستوى غير صالحة ({raw_level})")

            # التحقق من رمز التخصص
            ok_dept, dept_code = validate_code(raw_dept_code, "رمز التخصص")
            if not ok_dept:
                row_errors.append(f"رمز التخصص غير صالح ({raw_dept_code})")

            # التحقق من رمز المجموعة
            ok_grp, group_code = validate_code(raw_group_code, "رمز المجموعة")
            if not ok_grp:
                row_errors.append(f"رمز المجموعة غير صالح ({raw_group_code})")
            elif group_code in seen_group_codes:
                row_errors.append(f"رمز المجموعة مكرر داخل الملف ({group_code})")

            # التحقق من الجنس
            gender = normalize_gender(raw_gender)
            if gender is None:
                row_errors.append(f"قيمة الجنس غير صالحة ({raw_gender})؛ استخدم male أو female")

            if row_errors:
                result.errors.append(f"الصف {row_num}: " + "؛ ".join(row_errors))
                continue

            seen_group_codes.add(group_code)
            dept_name = raw_dept_name or seen_dept_names.get(dept_code) or dept_code
            seen_dept_names.setdefault(dept_code, dept_name)
            group_name = raw_group_name or group_code
            level_name = LEVEL_NAMES_AR.get(level_num, f"المستوى {level_num}")

            result.valid_rows.append(
                ParsedRow(
                    row_number=row_num,
                    level_number=level_num,
                    level_name=level_name,
                    department_code=dept_code,
                    department_name=dept_name,
                    group_code=group_code,
                    group_name=group_name,
                    gender=gender,
                )
            )
    finally:
        wb.close()

    return result
