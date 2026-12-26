#!/usr/bin/env python3
"""Harvest description sections from the latest 100 videos on each AI news YouTube channel."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from arrivals import mark_new_videos, previous_video_ids
from window import MODEL_DAYS, filter_videos, merge_videos, window_payload

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
CHANNELS = DATA / "channels.json"
OUT = DATA / "harvest.json"
VIDEOS_PER_CHANNEL = 100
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
BARE_GH_RE = re.compile(r"(?<![\w./])(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.I)
BARE_HF_RE = re.compile(r"(?<![\w./])(?:www\.)?(?:huggingface\.co|hf\.co)/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.I)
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
YT_INITIAL_RE = re.compile(r"var ytInitialData = (\{.*?\});</script>", re.S)
YT_PLAYER_RE = re.compile(r"ytInitialPlayerResponse\s*=\s*(\{.*?\});", re.S)
API_KEY_RE = re.compile(r'"INNERTUBE_API_KEY":"([^"]+)"')
CLIENT_RE = re.compile(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"')
VISITOR_RE = re.compile(r'"VISITOR_DATA":"([^"]+)"')
VIDEO_PAUSE = 0.7
CHANNEL_PAUSE = 1.1
PAGE_PAUSE = 0.6


def fetch(url: str, retries: int = 7, data: bytes | None = None, headers: dict | None = None) -> str:
    last = None
    req_headers = dict(UA)
    if headers:
        req_headers.update(headers)
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=req_headers)
            with urllib.request.urlopen(req, timeout=35) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2.0 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def clean_url(url: str) -> str:
    return url.rstrip(".,;:!?)]}>\"'")


def unwrap_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtube.com" in host and parsed.path.startswith("/redirect"):
        target = parse_qs(parsed.query).get("q") or parse_qs(parsed.query).get("url")
        if target:
            return clean_url(unquote(target[0]))
    return url


def canonical_github(owner: str, repo: str) -> str | None:
    repo = repo.removesuffix(".git")
    if owner.lower() in GH_SKIP or repo.lower() in {"blob", "tree", "issues", "pull", "wiki"}:
        return None
    if not owner or not repo:
        return None
    return f"https://github.com/{owner}/{repo}"


def canonical_hf(owner: str, repo: str) -> str | None:
    repo = repo.removesuffix(".git")
    if owner.lower() in HF_SKIP or not owner or not repo:
        return None
    return f"https://huggingface.co/{owner}/{repo}"


def extract_links(description: str) -> dict:
    text = description or ""
    urls = [unwrap_url(clean_url(u)) for u in URL_RE.findall(text)]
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
            if match:
                canonical = canonical_github(match.group(1), match.group(2))
                if canonical:
                    github.append(canonical)
        elif "huggingface.co" in host or host == "hf.co":
            match = HF_RE.search(url)
            if match:
                canonical = canonical_hf(match.group(1), match.group(2))
                if canonical:
                    huggingface.append(canonical)
        elif "youtube.com" in host or "youtu.be" in host:
            continue
        else:
            other.append(url)
    for owner, repo in BARE_GH_RE.findall(text):
        canonical = canonical_github(owner, repo)
        if canonical:
            github.append(canonical)
    for owner, repo in BARE_HF_RE.findall(text):
        canonical = canonical_hf(owner, repo)
        if canonical:
            huggingface.append(canonical)
    return {
        "github": list(dict.fromkeys(github)),
        "huggingface": list(dict.fromkeys(huggingface)),
        "other": other[:12],
        "all": urls,
    }


def video_record(
    channel: dict,
    video_id: str,
    title: str,
    published: str,
    description: str,
    url: str | None = None,
    description_complete: bool | None = None,
) -> dict:
    complete = bool(description and published) if description_complete is None else bool(description_complete)
    return {
        "channel": channel["name"],
        "channel_id": channel.get("channel_id"),
        "video_id": video_id,
        "title": title,
        "published": published,
        "url": url or f"https://www.youtube.com/watch?v={video_id}",
        "description": description,
        "description_complete": complete,
        "links": extract_links(description),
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
        videos.append(video_record(channel, video_id, title, published, description, link))
    return videos


def walk(obj, visit) -> None:
    if isinstance(obj, dict):
        visit(obj)
        for value in obj.values():
            walk(value, visit)
    elif isinstance(obj, list):
        for value in obj:
            walk(value, visit)


def parse_lockups(payload: dict) -> tuple[list[dict], str | None]:
    videos = []
    token = None
    seen = set()

    def visit(node: dict) -> None:
        nonlocal token
        lockup = node.get("lockupViewModel")
        if isinstance(lockup, dict) and lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
            video_id = str(lockup.get("contentId") or "").strip()
            title = (
                (((lockup.get("metadata") or {}).get("lockupMetadataViewModel") or {}).get("title") or {}).get("content")
                or ""
            )
            if video_id and video_id not in seen:
                seen.add(video_id)
                videos.append({"video_id": video_id, "title": title})
        renderer = node.get("videoRenderer") or node.get("gridVideoRenderer")
        if isinstance(renderer, dict):
            video_id = str(renderer.get("videoId") or "").strip()
            title_obj = renderer.get("title") or {}
            title = title_obj.get("simpleText") or "".join(run.get("text", "") for run in title_obj.get("runs") or [])
            if video_id and video_id not in seen:
                seen.add(video_id)
                videos.append({"video_id": video_id, "title": title})
        cont = node.get("continuationItemRenderer")
        if isinstance(cont, dict) and not token:
            token = (((cont.get("continuationEndpoint") or {}).get("continuationCommand") or {}).get("token"))

    walk(payload, visit)
    return videos, token


def innertube_context(client_version: str, visitor: str | None) -> dict:
    client = {"clientName": "WEB", "clientVersion": client_version, "hl": "en", "gl": "US"}
    if visitor:
        client["visitorData"] = visitor
    return {"client": client}


def innertube_post(path: str, api_key: str, client_version: str, payload: dict) -> dict:
    raw = fetch(
        f"https://www.youtube.com/youtubei/v1/{path}?key={api_key}&prettyPrint=false",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-YouTube-Client-Name": "1",
            "X-YouTube-Client-Version": client_version,
        },
    )
    return json.loads(raw)


def channel_videos_url(channel: dict) -> str:
    handle = channel.get("handle")
    if handle:
        return f"https://www.youtube.com/@{handle}/videos"
    channel_id = channel.get("channel_id")
    return f"https://www.youtube.com/channel/{channel_id}/videos"


def list_channel_videos(channel: dict, limit: int = VIDEOS_PER_CHANNEL) -> tuple[list[dict], dict]:
    html = fetch(channel_videos_url(channel))
    match = YT_INITIAL_RE.search(html)
    if not match:
        raise RuntimeError("no ytInitialData on videos page")
    api_key = API_KEY_RE.search(html)
    client = CLIENT_RE.search(html)
    visitor = VISITOR_RE.search(html)
    if not api_key or not client:
        raise RuntimeError("missing Innertube client data")
    creds = {
        "api_key": api_key.group(1),
        "client": client.group(1),
        "visitor": visitor.group(1) if visitor else None,
    }
    payload = json.loads(match.group(1))
    listed, token = parse_lockups(payload)
    seen = {row["video_id"] for row in listed}
    while token and len(listed) < limit:
        cont = innertube_post(
            "browse",
            creds["api_key"],
            creds["client"],
            {
                "context": innertube_context(creds["client"], creds["visitor"]),
                "continuation": token,
            },
        )
        more, token = parse_lockups(cont)
        added = 0
        for row in more:
            if row["video_id"] in seen:
                continue
            seen.add(row["video_id"])
            listed.append(row)
            added += 1
            if len(listed) >= limit:
                break
        if not added:
            break
        time.sleep(PAGE_PAUSE)
    if len(listed) < limit and token:
        raise RuntimeError(f"channel listing stopped at {len(listed)} videos with more pages remaining")
    return listed[:limit], creds


def details_from_player(player: dict) -> dict:
    details = player.get("videoDetails") or {}
    micro = ((player.get("microformat") or {}).get("playerMicroformatRenderer") or {})
    published = micro.get("publishDate") or micro.get("uploadDate") or ""
    if published and "T" not in str(published):
        published = f"{published}T00:00:00+00:00"
    return {
        "title": details.get("title") or "",
        "description": details.get("shortDescription") or "",
        "published": published,
    }


def fetch_player_details(video_id: str, api_key: str, client_version: str, visitor: str | None) -> dict:
    player = innertube_post(
        "player",
        api_key,
        client_version,
        {
            "context": innertube_context(client_version, visitor),
            "videoId": video_id,
        },
    )
    return details_from_player(player)


def fetch_watch_details(video_id: str) -> dict:
    html = fetch(f"https://www.youtube.com/watch?v={video_id}")
    match = YT_PLAYER_RE.search(html)
    if not match:
        raise RuntimeError(f"no player response on watch page for {video_id}")
    return details_from_player(json.loads(match.group(1)))


def choose_description(*values: str) -> str:
    texts = [value or "" for value in values]
    texts.sort(key=len, reverse=True)
    return texts[0]


def fetch_video_details(video_id: str, api_key: str, client_version: str, visitor: str | None, rss: dict | None = None) -> dict:
    player = {}
    watch = {}
    last_error = None
    for attempt in range(3):
        try:
            player = fetch_player_details(video_id, api_key, client_version, visitor)
            if player.get("description"):
                break
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        time.sleep(1.5 * (attempt + 1))
    if not player.get("description"):
        for attempt in range(3):
            try:
                watch = fetch_watch_details(video_id)
                if watch.get("description"):
                    break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
            time.sleep(1.5 * (attempt + 1))
    rss = rss or {}
    description = choose_description(player.get("description"), watch.get("description"), rss.get("description"))
    if not description and last_error:
        raise RuntimeError(f"{video_id}: {last_error}")
    return {
        "title": player.get("title") or watch.get("title") or rss.get("title") or "",
        "description": description,
        "published": player.get("published") or watch.get("published") or rss.get("published") or "",
    }


def known_video_map(videos: list[dict]) -> dict[str, dict]:
    known = {}
    for video in videos:
        video_id = video.get("video_id")
        if video_id:
            known[str(video_id)] = video
    return known


def harvest_channel(channel: dict, known: dict[str, dict]) -> list[dict]:
    rss_videos = []
    feed = channel.get("feed")
    if feed:
        try:
            rss_videos = parse_feed(fetch(feed), channel)
        except Exception as exc:  # noqa: BLE001
            print(f"  RSS fallback {channel['name']}: {exc}", flush=True)
    listed = []
    creds = None
    last_list_error = None
    for attempt in range(3):
        try:
            listed, creds = list_channel_videos(channel, VIDEOS_PER_CHANNEL)
            if listed:
                break
        except Exception as exc:  # noqa: BLE001
            last_list_error = exc
            print(f"  retry videos page {channel['name']} ({attempt + 1}/3): {exc}", flush=True)
            time.sleep(2.0 * (attempt + 1))
    if not listed:
        print(f"  videos page fallback {channel['name']}: {last_list_error}", flush=True)
        listed = [{"video_id": video["video_id"], "title": video["title"]} for video in rss_videos]

    rss_by_id = known_video_map(rss_videos)
    videos = []
    incomplete = 0
    cached_used = 0
    fetched = 0
    for row in listed[:VIDEOS_PER_CHANNEL]:
        video_id = row["video_id"]
        rss = rss_by_id.get(video_id) or {}
        cached = known.get(video_id) or {}
        in_rss = video_id in rss_by_id
        cache_ready = bool(cached.get("description") and cached.get("published"))
        # First retrieval must fetch the current description. After that, older
        # videos may use cache. RSS videos are always refreshed so newly added
        # URLs and repo names are not missed.
        if cache_ready and not in_rss:
            videos.append(
                video_record(
                    channel,
                    video_id,
                    cached.get("title") or row.get("title") or "",
                    cached.get("published") or "",
                    cached.get("description") or "",
                    cached.get("url"),
                    True,
                )
            )
            cached_used += 1
            continue
        details = {}
        if rss.get("description") and rss.get("published"):
            details = rss
        elif creds is not None:
            try:
                details = fetch_video_details(
                    video_id,
                    creds["api_key"],
                    creds["client"],
                    creds["visitor"],
                    rss,
                )
                fetched += 1
                time.sleep(VIDEO_PAUSE)
            except Exception as exc:  # noqa: BLE001
                print(f"  description retry later {video_id}: {exc}", flush=True)
        description = choose_description(
            details.get("description"),
            rss.get("description"),
            cached.get("description"),
        )
        published = details.get("published") or rss.get("published") or cached.get("published") or ""
        complete = bool(description and published)
        if not complete:
            incomplete += 1
        videos.append(
            video_record(
                channel,
                video_id,
                details.get("title") or row.get("title") or rss.get("title") or cached.get("title") or "",
                published,
                description,
                rss.get("url") or cached.get("url"),
                complete,
            )
        )
    print(
        f"  {channel['name']}: fetched {fetched}, cached {cached_used}, rss {len(rss_videos)}",
        flush=True,
    )
    if not videos:
        videos = rss_videos[:VIDEOS_PER_CHANNEL]
    if incomplete:
        print(f"  incomplete descriptions {channel['name']}: {incomplete}", flush=True)
    return videos


def main() -> None:
    channels = json.loads(CHANNELS.read_text())
    previous = []
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text()).get("videos") or []
        except json.JSONDecodeError:
            previous = []
    known = known_video_map(previous)
    videos = []
    failures = []
    scanned = 0
    per_channel = []
    for channel in channels:
        if not channel.get("channel_id") and not channel.get("feed"):
            failures.append({"channel": channel["name"], "error": channel.get("error") or "no channel id"})
            continue
        try:
            parsed = harvest_channel(channel, known)
            videos.extend(parsed)
            scanned += 1
            per_channel.append({"channel": channel["name"], "videos": len(parsed)})
            print(f"OK  {channel['name'][:28]:28} {len(parsed)} videos", flush=True)
        except Exception as exc:  # noqa: BLE001
            failures.append({"channel": channel["name"], "error": str(exc)})
            print(f"FAIL {channel['name'][:28]:28} {exc}", flush=True)
        time.sleep(CHANNEL_PAUSE)

    failed_names = {row["channel"] for row in failures}
    if failed_names:
        print(f"retrying {len(failed_names)} failed channels", flush=True)
        retry_failures = []
        for channel in channels:
            if channel["name"] not in failed_names:
                continue
            try:
                parsed = harvest_channel(channel, known)
                videos.extend(parsed)
                scanned += 1
                per_channel.append({"channel": channel["name"], "videos": len(parsed)})
                print(f"OK  {channel['name'][:28]:28} {len(parsed)} videos", flush=True)
            except Exception as exc:  # noqa: BLE001
                retry_failures.append({"channel": channel["name"], "error": str(exc)})
                print(f"FAIL {channel['name'][:28]:28} {exc}", flush=True)
            time.sleep(CHANNEL_PAUSE)
        failures = retry_failures

    previous_ids = previous_video_ids()
    videos = mark_new_videos(filter_videos(merge_videos(previous, videos)), previous_ids)
    new_videos = [video for video in videos if video.get("new")]
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "channels_scanned": scanned,
        "videos_per_channel": VIDEOS_PER_CHANNEL,
        "videos_scanned": len(videos),
        "new_videos": len(new_videos),
        "window_days": MODEL_DAYS,
        "window": window_payload(videos),
        "per_channel": per_channel,
        "failures": failures,
        "incomplete_descriptions": sum(1 for video in videos if not (video.get("description") or "").strip()),
        "videos": videos,
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(
        f"harvested {len(videos)} videos from {scanned} channels "
        f"(latest {VIDEOS_PER_CHANNEL} per channel, {len(new_videos)} new since last update) "
        f"in the last {MODEL_DAYS} days",
        flush=True,
    )


if __name__ == "__main__":
    main()
