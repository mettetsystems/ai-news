#!/usr/bin/env python3
"""Harvest video description sections from the top 50 AI news YouTube channels."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from window import MODEL_DAYS, filter_videos, merge_videos, window_payload

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
CHANNELS = DATA / "channels.json"
OUT = DATA / "harvest.json"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/129.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "media": "http://search.yahoo.com/mrss/",
    "yt": "http://www.youtube.com/xml/schemas/2015",
}
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
HF_RE = re.compile(
    r"https?://(?:www\.)?huggingface\.co/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.I,
)
GH_RE = re.compile(
    r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.I,
)
HF_SKIP = {"blog", "spaces", "docs", "datasets", "collections", "models", "organizations", "posts"}
GH_SKIP = {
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
}


def fetch(url: str, retries: int = 5) -> str:
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.4 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def clean_url(url: str) -> str:
    return url.rstrip(".,;:!?)]}>\"'")


def extract_links(description: str) -> dict:
    urls = [clean_url(u) for u in URL_RE.findall(description or "")]
    github = []
    huggingface = []
    other = []
    seen = set()
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        host = urlparse(url).netloc.lower()
        if "github.com" in host:
            match = GH_RE.search(url)
            if match and match.group(1).lower() not in GH_SKIP and match.group(2).lower() not in {"blob", "tree", "issues", "pull", "wiki"}:
                github.append(f"https://github.com/{match.group(1)}/{match.group(2)}")
        elif "huggingface.co" in host or host == "hf.co":
            match = HF_RE.search(url)
            if match and match.group(1).lower() not in HF_SKIP:
                huggingface.append(f"https://huggingface.co/{match.group(1)}/{match.group(2)}")
        elif "youtube.com" in host or "youtu.be" in host:
            continue
        else:
            other.append(url)
    return {
        "github": list(dict.fromkeys(github)),
        "huggingface": list(dict.fromkeys(huggingface)),
        "other": other[:12],
        "all": urls,
    }


def parse_feed(xml_text: str, channel: dict) -> list[dict]:
    root = ET.fromstring(xml_text)
    videos = []
    for entry in root.findall("atom:entry", NS):
        video_id = (entry.findtext("yt:videoId", default="", namespaces=NS) or "").strip()
        title = (entry.findtext("atom:title", default="", namespaces=NS) or "").strip()
        published = (entry.findtext("atom:published", default="", namespaces=NS) or "").strip()
        link_el = entry.find("atom:link", NS)
        link = link_el.get("href") if link_el is not None else f"https://www.youtube.com/watch?v={video_id}"
        group = entry.find("media:group", NS)
        description = ""
        if group is not None:
            description = group.findtext("media:description", default="", namespaces=NS) or ""
        videos.append(
            {
                "channel": channel["name"],
                "channel_id": channel.get("channel_id"),
                "video_id": video_id,
                "title": title,
                "published": published,
                "url": link,
                "description": description,
                "links": extract_links(description),
            }
        )
    return videos


def main() -> None:
    channels = json.loads(CHANNELS.read_text())
    videos = []
    failures = []
    scanned = 0
    for channel in channels:
        feed = channel.get("feed")
        if not feed or not channel.get("rss_ok"):
            failures.append({"channel": channel["name"], "error": channel.get("error") or "no feed"})
            continue
        try:
            xml_text = fetch(feed)
            parsed = parse_feed(xml_text, channel)
            videos.extend(parsed)
            scanned += 1
            print(f"OK  {channel['name'][:28]:28} {len(parsed)} videos", flush=True)
        except Exception as exc:  # noqa: BLE001
            failures.append({"channel": channel["name"], "error": str(exc)})
            print(f"FAIL {channel['name'][:28]:28} {exc}", flush=True)
        time.sleep(0.45)

    previous = []
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text()).get("videos") or []
        except json.JSONDecodeError:
            previous = []
    videos = filter_videos(merge_videos(previous, videos))
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "channels_scanned": scanned,
        "videos_scanned": len(videos),
        "window_days": MODEL_DAYS,
        "window": window_payload(videos),
        "failures": failures,
        "videos": videos,
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"harvested {len(videos)} videos from {scanned} channels in the last {MODEL_DAYS} days", flush=True)


if __name__ == "__main__":
    main()
