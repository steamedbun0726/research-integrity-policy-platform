import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from database import db_session, row_to_dict, rows_to_dicts
from services.security import get_current_user, require_moe

router = APIRouter(prefix="/api/moe", tags=["moe"], dependencies=[Depends(get_current_user)])


class CompilationAuditRequest(BaseModel):
    moe_review_status: str  # 审核通过 | 完善建议 | 退回补正
    moe_review_comment: str = ""
    moe_reviewed_by: str = "教育部监管干部"


class CampaignCreate(BaseModel):
    title: str
    target_scope: str = "全部接入高校"
    due_date: str = ""
    method: str = "系统提醒 + 服务指引"
    description: str = ""


class KbPublishRequest(BaseModel):
    kind: str  # interpretation | case | faq
    title: str
    tag: str = ""
    summary: str = ""
    content: str
    source_label: str = "教育部科教司"


@router.get("/dashboard")
def get_moe_dashboard(user: dict = Depends(get_current_user)):
    require_moe(user)
    """100% real anonymized macro aggregation across connected universities (zero scores/rankings/fake stats)."""
    with db_session() as conn:
        total_unis = conn.execute("SELECT COUNT(*) FROM universities WHERE status = '正常'").fetchone()[0]
        submitted_unis = conn.execute(
            "SELECT COUNT(DISTINCT university_id) FROM compilations WHERE status IN ('已报送','审核通过','需完善','已退回')"
        ).fetchone()[0]
        pending_audits = conn.execute(
            "SELECT COUNT(*) FROM compilations WHERE moe_review_status = '待审核'"
        ).fetchone()[0]
        selfchecked_unis = conn.execute(
            "SELECT COUNT(DISTINCT university_id) FROM detection_runs WHERE status IN ('awaiting_review', 'completed')"
        ).fetchone()[0]
        active_campaigns = conn.execute(
            "SELECT COUNT(*) FROM moe_campaigns WHERE status = '进行中'"
        ).fetchone()[0]

        # Real anonymous TOP8 frequent issue checkpoints across latest completed/awaiting_review run per university
        top_issues = rows_to_dicts(
            conn.execute(
                """WITH latest_runs AS (
                       SELECT university_id, MAX(id) AS run_id
                       FROM detection_runs
                       WHERE status IN ('awaiting_review', 'completed')
                       GROUP BY university_id
                   )
                   SELECT a.checkpoint_code, c.checkpoint_name, c.dim_code,
                          COUNT(DISTINCT lr.university_id) AS uni_count
                   FROM latest_runs lr
                   JOIN detection_runs r ON r.id = lr.run_id
                   JOIN checkpoint_arbitrations a ON a.run_id = lr.run_id AND a.final_has_issue = 1
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = r.version_id
                   GROUP BY a.checkpoint_code, c.checkpoint_name, c.dim_code
                   ORDER BY uni_count DESC, a.checkpoint_code ASC
                   LIMIT 8"""
            ).fetchall()
        )

        # Anonymized university self-check progress (never exposes real school name in monitor table)
        uni_rows = rows_to_dicts(conn.execute("SELECT id, status FROM universities ORDER BY id").fetchall())
        anon_progress = []
        for idx, u in enumerate(uni_rows, 1):
            uid = u["id"]
            comp = row_to_dict(
                conn.execute("SELECT version_label, status, moe_review_status FROM compilations WHERE university_id = ? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
            )
            run = row_to_dict(
                conn.execute("SELECT id, status, total_checkpoints, stage2_done FROM detection_runs WHERE university_id = ? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
            )
            fix = row_to_dict(
                conn.execute(
                    "SELECT COUNT(*) AS tot, SUM(CASE WHEN status IN ('已完成','已补证') THEN 1 ELSE 0 END) AS done FROM fix_items WHERE university_id = ?",
                    (uid,),
                ).fetchone()
            )
            doc_cnt = conn.execute("SELECT COUNT(*) FROM documents WHERE university_id = ? AND effective_status = '现行有效'", (uid,)).fetchone()[0]
            if run and run["total_checkpoints"]:
                cov = round((run["stage2_done"] / run["total_checkpoints"]) * 100)
                st_label = "正常推进" if run["status"] in ("awaiting_review", "completed") else "检测进行中"
            else:
                cov = 0
                st_label = "尚未开展自检（建议服务引导）"

            anon_progress.append(
                {
                    "anon_label": f"接入高校 #{idx:02d}",
                    "active_doc_count": doc_cnt,
                    "compilation_version": comp["version_label"] if comp else "未报送",
                    "compilation_status": comp["moe_review_status"] or comp["status"] if comp else "未报送",
                    "coverage_pct": cov,
                    "fix_progress": f"{fix['done'] or 0}/{fix['tot'] or 0}" if fix and fix["tot"] else "—",
                    "service_tag": st_label,
                }
            )

        ver = row_to_dict(
            conn.execute("SELECT version_code, title, total_checkpoints FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone()
        )

    return {
        "kpis": {
            "total_universities": total_unis,
            "submitted_universities": submitted_unis,
            "submit_rate": round((submitted_unis / total_unis) * 100) if total_unis else 0,
            "selfchecked_universities": selfchecked_unis,
            "selfcheck_rate": round((selfchecked_unis / total_unis) * 100) if total_unis else 0,
            "pending_audits": pending_audits,
            "active_campaigns": active_campaigns,
        },
        "active_version": ver,
        "top_issues": top_issues,
        "anon_progress": anon_progress,
    }


@router.get("/compilations")
def list_submitted_compilations(status: str | None = None, user: dict = Depends(get_current_user)):
    require_moe(user)
    sql = """SELECT c.*, u.name AS university_name, u.region
             FROM compilations c
             JOIN universities u ON u.id = c.university_id
             WHERE c.submitted_at != ''"""
    params: list = []
    if status:
        sql += " AND c.moe_review_status = ?"
        params.append(status)
    sql += " ORDER BY c.id DESC"
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
        for r in rows:
            doc_ids = json.loads(r["document_ids_json"] or "[]")
            r["document_ids"] = doc_ids
            if doc_ids:
                q = ",".join("?" for _ in doc_ids)
                r["documents"] = rows_to_dicts(
                    conn.execute(
                        f"SELECT id, title, doc_no, effective_status, category, clause_count FROM documents WHERE id IN ({q})",
                        doc_ids,
                    ).fetchall()
                )
            else:
                r["documents"] = []
    return {"compilations": rows}


@router.post("/compilations/{compilation_id}/audit")
def audit_compilation(compilation_id: int, body: CompilationAuditRequest, user: dict = Depends(get_current_user)):
    require_moe(user)
    status_map = {
        "审核通过": "审核通过",
        "完善建议": "需完善",
        "退回补正": "已退回",
    }
    if body.moe_review_status not in status_map:
        raise HTTPException(status_code=400, detail="审核意见仅支持：审核通过 / 完善建议 / 退回补正")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        comp = row_to_dict(conn.execute("SELECT * FROM compilations WHERE id = ?", (compilation_id,)).fetchone())
        if not comp:
            raise HTTPException(status_code=404, detail="报送汇编不存在")
        conn.execute(
            """UPDATE compilations
               SET status = ?, moe_review_status = ?, moe_review_comment = ?, moe_reviewed_by = ?, moe_reviewed_at = ?
               WHERE id = ?""",
            (status_map[body.moe_review_status], body.moe_review_status, body.moe_review_comment, body.moe_reviewed_by, now, compilation_id),
        )
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, actor_role, action, detail) VALUES (?, ?, 'moe_officer', '教育部汇编审核', ?)",
            (comp["university_id"], body.moe_reviewed_by, f"对《{comp['title']}》出具意见：{body.moe_review_status}。{body.moe_review_comment}"),
        )
    return {"ok": True}


@router.get("/campaigns")
def list_campaigns():
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute("SELECT * FROM moe_campaigns ORDER BY id DESC").fetchall())
    return {"campaigns": rows}


