import shutil
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from config import UPLOAD_DIR, ensure_dirs
from database import db_session, row_to_dict, rows_to_dicts
from services.excel_importer import import_indicator_excel
from services.security import get_current_user, require_moe

router = APIRouter(prefix="/api/indicators", tags=["indicators"], dependencies=[Depends(get_current_user)])


@router.get("/versions")
def list_versions():
    with db_session() as conn:
        rows = rows_to_dicts(conn.execute("SELECT * FROM indicator_versions ORDER BY is_active DESC, id DESC").fetchall())
    return {"versions": rows}


@router.get("/active")
def get_active_indicator_system(version_id: int | None = None, dim_code: str | None = None, requirement_type: str | None = None, q: str | None = None):
    with db_session() as conn:
        if version_id:
            ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE id = ?", (version_id,)).fetchone())
        else:
            ver = row_to_dict(conn.execute("SELECT * FROM indicator_versions WHERE is_active = 1 ORDER BY id DESC LIMIT 1").fetchone())
        if not ver:
            raise HTTPException(status_code=404, detail="尚未导入任何指标体系版本")

        vid = ver["id"]
        indicators = rows_to_dicts(
            conn.execute("SELECT * FROM indicators WHERE version_id = ? ORDER BY sort_order", (vid,)).fetchall()
        )

        cp_sql = "SELECT * FROM checkpoints WHERE version_id = ?"
        params: list = [vid]
        if dim_code:
            cp_sql += " AND dim_code = ?"
            params.append(dim_code)
        if requirement_type:
            cp_sql += " AND requirement_type = ?"
            params.append(requirement_type)
        if q:
            cp_sql += " AND (checkpoint_code LIKE ? OR checkpoint_name LIKE ? OR fulfill_condition LIKE ? OR policy_basis LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like])
        cp_sql += " ORDER BY sort_order"
        checkpoints = rows_to_dicts(conn.execute(cp_sql, params).fetchall())

        matrix = rows_to_dicts(conn.execute("SELECT * FROM matter_matrix WHERE version_id = ? ORDER BY id", (vid,)).fetchall())
        policies = rows_to_dicts(conn.execute("SELECT * FROM policies WHERE version_id = ? ORDER BY policy_code", (vid,)).fetchall())

        # Dimension counts from full version
        dim_stats = rows_to_dicts(
            conn.execute(
                """SELECT dim_code, dim_name, COUNT(*) AS checkpoint_count,
                          SUM(CASE WHEN requirement_type IN ('必须落实','明令禁止') THEN 1 ELSE 0 END) AS rigid_count
                   FROM checkpoints WHERE version_id = ? GROUP BY dim_code, dim_name ORDER BY dim_code""",
                (vid,),
            ).fetchall()
        )

    return {
        "version": ver,
        "dimensions": dim_stats,
        "indicators": indicators,
        "checkpoints": checkpoints,
        "matter_matrix": matrix,
        "policies": policies,
    }


@router.post("/versions/upload")
async def upload_indicator_excel(
    file: UploadFile = File(...),
    version_code: str = Form(...),
    title: str = Form(""),
    user: dict = Depends(get_current_user),
):
    require_moe(user)
    ensure_dirs()
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="仅支持上传 .xlsx 格式指标表")
    dest = UPLOAD_DIR / f"indicator_{version_code}_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = import_indicator_excel(dest, version_code=version_code.strip(), title=title.strip() or None)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"解析指标表失败：{exc}")
    return {"ok": True, **result}
