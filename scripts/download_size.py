#!/usr/bin/env python3
"""Estimate download sizes so the queue can run smaller jobs first."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from clone_repo import (
    github_zip_url,
    huggingface_zip_url,
    staging_dir,
    zip_destination,
    zip_part_path,
)
from tokens import auth_headers

UA = {"User-Agent": "ai-news-site/1.0"}
CACHE_TTL = 30 * 60
_CACHE: dict[str, tuple[float, int | None]] = {}


def _cached(key: str) -> int | None | object:
    row = _CACHE.get(key)
    if not row:
        return _MISSING
    stamped, value = row
    if time.time() - stamped > CACHE_TTL:
        return _MISSING
    return value


_MISSING = object()


def _store(key: str, value: int | None) -> int | None:
    _CACHE[key] = (time.time(), value)
    return value


def _header_size(headers) -> int | None:
    content_range = headers.get("Content-Range") or ""
    if "/" in content_range:
        total = content_range.rsplit("/", 1)[-1].strip()
        if total.isdigit():
            size = int(total)
            if size > 0:
                return size
    length = headers.get("Content-Length")
    if length:
        try:
            size = int(length)
            if size > 0:
                return size
        except ValueError:
            pass
    return None


def probe_url_size(url: str | None) -> int | None:
    if not url:
        return None
    cached = _cached(url)
    if cached is not _MISSING:
        return cached  # type: ignore[return-value]
    headers = {**UA, **auth_headers(url)}
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        try:
            req = urllib.request.Request(url, headers={**headers, **extra}, method=method)
            with urllib.request.urlopen(req, timeout=20) as resp:
                size = _header_size(resp.headers)
                if size:
                    return _store(url, size)
        except urllib.error.HTTPError as exc:
            size = _header_size(exc.headers or {})
            if size:
                return _store(url, size)
        except Exception:
            continue
    return _store(url, None)


def _fetch_json(url: str):
    req = urllib.request.Request(url, headers={**UA, "Accept": "application/json", **auth_headers(url)})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def huggingface_repo_size(repo: str) -> int | None:
    key = f"hf:{repo}"
    cached = _cached(key)
    if cached is not _MISSING:
        return cached  # type: ignore[return-value]
    try:
        meta = _fetch_json(f"https://huggingface.co/api/models/{repo}?blobs=true")
    except Exception:
        return _store(key, None)
    total = 0
    found = False
    for row in meta.get("siblings") or []:
        size = row.get("size")
        if isinstance(size, int) and size > 0:
            total += size
            found = True
    if found:
        return _store(key, total)
    used = meta.get("usedStorage")
    if isinstance(used, int) and used > 0:
        return _store(key, used)
    return _store(key, None)


def github_repo_size(repo: str) -> int | None:
    key = f"gh:{repo}"
    cached = _cached(key)
    if cached is not _MISSING:
        return cached  # type: ignore[return-value]
    try:
        meta = _fetch_json(f"https://api.github.com/repos/{repo}")
    except Exception:
        return _store(key, None)
    size_kb = meta.get("size")
    if isinstance(size_kb, int) and size_kb > 0:
        return _store(key, size_kb * 1024)
    return _store(key, None)


def saved_bytes(kind: str, repo: str, base: Path | None = None) -> int:
    dest = zip_destination(kind, repo, base)
    part = zip_part_path(kind, repo, base)
    stage = staging_dir(kind, repo, base)
    if dest.exists():
        return dest.stat().st_size
    if part.exists():
        return part.stat().st_size
    if stage.exists():
        total = 0
        for child in stage.rglob("*"):
            if child.is_file():
                try:
                    total += child.stat().st_size
                except OSError:
                    continue
        return total
    return 0


def estimate_job(kind: str, repo: str, action: str, base: Path | None = None) -> dict:
    total = None
    if action == "clone":
        total = huggingface_repo_size(repo) if kind == "huggingface" else github_repo_size(repo)
    elif kind == "github":
        total = probe_url_size(github_zip_url(repo)) or github_repo_size(repo)
    else:
        zip_url = huggingface_zip_url(repo)
        total = probe_url_size(zip_url) if zip_url else None
        if not total:
            total = huggingface_repo_size(repo)
    saved = saved_bytes(kind, repo, base)
    remaining = None
    if isinstance(total, int):
        if saved and saved >= total:
            remaining = None
        else:
            remaining = max(total - saved, 0)
    return {
        "bytes_estimate": total,
        "bytes_saved": saved,
        "bytes_remaining": remaining,
    }
