import html
import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

from config import EXPORT_DIR, ensure_dirs, find_browser_binary
from database import db_session, row_to_dict, rows_to_dicts

VERDICT_COLORS = {
    "已落实": ("#059669", "#ECFDF5", RGBColor(0x05, 0x96, 0x69), "ECFDF5"),
    "部分落实": ("#D97706", "#FFFBEB", RGBColor(0xD9, 0x77, 0x06), "FFFBEB"),
    "未落实": ("#DC2626", "#FEF2F2", RGBColor(0xDC, 0x26, 0x26), "FEF2F2"),
    "待验证": ("#475569", "#F1F5F9", RGBColor(0x47, 0x55, 0x69), "F1F5F9"),
}
VERDICT_DISPLAY = {
    "已落实": "有",
    "部分落实": "基本达标",
    "未落实": "完全没有",
    "待验证": "程序提示",
}


def _load_report_bundle(report_id: int) -> dict[str, Any]:
    with db_session() as conn:
        rep = row_to_dict(conn.execute("SELECT * FROM detection_reports WHERE id = ?", (report_id,)).fetchone())
        if not rep:
            raise ValueError(f"检测报告 {report_id} 不存在")
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (rep["run_id"],)).fetchone())
        arb_rows = rows_to_dicts(
            conn.execute(
                """SELECT a.*, c.checkpoint_name, c.dim_code, c.dim_name, c.indicator_code,
                          c.requirement_type, c.veto_type, c.policy_basis, c.sort_order
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ?
                   ORDER BY c.sort_order ASC""",
                (run["version_id"], rep["run_id"]),
            ).fetchall()
        )
        eval_rows = rows_to_dicts(
            conn.execute(
                "SELECT * FROM checkpoint_evaluations WHERE run_id = ? ORDER BY checkpoint_code, id",
                (rep["run_id"],),
            ).fetchall()
        )

    evals_by_cp: dict[str, list[dict[str, Any]]] = {}
    for ev in eval_rows:
        evals_by_cp.setdefault(ev["checkpoint_code"], []).append(ev)

    return {
        "report": rep,
        "run": run,
        "summary": json.loads(rep["summary_json"] or "{}"),
        "narrative": json.loads(rep["narrative_json"] or "{}"),
        "arbitrations": arb_rows,
        "evals_by_cp": evals_by_cp,
    }


