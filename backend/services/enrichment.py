import re
import sqlite3
from typing import Any


# Strictly pure procedural / formal filing / online-screenshot / case-file-only items (NEVER substantive text/clause rules!)
PROCEDURAL_CODES = {
    "A0.01",  # 前置清单编制
    "A1.04",  # 配套材料核验流程(0分辅助)
    "A2.01",  # 逐件提取辅助工作(0分辅助)
    "A2.03",  # 定位及修订建议辅助(0分辅助)
    "A4.04",  # 实施意见随附报审程序
    "C6.01", "C6.02", "C6.03",  # 网站公开在线检测
    "C7a.01", "C7b.01", "C7b.02",  # 审议记录与备案回执材料检测
    "D13.01", "D13.04",  # 调取文件与场景标注辅助(0分)
    "E9a.05",  # 配套材料完整性核验流程(0分)
    "E12.04", "E12.05",  # 交叉核对与联动跟踪记录(0分)
    "E13.01", "E13.02", "E13.03",  # 办结案卷抽查
    "F8a.01", "F8a.02", "F8a.03", "F8a.04",  # 网站学风专栏与年报公开在线检测
}
PURE_PROCEDURAL_JUDGES = {"在线检测", "材料检测", "案卷抽查", "材料检测＋在线检测", "在线检测＋材料检测（强制填写证据索引）"}


def _classify_checkpoint(cp: dict[str, Any]) -> dict[str, Any]:
    code = str(cp.get("checkpoint_code") or "")
    ind_code = str(cp.get("indicator_code") or "")
    name = str(cp.get("checkpoint_name") or "")
    req_type = str(cp.get("requirement_type") or "")
    fulfill = str(cp.get("fulfill_condition") or "")
    evidence = str(cp.get("evidence_requirement") or "")
    judge = str(cp.get("judge_method") or "")
    basis = str(cp.get("policy_basis") or "")
    note = str(cp.get("application_note") or "")
    combined = f"{name} {fulfill} {evidence} {judge} {basis} {note}"

    # 1. Clean residual scoring/weight wording (especially A4.04)
    cleaned_note = note
    cleaned_note = re.sub(r"分值不超过本项权重[。；;]?", "", cleaned_note)
    cleaned_note = re.sub(r"不另计分[。；;]?", "仅作材料范围提示。", cleaned_note)
    cleaned_note = re.sub(r"\s{2,}", " ", cleaned_note).strip()

    # 2. Procedural / formal verification vs substantive policy clause
    # NEVER classify substantive text/clause rules (文本比对/条款比对/veto items) as procedural!
    veto_type = str(cp.get("veto_type") or "否").strip()
    has_text_check = any(k in judge for k in ("文本比对", "条款比对", "结构检测", "语义", "负向检测"))
    is_proc = 0
    if veto_type != "否":
        is_proc = 0
    elif code in PROCEDURAL_CODES or ind_code in ("C6", "C7a", "C7b", "E13", "F8a"):
        is_proc = 1
    elif (not has_text_check) and (judge.strip() in PURE_PROCEDURAL_JUDGES or "运行" in judge):
        is_proc = 1

    # 3. Importance / necessity classification
    if is_proc:
        importance = "程序参考"
    elif req_type in ("明令禁止", "必须落实"):
        importance = "核心必备"
    else:
        importance = "建议完善"

    # 4. Boundary domain: 科研诚信 / 学术不端 / 交集与灰色地带 / 通用基础
    has_misconduct = any(k in basis for k in ("40号令", "3号文", "P02", "P04")) or "学术不端" in name
    has_integrity = any(k in basis for k in ("221号文", "2号文", "中办", "P01", "P03", "P05")) or any(
        k in name for k in ("科研失信", "科研诚信")
    )
    grey_zone_hints = any(
        k in f"{name} {fulfill}"
        for k in ("署名", "原始数据", "人工智能", "AI", "跨单位", "合作单位", "师德", "伦理", "撤稿", "挂名", "移送", "多单位")
    )
    if (has_misconduct and has_integrity) or grey_zone_hints:
        boundary = "交集与灰色地带"
    elif has_misconduct:
        boundary = "学术不端"
    elif has_integrity:
        boundary = "科研诚信"
    else:
        boundary = "通用基础"

    # 5. Severity scope: 一般失信 / 严重失信 / 两者皆涉 / 不区分
    has_severe = any(k in combined for k in ("严重失信", "特别严重", "较重", "入库", "联合惩戒", "汇交", "3年", "5年", "一票否决", "撤销学位", "开除"))
    has_general = any(k in combined for k in ("一般失信", "轻微", "批评教育", "诫勉", "谈话", "提醒", "学风教育", "诚信记录", "预防", "引导", "警示"))
    if has_severe and has_general:
        severity = "两者皆涉"
    elif has_severe:
        severity = "严重失信"
    elif has_general:
        severity = "一般失信"
    else:
        severity = "不区分"

    # 6. Plain-language checklist collection prompt for universities
    if is_proc:
        chk_item = f"【程序提示】核对本校是否有相关发文记录、配套附件或运行材料：{name}"
    else:
        chk_item = f"请收集本校现行制度中涉及「{name}」的相关文件或条款（可分散在不同文件中）"

    return {
        "application_note": cleaned_note,
        "weight_ref": "",
        "is_procedural": is_proc,
        "importance_level": importance,
        "boundary_domain": boundary,
        "severity_scope": severity,
        "checklist_item": chk_item,
    }


