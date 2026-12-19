import json
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import UPLOAD_DIR, ensure_dirs
from database import db_session, row_to_dict, rows_to_dicts
from services.compilation_builder import export_compilation_docx
from services.doc_parser import parse_document_file
from services.security import assert_university_access, get_current_user

router = APIRouter(prefix="/api/documents", tags=["documents"])


class DocumentUpdate(BaseModel):
    title: str | None = None
    doc_no: str | None = None
    issue_date: str | None = None
    effective_status: str | None = None
    replaced_by: str | None = None
    category: str | None = None
    department: str | None = None


class CompilationCreate(BaseModel):
    university_id: int
    version_label: str
    title: str = ""
    document_ids: list[int]
    revision_note: str = ""


@router.get("")
def list_documents(university_id: int, effective_status: str | None = None, category: str | None = None, q: str | None = None, user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    sql = """SELECT id, university_id, title, original_filename, file_type, doc_no, issue_date,
                    effective_status, replaced_by, category, source_channel, department,
                    char_count, clause_count, created_at, updated_at
             FROM documents WHERE university_id = ?"""
    params: list = [university_id]
    if effective_status:
        sql += " AND effective_status = ?"
        params.append(effective_status)
    if category:
        sql += " AND category = ?"
        params.append(category)
    if q:
        sql += " AND (title LIKE ? OR doc_no LIKE ? OR full_text LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])
    sql += " ORDER BY CASE effective_status WHEN '现行有效' THEN 1 WHEN '待发布' THEN 2 WHEN '征求意见稿' THEN 3 ELSE 4 END, id ASC"

    with db_session() as conn:
        docs = rows_to_dicts(conn.execute(sql, params).fetchall())
    return {"documents": docs}


@router.get("/{doc_id}")
def get_document_detail(doc_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        doc = row_to_dict(conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone())
        if not doc:
            raise HTTPException(status_code=404, detail="制度文件不存在")
        assert_university_access(user, doc["university_id"])
        clauses = rows_to_dicts(
            conn.execute("SELECT * FROM document_clauses WHERE document_id = ? ORDER BY sort_order", (doc_id,)).fetchall()
        )
    return {"document": doc, "clauses": clauses}


@router.get("/{doc_id}/clauses/search")
def search_university_clauses(doc_id: int, q: str = ""):
    with db_session() as conn:
        if q:
            rows = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM document_clauses WHERE document_id = ? AND (content LIKE ? OR clause_no LIKE ?) ORDER BY sort_order LIMIT 60",
                    (doc_id, f"%{q}%", f"%{q}%"),
                ).fetchall()
            )
        else:
            rows = rows_to_dicts(
                conn.execute("SELECT * FROM document_clauses WHERE document_id = ? ORDER BY sort_order LIMIT 60", (doc_id,)).fetchall()
            )
    return {"clauses": rows}


@router.get("/university/{university_id}/clauses")
def search_all_clauses_for_university(university_id: int, q: str = "", user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    with db_session() as conn:
        sql = """SELECT c.*, d.title AS doc_title, d.doc_no, d.effective_status
                 FROM document_clauses c
                 JOIN documents d ON d.id = c.document_id
                 WHERE d.university_id = ?"""
        params: list = [university_id]
        if q:
            sql += " AND (c.content LIKE ? OR c.clause_no LIKE ? OR d.title LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like])
        sql += " ORDER BY d.id, c.sort_order LIMIT 120"
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    return {"clauses": rows}


@router.post("/upload")
async def upload_document(
    university_id: int = Form(...),
    source_channel: str = Form("本地上传"),
    department: str = Form("校级"),
    effective_status: str = Form(""),
    category: str = Form(""),
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    assert_university_access(user, university_id, write=True)
    ensure_dirs()
    if not file.filename:
        raise HTTPException(status_code=400, detail="请选择文件")
    ext = Path(file.filename).suffix.lower()
    if ext not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(status_code=400, detail="仅支持上传 PDF、DOCX、TXT、MD 格式制度文件")

    uni_dir = UPLOAD_DIR / f"uni_{university_id}"
    uni_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    dest = uni_dir / f"{ts}_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        parsed = parse_document_file(dest, original_filename=file.filename)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"文件解析失败：{exc}")

    eff = effective_status.strip() or parsed["effective_status"]
    cat = category.strip() or parsed["category"]

    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO documents(
                   university_id, title, original_filename, file_path, file_type,
                   doc_no, issue_date, effective_status, replaced_by, category,
                   source_channel, department, char_count, clause_count, full_text
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                university_id,
                parsed["title"],
                file.filename,
                str(dest),
                parsed["file_type"],
                parsed["doc_no"],
                parsed["issue_date"],
                eff,
                parsed["replaced_by"],
                cat,
                source_channel,
                department,
                parsed["char_count"],
                parsed["clause_count"],
                parsed["full_text"],
            ),
        )
        doc_id = cur.lastrowid
        if parsed["clauses"]:
            conn.executemany(
                """INSERT INTO document_clauses(document_id, chapter, clause_no, content, sort_order)
                   VALUES (?, ?, ?, ?, ?)""",
                [(doc_id, c["chapter"], c["clause_no"], c["content"], c["sort_order"]) for c in parsed["clauses"]],
            )
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, action, detail) VALUES (?, '系统', '上传制度文件', ?)",
            (university_id, f"上传并解析《{parsed['title']}》（{parsed['clause_count']}条条款）"),
        )
        doc = row_to_dict(conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone())
    return {"ok": True, "document": doc}


