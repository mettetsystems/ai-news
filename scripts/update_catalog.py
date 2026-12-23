#!/usr/bin/env python3
"""Merge harvested description links into the project catalog."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from github_links import canonical_github_url, is_github_live, live_github_url, load_status
from tokens import auth_headers
from window import filter_videos

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
TODAY = date.today()
UA = {"User-Agent": "ai-news-site/1.0"}


def fetch_json(url: str):
    headers = {**UA, "Accept": "application/vnd.github+json", **auth_headers(url)}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={**UA, **auth_headers(url)})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "replace")


def clean_markup(text: str) -> str:
    cleaned = text or ""
    cleaned = re.sub(r"^---.*?---", " ", cleaned, flags=re.S)
    cleaned = re.sub(r"```.*?```", " ", cleaned, flags=re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    cleaned = re.sub(r"[#>*_`~|]+", " ", cleaned)
    cleaned = cleaned.replace("&nbsp;", " ").replace("&amp;", "&").replace("&middot;", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def sentences(text: str) -> list[str]:
    cleaned = clean_markup(text)
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    out = []
    for part in parts:
        piece = part.strip(" -*")
        if len(piece) < 40 or len(piece) > 280:
            continue
        low = piece.lower()
        if low.startswith(("license", "copyright", "table of", "citation", "quick start", "install")):
            continue
        if piece.count("/") > 3 or piece.count("{") or "safetensors" in low or "gguf" in low:
            continue
        out.append(piece if piece.endswith((".", "!", "?")) else piece + ".")
    return out


def three_sentences(name: str, summary: str, extras: list[str]) -> str:
    bits = sentences(summary)
    for extra in extras:
        if extra:
            bits.extend(sentences(extra) or [extra if extra.endswith((".", "!", "?")) else extra + "."])
    uniq = []
    seen = set()
    for bit in bits:
        key = bit.lower()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(bit)
    while len(uniq) < 3:
        fillers = [
            f"{name} is a public AI project linked from recent AI news video descriptions.",
            f"The listing points to the project's GitHub or Hugging Face page for source files and model details.",
            f"Developers can inspect the published materials to see how {name} is meant to be used.",
        ]
        uniq.append(fillers[len(uniq)])
    return " ".join(uniq[:3])


def license_from_hf(meta: dict) -> str | None:
    card = (meta.get("cardData") or {}).get("license") or meta.get("cardData_license")
    if card:
        return str(card)
    for tag in meta.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.split(":", 1)[1]
    return None


def is_mit_or_apache(license_name: str | None) -> bool:
    if not license_name:
        return False
    value = license_name.lower().replace("_", "-")
    return value in {"mit", "apache-2.0", "apache 2.0", "apache-2"}


def github_aliases(url: str | None) -> set[str]:
    aliases = set()
    canonical = canonical_github_url(url)
    live = live_github_url(url)
    for value in (url, canonical, live):
        if not value:
            continue
        text = str(value).lower().rstrip("/")
        aliases.add(text)
        ident = canonical_github_url(value)
        if ident:
            aliases.add(ident.lower())
            aliases.add(ident.rstrip("/").split("github.com/")[-1].lower())
    status = load_status()
    wanted = {(live or canonical or "").lower()}
    for key, record in (status.get("results") or {}).items():
        final = canonical_github_url((record or {}).get("final_url"))
        original = canonical_github_url(key) or canonical_github_url((record or {}).get("url"))
        if final and final.lower() in wanted and original:
            aliases.update(github_aliases_basic(original))
    return {alias for alias in aliases if alias}


def github_aliases_basic(url: str | None) -> set[str]:
    aliases = set()
    canonical = canonical_github_url(url)
    if not canonical:
        return aliases
    aliases.add(canonical.lower())
    aliases.add(canonical.rstrip("/").split("github.com/")[-1].lower())
    return aliases


def item_keys(item: dict) -> set[str]:
    keys = set()
    for field in ("url", "github_url", "huggingface_url", "repo"):
        value = item.get(field)
        if not value:
            continue
        keys.add(str(value).lower().rstrip("/"))
        if "github.com" in str(value).lower():
            keys.update(github_aliases(value))
    repo = item.get("repo")
    if repo:
        keys.add(str(repo).lower())
        if item.get("huggingface_url") or "huggingface.co" in str(item.get("url") or "").lower():
            keys.add(f"https://huggingface.co/{repo}".lower().rstrip("/"))
        if item.get("github_url") or "github.com" in str(item.get("url") or "").lower():
            keys.add(f"https://github.com/{repo}".lower().rstrip("/"))
            keys.update(github_aliases(repo))
            keys.update(github_aliases(item.get("github_url") or item.get("url")))
    return {key for key in keys if key}


def existing_keys(items: list[dict]) -> set[str]:
    keys = set()
    for item in items:
        keys.update(item_keys(item))
    return keys


def is_arxiv_item(item: dict) -> bool:
    return item.get("source") == "arxiv" or "arxiv.org" in str(item.get("url") or "").lower()


def paper_sentences(text: str) -> list[str]:
    cleaned = clean_markup(text)
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    out = []
    for part in parts:
        piece = part.strip(" -*")
        if len(piece) < 40:
            continue
        if len(piece) > 320:
            piece = piece[:317].rsplit(" ", 1)[0] + "."
        out.append(piece if piece.endswith((".", "!", "?")) else piece + ".")
    return out


def paper_description(paper: dict) -> str:
    title = paper.get("title") or paper.get("arxiv_id") or "This paper"
    bits = paper_sentences(paper.get("abstract") or "")
    extras = [
        f"{title} is a recent arXiv AI research paper.",
        f"The paper is published on arXiv as {paper.get('arxiv_id')}.",
    ]
    if paper.get("github") or paper.get("huggingface"):
        extras.append("The authors link public code or model files from the paper.")
    else:
        extras.append("The listing points to the arXiv abstract and PDF for the full method.")
    for extra in extras:
        if extra:
            bits.append(extra if extra.endswith((".", "!", "?")) else extra + ".")
    uniq = []
    seen = set()
    for bit in bits:
        key = bit.lower()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(bit)
    while len(uniq) < 3:
        uniq.append(extras[len(uniq) % len(extras)])
    return " ".join(uniq[:3])


def short_paper_name(title: str) -> str:
    text = clean_markup(title)
    if len(text) <= 88:
        return text
    cut = text[:85].rsplit(" ", 1)[0]
    return (cut or text[:85]) + "…"


def arxiv_record(paper: dict, index: int) -> dict:
    github_url = None
    for link in paper.get("github") or []:
        live = live_github_url(link)
        if live:
            github_url = live
            break
        if not is_github_live(link):
            print(f" skip dead GitHub {link}", flush=True)
    huggingface_url = (paper.get("huggingface") or [None])[0]
    published = (paper.get("published") or paper.get("updated") or "")[:10] or None
    title = paper.get("title") or paper.get("arxiv_id")
    return {
        "i": index,
        "name": short_paper_name(title or "arXiv paper"),
        "url": paper.get("url"),
        "title": title,
        "category": "research",
        "repo": None,
        "license": None,
        "updated": published,
        "published": paper.get("published"),
        "active": True,
        "mit_or_apache": False,
        "description": paper_description(paper),
        "source": "arxiv",
        "arxiv_id": paper.get("arxiv_id"),
        "pdf_url": paper.get("pdf_url"),
        "seo": paper.get("seo") or {},
        "mentioned_in": [
            {
                "channel": "arXiv",
                "title": title,
                "url": paper.get("url"),
                "published": paper.get("published"),
            }
        ],
        "huggingface_url": huggingface_url,
        "github_url": github_url,
        "is_model": False,
    }


def merge_arxiv_papers(items: list[dict], index: int) -> tuple[list[dict], int, list[str]]:
    path = DATA / "arxiv.json"
    if not path.exists():
        return items, index, []
    payload = json.loads(path.read_text())
    papers = payload.get("papers") or payload.get("latest") or []
    by_url = {
        str(item.get("url") or "").lower().rstrip("/"): item
        for item in items
        if is_arxiv_item(item)
    }
    added = []
    for paper in papers:
        url = str(paper.get("url") or "").lower().rstrip("/")
        if not url:
            continue
        existing = by_url.get(url)
        record = arxiv_record(paper, existing["i"] if existing else index)
        if existing:
            existing.clear()
            existing.update(record)
            continue
        items.append(record)
        by_url[url] = record
        added.append(record["name"])
        index += 1
    return items, index, added


def dedupe_items(items: list[dict]) -> list[dict]:
    kept: list[dict] = []
    index: dict[str, dict] = {}
    for item in items:
        keys = item_keys(item)
        match = next((index[key] for key in keys if key in index), None)
        if match and is_arxiv_item(item) != is_arxiv_item(match):
            match = None
        if not match:
            kept.append(item)
            for key in keys:
                index[key] = item
            continue
        mentions = match.setdefault("mentioned_in", [])
        for mention in item.get("mentioned_in") or []:
            if mention not in mentions:
                mentions.append(mention)
        if not match.get("github_url") and item.get("github_url"):
            match["github_url"] = item["github_url"]
        if not match.get("huggingface_url") and item.get("huggingface_url"):
            match["huggingface_url"] = item["huggingface_url"]
    return kept


def next_index(items: list[dict]) -> int:
    return max((item.get("i") or 0) for item in items) + 1 if items else 1


def hf_record(url: str, mentions: list[dict], index: int) -> dict | None:
    ident = url.rstrip("/").split("huggingface.co/")[-1]
    try:
        meta = fetch_json(f"https://huggingface.co/api/models/{ident}")
    except Exception:
        try:
            meta = fetch_json(f"https://huggingface.co/api/spaces/{ident}")
        except Exception:
            return None
    name = ident.split("/")[-1]
    license_name = license_from_hf(meta)
    summary = meta.get("description") or (meta.get("cardData") or {}).get("summary") or ""
    readme = ""
    try:
        readme = clean_markup(fetch_text(f"https://huggingface.co/{ident}/raw/main/README.md"))
    except Exception:
        readme = ""
    pipeline = meta.get("pipeline_tag") or "model"
    extras = [
        f"{name} is a public {pipeline} release from {ident.split('/')[0]} on Hugging Face.",
        (
            f"The weights are published on Hugging Face under {license_name}."
            if license_name
            else "The weights are published on Hugging Face for download and local or hosted inference."
        ),
        f"The model card describes how {name} is meant to be used.",
    ]
    return {
        "i": index,
        "name": name,
        "url": url,
        "title": name,
        "category": "open",
        "repo": ident,
        "license": license_name,
        "updated": (meta.get("lastModified") or "")[:10] or None,
        "active": True,
        "mit_or_apache": is_mit_or_apache(license_name),
        "description": three_sentences(name, summary, extras),
        "source": "youtube-description",
        "mentioned_in": mentions[:6],
        "huggingface_url": url,
        "github_url": None,
        "is_model": True,
    }


def gh_record(url: str, mentions: list[dict], index: int) -> dict | None:
    live_url = live_github_url(url)
    if not live_url:
        return None
    url = live_url
    ident = url.rstrip("/").split("github.com/")[-1]
    try:
        meta = fetch_json(f"https://api.github.com/repos/{ident}")
    except Exception:
        meta = {"name": ident.split("/")[-1], "description": "", "license": None, "pushed_at": None}
    name = meta.get("name") or ident.split("/")[-1]
    license_name = ((meta.get("license") or {}) or {}).get("spdx_id")
    summary = meta.get("description") or ""
    readme = ""
    try:
        readme = clean_markup(fetch_text(f"https://raw.githubusercontent.com/{ident}/HEAD/README.md"))
    except Exception:
        readme = ""
    extras = [
        f"{name} is a public GitHub project from {ident.split('/')[0]}.",
        (
            f"The public source is available on GitHub under {license_name}."
            if license_name and license_name != "NOASSERTION"
            else "The public source is available on GitHub."
        ),
        f"The repository documents how {name} is installed and used.",
    ]
    category = "open"
    return {
        "i": index,
        "name": name,
        "url": url,
        "title": name,
        "category": category,
        "repo": ident,
        "license": None if license_name == "NOASSERTION" else license_name,
        "updated": (meta.get("pushed_at") or "")[:10] or None,
        "active": True,
        "mit_or_apache": is_mit_or_apache(license_name),
        "description": three_sentences(name, summary or " ".join(sentences(readme)[:2]), extras),
        "source": "youtube-description",
        "mentioned_in": mentions[:6],
        "huggingface_url": None,
        "github_url": url,
    }


def attach_mentions(items: list[dict], videos: list[dict]) -> None:
    index = {}
    for item in items:
        for field in ("url", "github_url", "huggingface_url"):
            value = item.get(field)
            if value:
                index[value.lower().rstrip("/")] = item
        if item.get("repo"):
            index[f"https://github.com/{item['repo']}".lower()] = item
            index[f"https://huggingface.co/{item['repo']}".lower()] = item
            index[item["repo"].lower()] = item

    for video in videos:
        mention = {
            "channel": video["channel"],
            "title": video["title"],
            "url": video["url"],
            "published": video["published"],
        }
        links = (video.get("links") or {}).get("github", []) + (video.get("links") or {}).get("huggingface", [])
        for link in links:
            item = index.get(link.lower().rstrip("/"))
            if not item and "/" in link:
                ident = "/".join(link.rstrip("/").split("/")[-2:])
                item = index.get(ident.lower())
            if not item:
                live = live_github_url(link)
                if live:
                    item = index.get(live.lower()) or index.get(live.rstrip("/").split("github.com/")[-1].lower())
            if item:
                bucket = item.setdefault("mentioned_in", [])
                if mention not in bucket:
                    bucket.append(mention)


def main() -> None:
    classified = json.loads((ROOT / "classified_ai_tools.json").read_text())
    catalog_path = DATA / "catalog.json"
    items = json.loads(catalog_path.read_text()) if catalog_path.exists() else classified
    harvest = json.loads((DATA / "harvest.json").read_text())
    videos = filter_videos(harvest.get("videos") or [])
    keys = existing_keys(items)
    added = []
    index = next_index(items)

    candidates = []
    for video in videos:
        mention = {
            "channel": video["channel"],
            "title": video["title"],
            "url": video["url"],
            "published": video["published"],
        }
        for link in (video.get("links") or {}).get("huggingface", []):
            candidates.append(("hf", link, mention))
        for link in (video.get("links") or {}).get("github", []):
            candidates.append(("gh", link, mention))

    grouped: dict[tuple[str, str], list[dict]] = {}
    for kind, link, mention in candidates:
        grouped.setdefault((kind, link.rstrip("/")), []).append(mention)

    for (kind, link), mentions in grouped.items():
        ident = "/".join(link.split("/")[-2:]).lower()
        live = live_github_url(link) if kind == "gh" else None
        live_ident = live.rstrip("/").split("github.com/")[-1].lower() if live else None
        if link.lower() in keys or ident in keys or (live and live.lower() in keys) or (live_ident and live_ident in keys):
            continue
        if kind == "gh" and not is_github_live(link):
            print(f" skip dead GitHub {link}", flush=True)
            continue
        record = hf_record(link, mentions, index) if kind == "hf" else gh_record(link, mentions, index)
        time.sleep(0.15)
        if not record:
            continue
        items.append(record)
        added.append(record["name"])
        keys.update(item_keys(record))
        keys.add(link.lower())
        keys.add(ident)
        index += 1

    refreshed = []
    for item in items:
        if item.get("source") != "youtube-description":
            refreshed.append(item)
            continue
        mentions = item.get("mentioned_in") or []
        rebuilt = None
        if item.get("huggingface_url"):
            rebuilt = hf_record(item["huggingface_url"], mentions, item["i"])
        elif item.get("github_url"):
            if is_github_live(item["github_url"]):
                rebuilt = gh_record(item["github_url"], mentions, item["i"])
            else:
                item = dict(item)
                item["github_url"] = None
                print(f" drop dead GitHub {item.get('name')}", flush=True)
        time.sleep(0.08)
        refreshed.append(rebuilt or item)
    items = refreshed

    attach_mentions(items, videos)
    items, index, arxiv_added = merge_arxiv_papers(items, index)
    added.extend(arxiv_added)
    for item in items:
        github_url = item.get("github_url")
        if github_url and not is_github_live(github_url):
            item["github_url"] = None
            print(f" strip dead GitHub {item.get('name')}: {github_url}", flush=True)
    before = len(items)
    items = dedupe_items(items)
    if len(items) != before:
        print(f" removed {before - len(items)} duplicate catalog items", flush=True)
    catalog_path.write_text(json.dumps(items, indent=2, ensure_ascii=False))
    print(f"catalog {len(items)} items, added {len(added)}")
    for name in added[:30]:
        print(" +", name)


if __name__ == "__main__":
    main()
