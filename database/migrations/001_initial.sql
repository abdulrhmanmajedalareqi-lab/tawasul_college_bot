-- Migration 001: البنية الأساسية وبيانات الصفات والجهات الافتراضية
INSERT OR IGNORE INTO roles (code, name_ar, scope_type) VALUES
    ('batch_rep',  'مندوب الدفعة',                'cohort'),
    ('group_rep',  'مندوب مجموعة',                'group'),
    ('sci_male',   'مسؤول اللجنة العلمية للدفعة', 'cohort'),
    ('sci_female', 'مسؤولة اللجنة العلمية للدفعة', 'cohort');
