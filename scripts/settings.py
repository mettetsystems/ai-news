#!/usr/bin/env python3
"""Persist local site settings such as the clone directory."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
SETTINGS_PATH = ROOT / "data" / "settings.json"
DEFAULT_CLONE_DIR = ROOT / "downloads"


def _read_file() -> dict:
    if not SETTINGS_PATH.exists():
        return {}
    try:
        data = json.loads(SETTINGS_PATH.read_text())
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def normalize_clone_dir(value: str | None) -> Path:
    raw = (value or "").strip() or str(DEFAULT_CLONE_DIR)
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ValueError("clone directory must be an absolute path")
    resolved = path.resolve()
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"{resolved} is not a directory")
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def load_settings() -> dict:
    stored = _read_file()
    clone_dir = stored.get("clone_dir") or str(DEFAULT_CLONE_DIR)
    try:
        clone_path = normalize_clone_dir(clone_dir)
    except Exception:
        clone_path = normalize_clone_dir(str(DEFAULT_CLONE_DIR))
    return {"clone_dir": str(clone_path)}


def save_settings(clone_dir: str | None = None) -> dict:
    stored = _read_file()
    if clone_dir is not None:
        stored["clone_dir"] = str(normalize_clone_dir(clone_dir))
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(stored, indent=2) + "\n")
    return load_settings()


def clone_dir() -> Path:
    return Path(load_settings()["clone_dir"])
