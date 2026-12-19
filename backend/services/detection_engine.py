import asyncio
import json
import re
from datetime import datetime
from typing import Any

from database import db_session, row_to_dict, rows_to_dicts
from services.llm_client import call_chat_completion, extract_json_object

VALID_VERDICTS = ("已落实", "部分落实", "未落实", "待验证")
VALID_DIVERGENCE = ("无分歧", "结论分歧", "依据分歧", "结论与依据均分歧")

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
    if "未落实" in s or "不落实" in s or "缺失" in s:
        return "未落实"
    if "部分" in s:
        return "部分落实"
    if "待验证" in s or "运行" in s or "核验" in s or "不适用" in s:
        return "待验证"
    if "已落实" in s or "落实" in s or "通过" in s:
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
        f"你是高校科研诚信与学风建设制度合规性审核专家。当前正在核验【{uni_name}】的制度文件集合。\n"
        "核验原则：\n"
        "1. 严格去评分化，不打分、不排名，仅做四态判定：\n"
        "   - 「已落实」：制度文本存在完整、具体、可执行且与上位政策无抵触的对应条款。\n"
        "   - 「部分落实」：有原则性规定，但关键要素/时限/主体/程序不全，或与上位口径存在轻微偏差。\n"
        "   - 「未落实」：制度文本无对应条款，或存在与上位政策直接抵触/越权/剥夺救济权等违规情形。\n"
        "   - 「待验证」：该检查点属于网站专栏、年度报告公开、主管部门备案回执、案卷抽查等运行实效类要求，仅凭制度文本无法核实。\n"
        "2. 严禁捏造条文！所有条款引用必须真实出自下文提供的制度文件，注明文件名与条款号（如《XX办法》第X条）并摘录关键原句；若制度中无对应条款，evidence_doc/evidence_clause/evidence_quote 必须留空。\n"
        "3. 严格返回单个合法 JSON 对象，不要输出额外解释。\n\n"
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


