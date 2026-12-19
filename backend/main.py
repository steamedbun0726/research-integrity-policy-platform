from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import PROJECT_ROOT
from routers import auth, detections, documents, indicators, models, moe, university_ops
from services.bootstrap import bootstrap_system


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap_system()
    yield


app = FastAPI(
    title="高校科研诚信与学风建设制度管理平台（工作助手系统）",
    version="2.0.0",
    description="去评分化制度管理平台：真实 V6.1 指标体系 + 多模型同规则并行检测 + 仲裁分歧留痕 + 报告审核定稿 + Word/PDF 双格式导出",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(indicators.router)
app.include_router(documents.router)
app.include_router(models.router)
app.include_router(detections.router)
app.include_router(university_ops.router)
app.include_router(moe.router)


@app.get("/api/health")
def health():
    return {"ok": True, "service": "kycx-platform", "version": "2.0.0"}


# Serve built frontend static files when present
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return {"detail": "Not Found"}
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
