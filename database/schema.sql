-- =============================================================================
-- نظام التواصل الإداري والأكاديمي للكلية عبر Telegram
-- قاعدة البيانات الأساسية SQLite (Single Source of Truth)
-- =============================================================================

PRAGMA foreign_keys = ON;

-- 1. جدول إصدارات الترحيلات (للتحقق من التوافق عند الاستعادة)
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

-- 2. الكلية
CREATE TABLE IF NOT EXISTS colleges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Aden',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 3. المستويات الدراسية
CREATE TABLE IF NOT EXISTS levels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    college_id INTEGER NOT NULL REFERENCES colleges(id) ON DELETE RESTRICT,
    level_number INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);

-- 4. التخصصات
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    college_id INTEGER NOT NULL REFERENCES colleges(id) ON DELETE RESTRICT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);

-- 5. المجموعات (حقل الجنس مستقل عن الاسم)
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level_id INTEGER NOT NULL REFERENCES levels(id) ON DELETE RESTRICT,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    gender TEXT NOT NULL CHECK (gender IN ('male', 'female')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);

-- 6. المستخدمون
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL UNIQUE,
    full_name TEXT NOT NULL DEFAULT '',
    academic_id TEXT UNIQUE,
    username TEXT,
    gender TEXT CHECK (gender IN ('male', 'female') OR gender IS NULL),
    is_developer INTEGER NOT NULL DEFAULT 0 CHECK (is_developer IN (0, 1)),
    is_supervisor INTEGER NOT NULL DEFAULT 0 CHECK (is_supervisor IN (0, 1)),
    supervisor_scope TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 7. الصفات الأكاديمية للدفعة
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name_ar TEXT NOT NULL,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('cohort', 'group'))
);

-- 8. تعيينات صفات الدفعة (مع الاحتفاظ بالسجل التاريخي عبر is_active)
CREATE TABLE IF NOT EXISTS user_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    level_id INTEGER NOT NULL REFERENCES levels(id) ON DELETE RESTRICT,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    group_id INTEGER REFERENCES groups(id) ON DELETE RESTRICT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    approved_by_telegram_id INTEGER,
    approved_at TEXT NOT NULL,
    revoked_by_telegram_id INTEGER,
    revoked_at TEXT,
    revoke_reason TEXT
);

-- قيد قاعدة بيانات صارم: مقعد واحد فقط نشط لكل (صفة دفعة + مستوى + تخصص)
-- يمنع تكرار مندوب الدفعة أو مسؤول/مسؤولة اللجنة العلمية للدفعة
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_cohort_role
ON user_roles (role_id, level_id, department_id)
WHERE is_active = 1 AND group_id IS NULL;

-- قيد قاعدة بيانات صارم: مندوب واحد فقط نشط لكل مجموعة
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_group_role
ON user_roles (role_id, group_id)
WHERE is_active = 1 AND group_id IS NOT NULL;

-- 9. طلبات التسجيل
CREATE TABLE IF NOT EXISTS registration_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    level_id INTEGER NOT NULL REFERENCES levels(id) ON DELETE RESTRICT,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    group_id INTEGER REFERENCES groups(id) ON DELETE RESTRICT,
    full_name TEXT NOT NULL,
    academic_id TEXT NOT NULL,
    gender TEXT NOT NULL CHECK (gender IN ('male', 'female')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    topic_thread_id INTEGER,
    topic_message_id INTEGER,
    reviewed_by_telegram_id INTEGER,
    reviewed_by_name TEXT,
    reject_reason TEXT,
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);

-- منع وجود أكثر من طلب تسجيل معلق في الوقت نفسه لنفس المستخدم
CREATE UNIQUE INDEX IF NOT EXISTS uq_pending_registration_per_user
ON registration_requests (user_id)
WHERE status = 'pending';

-- 10. جهات الكلية الإدارية الديناميكية
CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    sort_order INTEGER NOT NULL DEFAULT 100,
    created_at TEXT NOT NULL
);