@router.post("/campaigns")
def create_campaign(body: CampaignCreate, user: dict = Depends(get_current_user)):
    require_moe(user)
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO moe_campaigns(title, target_scope, due_date, method, description) VALUES (?, ?, ?, ?, ?)",
            (body.title, body.target_scope, body.due_date, body.method, body.description),
        )
        cid = cur.lastrowid
        # Sync as service tasks to all active universities
        unis = conn.execute("SELECT id FROM universities WHERE status = '正常'").fetchall()
        for u in unis:
            conn.execute(
                """INSERT INTO tasks(university_id, title, category, source_ref, assigned_dept, due_date, status, notes)
                   VALUES (?, ?, '教育部专项', ?, '科研院', ?, '未启动', ?)""",
                (u["id"], f"【服务专项】{body.title}", f"campaign:{cid}", body.due_date, body.description),
            )
        row = row_to_dict(conn.execute("SELECT * FROM moe_campaigns WHERE id = ?", (cid,)).fetchone())
    return {"ok": True, "campaign": row}


@router.post("/kb/publish")
def publish_kb_article(body: KbPublishRequest, user: dict = Depends(get_current_user)):
    require_moe(user)
    if body.kind not in ("interpretation", "case", "faq"):
        raise HTTPException(status_code=400, detail="类型仅支持 interpretation / case / faq")
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO kb_articles(kind, title, tag, summary, content, source_label, is_published) VALUES (?, ?, ?, ?, ?, ?, 1)",
            (body.kind, body.title, body.tag, body.summary, body.content, body.source_label),
        )
        row = row_to_dict(conn.execute("SELECT * FROM kb_articles WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"ok": True, "article": row}


@router.delete("/kb/{article_id}")
def delete_kb_article(article_id: int, user: dict = Depends(get_current_user)):
    require_moe(user)
    with db_session() as conn:
        conn.execute("DELETE FROM kb_articles WHERE id = ?", (article_id,))
    return {"ok": True}
