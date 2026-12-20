"""
نموذج ملف الإعدادات الآمن (بدون أسرار).
انسخ هذا الملف باسم config_local.py عبر مدير الملفات في Orihost ثم ضع القيم الحقيقية.
لا ترفع config_local.py إلى GitHub أبداً.
"""

# توكن البوت من @BotFather
BOT_TOKEN = "PUT_YOUR_BOT_TOKEN_HERE"

# معرفات المطورين (Telegram User IDs) — يمكن إضافة أكثر من مطور داخل القائمة
DEVELOPER_IDS = [123456789]

# اسم الكلية الافتراضي (يمكن تعديله لاحقاً من لوحة المطور داخل البوت)
COLLEGE_NAME = "كلية الحاسوب وتكنولوجيا المعلومات"

# المنطقة الزمنية لعرض التواريخ والأوقات للمستخدمين (التخزين الداخلي يتم بـ UTC دائماً)
TIMEZONE = "Asia/Aden"

# مسار التخزين الدائم على Orihost (مجلد نسبي داخل جذر المشروع في الحاوية)
DATA_DIR = "data"
DB_FILENAME = "college_bot.db"
BACKUPS_SUBDIR = "backups"

# مستوى السجلات (INFO أو DEBUG أو WARNING)
LOG_LEVEL = "INFO"

# تنبيه مساحة التخزين عندما تقل المساحة الحرة عن هذه النسبة المئوية
DISK_FREE_WARN_PERCENT = 15.0
