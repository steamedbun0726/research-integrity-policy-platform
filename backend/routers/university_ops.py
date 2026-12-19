import json
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from config import EVIDENCE_DIR, ensure_dirs
from database import db_session, row_to_dict, rows_to_dicts
from services.detection_engine import compute_run_summary
from services.security import assert_university_access, get_current_user

router = APIRouter(prefix="/api/uni", tags=["university_ops"])


class FixItemUpdate(BaseModel):
    suggested_clause: str | None = None
    target_position: str | None = None
    status: str | None = None
    assigned_dept: str | None = None
    due_date: str | None = None
    draft_version: str | None = None


class TaskCreate(BaseModel):
    university_id: int
    title: str
    category: str = "日常事务"
    source_ref: str = ""
    assigned_dept: str = "科研院"
    due_date: str = ""
    status: str = "未启动"
    priority: str = "中"
    notes: str = ""


class TaskUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    assigned_dept: str | None = None
    due_date: str | None = None
    status: str | None = None
    priority: str | None = None
    notes: str | None = None


class AnnotationCreate(BaseModel):
    university_id: int
    target_type: str = "dashboard"
    target_id: str = ""
    author_name: str
    content: str


class OfficeRecordCreate(BaseModel):
    university_id: int
    kind: str  # meeting | minute | notice | contact | link
    title: str
    meta: dict = {}
    content: str = ""


@router.get("/dashboard/{university_id}")
def get_university_dashboard(university_id: int, user: dict = Depends(get_current_user)):
    """100% real aggregated dashboard data for a university (zero fabricated numbers)."""
    assert_university_access(user, university_id)
    with db_session() as conn:
        uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (university_id,)).fetchone())
        if not uni:
            raise HTTPException(status_code=404, detail="高校不存在")
        ver = row_to_dict(
            conn.execute("SELECT * FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone()
        )
        total_docs = conn.execute("SELECT COUNT(*) FROM documents WHERE university_id = ?", (university_id,)).fetchone()[0]
        active_docs = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE university_id = ? AND effective_status = '现行有效'",
            (university_id,),
        ).fetchone()[0]
        latest_comp = row_to_dict(
            conn.execute("SELECT * FROM compilations WHERE university_id = ? ORDER BY id DESC LIMIT 1", (university_id,)).fetchone()
        )
        latest_run = row_to_dict(
            conn.execute(
                "SELECT * FROM detection_runs WHERE university_id = ? AND status IN ('awaiting_review', 'completed') ORDER BY id DESC LIMIT 1",
                (university_id,),
            ).fetchone()
        )
        open_tasks = rows_to_dicts(
            conn.execute(
                "SELECT * FROM tasks WHERE university_id = ? AND status != '已归档' ORDER BY CASE status WHEN '进行中' THEN 1 WHEN '未启动' THEN 2 ELSE 3 END, id DESC LIMIT 10",
                (university_id,),
            ).fetchall()
        )
        fix_counts = row_to_dict(
            conn.execute(
                """SELECT COUNT(*) AS total,
                          SUM(CASE WHEN status IN ('已完成','已补证') THEN 1 ELSE 0 END) AS done
                   FROM fix_items WHERE university_id = ?""",
                (university_id,),
            ).fetchone()
        )
        annotations = rows_to_dicts(
            conn.execute(
                "SELECT * FROM leader_annotations WHERE university_id = ? ORDER BY id DESC LIMIT 10",
                (university_id,),
            ).fetchall()
        )
        recent_logs = rows_to_dicts(
            conn.execute(
                "SELECT * FROM activity_logs WHERE university_id = ? ORDER BY id DESC LIMIT 10",
                (university_id,),
            ).fetchall()
        )
        moe_campaigns = rows_to_dicts(
            conn.execute("SELECT * FROM moe_campaigns WHERE status = '进行中' ORDER BY id DESC LIMIT 5").fetchall()
        )

    latest_summary = compute_run_summary(latest_run["id"]) if latest_run else None
    return {
        "university": uni,
        "indicator_version": ver,
        "doc_stats": {"total": total_docs, "active": active_docs},
        "latest_compilation": latest_comp,
        "latest_run": latest_run,
        "latest_summary": latest_summary,
        "fix_counts": fix_counts,
        "open_tasks": open_tasks,
        "annotations": annotations,
        "recent_logs": recent_logs,
        "moe_campaigns": moe_campaigns,
    }


# ==================== 自我修复 ====================
@router.get("/fixes/{university_id}")
def list_fix_items(university_id: int, status: str | None = None, department: str | None = None, user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    sql = "SELECT * FROM fix_items WHERE university_id = ?"
    params: list = [university_id]
    if status:
        sql += " AND status = ?"
        params.append(status)
    if department:
        sql += " AND assigned_dept = ?"
        params.append(department)
    sql += " ORDER BY id DESC"
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    for r in rows:
        r["evidence_files"] = json.loads(r["evidence_files_json"] or "[]")
    return {"items": rows}


@router.patch("/fixes/{fix_id}")
def update_fix_item(fix_id: int, body: FixItemUpdate):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"ok": True}
    set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
    with db_session() as conn:
        conn.execute(
            f"UPDATE fix_items SET {set_sql}, updated_at = datetime('now','localtime') WHERE id = ?",
            [*updates.values(), fix_id],
        )
        item = row_to_dict(conn.execute("SELECT * FROM fix_items WHERE id = ?", (fix_id,)).fetchone())
    return {"ok": True, "item": item}


