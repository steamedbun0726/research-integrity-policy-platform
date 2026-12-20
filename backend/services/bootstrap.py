import json
import shutil
from pathlib import Path
from typing import Any

from config import SOURCE_DOCS_ROOT, SOURCE_EXCEL_PATH, UPLOAD_DIR, ensure_dirs
from database import db_session, init_db
from services.doc_parser import parse_document_file
from services.enrichment import apply_v21_enrichment
from services.excel_importer import import_indicator_excel
from services.security import DEFAULT_INITIAL_PASSWORD, hash_password

REAL_UNIVERSITIES = [
    {
        "name": "东南大学",
        "short_name": "东南大学",
        "code": "SEU",
        "region": "江苏省",
        "level": "教育部直属·双一流",
        "folder": "东南大学",
    },
    {
        "name": "华中科技大学",
        "short_name": "华中科大",
        "code": "HUST",
        "region": "湖北省",
        "level": "教育部直属·双一流",
        "folder": "华中科技大学",
    },
    {
        "name": "复旦大学",
        "short_name": "复旦大学",
        "code": "FDU",
        "region": "上海市",
        "level": "教育部直属·双一流",
        "folder": "复旦大学",
        "extra_files": ["复旦大学学术诚信与学风建设制度汇编（V1.0）.docx"],
    },
    {
        "name": "山东大学",
        "short_name": "山东大学",
        "code": "SDU",
        "region": "山东省",
        "level": "教育部直属·双一流",
        "folder": "山东大学",
    },
    {
        "name": "北京邮电大学",
        "short_name": "北邮",
        "code": "BUPT",
        "region": "北京市",
        "level": "教育部直属·双一流",
        "folder": None,
        "extra_files": ["北邮邮电大学科研诚信建设管理办法（征求意见稿）.docx"],
    },
]

