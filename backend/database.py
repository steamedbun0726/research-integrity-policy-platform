import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from config import DB_PATH, ensure_dirs


def get_connection() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS universities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    short_name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    region TEXT DEFAULT '',
    level TEXT DEFAULT '',
    status TEXT DEFAULT '正常',
    contact_name TEXT DEFAULT '',
    contact_email TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL,
    university_id INTEGER REFERENCES universities(id) ON DELETE SET NULL,
    department TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    password_hash TEXT DEFAULT '',
    last_login_at TEXT DEFAULT '',
    status TEXT DEFAULT '正常',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS indicator_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    source_file TEXT DEFAULT '',
    total_indicators INTEGER DEFAULT 0,
    total_checkpoints INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS indicators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES indicator_versions(id) ON DELETE CASCADE,
    dim_code TEXT NOT NULL,
    dim_name TEXT NOT NULL,
    dim_desc TEXT DEFAULT '',
    group_name TEXT DEFAULT '',
    indicator_code TEXT NOT NULL,
    indicator_name TEXT NOT NULL,
    perspective TEXT DEFAULT '',
    requirement_type TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    UNIQUE(version_id, indicator_code)
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES indicator_versions(id) ON DELETE CASCADE,
    indicator_code TEXT NOT NULL,
    dim_code TEXT NOT NULL,
    dim_name TEXT NOT NULL,
    checkpoint_code TEXT NOT NULL,
    checkpoint_name TEXT NOT NULL,
    requirement_type TEXT DEFAULT '',
    weight_ref TEXT DEFAULT '',
    fulfill_condition TEXT DEFAULT '',
    evidence_requirement TEXT DEFAULT '',
    applicable_condition TEXT DEFAULT '',
    allow_na TEXT DEFAULT '否',
    judge_method TEXT DEFAULT '',
    veto_type TEXT DEFAULT '否',
    veto_condition TEXT DEFAULT '',
    basis_nature TEXT DEFAULT '',
    policy_basis TEXT DEFAULT '',
    policy_original_text TEXT DEFAULT '',
    application_note TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    UNIQUE(version_id, checkpoint_code)
);

CREATE TABLE IF NOT EXISTS matter_matrix (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES indicator_versions(id) ON DELETE CASCADE,
    indicator_ref TEXT NOT NULL,
    misconduct_basis TEXT DEFAULT '',
    dishonesty_basis TEXT DEFAULT '',
    conflict_rule TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER REFERENCES indicator_versions(id) ON DELETE SET NULL,
    policy_code TEXT NOT NULL,
    title TEXT NOT NULL,
    doc_no TEXT DEFAULT '',
    scope_label TEXT DEFAULT '',
    verified_date TEXT DEFAULT '',
    official_url TEXT DEFAULT '',
    related_indicators TEXT DEFAULT '',
    full_text TEXT DEFAULT '',
    pack_version TEXT DEFAULT 'V6.1',
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    doc_no TEXT DEFAULT '',
    issue_date TEXT DEFAULT '',
    effective_status TEXT DEFAULT '现行有效',
    replaced_by TEXT DEFAULT '',
    category TEXT DEFAULT '查处程序',
    source_channel TEXT DEFAULT '本地上传',
    department TEXT DEFAULT '校级',
    char_count INTEGER DEFAULT 0,
    clause_count INTEGER DEFAULT 0,
    full_text TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS document_clauses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chapter TEXT DEFAULT '',
    clause_no TEXT DEFAULT '',
    content TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS compilations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    version_label TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT DEFAULT '草稿',
    document_ids_json TEXT DEFAULT '[]',
    revision_note TEXT DEFAULT '',
    submitted_at TEXT DEFAULT '',
    moe_review_status TEXT DEFAULT '',
    moe_review_comment TEXT DEFAULT '',
    moe_reviewed_by TEXT DEFAULT '',
    moe_reviewed_at TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS model_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    provider TEXT DEFAULT 'openai-compatible',
    base_url TEXT NOT NULL,
    api_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    role_hint TEXT DEFAULT 'any',
    temperature REAL DEFAULT 0.1,
    max_tokens INTEGER DEFAULT 2048,
    max_concurrency INTEGER DEFAULT 4,
    context_limit_chars INTEGER DEFAULT 60000,
    verify_ssl INTEGER DEFAULT 1,
    bypass_proxy INTEGER DEFAULT 0,
    extra_params_json TEXT DEFAULT '{}',
    is_fallback INTEGER DEFAULT 0,
    scope TEXT DEFAULT 'global',
    university_id INTEGER REFERENCES universities(id) ON DELETE CASCADE,
    is_active INTEGER DEFAULT 1,
    last_test_status TEXT DEFAULT '未测试',
    last_test_msg TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS detection_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    initiated_by_side TEXT DEFAULT 'university',
    compilation_id INTEGER REFERENCES compilations(id) ON DELETE SET NULL,
    version_id INTEGER NOT NULL REFERENCES indicator_versions(id),
    title TEXT NOT NULL,
    scope_type TEXT DEFAULT 'all',
    scope_value_json TEXT DEFAULT '[]',
    matter_type TEXT DEFAULT '两者均涉及',
    document_ids_json TEXT DEFAULT '[]',
    evaluator_model_ids_json TEXT DEFAULT '[]',
    arbiter_model_id INTEGER REFERENCES model_configs(id) ON DELETE SET NULL,
    reporter_model_id INTEGER REFERENCES model_configs(id) ON DELETE SET NULL,
    auto_generate_report INTEGER DEFAULT 1,
    status TEXT DEFAULT 'pending',
    current_stage TEXT DEFAULT '初始化',
    total_checkpoints INTEGER DEFAULT 0,
    stage1_done INTEGER DEFAULT 0,
    stage1_total INTEGER DEFAULT 0,
    stage2_done INTEGER DEFAULT 0,
    stage2_total INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    error_message TEXT DEFAULT '',
    started_at TEXT DEFAULT '',
    finished_at TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS checkpoint_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES detection_runs(id) ON DELETE CASCADE,
    checkpoint_code TEXT NOT NULL,
    model_config_id INTEGER NOT NULL,
    model_name TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    verdict TEXT DEFAULT '',
    has_issue INTEGER DEFAULT 0,
    high_risk INTEGER DEFAULT 0,
    evidence_doc TEXT DEFAULT '',
    evidence_clause TEXT DEFAULT '',
    evidence_quote TEXT DEFAULT '',
    analysis TEXT DEFAULT '',
    suggestion TEXT DEFAULT '',
    raw_response TEXT DEFAULT '',
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    error_msg TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(run_id, checkpoint_code, model_config_id)
);

