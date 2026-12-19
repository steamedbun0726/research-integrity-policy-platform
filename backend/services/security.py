import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Any

from fastapi import Header, HTTPException, Query

from database import db_session, row_to_dict

DEFAULT_INITIAL_PASSWORD = "Kycx@2026"
SESSION_TTL_DAYS = 7


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected = parts
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(dk, expected)


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now() + timedelta(days=SESSION_TTL_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        conn.execute("INSERT INTO user_sessions(token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, expires))
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, user_id))
    return token


def revoke_session(token: str) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))


def resolve_user_by_token(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        row = conn.execute(
            """SELECT us.id, us.username, us.display_name, us.role, us.university_id,
                      us.department, us.email, us.phone, us.status, us.last_login_at,
                      u.name AS university_name, u.short_name AS university_short_name, u.code AS university_code,
                      s.expires_at
               FROM user_sessions s
               JOIN users us ON us.id = s.user_id
               LEFT JOIN universities u ON u.id = us.university_id
               WHERE s.token = ?""",
            (token,),
        ).fetchone()
    if not row:
        return None
    user = dict(row)
    if user["expires_at"] < now or user["status"] != "正常":
        return None
    user.pop("expires_at", None)
    return user


def _extract_token(authorization: str | None, query_token: str | None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    if query_token:
        return query_token.strip()
    return ""


def get_current_user(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> dict[str, Any]:
    raw_token = _extract_token(authorization, token)
    user = resolve_user_by_token(raw_token)
    if not user:
        raise HTTPException(status_code=401, detail="登录已失效或未登录，请先登录账号")
    return user


def is_moe_user(user: dict[str, Any]) -> bool:
    return user.get("role") in ("moe_officer", "sys_admin")


def require_moe(user: dict[str, Any]) -> None:
    if not is_moe_user(user):
        raise HTTPException(status_code=403, detail="仅教育部监管干部或系统管理员可执行此操作")


def require_admin(user: dict[str, Any]) -> None:
    if user.get("role") != "sys_admin":
        raise HTTPException(status_code=403, detail="仅系统管理员可执行此操作")


def assert_university_access(user: dict[str, Any], university_id: int, write: bool = False, allow_leader_annotation: bool = False) -> None:
    """Enforce strict multi-tenant university isolation & role write permissions."""
    role = user.get("role")
    if role in ("moe_officer", "sys_admin"):
        return
    if user.get("university_id") != university_id:
        raise HTTPException(status_code=403, detail="无权访问其他高校的数据（租户严格隔离）")
    if write and role == "uni_leader" and not allow_leader_annotation:
        raise HTTPException(status_code=403, detail="分管校领导为只读权限，仅支持在线批示")
