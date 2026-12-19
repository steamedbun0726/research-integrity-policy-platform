import re
from pathlib import Path
from typing import Any

import openpyxl

from database import db_session

DIM_CODE_MAP = {
    "A": "A 依据与总体要求",
    "B": "B 组织机构与职责",
    "C": "C 制度体系完整性",
    "D": "D 科研诚信全流程管理",
    "E": "E 失信行为调查处理与惩戒",
    "F": "F 学风规范与教育预防",
}


def _clean(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _extract_indicator_code(cp_code: str) -> str:
    return cp_code.split(".")[0].strip() if "." in cp_code else cp_code.strip()


def _extract_dim_code(code: str) -> str:
    m = re.match(r"^([A-F])", code.strip().upper())
    return m.group(1) if m else "A"


def import_indicator_excel(excel_path: Path, version_code: str = "V6.1", title: str | None = None) -> dict[str, Any]:
    """Import an official indicator Excel workbook (e.g. V6.1) losslessly into SQLite."""
    wb = openpyxl.load_workbook(str(excel_path), data_only=True)
    title = title or f"高校科研诚信与学风建设检测指标体系（{version_code}）"

    indicators_data: list[dict[str, Any]] = []
    if "检测点结构" in wb.sheetnames:
        ws = wb["检测点结构"]
        cur_dim_label = ""
        cur_dim_desc = ""
        cur_group = ""
        order = 0
        for r in range(4, ws.max_row + 1):
            dim_cell = _clean(ws.cell(r, 2).value)
            desc_cell = _clean(ws.cell(r, 3).value)
            grp_cell = _clean(ws.cell(r, 4).value)
            ind_code = _clean(ws.cell(r, 5).value)
            ind_name = _clean(ws.cell(r, 6).value)
            perspective = _clean(ws.cell(r, 7).value)
            req_type = _clean(ws.cell(r, 8).value)

            if dim_cell and not dim_cell.startswith("合"):
                cur_dim_label = dim_cell
            if desc_cell:
                cur_dim_desc = desc_cell
            if grp_cell:
                cur_group = grp_cell
            if not ind_code or not re.match(r"^[A-F]\d+[a-z]?$", ind_code):
                continue
            order += 1
            d_code = _extract_dim_code(ind_code)
            indicators_data.append(
                {
                    "dim_code": d_code,
                    "dim_name": DIM_CODE_MAP.get(d_code, cur_dim_label),
                    "dim_desc": cur_dim_desc,
                    "group_name": cur_group,
                    "indicator_code": ind_code,
                    "indicator_name": ind_name,
                    "perspective": perspective,
                    "requirement_type": req_type,
                    "sort_order": order,
                }
            )

    checkpoints_data: list[dict[str, Any]] = []
    policy_excerpts_by_pid: dict[str, list[str]] = {}
    if "检查点规则" in wb.sheetnames:
        ws = wb["检查点规则"]
        order = 0
        for r in range(4, ws.max_row + 1):
            cp_code = _clean(ws.cell(r, 1).value)
            if not cp_code or not re.match(r"^[A-F]\d+[a-z]?\.\d+$", cp_code):
                continue
            order += 1
            ind_code = _extract_indicator_code(cp_code)
            d_code = _extract_dim_code(cp_code)
            orig_text = _clean(ws.cell(r, 14).value)

            # Collect authentic policy clause excerpts per P-ID for policy KB
            for m in re.finditer(r"【(P\d+)\s*([^】]+)】([^【]+)", orig_text):
                pid = m.group(1).strip()
                clause_title = m.group(2).strip()
                clause_body = m.group(3).strip()
                entry = f"【{clause_title}】{clause_body}"
                bucket = policy_excerpts_by_pid.setdefault(pid, [])
                if entry not in bucket:
                    bucket.append(entry)

            checkpoints_data.append(
                {
                    "indicator_code": ind_code,
                    "dim_code": d_code,
                    "dim_name": DIM_CODE_MAP.get(d_code, d_code),
                    "checkpoint_code": cp_code,
                    "checkpoint_name": _clean(ws.cell(r, 2).value),
                    "requirement_type": _clean(ws.cell(r, 3).value),
                    "weight_ref": _clean(ws.cell(r, 4).value),
                    "fulfill_condition": _clean(ws.cell(r, 5).value),
                    "evidence_requirement": _clean(ws.cell(r, 6).value),
                    "applicable_condition": _clean(ws.cell(r, 7).value),
                    "allow_na": _clean(ws.cell(r, 8).value),
                    "judge_method": _clean(ws.cell(r, 9).value),
                    "veto_type": _clean(ws.cell(r, 10).value),
                    "veto_condition": _clean(ws.cell(r, 11).value),
                    "basis_nature": _clean(ws.cell(r, 12).value),
                    "policy_basis": _clean(ws.cell(r, 13).value),
                    "policy_original_text": orig_text,
                    "application_note": _clean(ws.cell(r, 15).value),
                    "sort_order": order,
                }
            )

    matrix_data: list[dict[str, Any]] = []
    if "事项类型适用矩阵" in wb.sheetnames:
        ws = wb["事项类型适用矩阵"]
        for r in range(5, ws.max_row + 1):
            ref = _clean(ws.cell(r, 1).value)
            if not ref or ref.startswith("附：") or ref.startswith("221") or ref.startswith("3号") or ref.startswith("24号") or ref.startswith("40号"):
                continue
            if re.match(r"^[A-F]\d+[a-z]?", ref):
                matrix_data.append(
                    {
                        "indicator_ref": ref,
                        "misconduct_basis": _clean(ws.cell(r, 2).value),
                        "dishonesty_basis": _clean(ws.cell(r, 3).value),
                        "conflict_rule": _clean(ws.cell(r, 4).value),
                    }
                )

    policies_data: list[dict[str, Any]] = []
    if "政策依据" in wb.sheetnames:
        ws = wb["政策依据"]
        for r in range(4, ws.max_row + 1):
            pid = _clean(ws.cell(r, 1).value)
            if not pid or not re.match(r"^P\d+$", pid):
                continue
            excerpts = policy_excerpts_by_pid.get(pid, [])
            policies_data.append(
                {
                    "policy_code": pid,
                    "title": _clean(ws.cell(r, 2).value),
                    "doc_no": _clean(ws.cell(r, 3).value),
                    "scope_label": _clean(ws.cell(r, 4).value),
                    "verified_date": _clean(ws.cell(r, 5).value),
                    "official_url": _clean(ws.cell(r, 6).value),
                    "related_indicators": _clean(ws.cell(r, 7).value),
                    "full_text": "\n\n".join(excerpts),
                    "pack_version": version_code,
                }
            )

    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM indicator_versions WHERE version_code = ?", (version_code,)
        ).fetchone()
        if existing:
            version_id = existing["id"]
            conn.execute("DELETE FROM indicators WHERE version_id = ?", (version_id,))
            conn.execute("DELETE FROM checkpoints WHERE version_id = ?", (version_id,))
            conn.execute("DELETE FROM matter_matrix WHERE version_id = ?", (version_id,))
            conn.execute("DELETE FROM policies WHERE version_id = ?", (version_id,))
            conn.execute(
                """UPDATE indicator_versions
                   SET title = ?, source_file = ?, total_indicators = ?, total_checkpoints = ?, is_active = 1
                   WHERE id = ?""",
                (title, excel_path.name, len(indicators_data), len(checkpoints_data), version_id),
            )
        else:
            conn.execute("UPDATE indicator_versions SET is_active = 0")
            cur = conn.execute(
                """INSERT INTO indicator_versions(version_code, title, source_file, total_indicators, total_checkpoints, is_active)
                   VALUES (?, ?, ?, ?, ?, 1)""",
                (version_code, title, excel_path.name, len(indicators_data), len(checkpoints_data)),
            )
            version_id = cur.lastrowid

        conn.executemany(
            """INSERT INTO indicators(
                   version_id, dim_code, dim_name, dim_desc, group_name,
                   indicator_code, indicator_name, perspective, requirement_type, sort_order
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    version_id,
                    x["dim_code"],
                    x["dim_name"],
                    x["dim_desc"],
                    x["group_name"],
                    x["indicator_code"],
                    x["indicator_name"],
                    x["perspective"],
                    x["requirement_type"],
                    x["sort_order"],
                )
                for x in indicators_data
            ],
        )

        conn.executemany(
            """INSERT INTO checkpoints(
                   version_id, indicator_code, dim_code, dim_name, checkpoint_code, checkpoint_name,
                   requirement_type, weight_ref, fulfill_condition, evidence_requirement,
                   applicable_condition, allow_na, judge_method, veto_type, veto_condition,
                   basis_nature, policy_basis, policy_original_text, application_note, sort_order
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    version_id,
                    x["indicator_code"],
                    x["dim_code"],
                    x["dim_name"],
                    x["checkpoint_code"],
                    x["checkpoint_name"],
                    x["requirement_type"],
                    x["weight_ref"],
                    x["fulfill_condition"],
                    x["evidence_requirement"],
                    x["applicable_condition"],
                    x["allow_na"],
                    x["judge_method"],
                    x["veto_type"],
                    x["veto_condition"],
                    x["basis_nature"],
                    x["policy_basis"],
                    x["policy_original_text"],
                    x["application_note"],
                    x["sort_order"],
                )
                for x in checkpoints_data
            ],
        )

        conn.executemany(
            """INSERT INTO matter_matrix(version_id, indicator_ref, misconduct_basis, dishonesty_basis, conflict_rule)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    version_id,
                    x["indicator_ref"],
                    x["misconduct_basis"],
                    x["dishonesty_basis"],
                    x["conflict_rule"],
                )
                for x in matrix_data
            ],
        )

        conn.executemany(
            """INSERT INTO policies(
                   version_id, policy_code, title, doc_no, scope_label,
                   verified_date, official_url, related_indicators, full_text, pack_version
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    version_id,
                    x["policy_code"],
                    x["title"],
                    x["doc_no"],
                    x["scope_label"],
                    x["verified_date"],
                    x["official_url"],
                    x["related_indicators"],
                    x["full_text"],
                    x["pack_version"],
                )
                for x in policies_data
            ],
        )

    return {
        "version_id": version_id,
        "version_code": version_code,
        "indicators": len(indicators_data),
        "checkpoints": len(checkpoints_data),
        "matrix_rows": len(matrix_data),
        "policies": len(policies_data),
    }
