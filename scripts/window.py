#!/usr/bin/env python3
"""Rolling windows for news items and downloadable models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

NEWS_DAYS = 180
MODEL_DAYS = 730
WINDOW_DAYS = MODEL_DAYS


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(text[:10])
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def cutoff(days: int, now: datetime | None = None) -> datetime:
    return (now or utcnow()) - timedelta(days=days)


def video_in_window(video: dict, days: int = WINDOW_DAYS, now: datetime | None = None) -> bool:
    published = parse_dt(video.get("published"))
    return bool(published and published >= cutoff(days, now))


def filter_videos(videos: list[dict], days: int = WINDOW_DAYS, now: datetime | None = None) -> list[dict]:
    kept = [video for video in videos if video_in_window(video, days, now)]
    kept.sort(key=lambda video: video.get("published") or "", reverse=True)
    return kept


def merge_videos(previous: list[dict], incoming: list[dict]) -> list[dict]:
    by_id: dict[str, dict] = {}
    for video in previous + incoming:
        video_id = video.get("video_id") or video.get("url")
        if not video_id:
            continue
        by_id[str(video_id)] = video
    return list(by_id.values())


def window_index(videos: list[dict]) -> tuple[str, set[str]]:
    blob = "\n".join(
        f"{video.get('title') or ''}\n{video.get('description') or ''}" for video in videos
    ).lower()
    links: set[str] = set()
    for video in videos:
        extracted = video.get("links") or {}
        for kind in ("github", "huggingface", "other"):
            for url in extracted.get(kind) or []:
                links.add(str(url).lower().rstrip("/"))
        if video.get("url"):
            links.add(str(video["url"]).lower().rstrip("/"))
    return blob, links


def item_last_seen(item: dict) -> datetime | None:
    dates = [parse_dt(mention.get("published")) for mention in item.get("mentioned_in") or []]
    dates.append(parse_dt(item.get("updated")))
    dates = [value for value in dates if value]
    return max(dates) if dates else None


def matches_videos(item: dict, videos: list[dict], blob: str | None = None, links: set[str] | None = None) -> bool:
    if blob is None or links is None:
        blob, links = window_index(videos)

    allowed = {video.get("url") for video in videos}
    for mention in item.get("mentioned_in") or []:
        if mention.get("url") in allowed:
            return True

    for field in ("url", "github_url", "huggingface_url"):
        value = (item.get(field) or "").lower().rstrip("/")
        if value and (value in links or value in blob):
            return True

    repo = (item.get("repo") or "").lower()
    if repo and (f"github.com/{repo}" in blob or f"huggingface.co/{repo}" in blob):
        return True

    name = (item.get("name") or "").strip()
    if len(name) >= 5 and name.lower() in blob:
        return True
    return False


def item_in_window(
    item: dict,
    videos: list[dict],
    days: int,
    blob: str | None = None,
    links: set[str] | None = None,
) -> bool:
    window_videos = filter_videos(videos, days)
    if blob is None or links is None:
        blob, links = window_index(window_videos)
    if matches_videos(item, window_videos, blob, links):
        return True
    last_seen = item_last_seen(item)
    return bool(last_seen and last_seen >= cutoff(days))


def is_downloadable_model(item: dict) -> bool:
    return bool(item.get("download_url") or (item.get("category") == "open" and item.get("is_model")))


def item_visible(item: dict, videos: list[dict]) -> bool:
    if item.get("source") == "arxiv":
        last_seen = item_last_seen(item) or parse_dt(item.get("published") or item.get("updated"))
        return bool(last_seen and last_seen >= cutoff(NEWS_DAYS))
    days = MODEL_DAYS if is_downloadable_model(item) else NEWS_DAYS
    return item_in_window(item, videos, days)


def filter_mentions(item: dict, videos: list[dict]) -> dict:
    days = MODEL_DAYS if is_downloadable_model(item) else NEWS_DAYS
    window_videos = filter_videos(videos, days)
    allowed = {video.get("url") for video in window_videos}
    record = dict(item)
    mentions = []
    for mention in item.get("mentioned_in") or []:
        mention_url = mention.get("url") or ""
        if item.get("source") == "arxiv" or "arxiv.org" in mention_url:
            published = parse_dt(mention.get("published"))
            if published and published >= cutoff(NEWS_DAYS):
                mentions.append(mention)
            continue
        if mention_url in allowed and video_in_window(mention, days):
            mentions.append(mention)
    if mentions:
        record["mentioned_in"] = mentions
    else:
        record.pop("mentioned_in", None)
    return record


def window_payload(videos: list[dict], now: datetime | None = None) -> dict:
    current = now or utcnow()
    news_videos = filter_videos(videos, NEWS_DAYS, current)
    model_videos = filter_videos(videos, MODEL_DAYS, current)
    return {
        "days": NEWS_DAYS,
        "news_days": NEWS_DAYS,
        "model_days": MODEL_DAYS,
        "start": cutoff(NEWS_DAYS, current).date().isoformat(),
        "end": current.date().isoformat(),
        "model_start": cutoff(MODEL_DAYS, current).date().isoformat(),
        "videos": len(news_videos),
        "model_videos": len(model_videos),
    }
