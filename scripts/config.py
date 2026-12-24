"""Shared configuration & .env loader for botw-one-line pipeline."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
MODELS_OUT_DIR = DATA_DIR / "extracted_models"
BUILD_DIR = PROJECT_ROOT / "build"
RENDERS_DIR = PROJECT_ROOT / "renders"

def load_dotenv(env_path: Path | None = None) -> None:
    """Minimal zero-dependency .env loader (does not overwrite existing env vars)."""
    p = env_path or (PROJECT_ROOT / ".env")
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v

def require_env(name: str, hint: str = "") -> str:
    load_dotenv()
    val = os.environ.get(name, "").strip()
    if not val:
        msg = f"Missing required environment variable: {name}"
        if hint:
            msg += f" ({hint})"
        raise SystemExit(msg)
    return val

def get_env(name: str, default: str = "") -> str:
    load_dotenv()
    return os.environ.get(name, default).strip() or default

def ensure_dirs() -> None:
    for d in (DATA_DIR, MODELS_OUT_DIR, BUILD_DIR, RENDERS_DIR):
        d.mkdir(parents=True, exist_ok=True)
