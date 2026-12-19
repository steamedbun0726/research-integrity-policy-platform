import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
EVIDENCE_DIR = DATA_DIR / "evidence"
DB_PATH = DATA_DIR / "kycx.db"

# Read-only source paths: check project-local assets/ first (for Linux server deploy), then parent workspace
WORKSPACE_ROOT = PROJECT_ROOT.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
SOURCE_EXCEL_PATH = (
    ASSETS_DIR / "检测指标表（V6.1）最终修订版.xlsx"
    if (ASSETS_DIR / "检测指标表（V6.1）最终修订版.xlsx").exists()
    else WORKSPACE_ROOT / "检测指标表（V6.1）最终修订版.xlsx"
)
SOURCE_DOCS_ROOT = (
    ASSETS_DIR / "各高校相关文件库"
    if (ASSETS_DIR / "各高校相关文件库").exists()
    else WORKSPACE_ROOT / "各高校相关文件库"
)

# Browser executables for high-fidelity HTML -> PDF printing (Windows & Linux)
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
]


def ensure_dirs() -> None:
    for d in (DATA_DIR, UPLOAD_DIR, EXPORT_DIR, EVIDENCE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def find_browser_binary() -> str | None:
    for candidate in EDGE_CANDIDATES:
        if os.path.exists(candidate):
            return candidate
    return None