CREATE TABLE IF NOT EXISTS checkpoint_arbitrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES detection_runs(id) ON DELETE CASCADE,
    checkpoint_code TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    is_consistent INTEGER DEFAULT 1,
    divergence_type TEXT DEFAULT '无分歧',
    arbiter_verdict TEXT DEFAULT '',
    has_issue INTEGER DEFAULT 0,
    high_risk INTEGER DEFAULT 0,
    decision_rationale TEXT DEFAULT '',
    evidence_doc TEXT DEFAULT '',
    evidence_clause TEXT DEFAULT '',
    evidence_quote TEXT DEFAULT '',
    issue_analysis TEXT DEFAULT '',
    fix_suggestion TEXT DEFAULT '',
    raw_response TEXT DEFAULT '',
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    human_review_status TEXT DEFAULT '待复核',
    final_verdict TEXT DEFAULT '',
    final_has_issue INTEGER DEFAULT 0,
    final_evidence_doc TEXT DEFAULT '',
    final_evidence_clause TEXT DEFAULT '',
    final_evidence_quote TEXT DEFAULT '',
    final_fix_suggestion TEXT DEFAULT '',
    human_note TEXT DEFAULT '',
    reviewed_by TEXT DEFAULT '',
    reviewed_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(run_id, checkpoint_code)
);

CREATE TABLE IF NOT EXISTS detection_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES detection_runs(id) ON DELETE CASCADE,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    report_version INTEGER DEFAULT 1,
    status TEXT DEFAULT '待审核初稿',
    title TEXT NOT NULL,
    summary_json TEXT DEFAULT '{}',
    narrative_json TEXT DEFAULT '{}',
    reporter_model_name TEXT DEFAULT '',
    docx_path TEXT DEFAULT '',
    pdf_path TEXT DEFAULT '',
    approved_by TEXT DEFAULT '',
    approved_at TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS fix_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    run_id INTEGER REFERENCES detection_runs(id) ON DELETE SET NULL,
    checkpoint_code TEXT NOT NULL,
    checkpoint_name TEXT NOT NULL,
    verdict TEXT NOT NULL,
    issue_analysis TEXT DEFAULT '',
    original_clause TEXT DEFAULT '',
    suggested_clause TEXT DEFAULT '',
    target_position TEXT DEFAULT '',
    policy_basis TEXT DEFAULT '',
    status TEXT DEFAULT '待处理',
    assigned_dept TEXT DEFAULT '',
    due_date TEXT DEFAULT '',
    draft_version TEXT DEFAULT '',
    evidence_files_json TEXT DEFAULT '[]',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    category TEXT DEFAULT '日常事务',
    source_ref TEXT DEFAULT '',
    assigned_dept TEXT DEFAULT '科研院',
    due_date TEXT DEFAULT '',
    status TEXT DEFAULT '未启动',
    priority TEXT DEFAULT '中',
    notes TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS leader_annotations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    target_type TEXT DEFAULT 'dashboard',
    target_id TEXT DEFAULT '',
    author_name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS kb_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    tag TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    content TEXT NOT NULL,
    source_label TEXT DEFAULT '教育部科教司',
    is_published INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS moe_campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    target_scope TEXT DEFAULT '全部接入高校',
    due_date TEXT DEFAULT '',
    method TEXT DEFAULT '系统提醒 + 服务指引',
    status TEXT DEFAULT '进行中',
    description TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS office_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    meta_json TEXT DEFAULT '{}',
    content TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER,
    actor_name TEXT DEFAULT '系统',
    actor_role TEXT DEFAULT '',
    action TEXT NOT NULL,
    detail TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS benchmark_clauses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dim_code TEXT NOT NULL,
    dim_name TEXT NOT NULL,
    indicator_code TEXT DEFAULT '',
    topic_title TEXT NOT NULL,
    source_university TEXT NOT NULL,
    source_doc_title TEXT NOT NULL,
    clause_no TEXT DEFAULT '',
    clause_text TEXT NOT NULL,
    highlight_note TEXT DEFAULT '',
    domain_tag TEXT DEFAULT '通用基础',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS checklist_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    indicator_code TEXT NOT NULL,
    status TEXT DEFAULT '待收集',
    document_ids_json TEXT DEFAULT '[]',
    note TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(university_id, indicator_code)
);

