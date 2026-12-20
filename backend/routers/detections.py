import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from database import db_session, row_to_dict, rows_to_dicts
from services.detection_engine import (
    compute_run_summary,
    generate_report_for_run,
    pause_detection,
    start_detection_background,
)
from services.report_exporter import export_report_docx, export_report_pdf, render_report_html
from services.security import assert_university_access, get_current_user, is_moe_user

router = APIRouter(prefix="/api/detections", tags=["detections"])


class LaunchDetectionRequest(BaseModel):
    university_id: int
    initiated_by_side: str = "university"
    compilation_id: int | None = None
    title: str = ""
    scope_type: str = "all"  # all | rigid | dimension | custom
    scope_value: list[str] = []  # e.g. ["A","B"] or ["A1.01","B1.01"]
    matter_type: str = "两者均涉及"
    document_ids: list[int]
    evaluator_model_ids: list[int]
    arbiter_model_id: int | None = None
    reporter_model_id: int | None = None
    auto_generate_report: bool = True
    skip_procedural: bool = True


class HumanReviewRequest(BaseModel):
    human_review_status: str = "已确认"  # 已确认 | 已修改
    final_verdict: str
    final_evidence_doc: str = ""
    final_evidence_clause: str = ""
    final_evidence_quote: str = ""
    final_fix_suggestion: str = ""
    human_note: str = ""
    reviewed_by: str = "审核专员"


class GenerateReportRequest(BaseModel):
    report_status: str = "待审核初稿"  # 待审核初稿 | 已审核定稿
    approved_by: str = ""


@router.get("/runs")
def list_runs(university_id: int | None = None, side: str | None = None, user: dict = Depends(get_current_user)):
    if not is_moe_user(user):
        university_id = user.get("university_id")
    sql = """SELECT r.*, u.name AS university_name, v.version_code
             FROM detection_runs r
             JOIN universities u ON u.id = r.university_id
             JOIN indicator_versions v ON v.id = r.version_id
             WHERE 1=1"""
    params: list = []
    if university_id is not None:
        sql += " AND r.university_id = ?"
        params.append(university_id)
    if side:
        sql += " AND r.initiated_by_side = ?"
        params.append(side)
    sql += " ORDER BY r.id DESC"
    with db_session() as conn:
        runs = rows_to_dicts(conn.execute(sql, params).fetchall())
        for r in runs:
            r["evaluator_model_ids"] = json.loads(r["evaluator_model_ids_json"] or "[]")
            r["document_ids"] = json.loads(r["document_ids_json"] or "[]")
            r["latest_report"] = row_to_dict(
                conn.execute(
                    "SELECT id, report_version, status, title, created_at FROM detection_reports WHERE run_id = ? ORDER BY report_version DESC LIMIT 1",
                    (r["id"],),
                ).fetchone()
            )
            stats = row_to_dict(
                conn.execute(
                    """SELECT
                          SUM(CASE WHEN final_verdict='已落实' THEN 1 ELSE 0 END) AS ok_cnt,
                          SUM(CASE WHEN final_verdict='部分落实' THEN 1 ELSE 0 END) AS part_cnt,
                          SUM(CASE WHEN final_verdict='未落实' THEN 1 ELSE 0 END) AS no_cnt,
                          SUM(CASE WHEN final_verdict='待验证' THEN 1 ELSE 0 END) AS todo_cnt,
                          SUM(CASE WHEN is_consistent=0 AND status='done' THEN 1 ELSE 0 END) AS div_cnt,
                          SUM(CASE WHEN high_risk=1 AND status='done' THEN 1 ELSE 0 END) AS risk_cnt
                       FROM checkpoint_arbitrations WHERE run_id = ?""",
                    (r["id"],),
                ).fetchone()
            )
            r["quick_stats"] = stats
    return {"runs": runs}