def _find_cn_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_dimension_chart_png(dimensions: list[dict[str, Any]], out_path: Path) -> Path:
    """Render a crisp 2x-DPI horizontal stacked bar chart PNG for embedding into Word."""
    width = 1400
    row_h = 74
    top_pad = 92
    bottom_pad = 50
    height = max(360, top_pad + len(dimensions) * row_h + bottom_pad)
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    f_title = _find_cn_font(28, bold=True)
    f_label = _find_cn_font(22, bold=False)
    f_small = _find_cn_font(18, bold=False)

    draw.text((36, 22), "六大类别要点覆盖完整性分布图（不打分·非评价·按类别呈现）", fill=(15, 23, 42), font=f_title)

    # Legend
    legend_items = [
        ("已落实", "有", (16, 185, 129)),
        ("部分落实", "基本达标", (245, 158, 11)),
        ("未落实", "完全没有", (239, 68, 68)),
        ("待验证", "程序提示", (148, 163, 184)),
    ]
    lx = 860
    for _, disp_name, color in legend_items:
        draw.rounded_rectangle([lx, 30, lx + 20, 50], radius=4, fill=color)
        draw.text((lx + 28, 28), disp_name, fill=(51, 65, 85), font=f_small)
        lx += 126

    max_total = max((d.get("total", 0) for d in dimensions), default=1) or 1
    bar_left = 340
    bar_max_w = 880

    for idx, d in enumerate(dimensions):
        y = top_pad + idx * row_h
        label = d.get("dim_name") or d.get("dim_code") or ""
        draw.text((36, y + 12), label[:14], fill=(30, 41, 59), font=f_label)

        total = d.get("total", 0)
        x = bar_left
        bar_h = 34
        for key, _, color in legend_items:
            cnt = int(d.get(key, 0))
            if cnt <= 0:
                continue
            seg_w = max(4, int(bar_max_w * (cnt / max_total)))
            draw.rectangle([x, y + 10, x + seg_w, y + 10 + bar_h], fill=color)
            if seg_w >= 34:
                draw.text((x + seg_w // 2 - 10, y + 15), str(cnt), fill=(255, 255, 255), font=f_small)
            x += seg_w

        grade = d.get("completeness_grade") or "基本达标"
        draw.text((x + 14, y + 14), f"共{total}项 · {grade}", fill=(30, 58, 138), font=f_small)

    draw.rectangle([0, 0, width - 1, height - 1], outline=(226, 232, 240), width=2)
    img.save(str(out_path), format="PNG")
    return out_path


def _set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def _set_cell_margins(cell, top=80, bottom=80, left=110, right=110) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(table, color="CBD5E1") -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(borders)


def _repeat_header_row(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:tblHeader"))
    trPr.append(OxmlElement("w:cantSplit"))


def _prevent_row_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def _style_run(run, font_name="微软雅黑", size_pt=10.5, bold=False, color: RGBColor | None = None) -> None:
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color:
        run.font.color.rgb = color


def _add_heading_bar(doc: docx.Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="12" w:space="4" w:color="1E40AF"/></w:pBdr>')
    pPr.append(pBdr)
    r = p.add_run(text)
    _style_run(r, size_pt=15, bold=True, color=RGBColor(0x1E, 0x3A, 0x8A))


def _add_subheading(doc: docx.Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    _style_run(r, size_pt=12.5, bold=True, color=RGBColor(0x0F, 0x17, 0x2A))


def _add_body(
    doc: docx.Document,
    text: str,
    space_after: float = 6,
    bold_prefix: str = "",
    indent: bool = True,
) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.5
    if indent:
        pPr = p._p.get_or_add_pPr()
        pPr.append(parse_xml(f'<w:ind {nsdecls("w")} w:firstLineChars="200"/>'))
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        _style_run(rb, size_pt=12, bold=True, color=RGBColor(0x1E, 0x29, 0x3B))
    r = p.add_run(text)
    _style_run(r, size_pt=12, color=RGBColor(0x1E, 0x29, 0x3B))


def _add_page_number_footer(section) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p.add_run("高校科研诚信与学风建设制度管理平台 · 制度查漏补缺参考建议（不打分·非评价）  第 ")
    _style_run(r1, size_pt=8.5, color=RGBColor(0x64, 0x74, 0x8B))
    fld1 = parse_xml(r'<w:fldSimple %s w:instr="PAGE"/>' % nsdecls("w"))
    p._p.append(fld1)
    r2 = p.add_run(" 页 / 共 ")
    _style_run(r2, size_pt=8.5, color=RGBColor(0x64, 0x74, 0x8B))
    fld2 = parse_xml(r'<w:fldSimple %s w:instr="NUMPAGES"/>' % nsdecls("w"))
    p._p.append(fld2)
    r3 = p.add_run(" 页")
    _style_run(r3, size_pt=8.5, color=RGBColor(0x64, 0x74, 0x8B))


def _clean_clause_snippet(text: str, max_len: int = 240) -> str:
    """Clean PDF hard line-breaks, stray page numbers (e.g. '- 4 -'), and trim at sentence boundary."""
    if not text:
        return ""
    # Strip standalone or inline PDF page numbers like "- 4 -", "－4－", "— 12 —"
    s = re.sub(r"[-—–－]\s*\d+\s*[-—–－]", "", text)
    # Collapse all hard line breaks and redundant whitespace from PDF extraction
    s = re.sub(r"[\r\n]+", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    # Prefer ending cleanly at the last Chinese period or semicolon
    last_end = max(cut.rfind("。"), cut.rfind("；"))
    if last_end >= max_len // 2:
        return cut[: last_end + 1]
    return cut.rstrip("，、：:") + "……"


def _condense_complete_text(text: str, target_len: int = 125) -> str:
    """Strip verbose boilerplate prefixes and condense to complete sentences without EVER cutting mid-sentence."""
    if not text:
        return ""
    s = re.sub(r"[\r\n]+", " ", text)
    s = re.sub(r"\s{2,}", " ", s).strip()
    # Strip verbose lead-in boilerplate labels
    s = re.sub(r"^(合规缺口|制度缺口|问题定性|问题剖析|缺口说明|核验说明)[：:]\s*", "", s)
    if len(s) <= target_len:
        return s
    # Split by Chinese sentence-ending period while preserving the period
    sentences = [seg.strip() for seg in re.split(r"(?<=[。！？])", s) if seg.strip()]
    if not sentences:
        return s
    out = ""
    for sent in sentences:
        if not out:
            # Always keep the full first sentence intact — NEVER cut mid-sentence!
            out = sent
            if len(out) >= target_len:
                break
        elif len(out) + len(sent) <= target_len + 35:
            out += sent
        else:
            break
    # Ensure clean sentence ending
    if out and out[-1] not in "。！？；":
        out = out.rstrip("，、：:") + "。"
    return out


def _select_priority_gaps(arbs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return ALL checkpoints with issues (not just high-risk), ordered by priority:
    1. 完全没有 (未落实)
    2. 校内制度横向一致性/冲突 (C5.04/C5.01) & 高风险衔接项
    3. 其他 基本达标 (部分落实)
    4. 程序提示 (待验证)
    """
    issues = [a for a in arbs if (a.get("final_verdict") or a.get("arbiter_verdict")) != "已落实"]

    def _rank(a: dict[str, Any]) -> tuple[int, int]:
        fv = a.get("final_verdict") or a.get("arbiter_verdict") or "待验证"
        code = a.get("checkpoint_code") or ""
        sort_o = int(a.get("sort_order") or 9999)
        if fv == "未落实":
            return (0, sort_o)
        if code in ("C5.04", "C5.01") or a.get("high_risk"):
            return (1, sort_o)
        if fv == "部分落实":
            return (2, sort_o)
        return (3, sort_o)

    return sorted(issues, key=_rank)


def export_report_docx(report_id: int, include_audit_trail: bool = True, mode: str = "compact") -> Path:
    """Generate a high-grade official Word (.docx) advisory report.
    mode='compact' (default): 4-6 page executive advisory report focused on category completeness, critical gaps & benchmarks.
    mode='full': complete archive with full checkpoint traceability table & audit trail.
    """
    ensure_dirs()
    is_compact = mode != "full"
    bundle = _load_report_bundle(report_id)
    rep = bundle["report"]
    summary = bundle["summary"]
    narrative = bundle["narrative"]
    arbs = bundle["arbitrations"]
    evals_by_cp = bundle["evals_by_cp"]

    uni_name = summary.get("university", {}).get("name", "高校")
    ver_code = summary.get("version", {}).get("version_code", "V6.1")
    vc = summary.get("verdict_counts", {})

    doc = docx.Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.2)
    sec.left_margin = Cm(2.0)
    sec.right_margin = Cm(2.0)
    sec.different_first_page_header_footer = True
    _add_page_number_footer(sec)

    # Header for inner pages
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run(f"{uni_name}科研诚信与学风建设制度查漏补缺参考建议（{ver_code}·第{rep['report_version']}版）")
    _style_run(hr, size_pt=8.5, color=RGBColor(0x64, 0x74, 0x8B))

    # ================= COVER PAGE =================
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(44)
    badge = sp.add_run("高校科研诚信与学风建设工作助手系统")
    _style_run(badge, size_pt=12, bold=True, color=RGBColor(0x1D, 0x4E, 0xD8))

    tp = doc.add_paragraph()
    tp.paragraph_format.space_before = Pt(20)
    tp.paragraph_format.space_after = Pt(28)
    tr = tp.add_run(f"{uni_name}\n科研诚信与学风建设制度查漏补缺参考建议")
    _style_run(tr, size_pt=24, bold=True, color=RGBColor(0x0F, 0x17, 0x2A))

    # Metadata Table (clean business metadata only, no model/technical details)
    meta_rows = [
        ("受检高校", uni_name),
        ("参考要点体系", f"{summary.get('version', {}).get('title', ver_code)}（本次对照 {summary.get('total_checkpoints', 0)} 项要点）"),
        ("适用事项口径", summary.get("matter_type", "两者均涉及")),
        ("报告版本与状态", f"第 {rep['report_version']} 版 · {rep['status']}"),
        ("审核定稿信息", f"{rep['approved_by'] or '待审核定稿'} {('(' + rep['approved_at'] + ')') if rep.get('approved_at') else ''}"),
        ("报告生成日期", datetime.now().strftime("%Y-%m-%d %H:%M")),
    ]
    mtbl = doc.add_table(rows=len(meta_rows), cols=2)
    mtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(mtbl)
    for i, (k, v) in enumerate(meta_rows):
        row = mtbl.rows[i]
        _prevent_row_split(row)
        c0, c1 = row.cells[0], row.cells[1]
        c0.width = Cm(4.6)
        c1.width = Cm(12.4)
        _set_cell_shading(c0, "F8FAFC")
        _set_cell_margins(c0, top=110, bottom=110, left=130, right=130)
        _set_cell_margins(c1, top=110, bottom=110, left=130, right=130)
        _style_run(c0.paragraphs[0].add_run(k), size_pt=11, bold=True, color=RGBColor(0x33, 0x41, 0x55))
        _style_run(c1.paragraphs[0].add_run(str(v)), size_pt=11, color=RGBColor(0x0F, 0x17, 0x2A))

    # ================= TABLE OF CONTENTS PAGE =================
    doc.add_page_break()
    toc_title = doc.add_paragraph()
    toc_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_title.paragraph_format.space_before = Pt(12)
    toc_title.paragraph_format.space_after = Pt(18)
    _style_run(toc_title.add_run("目  录"), size_pt=18, bold=True, color=RGBColor(0x1E, 0x3A, 0x8A))

    toc_entries = [
        (1, "一、核查概况与送检制度清单"),
        (2, "（一）送检制度文件清单（效力基准）"),
        (1, "二、总体覆盖概况与六大类别完整性"),
        (2, "（一）科研诚信与学术不端交集及“灰色不管地带”补漏建议"),
        (2, "（二）一般失信与严重失信分层分类处理建议"),
        (2, "（三）校内不同制度间横向一致性与内部冲突提示"),
        (2, "（四）兄弟高校优秀条款参考范例（修订借鉴）"),
        (1, "三、全部待完善要点与修订建议清单"),
    ]
    if not is_compact:
        toc_entries.append((1, f"四、逐检查点全量溯源底稿表（共 {len(arbs)} 项）"))
        if include_audit_trail:
            div_cnt = sum(1 for a in arbs if (not a.get("is_consistent")) or a.get("human_review_status") == "已修改")
            toc_entries.append((1, f"五、附表：分歧与人工复核留痕（共 {div_cnt} 项）"))

    for lvl, title_txt in toc_entries:
        tp_i = doc.add_paragraph()
        tp_i.paragraph_format.space_before = Pt(6 if lvl == 1 else 2)
        tp_i.paragraph_format.space_after = Pt(4 if lvl == 1 else 2)
        if lvl == 2:
            tp_i.paragraph_format.left_indent = Cm(0.8)
        _style_run(
            tp_i.add_run(title_txt),
            size_pt=12.5 if lvl == 1 else 11,
            bold=(lvl == 1),
            color=RGBColor(0x1E, 0x3A, 0x8A) if lvl == 1 else RGBColor(0x33, 0x41, 0x55),
        )

    doc.add_page_break()

    # ================= SECTION 1: OVERVIEW & A0 =================
    _add_heading_bar(doc, "一、核查概况与送检制度清单")
    _add_body(
        doc,
        f"参照《{summary.get('version', {}).get('title', ver_code)}》要点要求，围绕 A 依据与总体要求、B 组织机构与职责、"
        f"C 制度体系完整性、D 科研诚信全流程管理、E 失信行为调查处理与惩戒、F 学风规范与教育预防六大类别，"
        f"对{uni_name}现行有效制度文件开展跨文件全面对照，形成本修订前查漏补缺参考建议。",
    )

    _add_subheading(doc, "（一）送检制度文件清单（效力基准）")
    docs_list = summary.get("documents", [])
    dtbl = doc.add_table(rows=len(docs_list) + 1, cols=5)
    dtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(dtbl)
    headers = ["序", "制度文件名称", "施行/成文日期", "效力状态", "条款/字数"]
    widths = [Cm(1.0), Cm(9.2), Cm(2.4), Cm(2.1), Cm(2.3)]
    _repeat_header_row(dtbl.rows[0])
    for j, h in enumerate(headers):
        cell = dtbl.rows[0].cells[j]
        cell.width = widths[j]
        _set_cell_shading(cell, "1E3A8A")
        _set_cell_margins(cell)
        _style_run(cell.paragraphs[0].add_run(h), size_pt=10, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    for i, d in enumerate(docs_list, 1):
        row = dtbl.rows[i]
        _prevent_row_split(row)
        vals = [
            str(i),
            d.get("title", ""),
            d.get("issue_date") or "未标注",
            d.get("effective_status", "现行有效"),
            f"{d.get('clause_count', 0)}条 / {d.get('char_count', 0)}字",
        ]
        for j, val in enumerate(vals):
            cell = row.cells[j]
            cell.width = widths[j]
            _set_cell_margins(cell, top=65, bottom=65, left=80, right=80)
            if i % 2 == 0:
                _set_cell_shading(cell, "F8FAFC")
            _style_run(cell.paragraphs[0].add_run(val), size_pt=9.5)

    # ================= SECTION 2: OVERALL & DIMENSIONS =================
    _add_heading_bar(doc, "二、总体覆盖概况与六大类别完整性")
    _add_body(doc, narrative.get("overall_summary", ""))

    # KPI Summary table
    ktbl = doc.add_table(rows=2, cols=6)
    ktbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(ktbl)
    k_headers = ["总体完整性档位", "已有条款（有）", "可细化（基本达标）", "暂未覆盖（完全没有）", "程序性参考提示", "上位衔接重点提示"]
    k_vals = [
        f"{summary.get('overall_completeness_grade', '基本达标')}",
        f"{vc.get('已落实', 0)} 项",
        f"{vc.get('部分落实', 0)} 项",
        f"{vc.get('未落实', 0)} 项",
        f"{vc.get('待验证', 0)} 项",
        f"{summary.get('high_risk_count', 0)} 项",
    ]
    k_colors = [
        RGBColor(0x1E, 0x3A, 0x8A),
        RGBColor(0x05, 0x96, 0x69),
        RGBColor(0xD9, 0x77, 0x06),
        RGBColor(0xDC, 0x26, 0x26),
        RGBColor(0x47, 0x55, 0x69),
        RGBColor(0xB9, 0x1C, 0x1C),
    ]
    for j in range(6):
        c0, c1 = ktbl.rows[0].cells[j], ktbl.rows[1].cells[j]
        _set_cell_shading(c0, "F1F5F9")
        _set_cell_margins(c0, top=70, bottom=70, left=70, right=70)
        _set_cell_margins(c1, top=90, bottom=90, left=70, right=70)
        c0.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        c1.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _style_run(c0.paragraphs[0].add_run(k_headers[j]), size_pt=9, bold=True, color=RGBColor(0x47, 0x55, 0x69))
        _style_run(c1.paragraphs[0].add_run(k_vals[j]), size_pt=11, bold=True, color=k_colors[j])

    # Embedded PNG Chart
    chart_path = EXPORT_DIR / f"chart_report_{report_id}.png"
    _render_dimension_chart_png(summary.get("dimensions", []), chart_path)
    cp_p = doc.add_paragraph()
    cp_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp_p.paragraph_format.space_before = Pt(10)
    cp_p.paragraph_format.space_after = Pt(8)
    cp_p.add_run().add_picture(str(chart_path), width=Cm(16.6))

    # Dimension Breakdown Table
    dims = summary.get("dimensions", [])
    dim_tbl = doc.add_table(rows=len(dims) + 1, cols=7)
    dim_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(dim_tbl)
    _repeat_header_row(dim_tbl.rows[0])
    d_headers = ["制度类别", "总计", "有", "基本达标", "完全没有", "程序提示", "类别完整性"]
    for j, h in enumerate(d_headers):
        cell = dim_tbl.rows[0].cells[j]
        _set_cell_shading(cell, "1E3A8A")
        _set_cell_margins(cell, top=65, bottom=65, left=70, right=70)
        _style_run(cell.paragraphs[0].add_run(h), size_pt=9.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    for i, d in enumerate(dims, 1):
        row = dim_tbl.rows[i]
        _prevent_row_split(row)
        tot = d.get("total", 0)
        ok = d.get("已落实", 0)
        grade = d.get("completeness_grade") or "基本达标"
        vals = [d.get("dim_name", ""), str(tot), str(ok), str(d.get("部分落实", 0)), str(d.get("未落实", 0)), str(d.get("待验证", 0)), grade]
        for j, val in enumerate(vals):
            cell = row.cells[j]
            _set_cell_margins(cell, top=55, bottom=55, left=70, right=70)
            if i % 2 == 0:
                _set_cell_shading(cell, "F8FAFC")
            _style_run(cell.paragraphs[0].add_run(val), size_pt=9, bold=(j == 6))

    # Boundary & Grey Zone + Severity Tier Advice
    if narrative.get("boundary_and_grey_zone_advice"):
        _add_subheading(doc, "（一）科研诚信与学术不端交集及“灰色不管地带”补漏建议")
        _add_body(doc, str(narrative["boundary_and_grey_zone_advice"]))
    if narrative.get("severity_tier_advice"):
        _add_subheading(doc, "（二）一般失信与严重失信分层分类处理建议")
        _add_body(doc, str(narrative["severity_tier_advice"]))

    # Cross-Document Internal Consistency Highlight (C5.04 / C5.01)
    c504 = next((a for a in arbs if a.get("checkpoint_code") == "C5.04"), None)
    if c504:
        _add_subheading(doc, "（三）校内不同制度间横向一致性与内部冲突提示")
        c504_v = VERDICT_DISPLAY.get(c504.get("final_verdict") or c504.get("arbiter_verdict") or "", "")
        _add_body(
            doc,
            f"对照本校《{c504.get('final_evidence_doc') or c504.get('evidence_doc') or '现行制度文件'}》横向核查（现状：{c504_v}）："
            f"{c504.get('issue_analysis') or '未发现明显内部冲突。'}",
            space_after=4,
        )
        c504_sug = c504.get("final_fix_suggestion") or c504.get("fix_suggestion") or ""
        if c504_sug:
            _add_body(doc, c504_sug, space_after=6, bold_prefix="校内制度衔接修订建议：")

    # Benchmark "好作业" Examples
    benches_by_dim = summary.get("benchmarks_by_dim") or {}
    flat_benches = [b for blist in benches_by_dim.values() for b in blist[:1]]
    if flat_benches:
        _add_subheading(doc, "（四）兄弟高校优秀条款参考范例（修订借鉴）")
        for b in flat_benches[:6]:
            clean_txt = _clean_clause_snippet(b.get("clause_text") or "", max_len=240)
            _add_body(
                doc,
                f"【{b.get('source_university')} · 《{b.get('source_doc_title')}》{b.get('clause_no') or ''}】"
                f"{clean_txt}（借鉴点：{b.get('highlight_note') or ''}）",
                space_after=6,
                bold_prefix=f"★ {b.get('topic_title')}：",
            )

    # ================= SECTION 3: ALL ISSUE POINTS & REMEDIATION =================
    _add_heading_bar(doc, "三、全部待完善要点与修订建议清单")
    if narrative.get("high_risk_analysis"):
        _add_body(doc, narrative["high_risk_analysis"])

    # ALL Issue Points Compact Table (concise, complete sentences, zero mid-sentence truncation!)
    all_issues = _select_priority_gaps(arbs)
    miss_cnt = sum(1 for a in all_issues if (a.get("final_verdict") or a.get("arbiter_verdict")) == "未落实")
    partial_cnt = sum(1 for a in all_issues if (a.get("final_verdict") or a.get("arbiter_verdict")) == "部分落实")
    proc_cnt = sum(1 for a in all_issues if (a.get("final_verdict") or a.get("arbiter_verdict")) == "待验证")
    _add_body(
        doc,
        f"本表完整收录全部待完善要点（共 {len(all_issues)} 项），按优先级排序：暂未覆盖（完全没有）{miss_cnt} 项、"
        f"校内冲突及可细化完善（基本达标）{partial_cnt} 项、程序性提示 {proc_cnt} 项。",
        space_after=5,
    )
    if not all_issues:
        _add_body(doc, "现有制度已覆盖全部要点，无待补充项。")
    else:
        gtbl = doc.add_table(rows=len(all_issues) + 1, cols=4)
        gtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(gtbl)
        _repeat_header_row(gtbl.rows[0])
        g_headers = ["编号与要点", "现状", "问题/冲突要点", "修订参考建议"]
        g_widths = [Cm(3.6), Cm(1.7), Cm(5.7), Cm(6.0)]
        for j, h in enumerate(g_headers):
            cell = gtbl.rows[0].cells[j]
            cell.width = g_widths[j]
            _set_cell_shading(cell, "1E3A8A")
            _set_cell_margins(cell, top=55, bottom=55, left=60, right=60)
            _style_run(cell.paragraphs[0].add_run(h), size_pt=9, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
        for i, a in enumerate(all_issues, 1):
            row = gtbl.rows[i]
            _prevent_row_split(row)
            fv = a.get("final_verdict") or a.get("arbiter_verdict") or "待验证"
            _, _, v_rgb, v_bg = VERDICT_COLORS.get(fv, VERDICT_COLORS["待验证"])
            disp_v = VERDICT_DISPLAY.get(fv, fv)
            ana = _condense_complete_text(a.get("issue_analysis") or "暂未在送检制度中检索到完整对应条款。", target_len=120)
            sug = _condense_complete_text(a.get("final_fix_suggestion") or a.get("fix_suggestion") or "建议结合上位政策补充完善。", target_len=120)
            vals = [f"{a['checkpoint_code']} {a['checkpoint_name']}", disp_v, ana, sug]
            for j, val in enumerate(vals):
                cell = row.cells[j]
                cell.width = g_widths[j]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
                _set_cell_margins(cell, top=48, bottom=48, left=60, right=60)
                if j == 1:
                    _set_cell_shading(cell, v_bg)
                    _style_run(cell.paragraphs[0].add_run(val), size_pt=8.5, bold=True, color=v_rgb)
                else:
                    if i % 2 == 0:
                        _set_cell_shading(cell, "F8FAFC")
                    _style_run(cell.paragraphs[0].add_run(val), size_pt=8.5, bold=(j == 0))

    # ================= SECTION 4: FULL TABLE (ONLY IN FULL ARCHIVE MODE) =================
    if not is_compact:
        doc.add_page_break()
        _add_heading_bar(doc, f"四、逐检查点全量溯源底稿表（共 {len(arbs)} 项）")
        ftbl = doc.add_table(rows=len(arbs) + 1, cols=6)
        ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(ftbl)
        _repeat_header_row(ftbl.rows[0])
        f_headers = ["编号", "要点全称", "要求性质", "覆盖现状", "条款依据与原文摘录", "说明与修订建议"]
        f_widths = [Cm(1.5), Cm(3.5), Cm(1.7), Cm(1.8), Cm(4.2), Cm(4.3)]
        for j, h in enumerate(f_headers):
            cell = ftbl.rows[0].cells[j]
            cell.width = f_widths[j]
            _set_cell_shading(cell, "1E3A8A")
            _set_cell_margins(cell, top=60, bottom=60, left=60, right=60)
            _style_run(cell.paragraphs[0].add_run(h), size_pt=8.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))

        for i, a in enumerate(arbs, 1):
            row = ftbl.rows[i]
            _prevent_row_split(row)
            fv = a.get("final_verdict") or a.get("arbiter_verdict") or "待验证"
            _, _, v_rgb, v_bg = VERDICT_COLORS.get(fv, VERDICT_COLORS["待验证"])
            ev_doc = a.get("final_evidence_doc") or a.get("evidence_doc") or ""
            ev_cl = a.get("final_evidence_clause") or a.get("evidence_clause") or ""
            ev_q = a.get("final_evidence_quote") or a.get("evidence_quote") or ""
            ev_text = " ".join(x for x in [f"《{ev_doc}》" if ev_doc else "", ev_cl] if x).strip()
            if ev_q:
                ev_text = f"{ev_text}\n“{ev_q[:160]}”" if ev_text else f"“{ev_q[:160]}”"
            if not ev_text:
                ev_text = "制度文本未见对应条款"

            note_parts = []
            if a.get("issue_analysis"):
                note_parts.append(a["issue_analysis"][:160])
            sug = a.get("final_fix_suggestion") or a.get("fix_suggestion") or ""
            if sug:
                note_parts.append(f"建议：{sug[:160]}")
            if a.get("human_note"):
                note_parts.append(f"人工复核：{a['human_note']}")
            note_text = "\n".join(note_parts) or "已有对应条款覆盖"

            verdict_label = VERDICT_DISPLAY.get(fv, fv) + ("\n[有分歧]" if not a.get("is_consistent") else "")
            vals = [
                a["checkpoint_code"],
                a["checkpoint_name"],
                a.get("requirement_type", ""),
                verdict_label,
                ev_text,
                note_text,
            ]
            for j, val in enumerate(vals):
                cell = row.cells[j]
                cell.width = f_widths[j]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
                _set_cell_margins(cell, top=50, bottom=50, left=55, right=55)
                if j == 3:
                    _set_cell_shading(cell, v_bg)
                    _style_run(cell.paragraphs[0].add_run(val), size_pt=8.5, bold=True, color=v_rgb)
                else:
                    if i % 2 == 0:
                        _set_cell_shading(cell, "F8FAFC")
                    _style_run(cell.paragraphs[0].add_run(val), size_pt=8.2, bold=(j == 0))

    # ================= SECTION 5: MULTI-MODEL DIVERGENCE & AUDIT TRAIL (FULL ARCHIVE ONLY) =================
    if include_audit_trail and (not is_compact):
        div_arbs = [a for a in arbs if (not a.get("is_consistent")) or a.get("human_review_status") == "已修改"]
        doc.add_page_break()
        _add_heading_bar(doc, f"五、附表：多模型分歧与仲裁/人工复核留痕（共 {len(div_arbs)} 项）")
        if narrative.get("audit_note"):
            _add_body(doc, narrative["audit_note"])
        if not div_arbs:
            _add_body(doc, "本次检测所有检查点多模型输出高度一致，且无人工改判记录。")
        else:
            atbl = doc.add_table(rows=len(div_arbs) + 1, cols=5)
            atbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(atbl)
            _repeat_header_row(atbl.rows[0])
            a_headers = ["检查点", "分歧类型", "各初检模型输出摘要", "仲裁模型决策依据", "最终审核定论"]
            a_widths = [Cm(2.4), Cm(1.8), Cm(4.8), Cm(4.8), Cm(3.2)]
            for j, h in enumerate(a_headers):
                cell = atbl.rows[0].cells[j]
                cell.width = a_widths[j]
                _set_cell_shading(cell, "334155")
                _set_cell_margins(cell, top=60, bottom=60, left=60, right=60)
                _style_run(cell.paragraphs[0].add_run(h), size_pt=8.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))

            for i, a in enumerate(div_arbs, 1):
                row = atbl.rows[i]
                _prevent_row_split(row)
                evs = evals_by_cp.get(a["checkpoint_code"], [])
                ev_summary = "\n".join(
                    f"• 初检模型{idx}：【{VERDICT_DISPLAY.get(ev['verdict'], ev['verdict'])}】{(ev.get('analysis') or '')[:90]}"
                    for idx, ev in enumerate(evs, 1)
                )
                raw_fv = a.get("final_verdict") or a.get("arbiter_verdict") or ""
                disp_fv = VERDICT_DISPLAY.get(raw_fv, raw_fv)
                hnote = a.get("human_note") or ""
                if hnote.startswith("采纳 "):
                    hnote = "经人工复核确认"
                final_txt = (
                    f"覆盖现状：{disp_fv}\n"
                    f"复核状态：{a.get('human_review_status', '待复核')}\n"
                    f"{('复核人：' + a['reviewed_by'] + ' ') if a.get('reviewed_by') else ''}"
                    f"{('备注：' + hnote) if hnote else ''}"
                ).strip()
                vals = [
                    f"{a['checkpoint_code']}\n{a['checkpoint_name']}",
                    a.get("divergence_type", "分歧"),
                    ev_summary or "—",
                    a.get("decision_rationale") or "—",
                    final_txt,
                ]
                for j, val in enumerate(vals):
                    cell = row.cells[j]
                    cell.width = a_widths[j]
                    _set_cell_margins(cell, top=55, bottom=55, left=55, right=55)
                    if i % 2 == 0:
                        _set_cell_shading(cell, "F8FAFC")
                    _style_run(cell.paragraphs[0].add_run(val), size_pt=8.2, bold=(j == 0))

    safe_uni = "".join(ch for ch in uni_name if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    mode_tag = "精简版" if is_compact else "完整底稿版"
    out_file = EXPORT_DIR / f"{safe_uni}_制度查漏补缺参考建议_{mode_tag}_{ver_code}_V{rep['report_version']}_R{report_id}.docx"
    doc.save(str(out_file))

    with db_session() as conn:
        conn.execute("UPDATE detection_reports SET docx_path = ? WHERE id = ?", (str(out_file), report_id))

    return out_file


def _render_dimension_svg(dimensions: list[dict[str, Any]]) -> str:
    width = 760
    row_h = 38
    top_pad = 36
    height = max(160, top_pad + len(dimensions) * row_h + 16)
    max_tot = max((d.get("total", 0) for d in dimensions), default=1) or 1
    bar_x = 185
    bar_w = 455
    colors = [("已落实", "有", "#10B981"), ("部分落实", "基本达标", "#F59E0B"), ("未落实", "完全没有", "#EF4444"), ("待验证", "程序提示", "#94A3B8")]

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" style="background:#fff;border:1px solid #e2e8f0;border-radius:8px;">',
        '<text x="16" y="22" font-size="13" font-weight="700" fill="#0f172a">六大类别要点覆盖完整性分布图（不打分·非评价）</text>',
    ]
    lx = 445
    for _, disp_name, color in colors:
        svg_parts.append(f'<rect x="{lx}" y="11" width="11" height="11" rx="2" fill="{color}"/>')
        svg_parts.append(f'<text x="{lx + 15}" y="21" font-size="11" fill="#334155">{disp_name}</text>')
        lx += 76

    for idx, d in enumerate(dimensions):
        y = top_pad + idx * row_h
        lbl = html.escape((d.get("dim_name") or d.get("dim_code") or "")[:13])
        svg_parts.append(f'<text x="16" y="{y + 18}" font-size="11.5" fill="#1e293b">{lbl}</text>')
        x = bar_x
        tot = d.get("total", 0)
        for key, _, color in colors:
            cnt = int(d.get(key, 0))
            if cnt <= 0:
                continue
            w = max(3, int(bar_w * (cnt / max_tot)))
            svg_parts.append(f'<rect x="{x}" y="{y + 5}" width="{w}" height="20" fill="{color}"/>')
            if w >= 20:
                svg_parts.append(f'<text x="{x + w / 2}" y="{y + 19}" text-anchor="middle" font-size="10" fill="#fff" font-weight="600">{cnt}</text>')
            x += w
        grade = html.escape(d.get("completeness_grade") or "基本达标")
        svg_parts.append(f'<text x="{x + 8}" y="{y + 19}" font-size="10.5" font-weight="700" fill="#1e3a8a">共{tot}项·{grade}</text>')

    svg_parts.append("</svg>")
    return "".join(svg_parts)


def render_report_html(report_id: int, include_audit_trail: bool = True, mode: str = "compact") -> str:
    """Render publication-grade print-ready HTML for web preview and headless Edge/LibreOffice PDF export."""
    is_compact = mode != "full"
    bundle = _load_report_bundle(report_id)
    rep = bundle["report"]
    summary = bundle["summary"]
    narrative = bundle["narrative"]
    arbs = bundle["arbitrations"]
    evals_by_cp = bundle["evals_by_cp"]

    e = html.escape
    uni_name = summary.get("university", {}).get("name", "高校")
    ver_code = summary.get("version", {}).get("version_code", "V6.1")
    vc = summary.get("verdict_counts", {})
    models_info = summary.get("models", {})
    eval_names = "、".join(m["name"] for m in models_info.get("evaluators", [])) or "未指定"
    arb_name = (models_info.get("arbiter") or {}).get("name") or "规则汇总"
    rep_name = rep.get("reporter_model_name") or "系统结构化引擎"

    docs_rows_html = "".join(
        f"<tr><td>{i}</td><td>{e(d.get('title', ''))}</td>"
        f"<td>{e(d.get('issue_date') or '未标注')}</td><td>{e(d.get('effective_status', ''))}</td>"
        f"<td>{d.get('clause_count', 0)}条 / {d.get('char_count', 0)}字</td></tr>"
        for i, d in enumerate(summary.get("documents", []), 1)
    )

    dim_rows_html = "".join(
        f"<tr><td>{e(d.get('dim_name', ''))}</td><td>{d.get('total', 0)}</td>"
        f"<td style='color:#059669;font-weight:600'>{d.get('已落实', 0)}</td>"
        f"<td style='color:#d97706;font-weight:600'>{d.get('部分落实', 0)}</td>"
        f"<td style='color:#dc2626;font-weight:600'>{d.get('未落实', 0)}</td>"
        f"<td style='color:#475569;font-weight:600'>{d.get('待验证', 0)}</td>"
        f"<td style='color:#1e3a8a;font-weight:700'>{e(d.get('completeness_grade') or '基本达标')}</td></tr>"
        for d in summary.get("dimensions", [])
    )

    ach_html = "".join(f"<li>{e(str(x))}</li>" for x in (narrative.get("key_achievements") or []))
    roadmap_html = "".join(
        f"<div class='road-card'><div class='road-title'>{e(p.get('phase', ''))} · {e(p.get('focus', ''))}</div>"
        f"<ul>{''.join(f'<li>{e(str(act))}</li>' for act in (p.get('actions') or []))}</ul></div>"
        for p in (narrative.get("remediation_roadmap") or [])
    )

    priority_gaps = _select_priority_gaps(arbs)
    miss_cnt = sum(1 for a in priority_gaps if (a.get("final_verdict") or a.get("arbiter_verdict")) == "未落实")
    partial_cnt = sum(1 for a in priority_gaps if (a.get("final_verdict") or a.get("arbiter_verdict")) == "部分落实")
    proc_cnt = sum(1 for a in priority_gaps if (a.get("final_verdict") or a.get("arbiter_verdict")) == "待验证")
    issue_arbs = priority_gaps
    issue_boxes = []
    for a in priority_gaps:
        fv_i = a.get("final_verdict") or a.get("arbiter_verdict") or "待验证"
        disp_v = VERDICT_DISPLAY.get(fv_i, fv_i)
        ana = _condense_complete_text(a.get("issue_analysis") or "暂未在送检制度中检索到完整对应条款。", target_len=120)
        sug = _condense_complete_text(a.get("final_fix_suggestion") or a.get("fix_suggestion") or "建议结合上位政策补充完善。", target_len=120)
        issue_boxes.append(
            f"<tr>"
            f"<td><b>{e(a['checkpoint_code'])}</b> {e(a['checkpoint_name'])}</td>"
            f"<td><span class='tag t-{e(fv_i)}'>{e(disp_v)}</span></td>"
            f"<td>{e(ana)}</td>"
            f"<td>{e(sug)}</td>"
            f"</tr>"
        )
    issues_html = (
        f"<p>本表完整收录全部待完善要点（共 {len(priority_gaps)} 项），按优先级排序：暂未覆盖（完全没有）{miss_cnt} 项、"
        f"校内冲突及可细化完善（基本达标）{partial_cnt} 项、程序性提示 {proc_cnt} 项。</p>"
        + (
            "<table><thead><tr><th style='width:22%'>编号与要点</th><th style='width:10%'>现状</th><th style='width:34%'>问题/冲突要点</th><th style='width:34%'>修订参考建议</th></tr></thead><tbody>"
            + "".join(issue_boxes)
            + "</tbody></table>"
            if issue_boxes
            else "<p>现有制度已覆盖全部要点，无待补充项。</p>"
        )
    )

    c504_html = ""
    c504_row = next((a for a in arbs if a.get("checkpoint_code") == "C5.04"), None)
    if c504_row:
        c504_v = VERDICT_DISPLAY.get(c504_row.get("final_verdict") or c504_row.get("arbiter_verdict") or "", "")
        c504_sug = c504_row.get("final_fix_suggestion") or c504_row.get("fix_suggestion") or ""
        c504_html = (
            f"<h3 id='sec2-3'>（三）校内不同制度间横向一致性与内部冲突提示</h3>"
            f"<p>对照本校《{e(c504_row.get('final_evidence_doc') or c504_row.get('evidence_doc') or '现行制度文件')}》横向核查（现状：{e(c504_v)}）："
            f"{e(c504_row.get('issue_analysis') or '未发现明显内部冲突。')}</p>"
            + (f"<p><b>校内制度衔接修订建议：</b>{e(c504_sug)}</p>" if c504_sug else "")
        )

    full_rows_html = []
    for a in arbs:
        fv = a.get("final_verdict") or a.get("arbiter_verdict") or "待验证"
        ev_doc = a.get("final_evidence_doc") or a.get("evidence_doc") or ""
        ev_cl = a.get("final_evidence_clause") or a.get("evidence_clause") or ""
        ev_q = a.get("final_evidence_quote") or a.get("evidence_quote") or ""
        ev_parts = []
        if ev_doc or ev_cl:
            ev_parts.append(f"<b>{e(('《' + ev_doc + '》') if ev_doc else '')} {e(ev_cl)}</b>")
        if ev_q:
            ev_parts.append(f"<div class='quote'>“{e(ev_q)}”</div>")
        ev_html = "".join(ev_parts) or "<span class='muted'>制度文本未见对应条款</span>"

        note_html = []
        if a.get("issue_analysis"):
            note_html.append(f"<div>{e(a['issue_analysis'])}</div>")
        sug = a.get("final_fix_suggestion") or a.get("fix_suggestion") or ""
        if sug:
            note_html.append(f"<div class='sug-inline'><b>建议：</b>{e(sug)}</div>")
        if a.get("human_note"):
            note_html.append(f"<div class='human-inline'><b>人工复核：</b>{e(a['human_note'])}</div>")

        mini_risk = '<div class="mini-risk">高风险</div>' if a.get("high_risk") else ""
        mini_div = '<div class="mini-div">有分歧</div>' if not a.get("is_consistent") else ""
        note_cell = "".join(note_html) or '<span class="muted">核验通过</span>'

        full_rows_html.append(
            f"<tr>"
            f"<td><b>{e(a['checkpoint_code'])}</b></td>"
            f"<td>{e(a['checkpoint_name'])}</td>"
            f"<td>{e(a.get('requirement_type', ''))}</td>"
            f"<td><span class='tag t-{e(fv)}'>{e(fv)}</span>{mini_risk}{mini_div}</td>"
            f"<td>{ev_html}</td>"
            f"<td>{note_cell}</td>"
            f"</tr>"
        )

    audit_section_html = ""
    if include_audit_trail and (not is_compact):
        div_arbs = [a for a in arbs if (not a.get("is_consistent")) or a.get("human_review_status") == "已修改"]
        div_rows = []
        for a in div_arbs:
            evs = evals_by_cp.get(a["checkpoint_code"], [])
            ev_li = "".join(
                f"<div><b>初检模型{idx}</b> [{e(VERDICT_DISPLAY.get(ev['verdict'], ev['verdict']))}]：{e((ev.get('analysis') or '')[:110])}</div>"
                for idx, ev in enumerate(evs, 1)
            )
            raw_fv = a.get("final_verdict") or a.get("arbiter_verdict") or ""
            disp_fv = VERDICT_DISPLAY.get(raw_fv, raw_fv)
            hnote = a.get("human_note") or ""
            if hnote.startswith("采纳 "):
                hnote = "经人工复核确认"
            div_rows.append(
                f"<tr>"
                f"<td><b>{e(a['checkpoint_code'])}</b><br/>{e(a['checkpoint_name'])}</td>"
                f"<td>{e(a.get('divergence_type', '分歧'))}</td>"
                f"<td>{ev_li or '—'}</td>"
                f"<td>{e(a.get('decision_rationale') or '—')}</td>"
                f"<td><b>{e(disp_fv)}</b><br/>"
                f"状态：{e(a.get('human_review_status', '待复核'))}"
                f"{('<br/>备注：' + e(hnote)) if hnote else ''}</td>"
                f"</tr>"
            )
        audit_section_html = f"""
        <div class="page-break"></div>
        <h2>五、附表：多模型分歧与仲裁/人工复核留痕（共 {len(div_arbs)} 项）</h2>
        <p>{e(narrative.get('audit_note') or '')}</p>
        {f'''<table><thead><tr><th style="width:14%">检查点</th><th style="width:10%">分歧类型</th>
        <th style="width:28%">各初检模型输出摘要</th><th style="width:30%">仲裁模型决策依据</th>
        <th style="width:18%">最终审核定论</th></tr></thead><tbody>{''.join(div_rows)}</tbody></table>'''
        if div_rows else '<p class="muted">本次检测所有检查点多模型输出高度一致，且无人工改判记录。</p>'}
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"/>
<title>{e(rep['title'])}</title>
<style>
  @page {{ size: A4; margin: 18mm 16mm 18mm 16mm; }}
  body {{ font-family: "Microsoft YaHei", "PingFang SC", "SimSun", sans-serif; color: #1e293b; font-size: 14.5px; line-height: 1.8; margin: 0; }}
  p {{ text-indent: 2em; margin: 8px 0; }}
  p.no-indent {{ text-indent: 0; }}
  .cover {{ min-height: 245mm; display: flex; flex-direction: column; justify-content: space-between; page-break-after: always; }}
  .cover-badge {{ color: #1d4ed8; font-weight: 700; font-size: 14px; letter-spacing: 1px; margin-top: 32px; }}
  .cover-title {{ font-size: 30px; font-weight: 800; color: #0f172a; line-height: 1.38; margin: 20px 0 32px; }}
  .toc-page {{ page-break-after: always; padding-top: 10px; }}
  .toc-title {{ text-align: center; font-size: 22px; font-weight: 800; color: #1e3a8a; letter-spacing: 6px; margin: 10px 0 24px; }}
  .toc-list {{ list-style: none; padding: 0; margin: 0; }}
  .toc-l1 {{ font-size: 15.5px; font-weight: 700; color: #1e3a8a; margin: 12px 0 6px; }}
  .toc-l2 {{ font-size: 14px; color: #334155; margin: 4px 0 4px 24px; }}
  .toc-list a {{ color: inherit; text-decoration: none; }}
  h2 {{ font-size: 18px; color: #1e3a8a; border-bottom: 2px solid #1e40af; padding-bottom: 5px; margin: 22px 0 12px; page-break-after: avoid; }}
  h3 {{ font-size: 15px; color: #0f172a; margin: 16px 0 8px; page-break-after: avoid; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 16px; font-size: 12px; line-height: 1.6; }}
  ul {{ margin: 6px 0 12px 20px; padding: 0; }}
  li {{ margin-bottom: 5px; }}
  thead {{ display: table-header-group; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  th {{ background: #1e3a8a; color: #fff; text-align: left; padding: 7px 8px; font-weight: 600; border: 1px solid #1e3a8a; }}
  td {{ padding: 6px 8px; border: 1px solid #cbd5e1; vertical-align: top; word-break: break-word; }}
  tbody tr:nth-child(even) {{ background: #f8fafc; }}
  .meta-tbl td:first-child {{ background: #f8fafc; font-weight: 700; width: 26%; color: #334155; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin: 12px 0; }}
  .kpi-box {{ border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 6px; text-align: center; background: #f8fafc; }}
  .kpi-box .k {{ font-size: 10.5px; color: #64748b; }}
  .kpi-box .v {{ font-size: 15px; font-weight: 800; margin-top: 3px; }}
  .tag {{ display: inline-block; padding: 1px 7px; border-radius: 4px; font-size: 10.5px; font-weight: 700; margin-right: 4px; }}
  .t-已落实 {{ background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }}
  .t-部分落实 {{ background: #fffbeb; color: #d97706; border: 1px solid #fde68a; }}
  .t-未落实 {{ background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; }}
  .t-待验证 {{ background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }}
  .t-req {{ background: #eff6ff; color: #1d4ed8; }}
  .t-risk {{ background: #fef2f2; color: #991b1b; border: 1px solid #f87171; }}
  .t-div {{ background: #faf5ff; color: #7e22ce; border: 1px solid #d8b4fe; }}
  .mini-risk {{ color: #dc2626; font-size: 9.5px; font-weight: 700; margin-top: 2px; }}
  .mini-div {{ color: #7e22ce; font-size: 9.5px; font-weight: 700; margin-top: 2px; }}
  .issue-box {{ border: 1px solid #e2e8f0; border-left: 3px solid #1d4ed8; border-radius: 6px; padding: 9px 11px; margin-bottom: 8px; break-inside: avoid; background: #fff; }}
  .issue-hd {{ margin-bottom: 4px; font-size: 12px; }}
  .cp-id {{ color: #1d4ed8; font-weight: 800; margin-right: 4px; }}
  .issue-meta, .issue-body, .issue-sug {{ font-size: 11px; margin-top: 3px; color: #334155; }}
  .road-card {{ border: 1px solid #dbeafe; background: #f8fbff; border-radius: 6px; padding: 9px 12px; margin-bottom: 8px; break-inside: avoid; }}
  .road-title {{ font-weight: 700; color: #1e3a8a; margin-bottom: 4px; }}
  .road-card ul {{ margin: 4px 0 0 18px; padding: 0; }}
  .quote {{ color: #334155; background: #f8fafc; border-left: 2px solid #94a3b8; padding: 2px 6px; margin-top: 3px; font-size: 10.5px; }}
  .sug-inline {{ color: #0f766e; margin-top: 3px; }}
  .human-inline {{ color: #7e22ce; margin-top: 3px; }}
  .muted {{ color: #94a3b8; }}
  .page-break {{ page-break-before: always; }}
</style>
</head>
<body>
  <div class="cover">
    <div>
      <div class="cover-badge">高校科研诚信与学风建设工作助手系统</div>
      <div class="cover-title">{e(uni_name)}<br/>科研诚信与学风建设制度查漏补缺参考建议</div>
      <table class="meta-tbl" style="font-size:13.5px;">
        <tbody>
          <tr><td>受检高校</td><td>{e(uni_name)}</td></tr>
          <tr><td>参考要点体系</td><td>{e(summary.get('version', {}).get('title', ver_code))}（本次对照 {summary.get('total_checkpoints', 0)} 项要点）</td></tr>
          <tr><td>适用事项口径</td><td>{e(summary.get('matter_type', '两者均涉及'))}</td></tr>
          <tr><td>报告版本与状态</td><td>第 {rep['report_version']} 版 · {e(rep['status'])}</td></tr>
          <tr><td>审核定稿信息</td><td>{e(rep.get('approved_by') or '待审核定稿')} {e(rep.get('approved_at') or '')}</td></tr>
          <tr><td>生成时间</td><td>{datetime.now().strftime('%Y-%m-%d %H:%M')}</td></tr>
        </tbody>
      </table>
    </div>
    <div style="text-align:center;color:#64748b;font-size:11.5px;border-top:1px solid #e2e8f0;padding-top:10px;">
      高校科研诚信与学风建设制度管理平台自动生成 · 仅供本校制度修订参考使用
    </div>
  </div>

  <div class="toc-page">
    <div class="toc-title">目 录</div>
    <ul class="toc-list">
      <li class="toc-l1"><a href="#sec1">一、核查概况与送检制度清单</a></li>
      <li class="toc-l2"><a href="#sec1-1">（一）送检制度文件清单（效力基准）</a></li>
      <li class="toc-l1"><a href="#sec2">二、总体覆盖概况与六大类别完整性</a></li>
      <li class="toc-l2"><a href="#sec2-1">（一）科研诚信与学术不端交集及灰色地带补漏建议</a></li>
      <li class="toc-l2"><a href="#sec2-2">（二）一般失信与严重失信分层分类处理建议</a></li>
      <li class="toc-l2"><a href="#sec2-3">（三）校内不同制度间横向一致性与内部冲突提示</a></li>
      <li class="toc-l1"><a href="#sec3">三、全部待完善要点与修订建议清单</a></li>
      {"" if is_compact else f'<li class="toc-l1"><a href="#sec4">四、逐检查点全量溯源底稿表（共 {len(arbs)} 项）</a></li>'}
    </ul>
  </div>

  <h2 id="sec1">一、核查概况与送检制度清单</h2>
  <p>参照《{e(summary.get('version', {}).get('title', ver_code))}》要点要求，围绕六大制度类别对{e(uni_name)}现行有效制度文件开展跨文件全面对照，形成本修订前查漏补缺参考建议。</p>
  <h3 id="sec1-1">（一）送检制度文件清单（效力基准）</h3>
  <table>
    <thead><tr><th style="width:7%">序</th><th style="width:52%">制度文件名称</th><th style="width:14%">日期</th><th style="width:12%">效力状态</th><th style="width:15%">条款/字数</th></tr></thead>
    <tbody>{docs_rows_html}</tbody>
  </table>

  <h2 id="sec2">二、总体覆盖概况与六大类别完整性</h2>
  <p>{e(narrative.get('overall_summary') or '')}</p>
  <div class="kpi-grid">
    <div class="kpi-box"><div class="k">总体完整性档位</div><div class="v" style="color:#1e3a8a">{e(summary.get('overall_completeness_grade') or '基本达标')}</div></div>
    <div class="kpi-box"><div class="k">已有条款（有）</div><div class="v" style="color:#059669">{vc.get('已落实', 0)} 项</div></div>
    <div class="kpi-box"><div class="k">可细化（基本达标）</div><div class="v" style="color:#d97706">{vc.get('部分落实', 0)} 项</div></div>
    <div class="kpi-box"><div class="k">暂未覆盖（完全没有）</div><div class="v" style="color:#dc2626">{vc.get('未落实', 0)} 项</div></div>
    <div class="kpi-box"><div class="k">程序性参考提示</div><div class="v" style="color:#475569">{vc.get('待验证', 0)} 项</div></div>
    <div class="kpi-box"><div class="k">上位衔接重点提示</div><div class="v" style="color:#b91c1c">{summary.get('high_risk_count', 0)} 项</div></div>
  </div>

  <div style="margin:10px 0;">{_render_dimension_svg(summary.get('dimensions', []))}</div>

  <table>
    <thead><tr><th>制度类别</th><th>总计</th><th>有</th><th>基本达标</th><th>完全没有</th><th>程序提示</th><th>类别完整性</th></tr></thead>
    <tbody>{dim_rows_html}</tbody>
  </table>

  {f"<h3 id='sec2-1'>（一）科研诚信与学术不端交集及灰色地带补漏建议</h3><p>{e(narrative.get('boundary_and_grey_zone_advice') or '')}</p>" if narrative.get('boundary_and_grey_zone_advice') else ""}
  {f"<h3 id='sec2-2'>（二）一般失信与严重失信分层分类处理建议</h3><p>{e(narrative.get('severity_tier_advice') or '')}</p>" if narrative.get('severity_tier_advice') else ""}
  {c504_html}

  <h2 id="sec3">三、全部待完善要点与修订建议清单（共 {len(issue_arbs)} 项）</h2>
  <p>{e(narrative.get('high_risk_analysis') or '')}</p>
  {issues_html}

  {"" if is_compact else f'''
  <div class="page-break"></div>
  <h2 id="sec4">四、逐检查点全量溯源底稿表（共 {len(arbs)} 项）</h2>
  <table>
    <thead>
      <tr>
        <th style="width:9%">编号</th>
        <th style="width:20%">要点全称</th>
        <th style="width:10%">要求性质</th>
        <th style="width:11%">覆盖现状</th>
        <th style="width:25%">条款依据与原文摘录</th>
        <th style="width:25%">说明与修订建议</th>
      </tr>
    </thead>
    <tbody>{''.join(full_rows_html)}</tbody>
  </table>
  '''}

  {audit_section_html}
</body>
</html>"""


def export_report_pdf(report_id: int, include_audit_trail: bool = True, mode: str = "compact") -> Path:
    """Export publication-grade PDF via headless Edge/Chrome, with automatic LibreOffice (soffice) fallback on Linux."""
    ensure_dirs()
    browser_bin = find_browser_binary()
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")

    bundle = _load_report_bundle(report_id)
    rep = bundle["report"]
    summary = bundle["summary"]
    uni_name = summary.get("university", {}).get("name", "高校")
    ver_code = summary.get("version", {}).get("version_code", "V6.1")
    safe_uni = "".join(ch for ch in uni_name if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    mode_tag = "精简版" if mode != "full" else "完整底稿版"
    pdf_file = EXPORT_DIR / f"{safe_uni}_制度查漏补缺参考建议_{mode_tag}_{ver_code}_V{rep['report_version']}_R{report_id}.pdf"

    if browser_bin:
        html_str = render_report_html(report_id, include_audit_trail=include_audit_trail, mode=mode)
        html_file = EXPORT_DIR / f"_tmp_report_{report_id}.html"
        html_file.write_text(html_str, encoding="utf-8")
        profile_dir = EXPORT_DIR / "_edge_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            browser_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-first-run",
            "--disable-extensions",
            "--disable-background-networking",
            f"--user-data-dir={str(profile_dir)}",
            "--run-all-compositor-stages-before-draw",
            "--no-pdf-header-footer",
            f"--print-to-pdf={str(pdf_file)}",
            html_file.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if not pdf_file.exists() or pdf_file.stat().st_size == 0:
            cmd[1] = "--headless"
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if not pdf_file.exists() or pdf_file.stat().st_size == 0:
            raise RuntimeError(f"PDF 生成失败：{res.stderr[:300]}")
    elif soffice_bin:
        docx_path = export_report_docx(report_id, include_audit_trail=include_audit_trail, mode=mode)
        lo_profile = EXPORT_DIR / "_lo_profile"
        lo_profile.mkdir(parents=True, exist_ok=True)
        cmd = [
            soffice_bin,
            f"-env:UserInstallation={lo_profile.as_uri()}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(EXPORT_DIR),
            str(docx_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        converted = docx_path.with_suffix(".pdf")
        if not converted.exists() or converted.stat().st_size == 0:
            raise RuntimeError(f"LibreOffice 转 PDF 失败：{res.stderr[:300]}")
        if converted != pdf_file:
            converted.replace(pdf_file)
    else:
        raise RuntimeError("未找到本机 Edge/Chrome 或 LibreOffice (soffice)，无法导出 PDF。")

    with db_session() as conn:
        conn.execute("UPDATE detection_reports SET pdf_path = ? WHERE id = ?", (str(pdf_file), report_id))

    return pdf_file
