import asyncio
import json
import re
from datetime import datetime
from typing import Any

from database import db_session, row_to_dict, rows_to_dicts
from services.llm_client import call_chat_completion, extract_json_object

VALID_VERDICTS = ("已落实", "部分落实", "未落实", "待验证")
VALID_DIVERGENCE = ("无分歧", "结论分歧", "依据分歧", "结论与依据均分歧")
VERDICT_DISPLAY_MAP = {
    "已落实": "有",
    "部分落实": "基本达标",
    "未落实": "完全没有",
    "待验证": "程序提示",
}


def compute_completeness_grade(implemented: int, partial: int, missing: int) -> str:
    """Compute category-level completeness grade: 全覆盖 / 有 / 基本达标 / 完全没有 (strictly non-scoring)."""
    substantive = implemented + partial + missing
    if substantive <= 0:
        return "有"
    if implemented == substantive:
        return "全覆盖"
    if implemented + partial == 0:
        return "完全没有"
    if (implemented / substantive) >= 0.65 and missing == 0:
        return "有"
    if (implemented / substantive) >= 0.75:
        return "有"
    return "基本达标"

# In-memory registry of active asyncio tasks, pause flags, and global multi-university concurrency guard
_ACTIVE_TASKS: dict[int, asyncio.Task] = {}
_PAUSE_FLAGS: set[int] = set()
_GLOBAL_RUN_SEMAPHORE = asyncio.Semaphore(2)  # Max 2 university pipelines concurrently to protect private GPU nodes


def _parse_extra_params(mcfg: dict[str, Any]) -> dict[str, Any]:
    try:
        val = json.loads(mcfg.get("extra_params_json") or "{}")
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def _get_active_fallback_model() -> dict[str, Any] | None:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM model_configs WHERE is_fallback = 1 AND is_active = 1 ORDER BY id ASC LIMIT 1"
        ).fetchone()
    cfg = row_to_dict(row)
    if cfg and str(cfg.get("base_url") or "").strip().startswith(("http://", "https://")):
        return cfg
    return None