@router.post("/runs")
async def launch_detection_run(body: LaunchDetectionRequest, user: dict = Depends(get_current_user)):
    assert_university_access(user, body.university_id, write=True)
    if not body.document_ids:
        raise HTTPException(status_code=400, detail="请至少选择 1 份制度文件作为检测对象")
    if not body.evaluator_model_ids:
        raise HTTPException(status_code=400, detail="请至少选择 1 个初检模型（可在“模型配置”中添加自配 Key 模型）")

    with db_session() as conn:
        uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (body.university_id,)).fetchone())
        if not uni:
            raise HTTPException(status_code=404, detail="高校不存在")
        ver = row_to_dict(
            conn.execute("SELECT * FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone()
        )
        if not ver:
            raise HTTPException(status_code=400, detail="尚未导入检测指标体系")

        # Validate evaluator models
        q_m = ",".join("?" for _ in body.evaluator_model_ids)
        eval_models = rows_to_dicts(
            conn.execute(f"SELECT id, name FROM model_configs WHERE id IN ({q_m})", body.evaluator_model_ids).fetchall()
        )
        if len(eval_models) != len(set(body.evaluator_model_ids)):
            raise HTTPException(status_code=400, detail="部分选定的初检模型不存在")

        # Select checkpoints by scope
        cp_sql = "SELECT checkpoint_code FROM checkpoints WHERE version_id = ?"
        cp_params: list = [ver["id"]]
        if body.scope_type == "core":
            cp_sql += " AND importance_level = '核心必备'"
        elif body.scope_type == "rigid":
            cp_sql += " AND requirement_type IN ('必须落实', '明令禁止')"
        elif body.scope_type == "dimension" and body.scope_value:
            q_d = ",".join("?" for _ in body.scope_value)
            cp_sql += f" AND dim_code IN ({q_d})"
            cp_params.extend(body.scope_value)
        elif body.scope_type == "custom" and body.scope_value:
            q_c = ",".join("?" for _ in body.scope_value)
            cp_sql += f" AND checkpoint_code IN ({q_c})"
            cp_params.extend(body.scope_value)
        if body.skip_procedural and body.scope_type != "custom":
            cp_sql += " AND COALESCE(is_procedural, 0) = 0"
        cp_sql += " ORDER BY sort_order"
        cp_codes = [r["checkpoint_code"] for r in conn.execute(cp_sql, cp_params).fetchall()]
        if not cp_codes:
            raise HTTPException(status_code=400, detail="当前检测范围未匹配到任何检查点")

        title = body.title.strip() or f"{uni['short_name']}合规检测（{ver['version_code']}·{len(cp_codes)}项·{len(eval_models)}模型）"
        stage1_total = len(cp_codes) * len(eval_models)
        stage2_total = len(cp_codes)

        cur = conn.execute(
            """INSERT INTO detection_runs(
                   university_id, initiated_by_side, compilation_id, version_id, title,
                   scope_type, scope_value_json, matter_type, document_ids_json,
                   evaluator_model_ids_json, arbiter_model_id, reporter_model_id,
                   auto_generate_report, status, current_stage,
                   total_checkpoints, stage1_total, stage2_total
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '准备启动', ?, ?, ?)""",
            (
                body.university_id,
                body.initiated_by_side,
                body.compilation_id,
                ver["id"],
                title,
                body.scope_type,
                json.dumps(body.scope_value, ensure_ascii=False),
                body.matter_type,
                json.dumps(body.document_ids),
                json.dumps(body.evaluator_model_ids),
                body.arbiter_model_id,
                body.reporter_model_id,
                1 if body.auto_generate_report else 0,
                len(cp_codes),
                stage1_total,
                stage2_total,
            ),
        )
        run_id = cur.lastrowid

        # Pre-seed pending evaluation & arbitration rows for exact live tracking & resumability
        conn.executemany(
            """INSERT INTO checkpoint_evaluations(run_id, checkpoint_code, model_config_id, model_name, status)
               VALUES (?, ?, ?, ?, 'pending')""",
            [(run_id, code, m["id"], m["name"]) for code in cp_codes for m in eval_models],
        )
        conn.executemany(
            """INSERT INTO checkpoint_arbitrations(run_id, checkpoint_code, status)
               VALUES (?, ?, 'pending')""",
            [(run_id, code) for code in cp_codes],
        )
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, action, detail) VALUES (?, '系统', '启动多模型检测', ?)",
            (body.university_id, f"发起《{title}》，共 {len(cp_codes)} 项检查点 × {len(eval_models)} 个初检模型"),
        )

    start_detection_background(run_id)
    return {"ok": True, "run_id": run_id, "total_checkpoints": len(cp_codes), "stage1_total": stage1_total}