INITIAL_KB_ARTICLES = [
    {
        "kind": "interpretation",
        "title": "《高等学校学术不端行为调查处理实施细则》（教科信〔2024〕3号）关键条款对照解读",
        "tag": "教科信〔2024〕3号",
        "summary": "围绕受理时限（15个工作日）、调查组组成（正式调查不少于3人/学术评议不少于5人）、中止与终止审批、申诉期限（30日）与复核期限（90个工作日）进行逐条口径说明。",
        "content": (
            "一、适用边界：高等学校调查处理学术不端行为适用教育部令第40号及教科信〔2024〕3号；调查处理科研失信行为适用国科发监〔2022〕221号。两类事项并行存在时，应按《事项类型适用矩阵》分别明示对应期限与程序，切忌“一刀切”。\n\n"
            "二、关键期限对比：\n"
            "1. 举报受理：两类事项均为15个工作日内提出是否受理意见并告知实名举报人；不予受理须说明理由。\n"
            "2. 调查中止：须经单位相关负责人批准，中止原因消除后及时恢复，中止时间不计入调查时限。\n"
            "3. 申诉与复核：3号文第二十八条规定自收到处理决定书之日起30日内申诉、15日内决定受理、90个工作日内反馈复核结果；221号文第四十一、四十三条规定15个工作日内申诉、15个工作日决定受理、90个工作日内完成复查复核。\n\n"
            "三、制度制定审议程序：依据3号文第三十五条，高校学术不端行为查处办法应当同时经学校学术委员会和教职工代表大会讨论通过（C7a刚性要件）。"
        ),
        "source_label": "依据 V6.1 指标体系与上位政策编制",
    },
    {
        "kind": "interpretation",
        "title": "《科研失信行为调查处理规则》（国科发监〔2022〕221号）废止衔接与一票否决红线提示",
        "tag": "国科发监〔2022〕221号",
        "summary": "梳理 221 号文废止原 323 号试行规则后的制度清理要求，以及 A3/E3/E3a/E3b/E6/E9b 六类高风险合规红线。",
        "content": (
            "一、失效依据清查（A2）：221号文第五十三条明确《科研诚信案件调查处理规则（试行）》（国科发监〔2019〕323号）同时废止。各高校须逐件清查现行制度，避免继续引用已废止文件作为立制依据。\n\n"
            "二、高风险合规红线：\n"
            "1. 受理门槛与处理下限（A3/E1b）：不得自行缩小调查范围或抬高匿名举报门槛；221号文第二条（一）至（五）项行为处理不得低于较重档。\n"
            "2. 回避与程序正当性（E3b/E7）：须明列回避情形并要求参与调查人员签署回避声明；处理决定作出前须书面告知被调查人事实、依据及陈述申辩权。\n"
            "3. 救济渠道开放性（E9b）：不得封闭向主管部门申诉的外部救济渠道。\n"
            "4. 严重失信报送（E10）：处理决定生效后按221号文第三十六条在10个工作日内报送并汇交科研诚信管理信息系统。"
        ),
        "source_label": "依据 V6.1 指标体系与上位政策编制",
    },
    {
        "kind": "interpretation",
        "title": "运行类“待验证”检查点取证与材料准备指引（F8a / C6 / C7b / E13）",
        "tag": "自检实操指引",
        "summary": "明确哪些检查点无法仅凭制度文本核验，以及高校应如何通过官网专栏截图、年度报告链接、备案回执、案卷台账完成补证闭环。",
        "content": (
            "本系统严格采用“已落实 / 部分落实 / 未落实 / 待验证”四态判定：\n"
            "1. F8a（三落实三公开运行状态）：须提供学校门户网站显著位置的学风建设专栏链接及截图、近两年学风建设年度报告公开页面、调查处理结果脱敏公开记录。\n"
            "2. C6 / C7b（制度公开与报备）：须提供信息公开网可检索截图及查处细则报主管部门备案回执。\n"
            "3. E13（案卷归档完整性）：须结合本单位“一案一档”制度规定，在内部合规核查中留存案卷要素自查台账（注意脱敏与保密审查）。\n"
            "在“自我修复”模块中，系统支持针对“待验证”项直接上传截图或台账附件完成内部留痕。"
        ),
        "source_label": "工作助手系统编写",
    },
    {
        "kind": "faq",
        "title": "“部分落实”和“待验证”有什么区别？会影响学校评价或排名吗？",
        "tag": "口径说明",
        "summary": "解释四态判定边界及“不评分、不排名”原则。",
        "content": (
            "1. 部分落实：指本校制度文本中已有相关原则性规定，但关键要素不全（例如缺少时限、主体不明确、配套细则缺位或与上位条款存在口径偏差），需通过修订条款补齐。\n"
            "2. 待验证：指该检查点属于运行实效核验类（如校园网专栏开设状态、年报公开状态、主管部门备案回执、案卷抽查记录），仅凭制度文本无法确认，需高校补充运行证据。\n"
            "3. 本平台严格定位于智能工作助手，不对高校进行任何评分与排名，所有检测结果仅供本校改进制度建设使用。"
        ),
        "source_label": "工作助手系统 FAQ",
    },
    {
        "kind": "faq",
        "title": "高校自检发现的问题会自动报送教育部吗？",
        "tag": "数据权限",
        "summary": "明确高校数据隔离边界与主动报送机制。",
        "content": (
            "不会。高校端开展的自我检测、多模型交叉审核、问题清单与修复任务均归本校租户独立所有，系统不会向教育部端自动暴露高校个体检测明细。\n"
            "教育部端仅接收高校主动提交的《制度汇编》报送单，并在宏观工作台展示完全匿名聚合的面上共性情况，用于精准发布政策解读与服务指引。"
        ),
        "source_label": "工作助手系统 FAQ",
    },
    {
        "kind": "faq",
        "title": "多模型并行检测与仲裁模型是如何协同工作的？",
        "tag": "多模型审核",
        "summary": "说明 M1/M2/M3 初检、仲裁汇总分歧留痕与报告生成模型的三阶段机制。",
        "content": (
            "1. 第一阶段（多模型独立初检）：针对 V6.1 全部 166 项（或选定范围）检查点，使用完全相同的规则、上位法条文和高校制度原文，并发驱动您自配的多组模型（如 M1/M2/M3）分别独立判定并给出条款依据。\n"
            "2. 第二阶段（仲裁模型汇总）：将各初检模型输出汇总交给仲裁模型，逐检查点给出最终判定；若模型间结论或依据存在不一致，系统完整保留各模型原话并记录仲裁决策依据，自动推送至「检测报告审核」工作台供人工重点复核。\n"
            "3. 第三阶段（报告生成模型成稿）：全部检查点处理完毕后，由程序精确锁定统计数字与 166 项明细表，并将问题清单交给报告生成模型撰写深度综合评价与整改路线图，支持一键导出 Word 与 PDF。"
        ),
        "source_label": "工作助手系统 FAQ",
    },
]


