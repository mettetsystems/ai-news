#!/usr/bin/env python3
"""Attach GitHub, Hugging Face, and download URLs to classified items."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from arrivals import (
    current_paper_ids,
    current_video_ids,
    item_key,
    mark_new_items,
    previous_item_keys,
    write_snapshot,
)
from clone_repo import huggingface_zip_url, pull_target
from github_links import canonical_github_url, live_github_url, load_status
from window import filter_mentions, filter_videos, item_visible, window_payload

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"

HF_HOSTS = {"huggingface.co", "www.huggingface.co", "hf.co"}
GH_HOSTS = {"github.com", "www.github.com"}
JUNK_GH_OWNERS = {
    "huggingface",
    "vercel",
    "github",
    "features",
    "sponsors",
    "nielsrogge",
    "vllm-project",
    "sgl-project",
}
HF_SKIP = {"blog", "spaces", "docs", "datasets", "collections", "models", "organizations"}
HF_IN_TEXT = re.compile(
    r"https?://(?:www\.)?huggingface\.co/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.I,
)
MODEL_KEYS = (
    "weights",
    "checkpoint",
    "llm",
    "tts",
    "asr",
    "diffusion",
    "embedding",
    "moe",
    "parameter",
    "open-weight",
    "open weight",
    "open-source model",
    "language model",
    "image model",
    "video model",
    "speech model",
    "gguf",
)


def load(name: str):
    path = DATA / name
    if not path.exists():
        return []
    return json.loads(path.read_text())


def hf_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.netloc.lower() not in HF_HOSTS:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) >= 2 and parts[0].lower() not in HF_SKIP:
        return f"{parts[0]}/{parts[1]}"
    return None


def gh_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.netloc.lower() not in GH_HOSTS:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) >= 2 and parts[0].lower() not in JUNK_GH_OWNERS:
        return f"{parts[0]}/{parts[1]}"
    return None


def related_github(link: str, name: str, repo: str | None) -> str | None:
    found = gh_id_from_url(link)
    if not found:
        return None
    owner, repo_name = found.split("/", 1)
    hay = f"{name} {repo or ''}".lower().replace(" ", "").replace("_", "").replace("-", "")
    needle = f"{owner}{repo_name}".lower().replace("_", "").replace("-", "")
    if repo and found.lower() == repo.lower():
        return found
    if repo and owner.lower() == repo.split("/", 1)[0].lower():
        return found
    compact_name = re.sub(r"[^a-z0-9]", "", name.lower())
    compact_repo = re.sub(r"[^a-z0-9]", "", repo_name.lower())
    if compact_name and compact_name[:8] in compact_repo:
        return found
    if compact_repo and compact_repo[:8] in hay:
        return found
    if needle and any(part and part in needle for part in [compact_name[:6]] if part):
        return found
    return None


def looks_like_model(item: dict) -> bool:
    if item.get("huggingface_url") or item.get("is_model"):
        return True
    text = " ".join(
        [
            item.get("name") or "",
            item.get("title") or "",
            item.get("description") or "",
        ]
    ).lower()
    if any(k in text for k in MODEL_KEYS):
        return True
    name = (item.get("name") or "").lower()
    return bool(re.search(r"\b\d+(\.\d+)?\s*[bmk]\b", name) or re.search(r"-\d+b\b", name))


def enrich_item(item: dict, page: dict, hf_ids: set[str], hf_by_name: dict, gh_repos: dict, link_status: dict) -> dict:
    source = item.get("url") or ""
    repo = item.get("repo")
    hf_id = hf_id_from_url(source) or hf_by_name.get(item.get("name"))
    gh_id = gh_id_from_url(source)

    if not hf_id:
        for match in HF_IN_TEXT.finditer(page.get("snippet") or ""):
            candidate = f"{match.group(1)}/{match.group(2)}"
            if candidate.split("/")[0].lower() not in HF_SKIP:
                hf_id = candidate
                break

    if not hf_id and repo and repo in hf_ids:
        hf_id = repo

    if item.get("github_url"):
        gh_id = gh_id or gh_id_from_url(item.get("github_url"))
    if item.get("huggingface_url"):
        hf_id = hf_id or hf_id_from_url(item.get("huggingface_url"))

    if not gh_id and repo and repo.lower() in gh_repos:
        gh_id = gh_repos[repo.lower()]
    source_is_hf = bool(hf_id_from_url(source) or item.get("huggingface_url"))
    if not gh_id and repo and repo.count("/") == 1 and repo not in hf_ids and not source_is_hf:
        gh_id = repo
    if not gh_id:
        for link in page.get("github") or []:
            found = related_github(link, item.get("name") or "", repo)
            if found:
                gh_id = found
                break

    if repo and repo in hf_ids:
        hf_id = repo

    huggingface_url = item.get("huggingface_url") or (f"https://huggingface.co/{hf_id}" if hf_id else None)
    github_url = item.get("github_url") or (f"https://github.com/{gh_id}" if gh_id else None)
    if source_is_hf and github_url and repo and github_url.lower().endswith("/" + repo.lower()) and repo.lower() not in gh_repos:
        github_url = None
    github_url = live_github_url(github_url, link_status)
    source_url = item.get("url")
    if canonical_github_url(source_url) and not live_github_url(source_url, link_status):
        source_url = huggingface_url

    record = dict(item)
    record["url"] = source_url
    record["huggingface_url"] = huggingface_url
    record["github_url"] = github_url
    record["is_model"] = looks_like_model({**item, "huggingface_url": huggingface_url})
    download_url = None
    zip_url = None
    if item.get("category") == "open" and record["is_model"]:
        download_url = huggingface_url or github_url
    record["download_url"] = download_url
    target = pull_target(record)
    if download_url and target:
        if target["kind"] == "github":
            zip_url = f"https://github.com/{target['repo']}/archive/HEAD.zip"
        else:
            zip_url = huggingface_zip_url(target["repo"]) or huggingface_url
        if zip_url:
            record["download_url"] = zip_url
            record["zip_url"] = zip_url
        else:
            record["zip_url"] = None
    record["pull"] = target
    record.pop("snippet", None)
    return record


def main() -> None:
    classified_path = ROOT / "classified_ai_tools.json"
    catalog_path = DATA / "catalog.json"
    if catalog_path.exists():
        items = json.loads(catalog_path.read_text())
    else:
        items = json.loads(classified_path.read_text())

    pages = {row["i"]: row for row in load("page_meta.json") if isinstance(row, dict) and "i" in row}
    hf_meta = load("hf_meta.json")
    gh_meta = load("discovered_gh.json")
    hf_ids = {row.get("id") for row in hf_meta if isinstance(row, dict) and row.get("id")}
    hf_by_name = {
        row.get("name"): row.get("id")
        for row in hf_meta
        if isinstance(row, dict) and row.get("id")
    }
    link_status = load_status()
    gh_repos = {
        row["repo"].lower(): row["repo"]
        for row in gh_meta
        if isinstance(row, dict)
        and row.get("repo")
        and row.get("exists", True)
        and live_github_url(row.get("repo"), link_status)
    }

    site_items = [
        enrich_item(item, pages.get(item.get("i"), {}), hf_ids, hf_by_name, gh_repos, link_status)
        for item in items
    ]

    harvest_path = DATA / "harvest.json"
    harvest = json.loads(harvest_path.read_text()) if harvest_path.exists() else {}
    videos = filter_videos(harvest.get("videos") or [])
    arxiv_path = DATA / "arxiv.json"
    arxiv = json.loads(arxiv_path.read_text()) if arxiv_path.exists() else {}
    site_items = [
        filter_mentions(item, videos)
        for item in site_items
        if item_visible(item, videos)
    ]
    previous_keys = previous_item_keys()
    site_items = mark_new_items(site_items, previous_keys)
    site_items.sort(key=lambda item: not item.get("new"))
    updated = arxiv.get("updated") or harvest.get("updated")
    if harvest.get("updated") and arxiv.get("updated"):
        updated = max(harvest.get("updated"), arxiv.get("updated"))
    new_items = [item for item in site_items if item.get("new")]
    new_videos = [video for video in videos if video.get("new")]

    out = ROOT / "site" / "data.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated": updated,
        "channels_scanned": harvest.get("channels_scanned", 0),
        "videos_scanned": len(videos),
        "videos_per_channel": harvest.get("videos_per_channel") or 100,
        "papers_scanned": arxiv.get("latest_count") or len(arxiv.get("latest") or []),
        "seo": arxiv.get("seo") or {},
        "window": window_payload(videos),
        "counts": {
            "total": len(site_items),
            "research": sum(1 for x in site_items if x["category"] == "research"),
            "closed": sum(1 for x in site_items if x["category"] == "closed"),
            "open": sum(1 for x in site_items if x["category"] == "open"),
            "downloadable": sum(1 for x in site_items if x.get("download_url")),
            "arxiv": sum(1 for x in site_items if x.get("source") == "arxiv"),
            "new": len(new_items),
            "new_videos": harvest.get("new_videos") if harvest.get("new_videos") is not None else len(new_videos),
        },
        "items": site_items,
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    write_snapshot(
        video_ids=current_video_ids(harvest),
        item_keys=[item_key(item) for item in site_items],
        paper_ids=current_paper_ids(arxiv),
        new_video_ids=[video.get("video_id") for video in new_videos if video.get("video_id")],
        new_item_keys=[item_key(item) for item in new_items],
    )
    print("wrote", out)
    print("new items", len(new_items))
    print("new videos", payload["counts"]["new_videos"])
    print("github", sum(1 for x in site_items if x.get("github_url")))
    print("huggingface", sum(1 for x in site_items if x.get("huggingface_url")))
    print("downloadable", payload["counts"]["downloadable"])
    missing_open = [
        x["name"]
        for x in site_items
        if x["category"] == "open" and not (x.get("github_url") or x.get("huggingface_url"))
    ]
    print("open missing links", missing_open)


if __name__ == "__main__":
    main()