CREATE INDEX IF NOT EXISTS idx_cp_version ON checkpoints(version_id, dim_code);
CREATE INDEX IF NOT EXISTS idx_docs_uni ON documents(university_id, effective_status);
CREATE INDEX IF NOT EXISTS idx_clauses_doc ON document_clauses(document_id);
CREATE INDEX IF NOT EXISTS idx_eval_run ON checkpoint_evaluations(run_id, checkpoint_code);
CREATE INDEX IF NOT EXISTS idx_arb_run ON checkpoint_arbitrations(run_id, checkpoint_code);
CREATE INDEX IF NOT EXISTS idx_bench_dim ON benchmark_clauses(dim_code, indicator_code);
CREATE INDEX IF NOT EXISTS idx_chkmap_uni ON checklist_mappings(university_id, indicator_code);
"""


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        # Safe incremental migrations for existing databases
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(model_configs)").fetchall()}
        migrations = [
            ("verify_ssl", "ALTER TABLE model_configs ADD COLUMN verify_ssl INTEGER DEFAULT 1"),
            ("bypass_proxy", "ALTER TABLE model_configs ADD COLUMN bypass_proxy INTEGER DEFAULT 0"),
            ("extra_params_json", "ALTER TABLE model_configs ADD COLUMN extra_params_json TEXT DEFAULT '{}'"),
            ("is_fallback", "ALTER TABLE model_configs ADD COLUMN is_fallback INTEGER DEFAULT 0"),
            ("scope", "ALTER TABLE model_configs ADD COLUMN scope TEXT DEFAULT 'global'"),
            ("university_id", "ALTER TABLE model_configs ADD COLUMN university_id INTEGER"),
        ]
        for col, ddl in migrations:
            if col not in cols:
                conn.execute(ddl)

        ucols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        for col, ddl in [
            ("password_hash", "ALTER TABLE users ADD COLUMN password_hash TEXT DEFAULT ''"),
            ("last_login_at", "ALTER TABLE users ADD COLUMN last_login_at TEXT DEFAULT ''"),
        ]:
            if col not in ucols:
                conn.execute(ddl)

        cpcols = {r["name"] for r in conn.execute("PRAGMA table_info(checkpoints)").fetchall()}
        for col, ddl in [
            ("importance_level", "ALTER TABLE checkpoints ADD COLUMN importance_level TEXT DEFAULT '核心必备'"),
            ("is_procedural", "ALTER TABLE checkpoints ADD COLUMN is_procedural INTEGER DEFAULT 0"),
            ("boundary_domain", "ALTER TABLE checkpoints ADD COLUMN boundary_domain TEXT DEFAULT '通用基础'"),
            ("severity_scope", "ALTER TABLE checkpoints ADD COLUMN severity_scope TEXT DEFAULT '不区分'"),
            ("checklist_item", "ALTER TABLE checkpoints ADD COLUMN checklist_item TEXT DEFAULT ''"),
        ]:
            if col not in cpcols:
                conn.execute(ddl)

        rcols = {r["name"] for r in conn.execute("PRAGMA table_info(detection_runs)").fetchall()}
        if "skip_procedural" not in rcols:
            conn.execute("ALTER TABLE detection_runs ADD COLUMN skip_procedural INTEGER DEFAULT 1")