# Topic extractors to curate authentic "好作业" benchmark clauses from the 5 universities' real clauses
BENCHMARK_TOPICS: list[dict[str, Any]] = [
    {
        "dim_code": "A",
        "dim_name": "A 依据与总体要求",
        "indicator_code": "A1",
        "topic_title": "上位法依据完整衔接与适用范围清晰界定",
        "domain_tag": "交集与灰色地带",
        "keywords": ["依据", "科研失信", "学术不端", "办法"],
        "highlight_note": "同时明确引用教育部令第40号、国科发监〔2022〕221号等现行上位文件，清晰覆盖教职工、学生及合作人员。",
    },
    {
        "dim_code": "B",
        "dim_name": "B 组织机构与职责",
        "indicator_code": "B1",
        "topic_title": "校院两级科研诚信与学风建设职责分工",
        "domain_tag": "通用基础",
        "keywords": ["学术委员会", "职责", "学风", "学院"],
        "highlight_note": "明确学校学术委员会、科研管理部门与二级学院的职责边界，避免校院两级推诿或“两不管”。",
    },
    {
        "dim_code": "C",
        "dim_name": "C 制度体系完整性",
        "indicator_code": "C1",
        "topic_title": "科研诚信全链条制度衔接与配套细则协同",
        "domain_tag": "科研诚信",
        "keywords": ["诚信", "制度", "管理", "档案"],
        "highlight_note": "将科研诚信建设嵌入项目、评审、考核与档案管理，形成多文件协同覆盖。",
    },
    {
        "dim_code": "D",
        "dim_name": "D 科研诚信全流程管理",
        "indicator_code": "D1",
        "topic_title": "科研原始数据留存、论文投稿前审查与署名规范",
        "domain_tag": "交集与灰色地带",
        "keywords": ["原始数据", "署名", "论文", "审核"],
        "highlight_note": "针对署名纠纷、数据溯源等科研诚信与学术不端交集高发区，提前在过程管理阶段设立刚性留痕规则。",
    },
    {
        "dim_code": "D",
        "dim_name": "D 科研诚信全流程管理",
        "indicator_code": "D4",
        "topic_title": "科研诚信承诺书与评审回避审核机制",
        "domain_tag": "科研诚信",
        "keywords": ["承诺", "诚信", "评审", "审核"],
        "highlight_note": "在项目申报、职称评审、学位申请等关键节点嵌入诚信承诺与诚信审核，防患于未然。",
    },
    {
        "dim_code": "E",
        "dim_name": "E 失信行为调查处理与惩戒",
        "indicator_code": "E1",
        "topic_title": "学术不端与科研失信行为清单及一般/严重情形区分",
        "domain_tag": "交集与灰色地带",
        "keywords": ["抄袭", "剽窃", "伪造", "篡改"],
        "highlight_note": "清晰列举典型失信与不端行为，并对情节较轻（一般失信）与情节严重（严重失信）作出分层界定。",
    },
    {
        "dim_code": "E",
        "dim_name": "E 失信行为调查处理与惩戒",
        "indicator_code": "E2",
        "topic_title": "举报受理条件、15个工作日时限与主动调查触发",
        "domain_tag": "学术不端",
        "keywords": ["受理", "举报", "工作日", "匿名"],
        "highlight_note": "明确实名与符合条件的匿名举报受理路径、15个工作日的受理反馈时限以及媒体线索主动调查机制。",
    },
    {
        "dim_code": "E",
        "dim_name": "E 失信行为调查处理与惩戒",
        "indicator_code": "E3",
        "topic_title": "事实调查与学术评议双轨程序及回避制度",
        "domain_tag": "学术不端",
        "keywords": ["调查组", "回避", "学术评议", "陈述"],
        "highlight_note": "规范行政调查与专家学术评议分离、直接利害关系回避以及被调查人陈述申辩权保障。",
    },
    {
        "dim_code": "E",
        "dim_name": "E 失信行为调查处理与惩戒",
        "indicator_code": "E6",
        "topic_title": "一般失信与严重失信分层处理措施及记入诚信档案",
        "domain_tag": "科研诚信",
        "keywords": ["处理", "处分", "科研诚信", "严重"],
        "highlight_note": "区分谈话提醒/批评教育等一般处理与取消资格/记入严重失信数据库等严厉惩戒，比例适当、梯度分明。",
    },
    {
        "dim_code": "E",
        "dim_name": "E 失信行为调查处理与惩戒",
        "indicator_code": "E9a",
        "topic_title": "处理决定书送达、异议申诉与复核救济渠道",
        "domain_tag": "交集与灰色地带",
        "keywords": ["申诉", "复核", "决定书", "异议"],
        "highlight_note": "明确校内申诉期限与复核程序，并保留不服校内复核结果时向上级主管部门申诉的外部救济渠道。",
    },
    {
        "dim_code": "F",
        "dim_name": "F 学风规范与教育预防",
        "indicator_code": "F1",
        "topic_title": "新生入学、新教师入职与导师常态化诚信教育",
        "domain_tag": "通用基础",
        "keywords": ["教育", "培训", "导师", "学风"],
        "highlight_note": "将学风与科研诚信教育纳入新生入学、新教工入职和导师上岗必修环节，构建预防为主的长效机制。",
    },
]