async def _call_model_cfg(
    mcfg: dict[str, Any],
    messages: list[dict[str, str]],
    max_tokens: int | None = None,
    timeout: float = 120.0,
    fallback_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke a configured model honoring verify_ssl, bypass_proxy, and extra_params; auto-fallback to private fallback model if configured and distinct."""
    try:
        return await call_chat_completion(
            base_url=mcfg["base_url"],
            api_key=mcfg["api_key"],
            model_id=mcfg["model_id"],
            messages=messages,
            temperature=float(mcfg.get("temperature") if mcfg.get("temperature") is not None else 0.1),
            max_tokens=max_tokens or int(mcfg.get("max_tokens") or 2048),
            timeout=timeout,
            json_mode=True,
            verify_ssl=bool(mcfg.get("verify_ssl", 1)),
            bypass_proxy=bool(mcfg.get("bypass_proxy", 0)),
            extra_params=_parse_extra_params(mcfg),
        )
    except Exception as primary_err:
        if fallback_cfg and fallback_cfg["id"] != mcfg["id"]:
            res = await call_chat_completion(
                base_url=fallback_cfg["base_url"],
                api_key=fallback_cfg["api_key"],
                model_id=fallback_cfg["model_id"],
                messages=messages,
                temperature=float(fallback_cfg.get("temperature") if fallback_cfg.get("temperature") is not None else 0.0),
                max_tokens=max_tokens or int(fallback_cfg.get("max_tokens") or 2048),
                timeout=timeout,
                json_mode=True,
                verify_ssl=bool(fallback_cfg.get("verify_ssl", 1)),
                bypass_proxy=bool(fallback_cfg.get("bypass_proxy", 0)),
                extra_params=_parse_extra_params(fallback_cfg),
            )
            res["used_fallback_name"] = fallback_cfg["name"]
            return res
        raise primary_err


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_verdict(val: Any) -> str:
    s = str(val or "").strip()
    if s in VALID_VERDICTS:
        return s
    if s in ("完全没有", "没有", "无"):
        return "未落实"
    if s in ("基本达标", "基本完整", "基本有"):
        return "部分落实"
    if s in ("程序提示",):
        return "待验证"
    if s in ("有", "全覆盖"):
        return "已落实"
    if "未落实" in s or "不落实" in s or "缺失" in s or "没有" in s:
        return "未落实"
    if "部分" in s or "基本达标" in s or "基本完整" in s or "基本有" in s:
        return "部分落实"
    if "待验证" in s or "运行" in s or "核验" in s or "不适用" in s or "程序" in s:
        return "待验证"
    if "已落实" in s or "落实" in s or "通过" in s or "全覆盖" in s or "有" == s:
        return "已落实"
    return "待验证"


def _normalize_divergence(val: Any, is_consistent: bool) -> str:
    if is_consistent:
        return "无分歧"
    s = str(val or "").strip()
    if s in VALID_DIVERGENCE:
        return s
    if "结论" in s and "依据" in s:
        return "结论与依据均分歧"
    if "依据" in s:
        return "依据分歧"
    return "结论分歧"


def build_university_corpus(docs: list[dict[str, Any]], max_chars: int = 60000, focus_keywords: list[str] | None = None) -> str:
    """Build full university institutional policy corpus (with clause boundaries).
    Uses full text when under max_chars (enabling LLM Prefix Caching); otherwise smart-extracts matching clauses.
    """
    parts: list[str] = []
    header_lines = ["【受检高校制度文件清单（A0前置基准）】"]
    for idx, d in enumerate(docs, 1):
        header_lines.append(
            f"{idx}. 《{d['title']}》 | 文号：{d.get('doc_no') or '未标注'} | "
            f"施行/成文日期：{d.get('issue_date') or '未标注'} | 效力状态：{d.get('effective_status')} | 分类：{d.get('category')}"
        )
    header = "\n".join(header_lines)
    total_chars = sum(len(d.get("full_text") or "") for d in docs)

    if total_chars <= max_chars:
        parts.append(header)
        for d in docs:
            parts.append(
                f"\n==================== 文件：《{d['title']}》（文号：{d.get('doc_no') or '无'}；效力：{d.get('effective_status')}） ====================\n"
                f"{(d.get('full_text') or '').strip()}"
            )
        return "\n".join(parts)

    # Smart fallback when corpus exceeds context window
    parts.append(header)
    kws = [k for k in (focus_keywords or []) if len(k) >= 2]
    budget = max_chars - len(header) - 500
    used = 0
    for d in docs:
        txt = d.get("full_text") or ""
        paragraphs = [p.strip() for p in txt.splitlines() if p.strip()]
        scored = []
        for i, p in enumerate(paragraphs):
            score = sum(2 for k in kws if k in p)
            if i < 12:
                score += 1  # Keep preamble / legal basis
            scored.append((score, i, p))
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen_idx = sorted(i for _, i, _ in scored[:120])
        excerpt = "\n".join(paragraphs[i] for i in chosen_idx)
        block = (
            f"\n==================== 文件摘选：《{d['title']}》（文号：{d.get('doc_no') or '无'}；效力：{d.get('effective_status')}） ====================\n"
            f"{excerpt}"
        )
        if used + len(block) > budget:
            block = block[: max(0, budget - used)]
        parts.append(block)
        used += len(block)
        if used >= budget:
            break
    return "\n".join(parts)


def _format_checkpoint_rule(cp: dict[str, Any], matrix_row: dict[str, Any] | None, matter_type: str) -> str:
    lines = [
        f"检查点编号：{cp['checkpoint_code']}",
        f"检查点名称：{cp['checkpoint_name']}",
        f"所属维度：{cp['dim_name']}（所属指标：{cp['indicator_code']}）",
        f"要求性质：{cp['requirement_type']}",
        f"满足条件：{cp['fulfill_condition']}",
        f"证据要求：{cp['evidence_requirement']}",
        f"适用条件：{cp['applicable_condition']}",
        f"判定方式：{cp['judge_method']}",
        f"一票否决候选：{cp['veto_type']}；否决实质条件：{cp['veto_condition']}",
        f"上位政策依据：{cp['policy_basis']}",
        f"上位政策条款原文：{cp['policy_original_text'] or '无'}",
        f"适用说明：{cp['application_note'] or '无'}",
    ]
    if matrix_row:
        lines.extend(
            [
                f"【事项类型适用矩阵（本次设定：{matter_type}）】",
                f"- 学术不端适用依据：{matrix_row['misconduct_basis']}",
                f"- 科研失信适用依据：{matrix_row['dishonesty_basis']}",
                f"- 两类不一致时处理规则：{matrix_row['conflict_rule']}",
            ]
        )
    return "\n".join(lines)


def _build_eval_messages(
    uni_name: str,
    corpus_text: str,
    cp: dict[str, Any],
    matrix_row: dict[str, Any] | None,
    matter_type: str,
) -> list[dict[str, str]]:
    system_prompt = (
        f"你是高校科研诚信与学风建设制度修订顾问。当前正在为【{uni_name}】做制度修订前的查漏补缺与参考提示。\n"
        "核查原则：\n"
        "1. 严格去评分化、去考核化，不打分、不排名、不做评判性定性，坚持“是否有？有就算”的务实宽松口径，仅做四态归类：\n"
        "   - 「已落实」（对应“有”）：本校任一现行有效制度文件中已有对应规定或明确覆盖该要点（有就算，不苛求逐字照搬上位法，允许要点分散在不同文件中）。\n"
        "   - 「部分落实」（对应“基本达标”）：制度中有原则性提及或部分覆盖，但关键要素/边界/程序在后续修订时建议进一步补全。\n"
        "   - 「未落实」（对应“完全没有”）：送检制度文件中未覆盖该要点，或与上位政策存在明显不一致，建议修订前纳入补充。\n"
        "   - 「待验证」（对应“程序提示”）：属于纯程序性/发文签批/官网专栏/年报公开/备案回执/案卷抽查或配套附件核验事项，仅作修订前材料提示，不计入实体制度缺失。\n"
        "2. A4专项规则：核查施行日期与废止衔接时，按文件性质与效力证据判断；无实际旧规替代和过渡问题时，不强行要求补写废止或过渡条款；配套细则未随附仅作材料范围提示，不得视同主体文件无施行依据。\n"
        "3. 严禁捏造条文！所有条款引用必须真实出自下文提供的制度文件，注明文件名与条款号（如《XX办法》第X条）并摘录关键原句；若制度中无对应条款，evidence_doc/evidence_clause/evidence_quote 必须留空。\n"
        "4. 表述语气必须温和、建设性、以“修订参考建议”为主，严禁使用考核扣分、批评指责等评价性口吻。\n"
        "5. 严格返回单个合法 JSON 对象，不要输出额外解释。\n\n"
        f"{corpus_text}"
    )

    user_prompt = (
        "请严格依据以下单条检查点规则，对上述高校制度文件进行逐项合规检测：\n\n"
        f"{_format_checkpoint_rule(cp, matrix_row, matter_type)}\n\n"
        "请仅输出如下结构的 JSON：\n"
        "{\n"
        '  "verdict": "已落实 | 部分落实 | 未落实 | 待验证",\n'
        '  "has_issue": true或false（当verdict为部分落实/未落实/待验证时为true，已落实时为false）,\n'
        '  "high_risk": true或false（是否涉及明令禁止抵触、一票否决实质条件、或关键程序/时限违背上位法）,\n'
        '  "evidence_doc": "命中制度文件名称，未命中填空字符串",\n'
        '  "evidence_clause": "命中的具体条款号（如 第十六条），未命中填空字符串",\n'
        '  "evidence_quote": "从该高校制度原文摘录的关键依据（不超过180字），未命中填空字符串",\n'
        '  "analysis": "判断存在问题或已落实的具体依据分析（紧扣满足条件与上位条文，100-260字）",\n'
        '  "suggestion": "若存在问题，给出可落地的条款修订建议或运行取证建议；若已落实则填空字符串"\n'
        "}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def resolve_majority_consensus(evals: list[dict[str, Any]]) -> dict[str, Any]:
    """Programmatically enforce unanimous + strict majority rule and eliminate pseudo-divergences."""
    verdicts = [_normalize_verdict(e.get("verdict")) for e in evals if e.get("verdict")]
    if not verdicts:
        return {
            "locked_verdict": None,
            "is_consistent": False,
            "divergence_type": "无多数分歧",
            "note": "无有效初检结论",
        }
    total = len(verdicts)
    counts: dict[str, int] = {}
    for v in verdicts:
        counts[v] = counts.get(v, 0) + 1
    distinct = set(counts.keys())

    # 1. Unanimous (e.g. 3/3 all say 基本达标) -> NEVER flag as divergence!
    if len(distinct) == 1:
        v = verdicts[0]
        return {
            "locked_verdict": v,
            "is_consistent": True,
            "divergence_type": "无分歧",
            "note": f"全部 {total} 个初检模型结论完全一致（{VERDICT_DISPLAY_MAP.get(v, v)}）。",
        }

    # 2. Strict majority (e.g. 2 vs 1) -> ALWAYS adopt majority verdict!
    top_v, top_cnt = max(counts.items(), key=lambda kv: kv[1])
    if top_cnt > total / 2:
        has_extreme_conflict = ("已落实" in distinct) and ("未落实" in distinct)
        if has_extreme_conflict:
            return {
                "locked_verdict": top_v,
                "is_consistent": False,
                "divergence_type": "极端对立（已按多数裁定）",
                "note": f"按少数服从多数原则暂定为【{VERDICT_DISPLAY_MAP.get(top_v, top_v)}】（{top_cnt}/{total}票），因存在「有」与「完全没有」对立，保留人工快速复核标记。",
            }
        return {
            "locked_verdict": top_v,
            "is_consistent": True,
            "divergence_type": "无分歧",
            "note": f"按少数服从多数原则采信多数模型结论【{VERDICT_DISPLAY_MAP.get(top_v, top_v)}】（{top_cnt}/{total}票，相邻档位微差不计为分歧）。",
        }

    # 3. No strict majority (e.g. 1:1:1 three-way split or 1:1 tie) -> True divergence for arbiter + human review
    return {
        "locked_verdict": None,
        "is_consistent": False,
        "divergence_type": "无多数分歧",
        "note": f"各初检模型未形成多数意见（{', '.join(f'{VERDICT_DISPLAY_MAP.get(k, k)}×{v}' for k, v in counts.items())}），由仲裁模型综合裁定并推送人工复核。",
    }


def _build_arbiter_messages(
    uni_name: str,
    cp: dict[str, Any],
    matrix_row: dict[str, Any] | None,
    matter_type: str,
    eval_rows: list[dict[str, Any]],
) -> list[dict[str, str]]:
    consensus = resolve_majority_consensus(eval_rows)
    locked_hint = (
        f"程序已按多数决规则锁定本项最终结论为【{consensus['locked_verdict']}】（{consensus['note']}），"
        "请保持该 arbiter_verdict 不变，重点整合最准确的条款依据、原文摘录与修订参考建议。"
        if consensus["locked_verdict"]
        else f"{consensus['note']} 请仔细对照规则与各模型依据，给出权威裁定并详细写明决策理由。"
    )
    system_prompt = (
        f"你是高校科研诚信制度查漏补缺的【首席仲裁模型】。你正在对【{uni_name}】的单个要点进行多模型结果汇总。\n"
        "你的职责：\n"
        "1. 审阅检查点原始规则、上位政策条文，以及多个初检大模型（M1, M2, M3...）各自独立的检测结果与条款依据。\n"
        "2. 严格遵守“全票一致即无分歧、少数服从多数”原则：\n"
        "   - 若全部模型结论一致，不得仅因引用条文表述略有差异而判定为分歧；\n"
        f"   - {locked_hint}\n"
        "3. 综合最准确的条款引用（不得编造）与温和、建设性的修订参考建议，在 decision_rationale 中简明说明各模型观点与采信依据。\n"
        "4. 严格返回单个合法 JSON 对象。"
    )

    eval_blocks = []
    for i, ev in enumerate(eval_rows, 1):
        eval_blocks.append(
            f"--- 初检模型 M{i}（{ev['model_name']}）---\n"
            f"判定：{ev['verdict']} | 存在问题：{'是' if ev['has_issue'] else '否'} | 高风险：{'是' if ev['high_risk'] else '否'}\n"
            f"引用文件：{ev['evidence_doc'] or '无'} | 条款号：{ev['evidence_clause'] or '无'}\n"
            f"原文摘录：{ev['evidence_quote'] or '无'}\n"
            f"判断依据与分析：{ev['analysis'] or '无'}\n"
            f"整改建议：{ev['suggestion'] or '无'}"
        )

    user_prompt = (
        "【检查点规则与上位政策依据】\n"
        f"{_format_checkpoint_rule(cp, matrix_row, matter_type)}\n\n"
        "【各初检模型独立输出】\n"
        + "\n\n".join(eval_blocks)
        + "\n\n请综合仲裁并仅输出如下 JSON：\n"
        "{\n"
        '  "is_consistent": true或false,\n'
        '  "divergence_type": "无分歧 | 结论分歧 | 依据分歧 | 结论与依据均分歧",\n'
        '  "arbiter_verdict": "已落实 | 部分落实 | 未落实 | 待验证",\n'
        '  "has_issue": true或false（arbiter_verdict不为已落实时必须为true）,\n'
        '  "high_risk": true或false,\n'
        '  "decision_rationale": "仲裁最终汇总输出的决策依据（逐一对照M1/M2/M3的异同，说明采信理由与存疑点，供人工复核）",\n'
        '  "evidence_doc": "综合采信的最准确制度文件名称，无则留空",\n'
        '  "evidence_clause": "综合采信的最准确条款号，无则留空",\n'
        '  "evidence_quote": "综合采信的条款原文摘录，无则留空",\n'
        '  "issue_analysis": "综合后的问题定性与合规缺口说明（已落实则简述落实亮点）",\n'
        '  "fix_suggestion": "综合后的可落地修订条款建议或运行取证建议（已落实可留空）"\n'
        "}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def compute_run_summary(run_id: int) -> dict[str, Any]:
    """Deterministically compute 100% accurate statistics from SQLite (zero LLM hallucination)."""
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        if not run:
            raise ValueError(f"检测任务 {run_id} 不存在")
        uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (run["university_id"],)).fetchone())
        ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE id = ?", (run["version_id"],)).fetchone())

        doc_ids = json.loads(run["document_ids_json"] or "[]")
        docs = []
        if doc_ids:
            q_marks = ",".join("?" for _ in doc_ids)
            docs = rows_to_dicts(
                conn.execute(
                    f"SELECT id, title, doc_no, issue_date, effective_status, category, char_count, clause_count FROM documents WHERE id IN ({q_marks}) ORDER BY id",
                    doc_ids,
                ).fetchall()
            )

        arb_rows = rows_to_dicts(
            conn.execute(
                """SELECT a.*, c.checkpoint_name, c.dim_code, c.dim_name, c.indicator_code,
                          c.requirement_type, c.veto_type, c.policy_basis, c.fulfill_condition, c.sort_order,
                          c.importance_level, c.is_procedural, c.boundary_domain, c.severity_scope
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ?
                   ORDER BY c.sort_order ASC""",
                (run["version_id"], run_id),
            ).fetchall()
        )
        bench_rows = rows_to_dicts(
            conn.execute("SELECT * FROM benchmark_clauses ORDER BY dim_code, id").fetchall()
        )

        eval_model_ids = json.loads(run["evaluator_model_ids_json"] or "[]")
        eval_models = []
        if eval_model_ids:
            q_marks = ",".join("?" for _ in eval_model_ids)
            eval_models = rows_to_dicts(
                conn.execute(
                    f"SELECT id, name, model_id, provider FROM model_configs WHERE id IN ({q_marks})",
                    eval_model_ids,
                ).fetchall()
            )
        arbiter_model = (
            row_to_dict(conn.execute("SELECT id, name, model_id FROM model_configs WHERE id = ?", (run["arbiter_model_id"],)).fetchone())
            if run["arbiter_model_id"]
            else None
        )
        reporter_model = (
            row_to_dict(conn.execute("SELECT id, name, model_id FROM model_configs WHERE id = ?", (run["reporter_model_id"],)).fetchone())
            if run["reporter_model_id"]
            else None
        )

    total = len(arb_rows)
    counts = {"已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0}
    dim_map: dict[str, dict[str, Any]] = {}
    req_map: dict[str, dict[str, int]] = {}
    boundary_map: dict[str, dict[str, Any]] = {}
    severity_map: dict[str, dict[str, Any]] = {}
    importance_map: dict[str, dict[str, Any]] = {}
    high_risk_count = 0
    divergence_total = 0
    issue_divergence_count = 0
    passed_divergence_count = 0
    human_reviewed_count = 0

    for r in arb_rows:
        v = r["final_verdict"] or r["arbiter_verdict"] or "待验证"
        if v not in counts:
            v = "待验证"
        counts[v] += 1

        d_code = r["dim_code"]
        if d_code not in dim_map:
            dim_map[d_code] = {
                "dim_code": d_code,
                "dim_name": r["dim_name"],
                "total": 0,
                "已落实": 0,
                "部分落实": 0,
                "未落实": 0,
                "待验证": 0,
                "completeness_grade": "有",
            }
        dim_map[d_code]["total"] += 1
        dim_map[d_code][v] += 1

        req = r["requirement_type"] or "其他"
        if req not in req_map:
            req_map[req] = {"total": 0, "已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0}
        req_map[req]["total"] += 1
        req_map[req][v] += 1

        bdom = r.get("boundary_domain") or "通用基础"
        if bdom not in boundary_map:
            boundary_map[bdom] = {"total": 0, "已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0, "completeness_grade": "有"}
        boundary_map[bdom]["total"] += 1
        boundary_map[bdom][v] += 1

        sev = r.get("severity_scope") or "不区分"
        if sev not in severity_map:
            severity_map[sev] = {"total": 0, "已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0, "completeness_grade": "有"}
        severity_map[sev]["total"] += 1
        severity_map[sev][v] += 1

        imp = r.get("importance_level") or "核心必备"
        if imp not in importance_map:
            importance_map[imp] = {"total": 0, "已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0, "completeness_grade": "有"}
        importance_map[imp]["total"] += 1
        importance_map[imp][v] += 1

        if r["high_risk"]:
            high_risk_count += 1
        if not r["is_consistent"]:
            divergence_total += 1
            if v != "已落实":
                issue_divergence_count += 1
            else:
                passed_divergence_count += 1
        if r["human_review_status"] in ("已确认", "已修改"):
            human_reviewed_count += 1

    for d_obj in dim_map.values():
        d_obj["completeness_grade"] = compute_completeness_grade(d_obj["已落实"], d_obj["部分落实"], d_obj["未落实"])
    for b_obj in boundary_map.values():
        b_obj["completeness_grade"] = compute_completeness_grade(b_obj["已落实"], b_obj["部分落实"], b_obj["未落实"])
    for s_obj in severity_map.values():
        s_obj["completeness_grade"] = compute_completeness_grade(s_obj["已落实"], s_obj["部分落实"], s_obj["未落实"])
    for i_obj in importance_map.values():
        i_obj["completeness_grade"] = compute_completeness_grade(i_obj["已落实"], i_obj["部分落实"], i_obj["未落实"])

    overall_completeness_grade = compute_completeness_grade(counts["已落实"], counts["部分落实"], counts["未落实"])
    benchmarks_by_dim: dict[str, list[dict[str, Any]]] = {}
    for br in bench_rows:
        benchmarks_by_dim.setdefault(br["dim_code"], []).append(
            {
                "id": br["id"],
                "dim_code": br["dim_code"],
                "indicator_code": br["indicator_code"],
                "topic_title": br["topic_title"],
                "source_university": br["source_university"],
                "source_doc_title": br["source_doc_title"],
                "clause_no": br["clause_no"],
                "clause_text": br["clause_text"],
                "highlight_note": br["highlight_note"],
                "domain_tag": br["domain_tag"],
            }
        )

    consistent_count = total - divergence_total
    consistency_rate = round((consistent_count / total) * 100, 1) if total > 0 else 100.0
    implemented_rate = round((counts["已落实"] / total) * 100, 1) if total > 0 else 0.0
    coverage_rate = round(((counts["已落实"] + counts["部分落实"]) / total) * 100, 1) if total > 0 else 0.0

    return {
        "run_id": run_id,
        "university": uni,
        "version": ver,
        "matter_type": run["matter_type"],
        "documents": docs,
        "models": {
            "evaluators": eval_models,
            "arbiter": arbiter_model,
            "reporter": reporter_model,
        },
        "total_checkpoints": total,
        "verdict_counts": counts,
        "verdict_display_counts": {
            "有": counts["已落实"],
            "基本达标": counts["部分落实"],
            "完全没有": counts["未落实"],
            "程序提示": counts["待验证"],
        },
        "overall_completeness_grade": overall_completeness_grade,
        "implemented_rate": implemented_rate,
        "coverage_rate": coverage_rate,
        "high_risk_count": high_risk_count,
        "consistency_rate": consistency_rate,
        "divergence_total": divergence_total,
        "issue_divergence_count": issue_divergence_count,
        "passed_divergence_count": passed_divergence_count,
        "human_reviewed_count": human_reviewed_count,
        "dimensions": [dim_map[k] for k in sorted(dim_map.keys())],
        "by_requirement_type": req_map,
        "by_boundary_domain": boundary_map,
        "by_severity_scope": severity_map,
        "by_importance_level": importance_map,
        "benchmarks_by_dim": benchmarks_by_dim,
        "total_tokens": run["total_tokens"],
        "started_at": run["started_at"],
        "finished_at": run["finished_at"],
    }


async def generate_report_for_run(
    run_id: int,
    report_status: str = "待审核初稿",
    approved_by: str = "",
) -> dict[str, Any]:
    """Stage 3: Pass all detected problem checkpoints + deterministic summary to the Report Generator LLM."""
    summary = compute_run_summary(run_id)
    with db_session() as conn:
        run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
        reporter_cfg = (
            row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (run["reporter_model_id"],)).fetchone())
            if run and run["reporter_model_id"]
            else None
        )
        # Fallback to arbiter model or system private fallback model if reporter not explicitly set
        if not reporter_cfg and run and run["arbiter_model_id"]:
            reporter_cfg = row_to_dict(
                conn.execute("SELECT * FROM model_configs WHERE id = ?", (run["arbiter_model_id"],)).fetchone()
            )
        if not reporter_cfg:
            reporter_cfg = _get_active_fallback_model()
        problem_rows = rows_to_dicts(
            conn.execute(
                """SELECT a.*, c.checkpoint_name, c.dim_code, c.dim_name, c.requirement_type, c.policy_basis
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ? AND a.final_has_issue = 1
                   ORDER BY a.high_risk DESC, c.sort_order ASC""",
                (run["version_id"], run_id),
            ).fetchall()
        )
        passed_rows = rows_to_dicts(
            conn.execute(
                """SELECT a.checkpoint_code, c.checkpoint_name, c.dim_code, c.dim_name,
                          a.final_evidence_doc, a.final_evidence_clause
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ? AND a.final_has_issue = 0
                   ORDER BY c.sort_order ASC""",
                (run["version_id"], run_id),
            ).fetchall()
        )
        prev_ver = conn.execute(
            "SELECT COALESCE(MAX(report_version), 0) FROM detection_reports WHERE run_id = ?",
            (run_id,),
        ).fetchone()[0]

    uni_name = summary["university"]["name"]
    vc = summary["verdict_counts"]
    problem_digest = []
    for p in problem_rows:
        fv = p["final_verdict"] or p["arbiter_verdict"]
        problem_digest.append(
            f"[{p['checkpoint_code']} | {p['dim_code']} | {p['requirement_type']} | {fv}"
            f"{' | 高风险' if p['high_risk'] else ''}"
            f"{' | 模型分歧' if not p['is_consistent'] else ''}] "
            f"{p['checkpoint_name']}；依据：{p['policy_basis']}；"
            f"问题：{p['issue_analysis'] or ''}；建议：{p['final_fix_suggestion'] or p['fix_suggestion'] or ''}"
        )

    passed_by_dim: dict[str, list[str]] = {}
    for pr in passed_rows:
        passed_by_dim.setdefault(pr["dim_name"], []).append(pr["checkpoint_name"])

    narrative: dict[str, Any] = {}
    reporter_model_name = reporter_cfg["name"] if reporter_cfg else "系统结构化汇总引擎"

    if reporter_cfg:
        system_prompt = (
            "你是服务高校科研诚信与学风建设制度修订的资深政策咨询顾问。\n"
            "原则要求：\n"
            "1. 严格坚持“不打分、不排名、非评价、重建议”定位：全篇采用温和、建设性的【修订前查漏补缺参考建议】口吻，严禁输出任何分数、考核定性或高校排名。\n"
            "2. 按类别完整性（全覆盖 / 有 / 基本达标 / 完全没有）呈现覆盖现状，体现“有就算，没写到的点出来供参考，写得好的亮点给予肯定”。\n"
            "3. 重点针对“科研诚信 vs 学术不端的交集与灰色不管地带”（如论文署名纠纷、原始数据管理、跨单位合作追责、AI使用规范等）以及“一般失信 vs 严重失信分层处理”提出务实可落地的制度补漏建议。\n"
            "4. 所有引用的统计数字必须严格与输入的【程序锁定统计数据】完全一致，严禁自行编造数字或虚构未提供的制度条款。\n"
            "5. 严格返回单个合法 JSON 对象。"
        )
        dim_grade_lines = "\n".join(
            f"- {d['dim_name']}：类别完整性【{d['completeness_grade']}】（有 {d['已落实']} 项 / 基本达标 {d['部分落实']} 项 / 完全没有 {d['未落实']} 项 / 程序提示 {d['待验证']} 项）"
            for d in summary["dimensions"]
        )
        user_prompt = (
            f"请为【{uni_name}】撰写《高校科研诚信与学风建设制度查漏补缺参考建议》的核心建议章节。\n\n"
            f"【程序锁定统计数据（严禁更改）】\n"
            f"- 参考要点版本：{summary['version']['version_code']}，本次共对照 {summary['total_checkpoints']} 项要点\n"
            f"- 总体完整性档位：【{summary['overall_completeness_grade']}】（有 {vc['已落实']} 项、基本达标 {vc['部分落实']} 项、"
            f"完全没有 {vc['未落实']} 项、程序提示 {vc['待验证']} 项）\n"
            f"- 按六大类别完整性分布：\n{dim_grade_lines}\n"
            f"- 对照制度文件：{'、'.join('《' + d['title'] + '》' for d in summary['documents'])}\n\n"
            f"【六类别已覆盖亮点概览】\n"
            + "\n".join(f"- {dn}（已覆盖 {len(items)} 项）：{'；'.join(items[:8])}" for dn, items in passed_by_dim.items())
            + "\n\n【待补漏/可完善要点清单（共 "
            + str(len(problem_rows))
            + " 项）】\n"
            + ("\n".join(problem_digest[:120]) if problem_digest else "本次对照未发现需要补充的实体要点。")
            + "\n\n请仅输出如下结构的 JSON：\n"
            "{\n"
            '  "overall_summary": "280-400字总体参考建议：用温和建设性口吻简述本校制度覆盖亮点、按类别完整性分布，并提炼修订前最值得优先补齐的要点方向（严禁出现分数或考核评价语）。",\n'
            '  "key_achievements": ["A类别已覆盖亮点（1-2句）", "B类别...", "C类别...", "D类别...", "E类别...", "F类别..."],\n'
            '  "high_risk_analysis": "针对核心必备尚未覆盖要点或与上位政策口径不一致之处的修订优先提醒（180-300字，建议式语气）。",\n'
            '  "boundary_and_grey_zone_advice": "专门分析本校制度在【科研诚信与学术不端交集及灰色不管地带】（如原始数据归属、署名争议、跨单位合作、撤稿处置、AI辅助科研规范等）的覆盖情况与具体衔接补漏建议（200-350字）。",\n'
            '  "severity_tier_advice": "专门分析本校制度对【一般失信（如轻微不端、批评教育、谈话提醒）与严重失信（如入库报送、年限限制、联合惩戒）】的分层界定是否清晰，并给出分层修订建议（160-280字）。",\n'
            '  "remediation_roadmap": [\n'
            '    {"phase": "修订优先补充（核心必备缺口）", "focus": "聚焦核心必备未覆盖要点与上位政策衔接", "actions": ["具体修改建议1", "具体修改建议2"]},\n'
            '    {"phase": "条款细化完善（基本达标项补全）", "focus": "聚焦原则提及但可细化边界/时限的条款", "actions": ["具体修改建议1", "具体修改建议2"]},\n'
            '    {"phase": "程序材料参考（非强制提示）", "focus": "修订发布时供参考的发文效力、配套细则与公开留痕提示", "actions": ["参考提示1", "参考提示2"]}\n'
            "  ],\n"
            '  "audit_note": "结合多模型交叉核对与分歧留痕情况给出的人工复核参考说明（80-150字）。"\n'
            "}"
        )
        try:
            res = await _call_model_cfg(
                reporter_cfg,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=max(int(reporter_cfg.get("max_tokens") or 2048), 3000),
                timeout=150.0,
                fallback_cfg=_get_active_fallback_model(),
            )
            if res.get("used_fallback_name"):
                reporter_model_name = f"{res['used_fallback_name']}（兜底）"
            narrative = extract_json_object(res["content"])
            tokens_added = res["prompt_tokens"] + res["completion_tokens"]
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET total_tokens = total_tokens + ? WHERE id = ?",
                    (tokens_added, run_id),
                )
            summary["total_tokens"] += tokens_added
        except Exception as exc:
            narrative = _build_deterministic_narrative(summary, problem_rows, passed_by_dim, error_note=str(exc))
    else:
        narrative = _build_deterministic_narrative(summary, problem_rows, passed_by_dim)

    new_ver = prev_ver + 1
    report_title = f"{uni_name}科研诚信与学风建设制度查漏补缺参考建议（{summary['version']['version_code']}·第{new_ver}版）"
    approved_at = _now_str() if report_status == "已审核定稿" else ""

    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO detection_reports(
                   run_id, university_id, report_version, status, title,
                   summary_json, narrative_json, reporter_model_name, approved_by, approved_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id,
                summary["university"]["id"],
                new_ver,
                report_status,
                report_title,
                json.dumps(summary, ensure_ascii=False),
                json.dumps(narrative, ensure_ascii=False),
                reporter_model_name,
                approved_by,
                approved_at,
            ),
        )
        report_id = cur.lastrowid

    return {
        "id": report_id,
        "run_id": run_id,
        "report_version": new_ver,
        "status": report_status,
        "title": report_title,
        "reporter_model_name": reporter_model_name,
        "summary": summary,
        "narrative": narrative,
    }


def _build_deterministic_narrative(
    summary: dict[str, Any],
    problem_rows: list[dict[str, Any]],
    passed_by_dim: dict[str, list[str]],
    error_note: str = "",
) -> dict[str, Any]:
    vc = summary["verdict_counts"]
    uni_name = summary["university"]["name"]
    high_risks = [p for p in problem_rows if p["high_risk"]]
    must_missing = [p for p in problem_rows if p["requirement_type"] in ("必须落实", "明令禁止") and (p["final_verdict"] or p["arbiter_verdict"]) == "未落实"]
    todo_items = [p for p in problem_rows if (p["final_verdict"] or p["arbiter_verdict"]) == "待验证"]

    overall = (
        f"本参考建议依据《{summary['version']['title']}》，对{uni_name}提交的 {len(summary['documents'])} 份现行制度文件"
        f"开展了跨文件联合对照（共 {summary['total_checkpoints']} 项要点）。"
        f"按类别完整性汇总，总体覆盖档位为【{summary.get('overall_completeness_grade', '基本达标')}】："
        f"已有明确条款（有）{vc['已落实']} 项，原则覆盖可细化（基本达标）{vc['部分落实']} 项，"
        f"暂未覆盖建议补齐（完全没有）{vc['未落实']} 项，程序性参考提示 {vc['待验证']} 项。"
        f"本报告不打分、不排名、不做考核性评价，旨在为学校修订制度前提供查漏补缺清单、边界衔接建议与兄弟高校优秀条款范例参考。"
    )
    if error_note:
        overall += f"（注：报告撰写模型调用异常，已自动生成结构化参考建议：{error_note[:120]}）"

    achievements = []
    for d in summary["dimensions"]:
        items = passed_by_dim.get(d["dim_name"], [])
        sample = "、".join(items[:5]) if items else "暂无已覆盖项"
        achievements.append(
            f"{d['dim_name']}【{d.get('completeness_grade', '基本达标')}】：共 {d['total']} 项，已有 {d['已落实']} 项、基本达标 {d['部分落实']} 项，涵盖{sample}等。"
        )

    hr_text = (
        f"修订前建议重点关注 {len(high_risks)} 项上位口径衔接提示及 {len(must_missing)} 项核心必备暂未覆盖要点。"
        + (
            "建议优先补充：" + "；".join(f"{x['checkpoint_code']}（{x['checkpoint_name']}）" for x in (high_risks or must_missing)[:6]) + "。"
            if (high_risks or must_missing)
            else "现有核心必备条款与上位政策衔接总体平稳，无明显抵触项。"
        )
    )

    bmap = summary.get("by_boundary_domain") or {}
    gz = bmap.get("交集与灰色地带", {})
    boundary_advice = (
        f"在【科研诚信与学术不端交集及灰色地带】共对照 {gz.get('total', 0)} 项要点（完整性：{gz.get('completeness_grade', '基本达标')}，"
        f"已有 {gz.get('已落实', 0)} 项、基本达标 {gz.get('部分落实', 0)} 项、未覆盖 {gz.get('未落实', 0)} 项）。"
        "建议在制度修订时重点明确：学术不端（40号令/3号文）与科研失信（221号文）在受理、调查与申诉期限上的分别适用规则，"
        "并对论文署名纠纷、原始数据留存与移交、跨单位合作人员追责、生成式人工智能（AI）辅助科研边界等容易出现“两不管”的灰色地带增设兜底衔接条款。"
    )
    smap = summary.get("by_severity_scope") or {}
    g_sev = smap.get("一般失信", {})
    h_sev = smap.get("严重失信", {})
    severity_advice = (
        f"在失信层级划分方面，一般失信相关要点覆盖 {g_sev.get('已落实', 0)}/{g_sev.get('total', 0)} 项，"
        f"严重失信相关要点覆盖 {h_sev.get('已落实', 0)}/{h_sev.get('total', 0)} 项。"
        "建议修订时清晰区分“一般失信”（可采用谈话提醒、批评教育、责令改正、校内通报等柔性纠偏措施）与"
        "“严重失信”（触发记入科研诚信严重失信行为数据库、10个工作日内报送、3至5年及以上资格限制与联合惩戒），确保处理梯度清晰、宽严相济。"
    )

    return {
        "overall_summary": overall,
        "key_achievements": achievements,
        "high_risk_analysis": hr_text,
        "boundary_and_grey_zone_advice": boundary_advice,
        "severity_tier_advice": severity_advice,
        "remediation_roadmap": [
            {
                "phase": "修订优先补充（核心必备缺口）",
                "focus": "补齐核心必备未覆盖要点与上位政策口径衔接",
                "actions": [f"参考范例补充 {x['checkpoint_code']} {x['checkpoint_name']}" for x in (high_risks + must_missing)[:4]]
                or ["核对全部核心必备条款表述并与上位新规保持一致"],
            },
            {
                "phase": "条款细化完善（基本达标项补全）",
                "focus": "对原则提及的条款进一步明确责任主体、时限与配套衔接",
                "actions": [
                    f"细化完善 {x['checkpoint_code']} {x['checkpoint_name']}"
                    for x in problem_rows
                    if (x["final_verdict"] or x["arbiter_verdict"]) == "部分落实"
                ][:4]
                or ["按制度修订计划开展跨文件条款一致性核对"],
            },
            {
                "phase": "程序材料参考（非强制提示）",
                "focus": "发文效力、配套细则随附与网站公开留痕提示",
                "actions": [f"修订发布时注意核对 {x['checkpoint_code']} {x['checkpoint_name']}" for x in todo_items[:4]]
                or ["保持学风建设专栏与年度报告常态化公开"],
            },
        ],
        "audit_note": (
            f"本次多模型交叉对照共记录分歧项 {summary['divergence_total']} 项（其中待补漏项内分歧 {summary['issue_divergence_count']} 项），"
            "各分歧点均已保留初检模型原始依据与仲裁参考理由，供修订起草小组人工复核。"
        ),
    }


async def _execute_detection_pipeline(run_id: int) -> None:
    """Background coroutine executing Stage 1 -> Stage 2 -> (optional) Stage 3."""
    _PAUSE_FLAGS.discard(run_id)
    try:
        with db_session() as conn:
            run = row_to_dict(conn.execute("SELECT * FROM detection_runs WHERE id = ?", (run_id,)).fetchone())
            if not run:
                return
            uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (run["university_id"],)).fetchone())
            doc_ids = json.loads(run["document_ids_json"] or "[]")
            eval_model_ids = json.loads(run["evaluator_model_ids_json"] or "[]")

            q_docs = ",".join("?" for _ in doc_ids)
            docs = rows_to_dicts(
                conn.execute(f"SELECT * FROM documents WHERE id IN ({q_docs}) ORDER BY id", doc_ids).fetchall()
            )
            q_mods = ",".join("?" for _ in eval_model_ids)
            evaluator_models = rows_to_dicts(
                conn.execute(f"SELECT * FROM model_configs WHERE id IN ({q_mods})", eval_model_ids).fetchall()
            )
            arbiter_model = (
                row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (run["arbiter_model_id"],)).fetchone())
                if run["arbiter_model_id"]
                else None
            )
            fallback_model = _get_active_fallback_model()

            # Determine checkpoints for this run from already seeded arbitration rows
            arb_codes = [
                r["checkpoint_code"]
                for r in conn.execute(
                    "SELECT checkpoint_code FROM checkpoint_arbitrations WHERE run_id = ? ORDER BY id",
                    (run_id,),
                ).fetchall()
            ]
            q_cp = ",".join("?" for _ in arb_codes)
            cp_rows = rows_to_dicts(
                conn.execute(
                    f"SELECT * FROM checkpoints WHERE version_id = ? AND checkpoint_code IN ({q_cp}) ORDER BY sort_order",
                    [run["version_id"], *arb_codes],
                ).fetchall()
            )
            cp_map = {c["checkpoint_code"]: c for c in cp_rows}

            matrix_rows = rows_to_dicts(
                conn.execute("SELECT * FROM matter_matrix WHERE version_id = ?", (run["version_id"],)).fetchall()
            )
            matrix_map: dict[str, dict[str, Any]] = {}
            for mr in matrix_rows:
                m = re.match(r"^([A-F]\d+[a-z]?)", mr["indicator_ref"].strip())
                if m:
                    matrix_map[m.group(1)] = mr

            conn.execute(
                """UPDATE detection_runs
                   SET status = 'stage1_evaluating', current_stage = '阶段一：多模型并行逐条初检',
                       started_at = CASE WHEN started_at = '' THEN ? ELSE started_at END,
                       error_message = ''
                   WHERE id = ?""",
                (_now_str(), run_id),
            )

        # Build per-model cached corpus strings
        model_corpora: dict[int, str] = {}
        for mcfg in evaluator_models:
            limit = int(mcfg.get("context_limit_chars") or 60000)
            model_corpora[mcfg["id"]] = build_university_corpus(docs, max_chars=limit)

        # ===================== STAGE 1: PARALLEL MULTI-MODEL EVALUATION =====================
        model_semaphores = {
            mcfg["id"]: asyncio.Semaphore(max(1, int(mcfg.get("max_concurrency") or 4)))
            for mcfg in evaluator_models
        }
        model_cfg_map = {mcfg["id"]: mcfg for mcfg in evaluator_models}

        with db_session() as conn:
            pending_evals = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM checkpoint_evaluations WHERE run_id = ? AND status != 'done' ORDER BY id",
                    (run_id,),
                ).fetchall()
            )

        async def _eval_one(ev_row: dict[str, Any]) -> None:
            if run_id in _PAUSE_FLAGS:
                return
            mcfg = model_cfg_map[ev_row["model_config_id"]]
            cp = cp_map[ev_row["checkpoint_code"]]
            matrix_row = matrix_map.get(cp["indicator_code"])
            sem = model_semaphores[mcfg["id"]]

            async with sem:
                if run_id in _PAUSE_FLAGS:
                    return
                corpus = model_corpora[mcfg["id"]]
                if sum(len(d.get("full_text") or "") for d in docs) > int(mcfg.get("context_limit_chars") or 60000):
                    kws = re.findall(r"[\u4e00-\u9fa5]{2,6}", cp["checkpoint_name"] + " " + cp["fulfill_condition"])[:12]
                    corpus = build_university_corpus(docs, max_chars=int(mcfg.get("context_limit_chars") or 60000), focus_keywords=kws)

                messages = _build_eval_messages(uni["name"], corpus, cp, matrix_row, run["matter_type"])
                try:
                    res = await _call_model_cfg(
                        mcfg,
                        messages=messages,
                        max_tokens=int(mcfg.get("max_tokens") or 1800),
                        fallback_cfg=fallback_model,
                    )
                    parsed = extract_json_object(res["content"])
                    verdict = _normalize_verdict(parsed.get("verdict"))
                    has_issue = 0 if verdict == "已落实" else 1
                    high_risk = 1 if bool(parsed.get("high_risk")) else 0
                    tokens = res["prompt_tokens"] + res["completion_tokens"]

                    with db_session() as conn:
                        conn.execute(
                            """UPDATE checkpoint_evaluations
                               SET status='done', verdict=?, has_issue=?, high_risk=?,
                                   evidence_doc=?, evidence_clause=?, evidence_quote=?,
                                   analysis=?, suggestion=?, raw_response=?,
                                   prompt_tokens=?, completion_tokens=?, latency_ms=?, error_msg=''
                               WHERE id=?""",
                            (
                                verdict,
                                has_issue,
                                high_risk,
                                str(parsed.get("evidence_doc") or ""),
                                str(parsed.get("evidence_clause") or ""),
                                str(parsed.get("evidence_quote") or ""),
                                str(parsed.get("analysis") or ""),
                                str(parsed.get("suggestion") or ""),
                                res["content"],
                                res["prompt_tokens"],
                                res["completion_tokens"],
                                res["latency_ms"],
                                ev_row["id"],
                            ),
                        )
                        conn.execute(
                            """UPDATE detection_runs
                               SET stage1_done = (SELECT COUNT(*) FROM checkpoint_evaluations WHERE run_id=? AND status='done'),
                                   total_tokens = total_tokens + ?
                               WHERE id=?""",
                            (run_id, tokens, run_id),
                        )
                except Exception as exc:
                    with db_session() as conn:
                        conn.execute(
                            "UPDATE checkpoint_evaluations SET status='failed', error_msg=? WHERE id=?",
                            (str(exc)[:500], ev_row["id"]),
                        )

        await asyncio.gather(*[_eval_one(row) for row in pending_evals])

        if run_id in _PAUSE_FLAGS:
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET status='paused', current_stage='已暂停（阶段一）' WHERE id=?",
                    (run_id,),
                )
            return

        # ===================== STAGE 2: ARBITER SYNTHESIS & DIVERGENCE LOGGING =====================
        with db_session() as conn:
            conn.execute(
                "UPDATE detection_runs SET status='stage2_arbitrating', current_stage='阶段二：仲裁模型汇总与分歧判别' WHERE id=?",
                (run_id,),
            )
            pending_arbs = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM checkpoint_arbitrations WHERE run_id = ? AND status != 'done' ORDER BY id",
                    (run_id,),
                ).fetchall()
            )

        arb_sem = asyncio.Semaphore(max(1, int((arbiter_model or {}).get("max_concurrency") or 4)))

        async def _arbitrate_one(arb_row: dict[str, Any]) -> None:
            if run_id in _PAUSE_FLAGS:
                return
            cp_code = arb_row["checkpoint_code"]
            cp = cp_map[cp_code]
            matrix_row = matrix_map.get(cp["indicator_code"])

            with db_session() as conn:
                evals = rows_to_dicts(
                    conn.execute(
                        "SELECT * FROM checkpoint_evaluations WHERE run_id = ? AND checkpoint_code = ? AND status = 'done' ORDER BY id",
                        (run_id, cp_code),
                    ).fetchall()
                )

            if not evals:
                with db_session() as conn:
                    conn.execute(
                        """UPDATE checkpoint_arbitrations
                           SET status='failed', decision_rationale='所有初检模型均调用失败，请检查 Key 或点击重跑'
                           WHERE id=?""",
                        (arb_row["id"],),
                    )
                return

            async with arb_sem:
                if run_id in _PAUSE_FLAGS:
                    return
                consensus = resolve_majority_consensus(evals)
                if arbiter_model:
                    messages = _build_arbiter_messages(uni["name"], cp, matrix_row, run["matter_type"], evals)
                    try:
                        res = await _call_model_cfg(
                            arbiter_model,
                            messages=messages,
                            max_tokens=int(arbiter_model.get("max_tokens") or 2048),
                            fallback_cfg=fallback_model,
                        )
                        parsed = extract_json_object(res["content"])
                        llm_verdict = _normalize_verdict(parsed.get("arbiter_verdict"))
                        # Programmatically enforce unanimity & strict majority rule
                        verdict = consensus["locked_verdict"] or llm_verdict
                        is_consistent = consensus["is_consistent"]
                        div_type = consensus["divergence_type"]
                        has_issue = 0 if verdict == "已落实" else 1
                        high_risk = 1 if bool(parsed.get("high_risk")) else 0
                        tokens = res["prompt_tokens"] + res["completion_tokens"]

                        ev_doc = str(parsed.get("evidence_doc") or "")
                        ev_clause = str(parsed.get("evidence_clause") or "")
                        ev_quote = str(parsed.get("evidence_quote") or "")
                        issue_ana = str(parsed.get("issue_analysis") or "")
                        fix_sug = str(parsed.get("fix_suggestion") or "")
                        rationale = str(parsed.get("decision_rationale") or "")
                        if consensus["note"] and consensus["note"] not in rationale:
                            rationale = f"{consensus['note']} {rationale}".strip()

                        with db_session() as conn:
                            conn.execute(
                                """UPDATE checkpoint_arbitrations
                                   SET status='done', is_consistent=?, divergence_type=?, arbiter_verdict=?,
                                       has_issue=?, high_risk=?, decision_rationale=?,
                                       evidence_doc=?, evidence_clause=?, evidence_quote=?,
                                       issue_analysis=?, fix_suggestion=?, raw_response=?,
                                       prompt_tokens=?, completion_tokens=?, latency_ms=?,
                                       final_verdict=?, final_has_issue=?, final_evidence_doc=?,
                                       final_evidence_clause=?, final_evidence_quote=?, final_fix_suggestion=?,
                                       updated_at=?
                                   WHERE id=?""",
                                (
                                    1 if is_consistent else 0,
                                    div_type,
                                    verdict,
                                    has_issue,
                                    high_risk,
                                    rationale,
                                    ev_doc,
                                    ev_clause,
                                    ev_quote,
                                    issue_ana,
                                    fix_sug,
                                    res["content"],
                                    res["prompt_tokens"],
                                    res["completion_tokens"],
                                    res["latency_ms"],
                                    verdict,
                                    has_issue,
                                    ev_doc,
                                    ev_clause,
                                    ev_quote,
                                    fix_sug,
                                    _now_str(),
                                    arb_row["id"],
                                ),
                            )
                            conn.execute(
                                """UPDATE detection_runs
                                   SET stage2_done = (SELECT COUNT(*) FROM checkpoint_arbitrations WHERE run_id=? AND status='done'),
                                       total_tokens = total_tokens + ?
                                   WHERE id=?""",
                                (run_id, tokens, run_id),
                            )
                    except Exception as exc:
                        with db_session() as conn:
                            conn.execute(
                                "UPDATE checkpoint_arbitrations SET status='failed', decision_rationale=? WHERE id=?",
                                (f"仲裁调用失败：{str(exc)[:400]}", arb_row["id"]),
                            )
                else:
                    # Majority-vote fallback if user explicitly chose no separate arbiter model
                    verdicts = [e["verdict"] for e in evals]
                    distinct = set(verdicts)
                    is_consistent = consensus["is_consistent"]
                    chosen_verdict = consensus["locked_verdict"] or max(distinct, key=lambda v: verdicts.count(v))
                    rep = next((e for e in evals if e["verdict"] == chosen_verdict), evals[0])
                    has_issue = 0 if chosen_verdict == "已落实" else 1
                    verdict_summary = ", ".join(f"{e['model_name']}={VERDICT_DISPLAY_MAP.get(e['verdict'], e['verdict'])}" for e in evals)
                    rationale = f"{consensus['note']}（各模型结论：{verdict_summary}）"
                    with db_session() as conn:
                        conn.execute(
                            """UPDATE checkpoint_arbitrations
                               SET status='done', is_consistent=?, divergence_type=?, arbiter_verdict=?,
                                   has_issue=?, high_risk=?, decision_rationale=?,
                                   evidence_doc=?, evidence_clause=?, evidence_quote=?,
                                   issue_analysis=?, fix_suggestion=?,
                                   final_verdict=?, final_has_issue=?, final_evidence_doc=?,
                                   final_evidence_clause=?, final_evidence_quote=?, final_fix_suggestion=?,
                                   updated_at=?
                               WHERE id=?""",
                            (
                                1 if is_consistent else 0,
                                consensus["divergence_type"],
                                chosen_verdict,
                                has_issue,
                                max(e["high_risk"] for e in evals),
                                rationale,
                                rep["evidence_doc"],
                                rep["evidence_clause"],
                                rep["evidence_quote"],
                                rep["analysis"],
                                rep["suggestion"],
                                chosen_verdict,
                                has_issue,
                                rep["evidence_doc"],
                                rep["evidence_clause"],
                                rep["evidence_quote"],
                                rep["suggestion"],
                                _now_str(),
                                arb_row["id"],
                            ),
                        )
                        conn.execute(
                            """UPDATE detection_runs
                               SET stage2_done = (SELECT COUNT(*) FROM checkpoint_arbitrations WHERE run_id=? AND status='done')
                               WHERE id=?""",
                            (run_id, run_id),
                        )

        await asyncio.gather(*[_arbitrate_one(row) for row in pending_arbs])

        if run_id in _PAUSE_FLAGS:
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET status='paused', current_stage='已暂停（阶段二）' WHERE id=?",
                    (run_id,),
                )
            return

        # ===================== STAGE 3: REPORT GENERATION MODEL =====================
        if run["auto_generate_report"]:
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET status='stage3_reporting', current_stage='阶段三：报告生成模型撰写检测报告' WHERE id=?",
                    (run_id,),
                )
            await generate_report_for_run(run_id, report_status="待审核初稿")
            final_status = "awaiting_review"
            final_stage = "初版报告已生成，待人工审核分歧项定稿"
        else:
            final_status = "awaiting_review"
            final_stage = "多模型初检与仲裁完成，待人工复核后生成报告"

        with db_session() as conn:
            conn.execute(
                "UPDATE detection_runs SET status=?, current_stage=?, finished_at=? WHERE id=?",
                (final_status, final_stage, _now_str(), run_id),
            )
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE detection_runs SET status='failed', current_stage='执行异常', error_message=? WHERE id=?",
                (str(exc)[:600], run_id),
            )
    finally:
        _ACTIVE_TASKS.pop(run_id, None)
        _PAUSE_FLAGS.discard(run_id)


def start_detection_background(run_id: int) -> None:
    if run_id in _ACTIVE_TASKS and not _ACTIVE_TASKS[run_id].done():
        return
    loop = asyncio.get_running_loop()

    async def _queued_runner() -> None:
        if _GLOBAL_RUN_SEMAPHORE.locked():
            with db_session() as conn:
                conn.execute(
                    "UPDATE detection_runs SET status='pending', current_stage='多校并发排队等待中' WHERE id=?",
                    (run_id,),
                )
        async with _GLOBAL_RUN_SEMAPHORE:
            await _execute_detection_pipeline(run_id)

    task = loop.create_task(_queued_runner())
    _ACTIVE_TASKS[run_id] = task


def pause_detection(run_id: int) -> bool:
    if run_id in _ACTIVE_TASKS and not _ACTIVE_TASKS[run_id].done():
        _PAUSE_FLAGS.add(run_id)
        return True
    return False
