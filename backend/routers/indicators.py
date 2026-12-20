import json
import shutil
from datetime import datetime
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Cm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from config import EXPORT_DIR, UPLOAD_DIR, ensure_dirs
from database import db_session, row_to_dict, rows_to_dicts
from services.enrichment import apply_v21_enrichment
from services.excel_importer import import_indicator_excel
from services.security import assert_university_access, get_current_user, is_moe_user, require_moe

router = APIRouter(prefix="/api/indicators", tags=["indicators"], dependencies=[Depends(get_current_user)])


class CheckpointMetaPatch(BaseModel):
    importance_level: str | None = None
    is_procedural: int | None = None
    boundary_domain: str | None = None
    severity_scope: str | None = None
    checklist_item: str | None = None


class ChecklistMappingPut(BaseModel):
    university_id: int
    status: str = "已收集"  # 待收集 | 已收集 | 不适用
    document_ids: list[int] = []
    note: str = ""


class BenchmarkCreate(BaseModel):
    dim_code: str
    dim_name: str
    indicator_code: str = ""
    topic_title: str
    source_university: str
    source_doc_title: str
    clause_no: str = ""
    clause_text: str
    highlight_note: str = ""
    domain_tag: str = "通用基础"


@router.get("/versions")
def list_versions():
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute("SELECT * FROM indicator_versions ORDER BY is_active DESC, id DESC").fetchall())
    return {"versions": rows}


@router.get("/active")
def get_active_indicator_system(
    version_id: int | None = None,
    dim_code: str | None = None,
    requirement_type: str | None = None,
    importance_level: str | None = None,
    boundary_domain: str | None = None,
    severity_scope: str | None = None,
    exclude_procedural: bool = False,
    q: str | None = None,
):
    with db_session() as conn:
        if version_id:
            ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE id = ?", (version_id,)).fetchone())
        else:
            ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone())
        if not ver:
            raise HTTPException(status_code=404, detail="尚未导入任何指标体系版本")

        vid = ver["id"]
        indicators = rows_to_dicts(
            conn.execute("SELECT * FROM indicators WHERE version_id = ? ORDER BY sort_order", (vid,)).fetchall()
        )

        cp_sql = "SELECT * FROM checkpoints WHERE version_id = ?"
        params: list = [vid]
        if dim_code:
            cp_sql += " AND dim_code = ?"
            params.append(dim_code)
        if requirement_type:
            cp_sql += " AND requirement_type = ?"
            params.append(requirement_type)
        if importance_level:
            cp_sql += " AND importance_level = ?"
            params.append(importance_level)
        if boundary_domain:
            cp_sql += " AND boundary_domain = ?"
            params.append(boundary_domain)
        if severity_scope:
            cp_sql += " AND severity_scope = ?"
            params.append(severity_scope)
        if exclude_procedural:
            cp_sql += " AND COALESCE(is_procedural, 0) = 0"
        if q:
            cp_sql += " AND (checkpoint_code LIKE ? OR checkpoint_name LIKE ? OR fulfill_condition LIKE ? OR policy_basis LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like])
        cp_sql += " ORDER BY sort_order"
        checkpoints = rows_to_dicts(conn.execute(cp_sql, params).fetchall())

        matrix = rows_to_dicts(conn.execute("SELECT * FROM matter_matrix WHERE version_id = ? ORDER BY id", (vid,)).fetchall())
        policies = rows_to_dicts(conn.execute("SELECT * FROM policies WHERE version_id = ? ORDER BY policy_code", (vid,)).fetchall())

        dim_stats = rows_to_dicts(
            conn.execute(
                """SELECT dim_code, dim_name, COUNT(*) AS checkpoint_count,
                          SUM(CASE WHEN importance_level = '核心必备' THEN 1 ELSE 0 END) AS core_count,
                          SUM(CASE WHEN COALESCE(is_procedural, 0) = 1 THEN 1 ELSE 0 END) AS procedural_count,
                          SUM(CASE WHEN requirement_type IN ('必须落实','明令禁止') THEN 1 ELSE 0 END) AS rigid_count
                   FROM checkpoints WHERE version_id = ? GROUP BY dim_code, dim_name ORDER BY dim_code""",
                (vid,),
            ).fetchall()
        )
        imp_stats = rows_to_dicts(
            conn.execute(
                "SELECT importance_level, COUNT(*) AS cnt FROM checkpoints WHERE version_id = ? GROUP BY importance_level",
                (vid,),
            ).fetchall()
        )
        boundary_stats = rows_to_dicts(
            conn.execute(
                "SELECT boundary_domain, COUNT(*) AS cnt FROM checkpoints WHERE version_id = ? GROUP BY boundary_domain",
                (vid,),
            ).fetchall()
        )
        severity_stats = rows_to_dicts(
            conn.execute(
                "SELECT severity_scope, COUNT(*) AS cnt FROM checkpoints WHERE version_id = ? GROUP BY severity_scope",
                (vid,),
            ).fetchall()
        )

    return {
        "version": ver,
        "dimensions": dim_stats,
        "importance_stats": imp_stats,
        "boundary_stats": boundary_stats,
        "severity_stats": severity_stats,
        "indicators": indicators,
        "checkpoints": checkpoints,
        "matter_matrix": matrix,
        "policies": policies,
    }