@router.patch("/{doc_id}")
def update_document(doc_id: int, body: DocumentUpdate, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        existing = row_to_dict(conn.execute("SELECT university_id FROM documents WHERE id = ?", (doc_id,)).fetchone())
        if not existing:
            raise HTTPException(status_code=404, detail="制度文件不存在")
        assert_university_access(user, existing["university_id"], write=True)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"ok": True}
    set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
    with db_session() as conn:
        conn.execute(
            f"UPDATE documents SET {set_clause}, updated_at = datetime('now','localtime') WHERE id = ?",
            [*updates.values(), doc_id],
        )
        doc = row_to_dict(conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone())
    return {"ok": True, "document": doc}


@router.delete("/{doc_id}")
def delete_document(doc_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        existing = row_to_dict(conn.execute("SELECT university_id FROM documents WHERE id = ?", (doc_id,)).fetchone())
        if existing:
            assert_university_access(user, existing["university_id"], write=True)
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    return {"ok": True}


# ==================== 制度汇编管理 ====================
@router.get("/compilations/list")
def list_compilations(university_id: int, user: dict = Depends(get_current_user)):
    assert_university_access(user, university_id)
    with db_session() as conn:
        rows = rows_to_dicts(
            conn.execute("SELECT * FROM compilations WHERE university_id = ? ORDER BY id DESC", (university_id,)).fetchall()
        )
    for r in rows:
        r["document_ids"] = json.loads(r["document_ids_json"] or "[]")
    return {"compilations": rows}


@router.post("/compilations")
def create_compilation(body: CompilationCreate, user: dict = Depends(get_current_user)):
    assert_university_access(user, body.university_id, write=True)
    if not body.document_ids:
        raise HTTPException(status_code=400, detail="请至少选择 1 份现行有效制度文件入编")
    with db_session() as conn:
        uni = row_to_dict(conn.execute("SELECT name FROM universities WHERE id = ?", (body.university_id,)).fetchone())
        title = body.title.strip() or f"{uni['name']}科研诚信与学风建设制度汇编（{body.version_label}）"
        cur = conn.execute(
            """INSERT INTO compilations(university_id, version_label, title, status, document_ids_json, revision_note)
               VALUES (?, ?, ?, '已发布', ?, ?)""",
            (body.university_id, body.version_label.strip(), title, json.dumps(body.document_ids), body.revision_note),
        )
        cid = cur.lastrowid
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, action, detail) VALUES (?, '高校诚信专员', '生成制度汇编', ?)",
            (body.university_id, f"生成 {title}（收录 {len(body.document_ids)} 件制度）"),
        )
        comp = row_to_dict(conn.execute("SELECT * FROM compilations WHERE id = ?", (cid,)).fetchone())
    comp["document_ids"] = body.document_ids
    return {"ok": True, "compilation": comp}


@router.post("/compilations/{compilation_id}/submit")
def submit_compilation_to_moe(compilation_id: int, user: dict = Depends(get_current_user)):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        comp = row_to_dict(conn.execute("SELECT * FROM compilations WHERE id = ?", (compilation_id,)).fetchone())
        if not comp:
            raise HTTPException(status_code=404, detail="汇编不存在")
        assert_university_access(user, comp["university_id"], write=True)
        conn.execute(
            """UPDATE compilations
               SET status = '已报送', submitted_at = ?, moe_review_status = '待审核'
               WHERE id = ?""",
            (now, compilation_id),
        )
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, action, detail) VALUES (?, '高校诚信专员', '报送制度汇编', ?)",
            (comp["university_id"], f"将《{comp['title']}》报送至教育部端审核"),
        )
    return {"ok": True, "submitted_at": now}


@router.get("/compilations/{compilation_id}/export-docx")
def download_compilation_docx(compilation_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        comp = row_to_dict(conn.execute("SELECT university_id FROM compilations WHERE id = ?", (compilation_id,)).fetchone())
        if not comp:
            raise HTTPException(status_code=404, detail="汇编不存在")
        assert_university_access(user, comp["university_id"])
    try:
        path = export_compilation_docx(compilation_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return FileResponse(
        path=str(path),
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