def _import_university_documents(conn, university_id: int, uni_cfg: dict[str, Any]) -> int:
    existing_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM documents WHERE university_id = ?", (university_id,)
    ).fetchone()["cnt"]
    if existing_count > 0:
        return existing_count

    files_to_import: list[Path] = []
    if uni_cfg.get("folder"):
        folder_path = SOURCE_DOCS_ROOT / uni_cfg["folder"]
        if folder_path.exists():
            for p in sorted(folder_path.iterdir()):
                if p.is_file() and p.suffix.lower() in (".pdf", ".docx"):
                    files_to_import.append(p)
    for extra in uni_cfg.get("extra_files", []):
        p = SOURCE_DOCS_ROOT / extra
        if p.exists() and p.is_file():
            files_to_import.append(p)

    imported = 0
    uni_upload_dir = UPLOAD_DIR / f"uni_{university_id}"
    uni_upload_dir.mkdir(parents=True, exist_ok=True)

    for src in files_to_import:
        dst = uni_upload_dir / src.name
        if not dst.exists():
            shutil.copy2(src, dst)
        parsed = parse_document_file(dst, original_filename=src.name)
        cur = conn.execute(
            """INSERT INTO documents(
                   university_id, title, original_filename, file_path, file_type,
                   doc_no, issue_date, effective_status, replaced_by, category,
                   source_channel, department, char_count, clause_count, full_text
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                university_id,
                parsed["title"],
                parsed["original_filename"],
                str(dst),
                parsed["file_type"],
                parsed["doc_no"],
                parsed["issue_date"],
                parsed["effective_status"],
                parsed["replaced_by"],
                parsed["category"],
                "目录导入",
                "校级",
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
                [
                    (doc_id, c["chapter"], c["clause_no"], c["content"], c["sort_order"])
                    for c in parsed["clauses"]
                ],
            )
        imported += 1

    return imported


def bootstrap_system() -> dict[str, Any]:
    """Initialize SQLite schema and load authentic workspace assets (V6.1 Excel + 5 real universities).
    Strictly ZERO fabricated detection results or fake metrics.
    """
    ensure_dirs()
    init_db()

    summary: dict[str, Any] = {"indicator_import": None, "universities": []}

    # 1. Import V6.1 indicator workbook if not yet loaded
    with db_session() as conn:
        ver_cnt = conn.execute("SELECT COUNT(*) AS c FROM indicator_versions").fetchone()["c"]

    if ver_cnt == 0 and SOURCE_EXCEL_PATH.exists():
        summary["indicator_import"] = import_indicator_excel(
            SOURCE_EXCEL_PATH,
            version_code="V6.1",
            title="科研诚信与学风建设检测指标表（V6.1 最终修订版）",
        )

    # 2. Import the 5 real universities + their authentic documents + role users
    with db_session() as conn:
        for cfg in REAL_UNIVERSITIES:
            row = conn.execute("SELECT id FROM universities WHERE code = ?", (cfg["code"],)).fetchone()
            if row:
                uni_id = row["id"]
            else:
                cur = conn.execute(
                    """INSERT INTO universities(name, short_name, code, region, level, status, contact_name, contact_email)
                       VALUES (?, ?, ?, ?, ?, '正常', ?, ?)""",
                    (
                        cfg["name"],
                        cfg["short_name"],
                        cfg["code"],
                        cfg["region"],
                        cfg["level"],
                        f"{cfg['short_name']}科研诚信专员",
                        f"integrity@{cfg['code'].lower()}.edu.cn",
                    ),
                )
                uni_id = cur.lastrowid

            doc_cnt = _import_university_documents(conn, uni_id, cfg)
            summary["universities"].append({"name": cfg["name"], "id": uni_id, "documents": doc_cnt})

            # Create standard 3 university-side roles per university (idempotent)
            code_l = cfg["code"].lower()
            uni_roles = [
                (f"{code_l}_specialist", f"{cfg['short_name']}·诚信专员", "uni_specialist", "科研院诚信办"),
                (f"{code_l}_liaison", f"{cfg['short_name']}·院系联络员", "dept_liaison", "信息工程学院"),
                (f"{code_l}_leader", f"{cfg['short_name']}·分管校领导", "uni_leader", "校领导班子"),
            ]
            for uname, dname, role, dept in uni_roles:
                conn.execute(
                    """INSERT OR IGNORE INTO users(username, display_name, role, university_id, department, email, password_hash)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (uname, dname, role, uni_id, dept, f"{uname}@{code_l}.edu.cn", hash_password(DEFAULT_INITIAL_PASSWORD)),
                )

            # Seed default real office links (only genuine official URLs from V6.1 Excel)
            link_cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM office_records WHERE university_id = ? AND kind = 'link'",
                (uni_id,),
            ).fetchone()["c"]
            if link_cnt == 0:
                official_links = [
                    ("教育部科学技术与信息化司", "https://www.moe.gov.cn/", "政策发布与学风建设指导"),
                    ("科技部科研诚信法规库（221号文）", "https://www.most.gov.cn/xxgk/xinxifenlei/fdzdgknr/fgzc/gfxwj/gfxwj2022/202209/t20220907_182313.html", "国科发监〔2022〕221号官方全文"),
                    ("教育部令第40号官方原文", "https://www.moe.gov.cn/jyb_xxgk/xxgk/zhengce/guizhang/202112/t20211206_585094.html", "高等学校预防与处理学术不端行为办法"),
                ]
                for title, url, desc in official_links:
                    conn.execute(
                        """INSERT INTO office_records(university_id, kind, title, meta_json, content)
                           VALUES (?, 'link', ?, ?, ?)""",
                        (uni_id, title, json.dumps({"url": url}, ensure_ascii=False), desc),
                    )

        # Create 2 MOE-side roles
        moe_roles = [
            ("moe_officer", "教育部·科教司监管干部", "moe_officer", "科学技术与信息化司"),
            ("sys_admin", "平台·系统管理员", "sys_admin", "信息化运维中心"),
        ]
        for uname, dname, role, dept in moe_roles:
            conn.execute(
                """INSERT OR IGNORE INTO users(username, display_name, role, university_id, department, email, password_hash)
                   VALUES (?, ?, ?, NULL, ?, ?, ?)""",
                (uname, dname, role, dept, f"{uname}@moe.gov.cn", hash_password(DEFAULT_INITIAL_PASSWORD)),
            )

        # Backfill password_hash for any existing users without a password yet
        empty_pw_users = conn.execute("SELECT id FROM users WHERE password_hash IS NULL OR password_hash = ''").fetchall()
        if empty_pw_users:
            default_hash = hash_password(DEFAULT_INITIAL_PASSWORD)
            conn.executemany("UPDATE users SET password_hash = ? WHERE id = ?", [(default_hash, r["id"]) for r in empty_pw_users])

        # Seed authentic KB articles (only if empty)
        kb_cnt = conn.execute("SELECT COUNT(*) AS c FROM kb_articles").fetchone()["c"]
        if kb_cnt == 0:
            for art in INITIAL_KB_ARTICLES:
                conn.execute(
                    """INSERT INTO kb_articles(kind, title, tag, summary, content, source_label, is_published)
                       VALUES (?, ?, ?, ?, ?, ?, 1)""",
                    (art["kind"], art["title"], art["tag"], art["summary"], art["content"], art["source_label"]),
                )

        # Seed ONLY private GLM-5.3-Flash as default fallback model (user configures other models freely)
        private_models = [
            (
                "私有化兜底 · GLM-5.3-Flash",
                "SGLang / 平头哥 PPU",
                "http://8.130.213.80:20001/v1",
                "builtin",
                "GLM-5.3-Flash",
                "any",
                0.0,
                8192,
                4,
                300000,
                1,
                1,
                json.dumps({"reasoning_effort": "low"}, ensure_ascii=False),
                1,
                1,
                "未测试",
                "平头哥 SGLang 私有化常态兜底端点（1M 上下文，已配置 reasoning_effort=low 与直连绕过代理）。",
            ),
        ]
        for pm in private_models:
            exists = conn.execute("SELECT id FROM model_configs WHERE model_id = ? AND provider = ?", (pm[4], pm[1])).fetchone()
            if not exists:
                conn.execute(
                    """INSERT INTO model_configs(
                           name, provider, base_url, api_key, model_id, role_hint,
                           temperature, max_tokens, max_concurrency, context_limit_chars,
                           verify_ssl, bypass_proxy, extra_params_json, is_fallback, is_active,
                           last_test_status, last_test_msg
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    pm,
                )

        summary["v21_enrichment"] = apply_v21_enrichment(conn)

    return summary