@router.patch("/checkpoints/{checkpoint_id}")
def update_checkpoint_classification(
    checkpoint_id: int,
    body: CheckpointMetaPatch,
    user: dict = Depends(get_current_user),
):
    with db_session() as conn:
        cp = row_to_dict(conn.execute("SELECT * FROM checkpoints WHERE id = ?", (checkpoint_id,)).fetchone())
        if not cp:
            raise HTTPException(status_code=404, detail="检查点不存在")
        updates: dict = {}
        if body.importance_level is not None:
            updates["importance_level"] = body.importance_level
        if body.is_procedural is not None:
            updates["is_procedural"] = 1 if body.is_procedural else 0
            if updates["is_procedural"] == 1 and body.importance_level is None:
                updates["importance_level"] = "程序参考"
        if body.boundary_domain is not None:
            updates["boundary_domain"] = body.boundary_domain
        if body.severity_scope is not None:
            updates["severity_scope"] = body.severity_scope
        if body.checklist_item is not None:
            updates["checklist_item"] = body.checklist_item
        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE checkpoints SET {set_clause} WHERE id = ?", [*updates.values(), checkpoint_id])
        updated = row_to_dict(conn.execute("SELECT * FROM checkpoints WHERE id = ?", (checkpoint_id,)).fetchone())
    return {"ok": True, "checkpoint": updated}


@router.get("/checklist")
def get_collection_checklist(
    university_id: int | None = None,
    include_procedural: bool = False,
    user: dict = Depends(get_current_user),
):
    """Structured checklist of policy points for universities to collect institutional files before evaluation."""
    if not is_moe_user(user):
        university_id = user.get("university_id")
    elif university_id is not None:
        assert_university_access(user, university_id)

    with db_session() as conn:
        ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone())
        if not ver:
            raise HTTPException(status_code=404, detail="尚未导入任何指标体系版本")
        vid = ver["id"]
        indicators = rows_to_dicts(conn.execute("SELECT * FROM indicators WHERE version_id = ? ORDER BY sort_order", (vid,)).fetchall())
        cp_sql = "SELECT * FROM checkpoints WHERE version_id = ?"
        if not include_procedural:
            cp_sql += " AND COALESCE(is_procedural, 0) = 0"
        cp_sql += " ORDER BY sort_order"
        cps = rows_to_dicts(conn.execute(cp_sql, (vid,)).fetchall())

        mappings: dict[str, dict] = {}
        if university_id is not None:
            mrows = rows_to_dicts(
                conn.execute("SELECT * FROM checklist_mappings WHERE university_id = ?", (university_id,)).fetchall()
            )
            for m in mrows:
                m["document_ids"] = json.loads(m.get("document_ids_json") or "[]")
                mappings[m["indicator_code"]] = m

    cps_by_ind: dict[str, list[dict]] = {}
    for cp in cps:
        cps_by_ind.setdefault(cp["indicator_code"], []).append(cp)

    groups_by_dim: dict[str, dict] = {}
    total_items = 0
    collected_items = 0
    for ind in indicators:
        ic = ind["indicator_code"]
        ind_cps = cps_by_ind.get(ic, [])
        if not ind_cps:
            continue
        total_items += 1
        mp = mappings.get(ic) or {"status": "待收集", "document_ids": [], "note": ""}
        if mp["status"] in ("已收集", "不适用"):
            collected_items += 1

        # Aggregate importance & domain tags from checkpoints
        imp_set = {c.get("importance_level") or "核心必备" for c in ind_cps}
        importance = "核心必备" if "核心必备" in imp_set else ("建议完善" if "建议完善" in imp_set else "程序参考")
        domains = sorted({c.get("boundary_domain") or "通用基础" for c in ind_cps})
        severities = sorted({c.get("severity_scope") or "不区分" for c in ind_cps if (c.get("severity_scope") or "不区分") != "不区分"})
        policy_bases = []
        for c in ind_cps:
            pb = (c.get("policy_basis") or "").strip()
            if pb and pb not in policy_bases:
                policy_bases.append(pb)

        d_code = ind["dim_code"]
        if d_code not in groups_by_dim:
            groups_by_dim[d_code] = {
                "dim_code": d_code,
                "dim_name": ind["dim_name"],
                "items": [],
            }
        groups_by_dim[d_code]["items"].append(
            {
                "indicator_code": ic,
                "indicator_name": ind["indicator_name"],
                "group_name": ind.get("group_name") or "",
                "importance_level": importance,
                "boundary_domains": domains,
                "severity_scopes": severities,
                "policy_basis": "；".join(policy_bases[:3]),
                "checkpoint_count": len(ind_cps),
                "checkpoints": [
                    {
                        "id": c["id"],
                        "checkpoint_code": c["checkpoint_code"],
                        "checkpoint_name": c["checkpoint_name"],
                        "importance_level": c.get("importance_level") or "核心必备",
                        "is_procedural": c.get("is_procedural") or 0,
                        "boundary_domain": c.get("boundary_domain") or "通用基础",
                        "severity_scope": c.get("severity_scope") or "不区分",
                        "checklist_item": c.get("checklist_item") or c["checkpoint_name"],
                        "policy_basis": c.get("policy_basis") or "",
                    }
                    for c in ind_cps
                ],
                "mapping": mp,
            }
        )

    return {
        "version": ver,
        "include_procedural": include_procedural,
        "total_indicators": total_items,
        "collected_indicators": collected_items,
        "dimensions": [groups_by_dim[k] for k in sorted(groups_by_dim.keys())],
    }


