#!/usr/bin/env python3
"""Load and store local GitHub and Hugging Face tokens."""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
TOKEN_PATH = ROOT / "data" / "tokens.json"


def _read_file() -> dict:
    if not TOKEN_PATH.exists():
        return {}
    try:
        data = json.loads(TOKEN_PATH.read_text())
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def load_tokens() -> dict:
    stored = _read_file()
    github = (stored.get("github_token") or os.environ.get("GITHUB_TOKEN") or "").strip()
    huggingface = (
        stored.get("huggingface_token")
        or os.environ.get("HF_TOKEN")
        or os.environ.get("HUGGING_FACE_HUB_TOKEN")
        or ""
    ).strip()
    return {"github_token": github, "huggingface_token": huggingface}


def token_status() -> dict:
    tokens = load_tokens()
    stored = _read_file()
    return {
        "github": bool(tokens["github_token"]),
        "huggingface": bool(tokens["huggingface_token"]),
        "github_saved": bool((stored.get("github_token") or "").strip()),
        "huggingface_saved": bool((stored.get("huggingface_token") or "").strip()),
        "path": str(TOKEN_PATH),
    }


def save_tokens(
    github_token: str | None = None,
    huggingface_token: str | None = None,
    clear_github: bool = False,
    clear_huggingface: bool = False,
) -> dict:
    stored = _read_file()
    if clear_github:
        stored.pop("github_token", None)
    elif github_token is not None and github_token.strip():
        stored["github_token"] = github_token.strip()
    if clear_huggingface:
        stored.pop("huggingface_token", None)
    elif huggingface_token is not None and huggingface_token.strip():
        stored["huggingface_token"] = huggingface_token.strip()

    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps(stored, indent=2) + "\n")
    TOKEN_PATH.chmod(0o600)
    return token_status()


def auth_headers(url: str) -> dict:
    tokens = load_tokens()
    headers: dict[str, str] = {}
    host = url.lower()
    if "api.github.com" in host or "github.com" in host or "githubusercontent.com" in host:
        if tokens["github_token"]:
            headers["Authorization"] = f"Bearer {tokens['github_token']}"
    if "huggingface.co" in host or "hf.co" in host:
        if tokens["huggingface_token"]:
            headers["Authorization"] = f"Bearer {tokens['huggingface_token']}"
    return headers
