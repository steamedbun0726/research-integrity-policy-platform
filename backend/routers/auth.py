import io
import openpyxl
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel

from database import db_session, row_to_dict, rows_to_dicts
from services.security import (
    DEFAULT_INITIAL_PASSWORD,
    create_session,
    get_current_user,
    hash_password,
    is_moe_user,
    require_moe,
    revoke_session,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UniversityCreate(BaseModel):
    name: str
    short_name: str
    code: str
    region: str = ""
    level: str = "普通本科高校"
    contact_name: str = ""
    contact_email: str = ""


class UserCreate(BaseModel):
    username: str
    display_name: str
    role: str
    university_id: int | None = None
    department: str = ""
    email: str = ""
    phone: str = ""
    password: str = DEFAULT_INITIAL_PASSWORD


@router.get("/demo-accounts")
def list_demo_accounts():
    """Public helper for login screen quick-fill during pilot/testing (returns usernames & roles only, never hashes)."""
    with db_session() as conn:
        unis = rows_to_dicts(
            conn.execute(
                """SELECT u.id, u.name, u.short_name, u.code, u.region,
                          (SELECT COUNT(*) FROM documents d WHERE d.university_id = u.id) AS doc_count
                   FROM universities u WHERE u.status = '正常' ORDER BY u.id"""
            ).fetchall()
        )
        users = rows_to_dicts(
            conn.execute(
                """SELECT us.username, us.display_name, us.role, us.university_id, u.short_name AS university_short_name
                   FROM users us LEFT JOIN universities u ON u.id = us.university_id
                   WHERE us.status = '正常' ORDER BY us.id"""
            ).fetchall()
        )
    return {"universities": unis, "users": users, "initial_password_hint": DEFAULT_INITIAL_PASSWORD}


@router.post("/login")
def login(body: LoginRequest):
    uname = body.username.strip()
    if not uname or not body.password:
        raise HTTPException(status_code=400, detail="请输入用户名和密码")
    with db_session() as conn:
        user = row_to_dict(
            conn.execute(
                """SELECT us.*, u.name AS university_name, u.short_name AS university_short_name, u.code AS university_code
                   FROM users us
                   LEFT JOIN universities u ON u.id = us.university_id
                   WHERE us.username = ?""",
                (uname,),
            ).fetchone()
        )
    if not user or not verify_password(body.password, user.get("password_hash") or ""):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if user["status"] != "正常":
        raise HTTPException(status_code=403, detail="该账号已被停用，请联系管理员")

    token = create_session(user["id"])
    user.pop("password_hash", None)
    return {"ok": True, "token": token, "user": user}


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        revoke_session(authorization[7:].strip())
    return {"ok": True}


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)):
    return {"user": user}


@router.post("/change-password")
def change_password(body: ChangePasswordRequest, user: dict = Depends(get_current_user)):
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="新密码长度不能少于 6 位")
    with db_session() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_password(body.old_password, row["password_hash"] or ""):
            raise HTTPException(status_code=400, detail="原密码不正确")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(body.new_password), user["id"]))
    return {"ok": True}


@router.get("/context")
def get_portal_context(q: str = "", region: str = "", user: dict = Depends(get_current_user)):
    """Return authorized universities list (MOE sees all; university user sees only their own university)."""
    with db_session() as conn:
        if is_moe_user(user):
            sql = """SELECT u.*,
                            (SELECT COUNT(*) FROM documents d WHERE d.university_id = u.id) AS doc_count,
                            (SELECT COUNT(*) FROM documents d WHERE d.university_id = u.id AND d.effective_status = '现行有效') AS active_doc_count,
                            (SELECT COUNT(*) FROM detection_runs r WHERE r.university_id = u.id) AS run_count
                     FROM universities u WHERE 1=1"""
            params: list = []
            if q:
                sql += " AND (u.name LIKE ? OR u.short_name LIKE ? OR u.code LIKE ?)"
                like = f"%{q}%"
                params.extend([like, like, like])
            if region:
                sql += " AND u.region LIKE ?"
                params.append(f"%{region}%")
            sql += " ORDER BY u.id"
            unis = rows_to_dicts(conn.execute(sql, params).fetchall())
        else:
            unis = rows_to_dicts(
                conn.execute(
                    """SELECT u.*,
                              (SELECT COUNT(*) FROM documents d WHERE d.university_id = u.id) AS doc_count,
                              (SELECT COUNT(*) FROM documents d WHERE d.university_id = u.id AND d.effective_status = '现行有效') AS active_doc_count,
                              (SELECT COUNT(*) FROM detection_runs r WHERE r.university_id = u.id) AS run_count
                       FROM universities u WHERE u.id = ?""",
                    (user.get("university_id"),),
                ).fetchall()
            )
    return {"universities": unis, "current_user": user}


