#!/usr/bin/env python3
"""Canonical GitHub URLs and cached headless-browser validation results."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
STATUS_PATH = DATA / "github_link_status.json"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
GH_HOSTS = {"github.com", "www.github.com"}
GH_SKIP_OWNERS = {
    "features",
    "topics",
    "settings",
    "marketplace",
    "orgs",
    "login",
    "about",
    "pricing",
    "sponsors",
    "collections",
    "events",
    "explore",
    "notifications",
    "github",
    "security",
}


def canonical_github_url(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    if REPO_RE.match(text):
        owner, repo = text.split("/", 1)
        repo = repo.removesuffix(".git")
        if owner.lower() in GH_SKIP_OWNERS:
            return None
        if not REPO_RE.match(f"{owner}/{repo}"):
            return None
        return f"https://github.com/{owner}/{repo}"
    parsed = urlparse(text)
    host = parsed.netloc.lower()
    if host not in GH_HOSTS and "github.com" not in host:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    repo = repo.removesuffix(".git")
    if owner.lower() in GH_SKIP_OWNERS:
        return None
    if repo.lower() in {"blob", "tree", "issues", "pull", "wiki", "releases", "archive"}:
        return None
    if not REPO_RE.match(f"{owner}/{repo}"):
        return None
    return f"https://github.com/{owner}/{repo}"


def load_status() -> dict:
    if not STATUS_PATH.exists():
        return {"results": {}}
    try:
        payload = json.loads(STATUS_PATH.read_text())
    except json.JSONDecodeError:
        return {"results": {}}
    if not isinstance(payload, dict):
        return {"results": {}}
    payload.setdefault("results", {})
    return payload


def status_for(url: str | None, payload: dict | None = None) -> dict | None:
    canonical = canonical_github_url(url)
    if not canonical:
        return None
    results = (payload or load_status()).get("results") or {}
    record = results.get(canonical) or results.get(canonical.lower())
    if record:
        return record
    wanted = canonical.lower()
    for key, value in results.items():
        if str(key).lower() == wanted:
            return value
        final = canonical_github_url((value or {}).get("final_url"))
        if final and final.lower() == wanted:
            return value
    return None


def live_github_url(url: str | None, payload: dict | None = None) -> str | None:
    canonical = canonical_github_url(url)
    if not canonical:
        return None
    record = status_for(canonical, payload)
    if not record or record.get("status") != "live":
        return None
    return canonical_github_url(record.get("final_url")) or canonical


def is_github_live(url: str | None, payload: dict | None = None) -> bool:
    return live_github_url(url, payload) is not None