@router.get("/runs/{run_id}")
def get_run_detail(run_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise HTTPException(status_code=404, detail="检测任务不存在")
        assert_university_access(user, run["university_id"])
        reports = rows_to_dicts(
            conn.execute(
                "SELECT id, report_version, status, title, reporter_model_name, approved_by, approved_at, created_at FROM detection_reports WHERE run_id = ? ORDER BY report_version DESC",
                (run_id,),
            ).fetchall()
        )
        failed_evals = conn.execute(
            "SELECT COUNT(*) FROM checkpoint_evaluations WHERE run_id = ? AND status = 'failed'", (run_id,)
        ).fetchone()[0]
        failed_arbs = conn.execute(
            "SELECT COUNT(*) FROM checkpoint_arbitrations WHERE run_id = ? AND status = 'failed'", (run_id,)
        ).fetchone()[0]

    summary = compute_run_summary(run_id)
    return {
        "run": run,
        "summary": summary,
        "reports": reports,
        "failed_evals": failed_evals,
        "failed_arbs": failed_arbs,
    }


@router.post("/runs/{run_id}/pause")
def pause_run(run_id: int):
    signaled = pause_detection(run_id)
    return {"ok": True, "signaled": signaled}


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: int):
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT id FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise HTTPException(status_code=404, detail="检测任务不存在")
        # Reset failed rows to pending so resume retries them
        conn.execute(
            "UPDATE checkpoint_evaluations SET status='pending', error_msg='' WHERE run_id=? AND status='failed'",
            (run_id,),
        )
        conn.execute(
            "UPDATE checkpoint_arbitrations SET status='pending' WHERE run_id=? AND status='failed'",
            (run_id,),
        )
    start_detection_background(run_id)
    return {"ok": True}


@router.delete("/runs/{run_id}")
def delete_run(run_id: int):
    pause_detection(run_id)
    with db_session() as conn:
        conn.execute("DELETE FROM detection_runs WHERE id = ?", (run_id,))
    return {"ok": True}