def _create_university_with_accounts(conn, name: str, short_name: str, code: str, region: str = "", level: str = "普通本科高校", contact_name: str = "", contact_email: str = "") -> int:
    code_u = code.strip().upper()
    cur = conn.execute(
        """INSERT INTO universities(name, short_name, code, region, level, status, contact_name, contact_email)
           VALUES (?, ?, ?, ?, ?, '正常', ?, ?)""",
        (name.strip(), short_name.strip(), code_u, region.strip(), level.strip(), contact_name.strip(), contact_email.strip()),
    )
    uni_id = cur.lastrowid
    code_l = code_u.lower()
    pw_hash = hash_password(DEFAULT_INITIAL_PASSWORD)
    for uname, dname, role, dept in [
        (f"{code_l}_specialist", f"{short_name.strip()}·诚信专员", "uni_specialist", "科研院诚信办"),
        (f"{code_l}_liaison", f"{short_name.strip()}·院系联络员", "dept_liaison", "二级院系"),
        (f"{code_l}_leader", f"{short_name.strip()}·分管校领导", "uni_leader", "校领导班子"),
    ]:
        conn.execute(
            """INSERT OR IGNORE INTO users(username, display_name, role, university_id, department, email, password_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uname, dname, role, uni_id, dept, contact_email or f"{uname}@{code_l}.edu.cn", pw_hash),
        )
    return uni_id


@router.post("/universities")
def create_university(body: UniversityCreate, user: dict = Depends(get_current_user)):
    require_moe(user)
    with db_session() as conn:
        exists = conn.execute(
            "SELECT id FROM universities WHERE name = ? OR code = ?", (body.name.strip(), body.code.strip().upper())
        ).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="高校名称或英文代码已存在")
        uni_id = _create_university_with_accounts(
            conn, body.name, body.short_name, body.code, body.region, body.level, body.contact_name, body.contact_email
        )
        uni = row_to_dict(conn.execute("SELECT * FROM universities WHERE id = ?", (uni_id,)).fetchone())
    return uni


@router.post("/universities/import-excel")
async def batch_import_universities_excel(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    """Batch import multiple universities from an Excel (.xlsx) sheet: columns [高校全称, 简称, 英文代码, 省市, 层次, 联系人, 邮箱]."""
    require_moe(user)
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="请上传 .xlsx 格式高校台账表")
    raw = await file.read()
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    ws = wb.active
    created, skipped = 0, 0
    with db_session() as conn:
        for r in range(2, ws.max_row + 1):
            name = str(ws.cell(r, 1).value or "").strip()
            short_name = str(ws.cell(r, 2).value or name).strip()
            code = str(ws.cell(r, 3).value or "").strip().upper()
            region = str(ws.cell(r, 4).value or "").strip()
            level = str(ws.cell(r, 5).value or "普通本科高校").strip()
            contact = str(ws.cell(r, 6).value or "").strip()
            email = str(ws.cell(r, 7).value or "").strip()
            if not name or not code:
                continue
            exists = conn.execute("SELECT id FROM universities WHERE name = ? OR code = ?", (name, code)).fetchone()
            if exists:
                skipped += 1
                continue
            _create_university_with_accounts(conn, name, short_name, code, region, level, contact, email)
            created += 1
    return {"ok": True, "created": created, "skipped": skipped, "initial_password": DEFAULT_INITIAL_PASSWORD}


@router.patch("/universities/{uni_id}/status")
def toggle_university_status(uni_id: int, status: str, user: dict = Depends(get_current_user)):
    require_moe(user)
    if status not in ("正常", "停用"):
        raise HTTPException(status_code=400, detail="状态仅支持：正常 / 停用")
    with db_session() as conn:
        conn.execute("UPDATE universities SET status = ? WHERE id = ?", (status, uni_id))
    return {"ok": True, "status": status}


# ==================== 账号管理（多校 + 教育部） ====================
@router.get("/users")
def list_users(university_id: int | None = None, q: str = "", user: dict = Depends(get_current_user)):
    if not is_moe_user(user) and user.get("role") != "uni_specialist":
        raise HTTPException(status_code=403, detail="无权查看账号列表")

    sql = """SELECT us.id, us.username, us.display_name, us.role, us.university_id,
                    us.department, us.email, us.phone, us.status, us.last_login_at, us.created_at,
                    u.name AS university_name, u.short_name AS university_short_name
             FROM users us
             LEFT JOIN universities u ON u.id = us.university_id
             WHERE 1=1"""
    params: list = []
    if is_moe_user(user):
        if university_id is not None:
            sql += " AND us.university_id = ?"
            params.append(university_id)
    else:
        sql += " AND us.university_id = ?"
        params.append(user.get("university_id"))
    if q:
        sql += " AND (us.username LIKE ? OR us.display_name LIKE ? OR us.department LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])
    sql += " ORDER BY us.id DESC"

    with db_session() as conn:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    return {"users": rows}


@router.post("/users")
def create_user(body: UserCreate, user: dict = Depends(get_current_user)):
    valid_roles = ("uni_specialist", "dept_liaison", "uni_leader", "moe_officer", "sys_admin")
    if body.role not in valid_roles:
        raise HTTPException(status_code=400, detail=f"无效角色，仅支持 {valid_roles}")

    target_uni_id = body.university_id
    if is_moe_user(user):
        if body.role in ("uni_specialist", "dept_liaison", "uni_leader") and not target_uni_id:
            raise HTTPException(status_code=400, detail="高校角色账号必须绑定所属高校")
        if body.role in ("moe_officer", "sys_admin"):
            target_uni_id = None
    elif user.get("role") == "uni_specialist":
        if body.role not in ("uni_specialist", "dept_liaison", "uni_leader"):
            raise HTTPException(status_code=403, detail="高校专员仅可创建本校校内角色账号")
        target_uni_id = user.get("university_id")
    else:
        raise HTTPException(status_code=403, detail="无权创建账号")

    raw_pw = body.password.strip() or DEFAULT_INITIAL_PASSWORD
    with db_session() as conn:
        try:
            cur = conn.execute(
                """INSERT INTO users(username, display_name, role, university_id, department, email, phone, password_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (body.username.strip(), body.display_name.strip(), body.role, target_uni_id, body.department.strip(), body.email.strip(), body.phone.strip(), hash_password(raw_pw)),
            )
            uid = cur.lastrowid
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"创建账号失败（用户名可能重复）：{e}")
        created = row_to_dict(
            conn.execute(
                "SELECT id, username, display_name, role, university_id, department, email, phone, status FROM users WHERE id = ?",
                (uid,),
            ).fetchone()
        )
    return {"ok": True, "user": created}


