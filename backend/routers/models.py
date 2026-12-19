import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from database import db_session, row_to_dict, rows_to_dicts
from services.llm_client import test_model_connection
from services.security import get_current_user, is_moe_user

router = APIRouter(prefix="/api/models", tags=["models"])


class ModelConfigCreate(BaseModel):
    name: str
    provider: str = "openai-compatible"
    base_url: str
    api_key: str
    model_id: str
    role_hint: str = "any"
    temperature: float = 0.1
    max_tokens: int = 2048
    max_concurrency: int = 4
    context_limit_chars: int = 60000
    verify_ssl: int = 1
    bypass_proxy: int = 0
    extra_params_json: str = "{}"
    is_fallback: int = 0
    is_active: int = 1


class ModelConfigUpdate(BaseModel):
    name: str | None = None
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model_id: str | None = None
    role_hint: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    max_concurrency: int | None = None
    context_limit_chars: int | None = None
    verify_ssl: int | None = None
    bypass_proxy: int | None = None
    extra_params_json: str | None = None
    is_fallback: int | None = None
    is_active: int | None = None


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 8:
        return "****"
    return f"{k[:4]}****{k[-4:]}"


def _serialize_model(row: dict, user: dict) -> dict:
    item = dict(row)
    item["api_key_masked"] = _mask_key(item.get("api_key", ""))
    item.pop("api_key", None)
    # Determine whether current user can edit/delete this model
    if is_moe_user(user):
        item["can_edit"] = True
    else:
        item["can_edit"] = (
            user.get("role") == "uni_specialist"
            and item.get("scope") == "university"
            and item.get("university_id") == user.get("university_id")
        )
    return item


@router.get("")
def list_models(user: dict = Depends(get_current_user)):
    """Return global/fallback models + current university's private models (strict Key tenant isolation)."""
    with db_session() as conn:
        if is_moe_user(user):
            rows = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM model_configs WHERE scope = 'global' OR university_id IS NULL ORDER BY is_fallback DESC, is_active DESC, id ASC"
                ).fetchall()
            )
        else:
            rows = rows_to_dicts(
                conn.execute(
                    """SELECT * FROM model_configs
                       WHERE scope = 'global' OR university_id = ?
                       ORDER BY CASE WHEN scope = 'university' THEN 0 ELSE 1 END, is_fallback DESC, is_active DESC, id ASC""",
                    (user.get("university_id"),),
                ).fetchall()
            )
    return {"models": [_serialize_model(r, user) for r in rows]}


@router.post("")
def create_model(body: ModelConfigCreate, user: dict = Depends(get_current_user)):
    if user.get("role") in ("uni_leader", "dept_liaison"):
        raise HTTPException(status_code=403, detail="当前角色无权添加大模型配置")
    try:
        json.loads(body.extra_params_json or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="扩展参数必须是合法的 JSON 字符串")

    scope = "global" if is_moe_user(user) else "university"
    uni_id = None if scope == "global" else user.get("university_id")
    is_fb = 1 if (body.is_fallback and scope == "global") else 0

    with db_session() as conn:
        if is_fb:
            conn.execute("UPDATE model_configs SET is_fallback = 0 WHERE scope = 'global'")
        cur = conn.execute(
            """INSERT INTO model_configs(
                   name, provider, base_url, api_key, model_id, role_hint,
                   temperature, max_tokens, max_concurrency, context_limit_chars,
                   verify_ssl, bypass_proxy, extra_params_json, is_fallback, scope, university_id, is_active
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                body.name.strip(),
                body.provider.strip(),
                body.base_url.strip(),
                body.api_key.strip(),
                body.model_id.strip(),
                body.role_hint,
                body.temperature,
                body.max_tokens,
                max(1, min(16, body.max_concurrency)),
                body.context_limit_chars,
                1 if body.verify_ssl else 0,
                1 if body.bypass_proxy else 0,
                body.extra_params_json or "{}",
                is_fb,
                scope,
                uni_id,
                1 if body.is_active else 0,
            ),
        )
        mid = cur.lastrowid
        row = row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (mid,)).fetchone())
    return {"ok": True, "model": _serialize_model(row, user)}


def _assert_can_modify_model(row: dict | None, user: dict) -> dict:
    if not row:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    if is_moe_user(user):
        return row
    if user.get("role") == "uni_specialist" and row.get("scope") == "university" and row.get("university_id") == user.get("university_id"):
        return row
    raise HTTPException(status_code=403, detail="无权修改或删除平台公共兜底模型或其他高校私有模型")


@router.patch("/{model_config_id}")
def update_model(model_config_id: int, body: ModelConfigUpdate, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        existing = row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (model_config_id,)).fetchone())
        _assert_can_modify_model(existing, user)

        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if "api_key" in updates and not str(updates["api_key"]).strip():
            updates.pop("api_key")
        if "extra_params_json" in updates:
            try:
                json.loads(updates["extra_params_json"] or "{}")
            except Exception:
                raise HTTPException(status_code=400, detail="扩展参数必须是合法的 JSON 字符串")
        if not is_moe_user(user):
            updates.pop("is_fallback", None)
        if not updates:
            return {"ok": True, "model": _serialize_model(existing, user)}
        if "base_url" in updates and str(updates["base_url"]).strip().startswith(("http://", "https://")) and "is_active" not in updates:
            updates["is_active"] = 1

        if updates.get("is_fallback"):
            conn.execute("UPDATE model_configs SET is_fallback = 0 WHERE scope = 'global'")
        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE model_configs SET {set_sql} WHERE id = ?", [*updates.values(), model_config_id])
        row = row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (model_config_id,)).fetchone())
    return {"ok": True, "model": _serialize_model(row, user)}


@router.delete("/{model_config_id}")
def delete_model(model_config_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        existing = row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (model_config_id,)).fetchone())
        _assert_can_modify_model(existing, user)
        conn.execute("DELETE FROM model_configs WHERE id = ?", (model_config_id,))
    return {"ok": True}


@router.post("/{model_config_id}/test")
async def test_model(model_config_id: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM model_configs WHERE id = ?", (model_config_id,)).fetchone())
    if not row:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    if not is_moe_user(user) and row.get("scope") == "university" and row.get("university_id") != user.get("university_id"):
        raise HTTPException(status_code=403, detail="无权测试其他高校的私有模型")
    extra_params = {}
    try:
        extra_params = json.loads(row.get("extra_params_json") or "{}")
    except Exception:
        pass
    try:
        res = await test_model_connection(
            row["base_url"],
            row["api_key"],
            row["model_id"],
            verify_ssl=bool(row.get("verify_ssl", 1)),
            bypass_proxy=bool(row.get("bypass_proxy", 0)),
            extra_params=extra_params,
        )
        served_note = f" | /v1/models={','.join(res['served_models'])}" if res.get("served_models") else ""
        status_txt = f"连通正常 ({res['latency_ms']}ms){served_note}"
        with db_session() as conn:
            conn.execute(
                "UPDATE model_configs SET is_active = 1, last_test_status = '正常', last_test_msg = ? WHERE id = ?",
                (status_txt, model_config_id),
            )
        return {"ok": True, **res}
    except Exception as exc:
        err = str(exc)[:300]
        with db_session() as conn:
            conn.execute(
                "UPDATE model_configs SET last_test_status = '失败', last_test_msg = ? WHERE id = ?",
                (err, model_config_id),
            )
        return {"ok": False, "error": err}
