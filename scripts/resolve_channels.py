#!/usr/bin/env python3
"""Resolve the top 50 AI news YouTube channels to IDs and RSS feeds."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
SEEDS = ROOT / "data" / "channel_seeds.json"
OUT = ROOT / "data" / "channels.json"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/129.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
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
            time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def resolve_one(seed: dict) -> dict:
    handle = seed["handle"]
    channel_id = None
    title = None
    error = None
    try:
        html = fetch(f"https://www.youtube.com/@{handle}")
        match = re.search(r'"externalId":"(UC[\w-]{22})"', html) or re.search(
            r'"browseId":"(UC[\w-]{22})"', html
        )
        title_match = re.search(r'<meta property="og:title" content="([^"]+)"', html)
        channel_id = match.group(1) if match else None
        title = title_match.group(1) if title_match else None
        if not channel_id:
            error = "no externalId"
    except Exception as exc:  # noqa: BLE001
        error = str(exc)

    rss_ok = False
    latest = None
    recent_videos = 0
    if channel_id:
        try:
            xml = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
            rss_ok = "<feed" in xml and "<entry>" in xml
            pubs = re.findall(r"<entry>.*?<published>([^<]+)</published>", xml, flags=re.S)
            latest = pubs[0] if pubs else None
            recent_videos = xml.count("<entry>")
            title_match = re.search(r"<title>([^<]+)</title>", xml)
            if title_match:
                title = title or title_match.group(1)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)

    return {
        **seed,
        "channel_id": channel_id,
        "resolved_title": title,
        "rss_ok": rss_ok,
        "latest": latest,
        "recent_videos": recent_videos,
        "feed": f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}" if channel_id else None,
        "url": f"https://www.youtube.com/@{handle}",
        "error": None if channel_id and rss_ok else error,
    }


def main() -> None:
    seeds = json.loads(SEEDS.read_text())
    resolved = []
    for seed in seeds:
        row = resolve_one(seed)
        resolved.append(row)
        status = "OK" if row["rss_ok"] else "FAIL"
        print(
            f"{status:4} {seed['name'][:28]:28} {row['channel_id']} {row['resolved_title']} {row['latest']} {row['recent_videos']} {row['error'] or ''}",
            flush=True,
        )
        time.sleep(0.4)
    OUT.write_text(json.dumps(resolved, indent=2, ensure_ascii=False))
    ok = sum(1 for row in resolved if row["rss_ok"])
    print(f"resolved {ok} / {len(resolved)}", flush=True)
    if ok < 50:
        sys.exit(0)


if __name__ == "__main__":
    main()