@router.patch("/users/{uid}/status")
def toggle_user_status(uid: int, status: str, user: dict = Depends(get_current_user)):
    if status not in ("正常", "停用"):
        raise HTTPException(status_code=400, detail="状态仅支持：正常 / 停用")
    if uid == user["id"]:
        raise HTTPException(status_code=400, detail="不能停用当前登录账号")
    with db_session() as conn:
        target = row_to_dict(conn.execute("SELECT id, university_id FROM users WHERE id = ?", (uid,)).fetchone())
        if not target:
            raise HTTPException(status_code=404, detail="账号不存在")
        if not is_moe_user(user):
            if user.get("role") != "uni_specialist" or target["university_id"] != user.get("university_id"):
                raise HTTPException(status_code=403, detail="无权操作其他租户账号")
        conn.execute("UPDATE users SET status = ? WHERE id = ?", (status, uid))
        if status == "停用":
            conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (uid,))
    return {"ok": True}


@router.post("/users/{uid}/reset-password")
def reset_user_password(uid: int, new_password: str = DEFAULT_INITIAL_PASSWORD, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        target = row_to_dict(conn.execute("SELECT id, university_id FROM users WHERE id = ?", (uid,)).fetchone())
        if not target:
            raise HTTPException(status_code=404, detail="账号不存在")
        if not is_moe_user(user):
            if user.get("role") != "uni_specialist" or target["university_id"] != user.get("university_id"):
                raise HTTPException(status_code=403, detail="无权重置其他租户账号密码")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), uid))
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (uid,))
    return {"ok": True, "reset_to": new_password}