def _build_arbiter_messages(
    uni_name: str,
    cp: dict[str, Any],
    matrix_row: dict[str, Any] | None,
    matter_type: str,
    eval_rows: list[dict[str, Any]],
) -> list[dict[str, str]]:
    system_prompt = (
        f"你是高校科研诚信制度合规检测的【首席仲裁模型】。你正在对【{uni_name}】的单个检查点进行多模型结果仲裁与汇总。\n"
        "你的职责：\n"
        "1. 审阅检查点原始规则、上位政策条文，以及多个初检大模型（M1, M2, M3...）各自独立的检测结果与条款依据。\n"
        "2. 判断各初检模型之间是否一致：\n"
        "   - 不仅看四态标签（已落实/部分落实/未落实/待验证）是否相同，还要审视各模型引用的条款依据与问题分析是否存在实质冲突。\n"
        "   - 若任一模型结论不同，或核心判断依据冲突，必须将 is_consistent 设为 false，并指明 divergence_type。\n"
        "3. 给出该检查点权威、审慎的最终汇总判定（arbiter_verdict），综合最准确的条款引用（不得编造）与可落地整改建议。\n"
        "4. 重点要求：无论是否一致（尤其是存在问题且模型输出不一致时），你必须在 decision_rationale 中清晰写出【最终汇总输出的决策依据】——说明各模型的观点异同、你采信或否定某模型判断的具体理由，以便后续人工复核完善。\n"
        "5. 严格返回单个合法 JSON 对象。"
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
                          c.requirement_type, c.veto_type, c.policy_basis, c.fulfill_condition, c.sort_order
                   FROM checkpoint_arbitrations a
                   JOIN checkpoints c ON c.checkpoint_code = a.checkpoint_code AND c.version_id = ?
                   WHERE a.run_id = ?
                   ORDER BY c.sort_order ASC""",
                (run["version_id"], run_id),
            ).fetchall()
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
            }
        dim_map[d_code]["total"] += 1
        dim_map[d_code][v] += 1

        req = r["requirement_type"] or "其他"
        if req not in req_map:
            req_map[req] = {"total": 0, "已落实": 0, "部分落实": 0, "未落实": 0, "待验证": 0}
        req_map[req]["total"] += 1
        req_map[req][v] += 1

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
            "你是教育部与高校科研诚信制度建设资深报告撰写专家。\n"
            "原则要求：\n"
            "1. 严格遵循“不评分、不排名、服务高校制度完善”定位，严禁输出任何分数、总分或高校排名。\n"
            "2. 所有引用的统计数字必须严格与输入的【程序锁定统计数据】完全一致，严禁自行编造数字或虚构未提供的制度条款。\n"
            "3. 输出语言规范、客观、务实，符合高校制度合规性检测报告公文风格。\n"
            "4. 严格返回单个合法 JSON 对象。"
        )
        user_prompt = (
            f"请为【{uni_name}】撰写《高校科研诚信与学风建设制度文件合规性检测报告》的核心分析章节。\n\n"
            f"【程序锁定统计数据（严禁更改）】\n"
            f"- 检测指标版本：{summary['version']['version_code']}，本次共核验 {summary['total_checkpoints']} 个检查点\n"
            f"- 四态分布：已落实 {vc['已落实']} 项（{summary['implemented_rate']}%）、部分落实 {vc['部分落实']} 项、"
            f"未落实 {vc['未落实']} 项、待验证 {vc['待验证']} 项\n"
            f"- 高风险/红线提示：{summary['high_risk_count']} 项；多模型初检一致率：{summary['consistency_rate']}%（存在分歧 {summary['divergence_total']} 项）\n"
            f"- 送检制度文件：{'、'.join('《' + d['title'] + '》' for d in summary['documents'])}\n\n"
            f"【六维度已落实亮点概览】\n"
            + "\n".join(f"- {dn}（已落实 {len(items)} 项）：{'；'.join(items[:8])}" for dn, items in passed_by_dim.items())
            + "\n\n【全部检测出存在问题的检查点清单（共 "
            + str(len(problem_rows))
            + " 项）】\n"
            + ("\n".join(problem_digest[:120]) if problem_digest else "本次检测未发现存在问题的检查点。")
            + "\n\n请仅输出如下结构的 JSON：\n"
            "{\n"
            '  "overall_summary": "300-450字总体结论：先述统计概况，再客观肯定本校制度架构特色与成效，最后高度凝练核心短板与优先整改方向。",\n'
            '  "key_achievements": ["A维度主要成效提炼（1-2句）", "B维度...", "C维度...", "D维度...", "E维度...", "F维度..."],\n'
            '  "high_risk_analysis": "针对明令禁止/一票否决风险项及必须落实未落实项的深度合规风险剖析（200-350字）。",\n'
            '  "remediation_roadmap": [\n'
            '    {"phase": "近期优先整改（1个月内）", "focus": "聚焦高风险与必须落实未落实项", "actions": ["具体动作1", "具体动作2"]},\n'
            '    {"phase": "中期制度完善（1-3个月）", "focus": "聚焦部分落实条款补齐与配套细则完善", "actions": ["具体动作1", "具体动作2"]},\n'
            '    {"phase": "长效运行取证（持续推进）", "focus": "聚焦待验证项台账/官网专栏公开与审议备案", "actions": ["具体动作1", "具体动作2"]}\n'
            "  ],\n"
            '  "audit_note": "结合多模型交叉检测与仲裁分歧情况给出的复核与使用说明（80-150字）。"\n'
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
    report_title = f"{uni_name}科研诚信与学风建设制度文件合规性检测报告（{summary['version']['version_code']}·第{new_ver}版）"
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
        f"本次依据《{summary['version']['title']}》对{uni_name}送检的 {len(summary['documents'])} 份制度文件，"
        f"围绕 {summary['total_checkpoints']} 项检查点开展了多模型同规则并行检测与仲裁汇总。"
        f"结果显示：已落实 {vc['已落实']} 项（落实率 {summary['implemented_rate']}%），部分落实 {vc['部分落实']} 项，"
        f"未落实 {vc['未落实']} 项，待验证 {vc['待验证']} 项；多模型初检一致率达 {summary['consistency_rate']}%。"
        f"本报告坚持“不评分、不排名”原则，聚焦制度条款缺口、高风险合规瑕疵及运行类取证任务，为学校后续制度修订与治理闭环提供依据。"
    )
    if error_note:
        overall += f"（注：报告生成模型调用异常已自动降级为结构化汇总：{error_note[:120]}）"

    achievements = []
    for d in summary["dimensions"]:
        items = passed_by_dim.get(d["dim_name"], [])
        sample = "、".join(items[:5]) if items else "暂无已落实项"
        achievements.append(f"{d['dim_name']}：共 {d['total']} 项，已落实 {d['已落实']} 项，涵盖{sample}等。")

    hr_text = (
        f"本次共识别高风险提示 {len(high_risks)} 项、刚性未落实 {len(must_missing)} 项。"
        + (
            "重点涉及：" + "；".join(f"{x['checkpoint_code']}（{x['checkpoint_name']}）" for x in (high_risks or must_missing)[:6]) + "，建议优先纳入制度修订草案。"
            if (high_risks or must_missing)
            else "未发现明显与上位政策抵触的一票否决级高风险瑕疵。"
        )
    )

    return {
        "overall_summary": overall,
        "key_achievements": achievements,
        "high_risk_analysis": hr_text,
        "remediation_roadmap": [
            {
                "phase": "近期优先整改（1个月内）",
                "focus": "清零高风险瑕疵与刚性未落实检查点",
                "actions": [f"修订补齐 {x['checkpoint_code']} {x['checkpoint_name']}" for x in (high_risks + must_missing)[:4]]
                or ["核对全部刚性检查点条款表述并留存台账"],
            },
            {
                "phase": "中期制度完善（1-3个月）",
                "focus": "完善部分落实条款与配套实施细则",
                "actions": [
                    f"细化 {x['checkpoint_code']} {x['checkpoint_name']}"
                    for x in problem_rows
                    if (x["final_verdict"] or x["arbiter_verdict"]) == "部分落实"
                ][:4]
                or ["按制度修订计划开展校内横向一致性比对"],
            },
            {
                "phase": "长效运行取证（持续推进）",
                "focus": "完成待验证运行类检查点取证留痕",
                "actions": [f"补充 {x['checkpoint_code']} {x['checkpoint_name']} 的官网截图/备案回执/台账佐证" for x in todo_items[:4]]
                or ["保持学风建设专栏与年度报告常态化公开"],
            },
        ],
        "audit_note": (
            f"本次多模型并行检测共记录分歧项 {summary['divergence_total']} 项（其中问题项内分歧 {summary['issue_divergence_count']} 项），"
            "各分歧检查点均已完整保留各初检模型原始依据与仲裁模型决策理由，建议审核专家逐项复核定稿。"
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
                        verdict = _normalize_verdict(parsed.get("arbiter_verdict"))
                        # Verify programmatic verdict consistency in addition to semantic arbiter consistency
                        distinct_verdicts = {e["verdict"] for e in evals}
                        is_consistent = bool(parsed.get("is_consistent", True)) and (len(distinct_verdicts) <= 1)
                        div_type = _normalize_divergence(parsed.get("divergence_type"), is_consistent)
                        has_issue = 0 if verdict == "已落实" else 1
                        high_risk = 1 if bool(parsed.get("high_risk")) else 0
                        tokens = res["prompt_tokens"] + res["completion_tokens"]

                        ev_doc = str(parsed.get("evidence_doc") or "")
                        ev_clause = str(parsed.get("evidence_clause") or "")
                        ev_quote = str(parsed.get("evidence_quote") or "")
                        issue_ana = str(parsed.get("issue_analysis") or "")
                        fix_sug = str(parsed.get("fix_suggestion") or "")
                        rationale = str(parsed.get("decision_rationale") or "")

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
                    is_consistent = len(distinct) <= 1
                    chosen_verdict = max(distinct, key=lambda v: verdicts.count(v))
                    rep = next((e for e in evals if e["verdict"] == chosen_verdict), evals[0])
                    has_issue = 0 if chosen_verdict == "已落实" else 1
                    verdict_summary = ", ".join(f"{e['model_name']}={e['verdict']}" for e in evals)
                    rationale = (
                        "各初检模型结论一致。"
                        if is_consistent
                        else f"未配置独立仲裁模型，按多数一致规则暂定为【{chosen_verdict}】（各模型结论：{verdict_summary}），请人工重点复核。"
                    )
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
                                "无分歧" if is_consistent else "结论分歧",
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
