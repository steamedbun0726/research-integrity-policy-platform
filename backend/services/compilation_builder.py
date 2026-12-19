import json
from datetime import datetime
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

from config import EXPORT_DIR, ensure_dirs
from database import db_session, row_to_dict, rows_to_dicts
from services.report_exporter import _set_cell_margins, _set_cell_shading, _set_table_borders, _style_run

CATEGORY_ORDER = ["组织与规划", "查处程序", "全过程管理", "教育与学风", "综合汇编"]


def export_compilation_docx(compilation_id: int) -> Path:
    """Compile active institutional documents in four-part order into an official Word handbook."""
    ensure_dirs()
    with db_session() as conn:
        comp = row_to_dict(conn.execute("SELECT * FROM compilations WHERE id = ?", (compilation_id,)).fetchone())
        if not comp:
            raise ValueError("汇编记录不存在")
        uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (comp["university_id"],)).fetchone())
        doc_ids = json.loads(comp["document_ids_json"] or "[]")
        docs = []
        if doc_ids:
            q = ",".join("?" for _ in doc_ids)
            docs = rows_to_dicts(
                conn.execute(f"SELECT * FROM documents WHERE id IN ({q})", doc_ids).fetchall()
            )

    docs.sort(key=lambda d: (CATEGORY_ORDER.index(d["category"]) if d["category"] in CATEGORY_ORDER else 99, d["id"]))

    d = docx.Document()
    sec = d.sections[0]
    sec.top_margin = Cm(2.4)
    sec.bottom_margin = Cm(2.4)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(2.2)

    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(60)
    _style_run(p.add_run(f"{uni['name']}\n科研诚信与学风建设制度汇编"), size_pt=22, bold=True, color=RGBColor(0x0F, 0x17, 0x2A))

    p2 = d.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.paragraph_format.space_before = Pt(14)
    _style_run(p2.add_run(f"版本：{comp['version_label']} ｜ 编印日期：{datetime.now().strftime('%Y-%m-%d')}"), size_pt=12, color=RGBColor(0x47, 0x55, 0x69))

    if comp.get("revision_note"):
        p3 = d.add_paragraph()
        p3.paragraph_format.space_before = Pt(24)
        _style_run(p3.add_run("修订与汇编说明：\n"), size_pt=11, bold=True)
        _style_run(p3.add_run(comp["revision_note"]), size_pt=10.5)

    d.add_page_break()

    # Table of Contents & Validity Schedule
    h = d.add_paragraph()
    _style_run(h.add_run("目 录 与 效 力 状 态 附 表"), size_pt=15, bold=True, color=RGBColor(0x1E, 0x3A, 0x8A))
    tbl = d.add_table(rows=len(docs) + 1, cols=5)
    _set_table_borders(tbl)
    for j, col_name in enumerate(["序", "制度名称", "文号", "汇编归类", "效力状态"]):
        c = tbl.rows[0].cells[j]
        _set_cell_shading(c, "1E3A8A")
        _set_cell_margins(c)
        _style_run(c.paragraphs[0].add_run(col_name), size_pt=9.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    for i, item in enumerate(docs, 1):
        vals = [str(i), item["title"], item.get("doc_no") or "未标注", item.get("category", ""), item.get("effective_status", "")]
        for j, v in enumerate(vals):
            c = tbl.rows[i].cells[j]
            _set_cell_margins(c, top=60, bottom=60, left=70, right=70)
            _style_run(c.paragraphs[0].add_run(v), size_pt=9)

    for idx, item in enumerate(docs, 1):
        d.add_page_break()
        hp = d.add_paragraph()
        _style_run(hp.add_run(f"第 {idx} 篇  {item['title']}"), size_pt=14, bold=True, color=RGBColor(0x1E, 0x3A, 0x8A))
        mp = d.add_paragraph()
        _style_run(
            mp.add_run(f"文号：{item.get('doc_no') or '未标注'} ｜ 施行日期：{item.get('issue_date') or '未标注'} ｜ 效力状态：{item.get('effective_status')}"),
            size_pt=9.5,
            color=RGBColor(0x64, 0x74, 0x8B),
        )
        for line in (item.get("full_text") or "").splitlines():
            t = line.strip()
            if t:
                bp = d.add_paragraph()
                bp.paragraph_format.space_after = Pt(4)
                bp.paragraph_format.line_spacing = 1.4
                _style_run(bp.add_run(t), size_pt=10.5)

    safe_uni = "".join(ch for ch in uni["name"] if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    out_path = EXPORT_DIR / f"{safe_uni}_制度汇编_{comp['version_label']}_C{compilation_id}.docx"
    d.save(str(out_path))
    return out_path