@router.post("/fixes/{fix_id}/evidence")
async def upload_fix_evidence(fix_id: int, file: UploadFile = File(...), note: str = Form("")):
    ensure_dirs()
    with db_session() as conn:
        item = row_to_dict(conn.execute("SELECT * FROM fix_items WHERE id = ?", (fix_id,)).fetchone())
        if not item:
            raise HTTPException(status_code=404, detail="修复项不存在")
        ts = datetime.now().strftime("%Y%m%d%H%M%S")
        fname = f"fix_{fix_id}_{ts}_{file.filename}"
        dest = EVIDENCE_DIR / fname
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        files = json.loads(item["evidence_files_json"] or "[]")
        files.append({"filename": file.filename, "stored_name": fname, "note": note, "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
        conn.execute(
            "UPDATE fix_items SET evidence_files_json = ?, status = '已补证', updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps(files, ensure_ascii=False), fix_id),
        )
    return {"ok": True, "evidence_files": files}


# ==================== 工作清单与工作推进 ====================
@router.get("/tasks/{university_id}")
def list_tasks(university_id: int, category: str | None = None, assigned_dept: str | None = None, status: str | None = None, user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    sql = "SELECT * FROM tasks WHERE university_id = ?"
    params: list = [university_id]
    if category:
        sql += " AND category = ?"
        params.append(category)
    if assigned_dept:
        sql += " AND assigned_dept = ?"
        params.append(assigned_dept)
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY id DESC"
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    return {"tasks": rows}


@router.post("/tasks")
def create_task(body: TaskCreate, user: dict = Depends(get_current_user)):
    assert_university_access(user, body.university_id, write=True)
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO tasks(university_id, title, category, source_ref, assigned_dept, due_date, status, priority, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (body.university_id, body.title, body.category, body.source_ref, body.assigned_dept, body.due_date, body.status, body.priority, body.notes),
        )
        task = row_to_dict(conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"ok": True, "task": task}


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"ok": True}
    set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
    with db_session() as conn:
        conn.execute(
            f"UPDATE tasks SET {set_sql}, updated_at = datetime('now','localtime') WHERE id = ?",
            [*updates.values(), task_id],
        )
        task = row_to_dict(conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())
    return {"ok": True, "task": task}


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int):
    with db_session() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return {"ok": True}


# ==================== 校领导批示（只读+批示） ====================
@router.post("/annotations")
def add_leader_annotation(body: AnnotationCreate, user: dict = Depends(get_current_user)):
    assert_university_access(user, body.university_id, write=True, allow_leader_annotation=True)
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO leader_annotations(university_id, target_type, target_id, author_name, content) VALUES (?, ?, ?, ?, ?)",
            (body.university_id, body.target_type, body.target_id, body.author_name, body.content),
        )
        row = row_to_dict(conn.execute("SELECT * FROM leader_annotations WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"ok": True, "annotation": row}


# ==================== 上位政策知识库 ====================
@router.get("/kb")
def list_kb_articles(kind: str | None = None):
    sql = "SELECT * FROM kb_articles WHERE is_published = 1"
    params: list = []
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    sql += " ORDER BY id DESC"
    with db_session() as conn:
        articles = rows_to_dicts(conn.execute(sql, params).fetchall())
        policies = rows_to_dicts(conn.execute("SELECT * FROM policies ORDER BY policy_code").fetchall())
    return {"policies": policies, "articles": articles}


# ==================== 办公小助手 ====================
@router.get("/office/{university_id}")
def list_office_records(university_id: int, kind: str | None = None, user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    sql = "SELECT * FROM office_records WHERE university_id = ?"
    params: list = [university_id]
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    sql += " ORDER BY id DESC"
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    for r in rows:
        r["meta"] = json.loads(r["meta_json"] or "{}")
    return {"records": rows}


@router.post("/office")
def create_office_record(body: OfficeRecordCreate, user: dict = Depends(get_current_user)):
    assert_university_access(user, body.university_id, write=True)
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO office_records(university_id, kind, title, meta_json, content) VALUES (?, ?, ?, ?, ?)",
            (body.university_id, body.kind, body.title, json.dumps(body.meta, ensure_ascii=False), body.content),
        )
        row = row_to_dict(conn.execute("SELECT * FROM office_records WHERE id = ?", (cur.lastrowid,)).fetchone())
    row["meta"] = body.meta
    return {"ok": True, "record": row}


@router.post("/office/{record_id}/extract-todos")
def extract_todos_from_minute(record_id: int):
    """Extract actionable lines from meeting minutes and insert them into Work Checklist."""
    with db_session() as conn:
        rec = row_to_dict(conn.execute("SELECT * FROM office_records WHERE id = ?", (record_id,)).fetchone())
        if not rec:
            raise HTTPException(status_code=404, detail="会议纪要不存在")
        lines = [ln.strip().lstrip("-•1234567890.、) ") for ln in (rec["content"] or "").splitlines() if ln.strip()]
        todo_lines = [ln for ln in lines if len(ln) >= 6][:10]
        created = 0
        for ln in todo_lines:
            conn.execute(
                """INSERT INTO tasks(university_id, title, category, source_ref, assigned_dept, status)
                   VALUES (?, ?, '日常事务', ?, '科研院', '未启动')""",
                (rec["university_id"], ln[:120], f"minute:{record_id}"),
            )
            created += 1
    return {"ok": True, "created_count": created}


@router.delete("/office/{record_id}")
def delete_office_record(record_id: int):
    with db_session() as conn:
        conn.execute("DELETE FROM office_records WHERE id = ?", (record_id,))
    return {"ok": True}