def _seed_authentic_benchmarks(conn: sqlite3.Connection) -> int:
    existing = conn.execute("SELECT COUNT(*) AS c FROM benchmark_clauses").fetchone()["c"]
    if existing > 0:
        return existing

    rows = conn.execute(
        """SELECT dc.clause_no, dc.content, d.title AS doc_title, u.name AS uni_name
           FROM document_clauses dc
           JOIN documents d ON d.id = dc.document_id
           JOIN universities u ON u.id = d.university_id
           WHERE length(dc.content) BETWEEN 60 AND 900"""
    ).fetchall()
    if not rows:
        return 0

    inserted = 0
    used_snippets: set[str] = set()
    for topic in BENCHMARK_TOPICS:
        kws = topic["keywords"]
        candidates = []
        for r in rows:
            txt = (r["content"] or "").strip()
            if not txt or txt[:60] in used_snippets:
                continue
            hits = sum(1 for k in kws if k in txt)
            if hits >= 2:
                # Prefer clauses with moderate, readable length (120-500 chars) and explicit clause number
                length_bonus = 2 if 120 <= len(txt) <= 520 else 0
                clause_bonus = 1 if (r["clause_no"] or "").strip() else 0
                candidates.append((hits * 10 + length_bonus + clause_bonus, r))
        candidates.sort(key=lambda x: -x[0])

        # Pick up to 2 distinct universities per topic for rich cross-school "抄作业" comparison
        picked_unis: set[str] = set()
        for _, best in candidates:
            if best["uni_name"] in picked_unis:
                continue
            snippet = (best["content"] or "").strip()[:650]
            used_snippets.add(snippet[:60])
            picked_unis.add(best["uni_name"])
            conn.execute(
                """INSERT INTO benchmark_clauses(
                       dim_code, dim_name, indicator_code, topic_title,
                       source_university, source_doc_title, clause_no, clause_text,
                       highlight_note, domain_tag
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    topic["dim_code"],
                    topic["dim_name"],
                    topic["indicator_code"],
                    topic["topic_title"],
                    best["uni_name"],
                    best["doc_title"],
                    best["clause_no"] or "",
                    snippet,
                    topic["highlight_note"],
                    topic["domain_tag"],
                ),
            )
            inserted += 1
            if len(picked_unis) >= 2:
                break
    return inserted


def apply_v21_enrichment(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotently enrich checkpoints (necessity/procedural/boundary/severity + A4 cleanup) and seed authentic benchmarks."""
    # Auto-heal any DB where the earlier overly-broad procedural rule misclassified E3.01 as procedural
    misclassified = conn.execute(
        "SELECT COUNT(*) AS c FROM checkpoints WHERE checkpoint_code = 'E3.01' AND COALESCE(is_procedural, 0) = 1"
    ).fetchone()["c"]
    cps = conn.execute("SELECT * FROM checkpoints").fetchall()
    updated = 0
    for r in cps:
        cp = dict(r)
        needs_update = (
            misclassified > 0
            or not (cp.get("checklist_item") or "").strip()
            or "分值不超过本项权重" in (cp.get("application_note") or "")
            or bool((cp.get("weight_ref") or "").strip())
        )
        if not needs_update:
            continue
        vals = _classify_checkpoint(cp)
        conn.execute(
            """UPDATE checkpoints
               SET application_note = ?,
                   weight_ref = ?,
                   is_procedural = ?,
                   importance_level = ?,
                   boundary_domain = ?,
                   severity_scope = ?,
                   checklist_item = ?
               WHERE id = ?""",
            (
                vals["application_note"],
                vals["weight_ref"],
                vals["is_procedural"],
                vals["importance_level"],
                vals["boundary_domain"],
                vals["severity_scope"],
                vals["checklist_item"],
                cp["id"],
            ),
        )
        updated += 1

    bench_count = _seed_authentic_benchmarks(conn)
    return {"checkpoints_enriched": updated, "benchmarks_total": bench_count}