@router.get("/runs/{run_id}/items")
def get_run_checkpoint_items(
    run_id: int,
    verdict: str | None = None,
    filter_mode: str | None = None,  # all | issues | issue_divergence | passed_divergence | all_divergence | high_risk
    dim_code: str | None = None,
    review_status: str | None = None,
    q: str | None = None,
    user: dict = Depends(get_current_user),
):
    """Return per-checkpoint arbitration records paired with every evaluator model's (M1/M2/M3) original output."""
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise HTTPException(status_code=404, detail="检测任务不存在")
        assert_university_access(user, run["university_id"])

        sql = """SELECT a.*, c.checkpoint_name, c.dim_code, c.dim_name, c.indicator_code,
                        c.requirement_type, c.fulfill_condition, c.policy_basis, c.policy_original_text,
                        c.veto_type, c.veto_condition
                 FROM checkpoint_arbitrations a
                 JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                 WHERE a.run_id = ?"""
        params: list = [run["version_id"], run_id]
        if verdict:
            sql += " AND (a.final_verdict = ? OR (a.final_verdict = '' AND a.arbiter_verdict = ?))"
            params.extend([verdict, verdict])
        if dim_code:
            sql += " AND c.dim_code = ?"
            params.append(dim_code)
        if review_status:
            sql += " AND a.human_review_status = ?"
            params.append(review_status)
        if filter_mode == "issues":
            sql += " AND a.final_has_issue = 1"
        elif filter_mode == "issue_divergence":
            sql += " AND a.final_has_issue = 1 AND a.is_consistent = 0"
        elif filter_mode == "passed_divergence":
            sql += " AND a.final_has_issue = 0 AND a.is_consistent = 0 AND a.status = 'done'"
        elif filter_mode == "all_divergence":
            sql += " AND a.is_consistent = 0 AND a.status = 'done'"
        elif filter_mode == "high_risk":
            sql += " AND a.high_risk = 1"
        if q:
            sql += " AND (a.checkpoint_code LIKE ? OR c.checkpoint_name LIKE ? OR a.issue_analysis LIKE ? OR a.decision_rationale LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like])
        sql += " ORDER BY c.sort_order ASC"

        items = rows_to_dicts(conn.execute(sql, params).fetchall())
        eval_rows = rows_to_dicts(
            conn.execute("SELECT * FROM checkpoint_evaluations WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
        )

    evals_by_cp: dict[str, list[dict]] = {}
    for ev in eval_rows:
        evals_by_cp.setdefault(ev["checkpoint_code"], []).append(ev)

    for it in items:
        it["evaluations"] = evals_by_cp.get(it["checkpoint_code"], [])

    return {"items": items}


@router.patch("/runs/{run_id}/items/{checkpoint_code}/review")
def review_checkpoint_item(run_id: int, checkpoint_code: str, body: HumanReviewRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT university_id FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise HTTPException(status_code=404, detail="检测任务不存在")
        assert_university_access(user, run["university_id"], write=True)
    if body.final_verdict not in ("已落实", "部分落实", "未落实", "待验证"):
        raise HTTPException(status_code=400, detail="判定仅支持：已落实 / 部分落实 / 未落实 / 待验证")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    has_issue = 0 if body.final_verdict == "已落实" else 1
    with db_session() as conn:
        row = conn.execute(
            "SELECT id FROM checkpoint_arbitrations WHERE run_id = ? AND checkpoint_code = ?",
            (run_id, checkpoint_code),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="检查点仲裁记录不存在")
        conn.execute(
            """UPDATE checkpoint_arbitrations
               SET human_review_status = ?, final_verdict = ?, final_has_issue = ?,
                   final_evidence_doc = ?, final_evidence_clause = ?, final_evidence_quote = ?,
                   final_fix_suggestion = ?, human_note = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
               WHERE run_id = ? AND checkpoint_code = ?""",
            (
                body.human_review_status,
                body.final_verdict,
                has_issue,
                body.final_evidence_doc,
                body.final_evidence_clause,
                body.final_evidence_quote,
                body.final_fix_suggestion,
                body.human_note,
                body.reviewed_by,
                now,
                now,
                run_id,
                checkpoint_code,
            ),
        )
        updated = row_to_dict(
            conn.execute(
                "SELECT * FROM checkpoint_arbitrations WHERE run_id = ? AND checkpoint_code = ?",
                (run_id, checkpoint_code),
            ).fetchone()
        )
    return {"ok": True, "item": updated}


@router.post("/runs/{run_id}/items/batch-confirm-consistent")
def batch_confirm_consistent_items(run_id: int, reviewed_by: str = "审核专员"):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        cur = conn.execute(
            """UPDATE checkpoint_arbitrations
               SET human_review_status = '已确认', reviewed_by = ?, reviewed_at = ?, updated_at = ?
               WHERE run_id = ? AND status = 'done' AND is_consistent = 1 AND human_review_status = '待复核'""",
            (reviewed_by, now, now, run_id),
        )
        cnt = cur.rowcount
    return {"ok": True, "confirmed_count": cnt}


@router.post("/runs/{run_id}/reports/generate")
async def trigger_report_generation(run_id: int, body: GenerateReportRequest):
    try:
        report = await generate_report_for_run(
            run_id,
            report_status=body.report_status,
            approved_by=body.approved_by,
        )
        if body.report_status == "已审核定稿":
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET status='completed', current_stage='已审核定稿并生成正式报告' WHERE id=?",
                    (run_id,),
                )
        return {"ok": True, "report": report}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"生成报告失败：{exc}")


@router.get("/reports/{report_id}")
def get_report_detail(report_id: int):
    with db_session() as conn:
        rep = row_to_dict(conn.execute("SELECT * FROM detection_reports WHERE id = ?", (report_id,)).fetchone())
    if not rep:
        raise HTTPException(status_code=404, detail="报告不存在")
    rep["summary"] = json.loads(rep["summary_json"] or "{}")
    rep["narrative"] = json.loads(rep["narrative_json"] or "{}")
    return {"report": rep}


