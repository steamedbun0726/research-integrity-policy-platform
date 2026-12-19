import re
from pathlib import Path
from typing import Any

import docx
import pymupdf


DOC_NO_PATTERN = re.compile(
    r"([一-龥]{1,8}[〔\[（(]\s*20\d{2}\s*[〕\]）)]\s*\d+\s*号)"
)
DATE_PATTERN = re.compile(r"(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|20\d{2}-\d{1,2}-\d{1,2})")
CHAPTER_PATTERN = re.compile(r"^\s*(第[一二三四五六七八九十百]+章[^\n]{0,40})")
CLAUSE_PATTERN = re.compile(r"^\s*(第[一二三四五六七八九十百零\d]+条)\s*(.*)")
SECTION_NUM_PATTERN = re.compile(r"^\s*([一二三四五六七八九十]+、[^\n]{1,50})")


def extract_text_from_file(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        doc = pymupdf.open(str(file_path))
        pages = []
        for page in doc:
            txt = page.get_text("text")
            if txt:
                pages.append(txt.strip())
        doc.close()
        return "\n".join(pages)
    if ext == ".docx":
        d = docx.Document(str(file_path))
        parts: list[str] = []
        for p in d.paragraphs:
            t = p.text.strip()
            if t:
                parts.append(t)
        for tbl in d.tables:
            for row in tbl.rows:
                row_txt = " | ".join(c.text.strip().replace("\n", " ") for c in row.cells if c.text.strip())
                if row_txt:
                    parts.append(row_txt)
        return "\n".join(parts)
    if ext in (".txt", ".md"):
        return file_path.read_text(encoding="utf-8", errors="ignore")
    raise ValueError(f"不支持的文件格式: {ext}，请上传 PDF、DOCX 或 TXT 文件")


def infer_category(title: str) -> str:
    if any(k in title for k in ("汇编",)):
        return "综合汇编"
    if any(k in title for k in ("调查", "查处", "处理", "不端", "失范", "认定")):
        return "查处程序"
    if any(k in title for k in ("数据", "备案", "论文", "评阅", "涉密", "发表", "伦理")):
        return "全过程管理"
    if any(k in title for k in ("工作方案", "实施意见", "若干措施", "学术委员会", "章程", "指导性意见")):
        return "组织与规划"
    return "教育与学风"


def infer_effective_status(filename: str, text_head: str) -> tuple[str, str]:
    if "待发布" in filename:
        return "待发布", ""
    if "征求意见稿" in filename:
        return "征求意见稿", ""
    if "V1.0" in filename or "简版1.0" in filename:
        return "已废止", "被 V2.0 / 简版2.0 替代"
    if "废止" in filename:
        return "已废止", ""
    return "现行有效", ""


def extract_metadata(filename: str, full_text: str) -> dict[str, Any]:
    title = Path(filename).stem
    title = re.sub(r"\(\d+\)$", "", title).strip()
    head = full_text[:1500]

    doc_no = ""
    m_no = DOC_NO_PATTERN.search(filename) or DOC_NO_PATTERN.search(head)
    if m_no:
        doc_no = re.sub(r"\s+", "", m_no.group(1))

    issue_date = ""
    m_date = DATE_PATTERN.search(head)
    if not m_date:
        m_date = DATE_PATTERN.search(full_text[-1200:])
    if m_date:
        issue_date = re.sub(r"\s+", "", m_date.group(1))

    eff_status, replaced_by = infer_effective_status(filename, head)
    category = infer_category(title)

    return {
        "title": title,
        "doc_no": doc_no,
        "issue_date": issue_date,
        "effective_status": eff_status,
        "replaced_by": replaced_by,
        "category": category,
    }


def split_clauses(full_text: str) -> list[dict[str, Any]]:
    """Parse Chinese institutional policy documents into chapter + article ('第X条') clauses."""
    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
    clauses: list[dict[str, Any]] = []
    current_chapter = "总则/正文"
    current_clause_no = ""
    buffer: list[str] = []

    def flush() -> None:
        if current_clause_no and buffer:
            body = "\n".join(buffer).strip()
            if body:
                clauses.append(
                    {
                        "chapter": current_chapter,
                        "clause_no": current_clause_no,
                        "content": body,
                    }
                )

    for ln in lines:
        m_ch = CHAPTER_PATTERN.match(ln)
        if m_ch and len(ln) <= 45:
            flush()
            current_chapter = m_ch.group(1).strip()
            current_clause_no = ""
            buffer = []
            continue

        m_cl = CLAUSE_PATTERN.match(ln)
        if m_cl:
            flush()
            current_clause_no = m_cl.group(1).strip()
            rest = m_cl.group(2).strip()
            buffer = [f"{current_clause_no} {rest}".strip()]
            continue

        if current_clause_no:
            buffer.append(ln)

    flush()

    # Fallback for "若干措施/工作方案/实施意见" documents structured by "一、二、三、" instead of "第X条"
    if len(clauses) < 3:
        clauses = []
        current_sec = "总体说明"
        buf: list[str] = []
        idx = 0
        for ln in lines:
            m_sec = SECTION_NUM_PATTERN.match(ln)
            if m_sec and len(ln) <= 60:
                if buf:
                    idx += 1
                    clauses.append(
                        {
                            "chapter": current_sec,
                            "clause_no": f"第{idx}节",
                            "content": "\n".join(buf).strip(),
                        }
                    )
                current_sec = m_sec.group(1).strip()
                buf = [ln]
            else:
                buf.append(ln)
        if buf:
            idx += 1
            clauses.append(
                {
                    "chapter": current_sec,
                    "clause_no": f"第{idx}节",
                    "content": "\n".join(buf).strip(),
                }
            )

    for i, c in enumerate(clauses, 1):
        c["sort_order"] = i
    return clauses


def parse_document_file(file_path: Path, original_filename: str | None = None) -> dict[str, Any]:
    fname = original_filename or file_path.name
    full_text = extract_text_from_file(file_path)
    meta = extract_metadata(fname, full_text)
    clauses = split_clauses(full_text)
    return {
        **meta,
        "original_filename": fname,
        "file_type": file_path.suffix.lower().lstrip("."),
        "char_count": len(full_text),
        "clause_count": len(clauses),
        "full_text": full_text,
        "clauses": clauses,
    }
