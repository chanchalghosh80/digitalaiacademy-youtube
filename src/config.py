"""Configuration and workspace path management."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def now_ist() -> datetime:
    """Return current datetime in Indian Standard Time (UTC+05:30)."""
    return datetime.now(IST)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.yaml"
QUEUE_DIR = ROOT_DIR / "queue"
OUTPUT_DIR = ROOT_DIR / "output"
CREDENTIALS_DIR = ROOT_DIR / "credentials"

QUEUE_STAGES = ("ideas", "drafts", "ready", "published")


def load_config() -> dict[str, Any]:
    """Load config.yaml and .env variables."""
    load_dotenv(ROOT_DIR / ".env")
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    ensure_directories()
    return cfg


def ensure_directories() -> None:
    """Create required project directories if missing."""
    for stage in QUEUE_STAGES:
        (QUEUE_DIR / stage).mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)


def get_env(name: str, default: str = "") -> str:
    """Read an environment variable safely."""
    return os.getenv(name, default).strip()


def slugify(text: str, max_len: int = 56) -> str:
    """Convert text into a clean filesystem-safe slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    if not cleaned:
        cleaned = "video"
    return cleaned[:max_len].strip("-")


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert #RRGGBB string to an RGB tuple."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def resolve_font(cfg: dict[str, Any], bold: bool = True) -> str:
    """Return an existing font file path for Pillow rendering."""
    theme = cfg.get("theme", {})
    candidates = [
        theme.get("font_bold" if bold else "font_regular", ""),
        theme.get("font_fallback", ""),
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return ""