@router.get("/reports/{report_id}/preview-html", response_class=HTMLResponse)
def preview_report_html(report_id: int, include_audit_trail: bool = True, mode: str = "compact", user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rep = row_to_dict(conn.execute("SELECT university_id FROM detection_reports WHERE id = ?", (report_id,)).fetchone())
        if not rep:
            raise HTTPException(status_code=404, detail="报告不存在")
        assert_university_access(user, rep["university_id"])
    try:
        return HTMLResponse(content=render_report_html(report_id, include_audit_trail=include_audit_trail, mode=mode))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/reports/{report_id}/export-docx")
def download_report_docx(report_id: int, include_audit_trail: bool = True, mode: str = "compact", user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rep = row_to_dict(conn.execute("SELECT university_id FROM detection_reports WHERE id = ?", (report_id,)).fetchone())
        if not rep:
            raise HTTPException(status_code=404, detail="报告不存在")
        assert_university_access(user, rep["university_id"])
    try:
        path = export_report_docx(report_id, include_audit_trail=include_audit_trail, mode=mode)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"导出 Word 失败：{exc}")
    return FileResponse(
        path=str(path),
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/reports/{report_id}/export-pdf")
def download_report_pdf(report_id: int, include_audit_trail: bool = True, mode: str = "compact", user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rep = row_to_dict(conn.execute("SELECT university_id FROM detection_reports WHERE id = ?", (report_id,)).fetchone())
        if not rep:
            raise HTTPException(status_code=404, detail="报告不存在")
        assert_university_access(user, rep["university_id"])
    try:
        path = export_report_pdf(report_id, include_audit_trail=include_audit_trail, mode=mode)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"导出 PDF 失败：{exc}")
    return FileResponse(
        path=str(path),
        filename=path.name,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/runs/{run_id}/convert-to-fixes")
def convert_run_issues_to_fixes(run_id: int):
    """Push all confirmed problem checkpoints of a run into Self-Fix workspace & Work Checklist."""
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise HTTPException(status_code=404, detail="检测任务不存在")
        issues = rows_to_dicts(
            conn.execute(
                """SELECT a.*, c.checkpoint_name, c.policy_basis
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ? AND a.final_has_issue = 1""",
                (run["version_id"], run_id),
            ).fetchall()
        )
        created = 0
        for it in issues:
            exists = conn.execute(
                "SELECT id FROM fix_items WHERE university_id = ? AND run_id = ? AND checkpoint_code = ?",
                (run["university_id"], run_id, it["checkpoint_code"]),
            ).fetchone()
            if exists:
                continue
            fv = it["final_verdict"] or it["arbiter_verdict"]
            orig = f"《{it['final_evidence_doc']}》{it['final_evidence_clause']}：{it['final_evidence_quote']}" if it.get("final_evidence_quote") else "原制度暂无对应条款"
            sug = it["final_fix_suggestion"] or it["fix_suggestion"] or ""
            conn.execute(
                """INSERT INTO fix_items(
                       university_id, run_id, checkpoint_code, checkpoint_name, verdict,
                       issue_analysis, original_clause, suggested_clause, target_position, policy_basis, status, assigned_dept
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '待处理', '科研院')""",
                (
                    run["university_id"],
                    run_id,
                    it["checkpoint_code"],
                    it["checkpoint_name"],
                    fv,
                    it["issue_analysis"] or "",
                    orig,
                    sug,
                    "待确定拟插入章节" if fv != "待验证" else "需上传运行佐证材料",
                    it["policy_basis"] or "",
                ),
            )
            conn.execute(
                """INSERT INTO tasks(university_id, title, category, source_ref, assigned_dept, status, priority)
                   VALUES (?, ?, '检测问题转化', ?, '科研院', '未启动', ?)""",
                (
                    run["university_id"],
                    f"[{it['checkpoint_code']}] {it['checkpoint_name']}（{fv}）",
                    f"run:{run_id}:{it['checkpoint_code']}",
                    "高" if it["high_risk"] or fv == "未落实" else "中",
                ),
            )
            created += 1
        conn.execute(
            "INSERT INTO activity_logs(university_id, actor_name, action, detail) VALUES (?, '高校诚信专员', '问题转入自我修复', ?)",
            (run["university_id"], f"将检测任务 #{run_id} 的 {created} 项问题转入自我修复与工作清单"),
        )
    return {"ok": True, "created_count": created}