-- 11. صفات الجهات الإدارية
CREATE TABLE IF NOT EXISTS organization_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    allow_multiple INTEGER NOT NULL DEFAULT 0 CHECK (allow_multiple IN (0, 1)),
    gender TEXT CHECK (gender IN ('male', 'female') OR gender IS NULL),
    permissions_json TEXT NOT NULL DEFAULT '{}',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    sort_order INTEGER NOT NULL DEFAULT 100,
    created_at TEXT NOT NULL,
    UNIQUE (organization_id, name)
);

-- 12. ربط المسؤولين بصفات جهات الكلية
CREATE TABLE IF NOT EXISTS role_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_role_id INTEGER NOT NULL REFERENCES organization_roles(id) ON DELETE RESTRICT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    is_single_holder INTEGER NOT NULL DEFAULT 1 CHECK (is_single_holder IN (0, 1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    assigned_by_telegram_id INTEGER,
    assigned_at TEXT NOT NULL,
    revoked_by_telegram_id INTEGER,
    revoked_at TEXT
);

-- منع تكرار تعيين نفس المستخدم في نفس الصفة الإدارية وهو نشط
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_user_org_role
ON role_assignments (organization_role_id, user_id)
WHERE is_active = 1;

-- منع وجود أكثر من مسؤول نشط إذا كانت الصفة فردية (allow_multiple = 0)
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_single_org_role
ON role_assignments (organization_role_id)
WHERE is_active = 1 AND is_single_holder = 1;

-- 14. المحادثات (المراسلات)
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    initiator_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    initiator_role_label TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('user_role', 'org_role', 'broadcast', 'bot_admin', 'direct')),
    target_ref_id INTEGER,
    target_label TEXT NOT NULL,
    category TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL,
    last_message_at TEXT NOT NULL
);

-- 15. الرسائل الأصلية
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL UNIQUE,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
    sender_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    sender_role_label TEXT NOT NULL,
    recipient_label TEXT NOT NULL,
    reply_to_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
    message_type TEXT NOT NULL,
    text_content TEXT,
    file_id TEXT,
    file_name TEXT,
    file_size INTEGER,
    media_group_id TEXT,
    original_chat_id INTEGER NOT NULL,
    original_message_id INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

-- 16. ربط الرسائل بالمستلمين (Message Mapping)
CREATE TABLE IF NOT EXISTS message_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE RESTRICT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
    sender_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    recipient_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    original_message_id INTEGER NOT NULL,
    delivered_chat_id INTEGER,
    delivered_message_id INTEGER,
    reply_to_message_id INTEGER,
    message_type TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0 CHECK (delivered IN (0, 1)),
    delivery_status TEXT NOT NULL DEFAULT 'pending' CHECK (delivery_status IN ('pending', 'delivered', 'failed', 'blocked', 'not_started')),
    delivery_error TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    UNIQUE (message_id, recipient_user_id)
);

-- 18. سجل العمليات الإدارية
CREATE TABLE IF NOT EXISTS admin_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_telegram_id INTEGER NOT NULL,
    actor_name TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    details_json TEXT,
    created_at TEXT NOT NULL
);

-- 19. إعدادات البوت الديناميكية
CREATE TABLE IF NOT EXISTS bot_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 20. تخزين جلسات FSM الدائمة في SQLite
CREATE TABLE IF NOT EXISTS fsm_states (
    bot_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    thread_id INTEGER NOT NULL DEFAULT 0,
    state TEXT,
    data_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (bot_id, chat_id, user_id, thread_id)
);

-- =============================================================================
-- الفهارس لتحسين أداء الاستعلامات والبحث
-- =============================================================================
CREATE INDEX IF NOT EXISTS idx_groups_cohort ON groups (level_id, department_id, is_active);
CREATE INDEX IF NOT EXISTS idx_user_roles_user ON user_roles (user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_user_roles_cohort ON user_roles (level_id, department_id, is_active);
CREATE INDEX IF NOT EXISTS idx_reg_requests_status ON registration_requests (status, created_at);
CREATE INDEX IF NOT EXISTS idx_role_assignments_user ON role_assignments (user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages (conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages (sender_user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_mappings_recipient ON message_mappings (recipient_user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_mappings_failed ON message_mappings (delivered, delivery_status);
CREATE INDEX IF NOT EXISTS idx_users_name ON users (full_name);
CREATE INDEX IF NOT EXISTS idx_admin_logs_time ON admin_logs (created_at);
