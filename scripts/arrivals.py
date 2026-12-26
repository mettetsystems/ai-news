#!/usr/bin/env python3
"""Track videos and catalog cards that arrived since the last site update."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
SITE = ROOT / "site"
SNAPSHOT = DATA / "update_snapshot.json"


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return default


def item_key(item: dict) -> str:
    for field in ("arxiv_id", "url", "github_url", "huggingface_url", "repo"):
        value = item.get(field)
        if value:
            return f"{field}:{str(value).strip().lower().rstrip('/')}"
    name = str(item.get("name") or item.get("title") or "").strip().lower()
    source = str(item.get("source") or item.get("category") or "").strip().lower()
    return f"name:{source}:{name}"


def video_key(video: dict) -> str:
    return str(video.get("video_id") or video.get("url") or "").strip()


def current_video_ids(harvest: dict | None = None) -> list[str]:
    payload = harvest if harvest is not None else load_json(DATA / "harvest.json", {})
    ids = []
    seen = set()
    for video in payload.get("videos") or []:
        key = video_key(video)
        if key and key not in seen:
            seen.add(key)
            ids.append(key)
    return ids


def current_item_keys(items: list[dict] | None = None) -> list[str]:
    if items is None:
        site = load_json(SITE / "data.json", {})
        items = site.get("items") or load_json(DATA / "catalog.json", [])
    keys = []
    seen = set()
    for item in items:
        key = item_key(item)
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def current_paper_ids(arxiv: dict | None = None) -> list[str]:
    payload = arxiv if arxiv is not None else load_json(DATA / "arxiv.json", {})
    ids = []
    seen = set()
    for paper in payload.get("papers") or payload.get("latest") or []:
        arxiv_id = str(paper.get("arxiv_id") or "").strip()
        if arxiv_id and arxiv_id not in seen:
            seen.add(arxiv_id)
            ids.append(arxiv_id)
    return ids


def load_snapshot() -> dict:
    payload = load_json(SNAPSHOT, {})
    return payload if isinstance(payload, dict) else {}


def write_snapshot(
    *,
    video_ids: list[str] | None = None,
    item_keys: list[str] | None = None,
    paper_ids: list[str] | None = None,
    new_video_ids: list[str] | None = None,
    new_item_keys: list[str] | None = None,
) -> dict:
    previous = load_snapshot()
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "video_ids": video_ids if video_ids is not None else previous.get("video_ids") or current_video_ids(),
        "item_keys": item_keys if item_keys is not None else previous.get("item_keys") or current_item_keys(),
        "paper_ids": paper_ids if paper_ids is not None else previous.get("paper_ids") or current_paper_ids(),
        "new_video_ids": new_video_ids if new_video_ids is not None else previous.get("new_video_ids") or [],
        "new_item_keys": new_item_keys if new_item_keys is not None else previous.get("new_item_keys") or [],
    }
    SNAPSHOT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return payload


def ensure_baseline() -> dict:
    snapshot = load_snapshot()
    if snapshot.get("video_ids") or snapshot.get("item_keys"):
        return snapshot
    return write_snapshot(
        video_ids=current_video_ids(),
        item_keys=current_item_keys(),
        paper_ids=current_paper_ids(),
        new_video_ids=[],
        new_item_keys=[],
    )


def previous_video_ids() -> set[str]:
    snapshot = ensure_baseline()
    return {str(value) for value in snapshot.get("video_ids") or [] if value}


def previous_item_keys() -> set[str]:
    snapshot = ensure_baseline()
    return {str(value) for value in snapshot.get("item_keys") or [] if value}


def mark_new_videos(videos: list[dict], previous: set[str] | None = None) -> list[dict]:
    known = previous if previous is not None else previous_video_ids()
    marked = []
    for video in videos:
        record = dict(video)
        record["new"] = video_key(record) not in known
        marked.append(record)
    return marked


def mark_new_items(items: list[dict], previous: set[str] | None = None) -> list[dict]:
    known = previous if previous is not None else previous_item_keys()
    marked = []
    for item in items:
        record = dict(item)
        record["new"] = item_key(record) not in known
        marked.append(record)
    return marked