@router.put("/checklist-mappings/{indicator_code}")
def upsert_checklist_mapping(
    indicator_code: str,
    body: ChecklistMappingPut,
    user: dict = Depends(get_current_user),
):
    assert_university_access(user, body.university_id, write=True)
    with db_session() as conn:
        conn.execute(
            """INSERT INTO checklist_mappings(university_id, indicator_code, status, document_ids_json, note, updated_at)
               VALUES (?, ?, ?, ?, ?, datetime('now', 'localtime'))
               ON CONFLICT(university_id, indicator_code) DO UPDATE SET
                   status = excluded.status,
                   document_ids_json = excluded.document_ids_json,
                   note = excluded.note,
                   updated_at = datetime('now', 'localtime')""",
            (body.university_id, indicator_code, body.status, json.dumps(body.document_ids), body.note.strip()),
        )
    return {"ok": True}


@router.get("/checklist/export")
def export_collection_checklist(
    format: str = "xlsx",
    include_procedural: bool = False,
    user: dict = Depends(get_current_user),
):
    """Export 《高校科研诚信与学风建设制度要点收集清单》 as Excel (.xlsx) or Word (.docx)."""
    ensure_dirs()
    data = get_collection_checklist(university_id=user.get("university_id"), include_procedural=include_procedural, user=user)
    ver_code = data["version"]["version_code"]
    ts = datetime.now().strftime("%Y%m%d")

    if format.lower() == "docx":
        doc = docx.Document()
        p = doc.add_paragraph()
        r = p.add_run(f"高校科研诚信与学风建设制度要点收集清单（{ver_code}）")
        r.bold = True
        r.font.size = Pt(16)
        r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
        intro = doc.add_paragraph(
            "使用说明：本清单用于高校在制度修订或自检前按类别全面收集校内现行有效制度文件（允许同一要点分散在不同文件中）。"
            "不打分、不排名，收集完成后可直接上传系统进行查漏补缺并获取兄弟高校参考范例。"
        )
        intro.runs[0].font.size = Pt(9.5)

        for dim in data["dimensions"]:
            hp = doc.add_paragraph()
            hp.paragraph_format.space_before = Pt(10)
            hr = hp.add_run(f"{dim['dim_name']}（共 {len(dim['items'])} 项要点组）")
            hr.bold = True
            hr.font.size = Pt(12)
            hr.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

            tbl = doc.add_table(rows=len(dim["items"]) + 1, cols=6)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            tbl.style = "Table Grid"
            hdrs = ["编号", "制度要点名称", "重要性", "所属领域/失信层级", "上位政策依据", "本校对应文件（待填）"]
            for j, h in enumerate(hdrs):
                cell = tbl.rows[0].cells[j]
                run = cell.paragraphs[0].add_run(h)
                run.bold = True
                run.font.size = Pt(9)
            for i, it in enumerate(dim["items"], 1):
                row = tbl.rows[i]
                tag_str = " / ".join(it["boundary_domains"])
                if it["severity_scopes"]:
                    tag_str += f"（{'/'.join(it['severity_scopes'])}）"
                vals = [
                    it["indicator_code"],
                    f"{it['indicator_name']}\n包含要点：{'；'.join(c['checkpoint_name'] for c in it['checkpoints'][:4])}",
                    it["importance_level"],
                    tag_str,
                    it["policy_basis"] or "—",
                    it["mapping"]["status"] if it["mapping"]["status"] != "待收集" else "□ 已收集  □ 暂缺",
                ]
                for j, v in enumerate(vals):
                    run = row.cells[j].paragraphs[0].add_run(v)
                    run.font.size = Pt(8.5)

        out = EXPORT_DIR / f"高校科研诚信制度要点收集清单_{ver_code}_{ts}.docx"
        doc.save(str(out))
        return FileResponse(
            path=str(out),
            filename=out.name,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    # Default: Excel (.xlsx)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "制度要点收集清单"
    headers = [
        "制度类别",
        "指标编号",
        "要点名称",
        "必要性/重要性",
        "领域归属（科研诚信/学术不端/交集）",
        "失信层级（一般/严重）",
        "上位政策依据",
        "包含具体收集要点",
        "本校对应文件名称与文号（请学校填写）",
        "覆盖自查（有/基本达标/暂缺）",
    ]
    ws.append(headers)
    header_fill = PatternFill("solid", fgColor="1E3A8A")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for dim in data["dimensions"]:
        for it in dim["items"]:
            ws.append(
                [
                    dim["dim_name"],
                    it["indicator_code"],
                    it["indicator_name"],
                    it["importance_level"],
                    "、".join(it["boundary_domains"]),
                    "、".join(it["severity_scopes"]) or "不区分",
                    it["policy_basis"],
                    "\n".join(f"• {c['checkpoint_code']} {c['checkpoint_name']}" for c in it["checkpoints"]),
                    it["mapping"].get("note") or "",
                    it["mapping"].get("status") or "待收集",
                ]
            )

    widths = [20, 10, 24, 14, 22, 16, 26, 44, 30, 16]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    out = EXPORT_DIR / f"高校科研诚信制度要点收集清单_{ver_code}_{ts}.xlsx"
    wb.save(str(out))
    return FileResponse(
        path=str(out),
        filename=out.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.get("/benchmarks")
def list_benchmarks(dim_code: str | None = None, domain_tag: str | None = None, q: str | None = None):
    """List authentic '好作业' benchmark clauses from real universities for peer learning."""
    sql = "SELECT * FROM benchmark_clauses WHERE 1=1"
    params: list = []
    if dim_code:
        sql += " AND dim_code = ?"
        params.append(dim_code)
    if domain_tag:
        sql += " AND domain_tag = ?"
        params.append(domain_tag)
    if q:
        sql += " AND (topic_title LIKE ? OR clause_text LIKE ? OR source_university LIKE ? OR highlight_note LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like, like])
    sql += " ORDER BY dim_code ASC, id ASC"
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    return {"benchmarks": rows}


@router.post("/benchmarks")
def add_benchmark(body: BenchmarkCreate, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO benchmark_clauses(
                   dim_code, dim_name, indicator_code, topic_title,
                   source_university, source_doc_title, clause_no, clause_text,
                   highlight_note, domain_tag
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                body.dim_code,
                body.dim_name,
                body.indicator_code,
                body.topic_title.strip(),
                body.source_university.strip(),
                body.source_doc_title.strip(),
                body.clause_no.strip(),
                body.clause_text.strip(),
                body.highlight_note.strip(),
                body.domain_tag,
            ),
        )
        row = row_to_dict(conn.execute("SELECT * FROM benchmark_clauses WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"ok": True, "benchmark": row}


@router.post("/versions/upload")
async def upload_indicator_excel(
    file: UploadFile = File(...),
    version_code: str = Form(...),
    title: str = Form(""),
    user: dict = Depends(get_current_user),
):
    require_moe(user)
    ensure_dirs()
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="仅支持上传 .xlsx 格式指标表")
    dest = UPLOAD_DIR / f"indicator_{version_code}_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = import_indicator_excel(dest, version_code=version_code.strip(), title=title.strip() or None)
        with db_session() as conn:
            apply_v21_enrichment(conn)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"解析指标表失败：{exc}")
    return {"ok": True, **result}
