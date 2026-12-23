#!/usr/bin/env python3
"""Harvest the 50 latest AI research papers from arXiv, with an SEO filter when possible."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from window import NEWS_DAYS, cutoff, parse_dt

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
OUT = DATA / "arxiv.json"
KEEP = 50
CANDIDATES = 200
UA = {
    "User-Agent": "ai-news-site/1.0 (local research harvest; contact localhost)",
    "Accept": "application/atom+xml, application/xml, text/xml, */*",
}
ATOM = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
AI_CATS = (
    "cs.AI",
    "cs.LG",
    "cs.CL",
    "cs.CV",
    "cs.NE",
    "cs.IR",
    "cs.RO",
    "cs.MA",
    "stat.ML",
)
AI_QUERY = " OR ".join(f"cat:{cat}" for cat in AI_CATS)
SEO_TERMS = {
    "large language model": 8,
    "language model": 6,
    "llm": 7,
    "gpt": 6,
    "chatgpt": 6,
    "claude": 5,
    "gemini": 5,
    "ai agent": 8,
    "agentic": 7,
    "multi-agent": 6,
    "rag": 6,
    "retrieval augmented": 6,
    "retrieval-augmented": 6,
    "multimodal": 6,
    "vision language": 6,
    "vision-language": 6,
    "text to image": 6,
    "text-to-image": 6,
    "text to video": 6,
    "text-to-video": 6,
    "diffusion": 5,
    "transformer": 4,
    "reasoning": 5,
    "chain of thought": 6,
    "chain-of-thought": 6,
    "fine-tuning": 5,
    "fine tuning": 5,
    "lora": 5,
    "rlhf": 5,
    "alignment": 4,
    "open source": 5,
    "open-source": 5,
    "foundation model": 6,
    "world model": 6,
    "robot": 4,
    "robotics": 5,
    "speech": 4,
    "text to speech": 5,
    "text-to-speech": 5,
    "code generation": 6,
    "coding agent": 7,
    "tool use": 5,
    "tool-use": 5,
    "embedding": 4,
    "benchmark": 3,
    "inference": 3,
    "quantization": 4,
    "mixture of experts": 5,
    "moe": 4,
    "reinforcement learning": 5,
    "computer vision": 4,
    "object detection": 4,
    "image generation": 5,
    "video generation": 5,
    "neural network": 3,
    "deep learning": 4,
    "artificial intelligence": 5,
    "machine learning": 4,
}
GH_RE = re.compile(
    r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.I,
)
HF_RE = re.compile(
    r"https?://(?:www\.)?huggingface\.co/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.I,
)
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
    "github",
}
HF_SKIP = {"blog", "spaces", "docs", "datasets", "collections", "models", "organizations", "posts"}
TRENDS_URL = "https://trends.google.com/trending/rss?geo=US"
AI_TREND_HINTS = (
    "ai",
    "llm",
    "gpt",
    "openai",
    "claude",
    "gemini",
    "model",
    "agent",
    "robot",
    "chatgpt",
    "neural",
    "machine learning",
)


def fetch(url: str, retries: int = 5, timeout: int = 30) -> str:
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.6 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def clean_text(value: str | None) -> str:
    text = re.sub(r"\s+", " ", value or "").strip()
    return text


def normalize_arxiv_id(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    text = text.split("/abs/")[-1]
    text = text.split("arxiv.org/")[-1]
    text = re.sub(r"v\d+$", "", text)
    return text or None


def extract_github(text: str) -> list[str]:
    found = []
    seen = set()
    for match in GH_RE.finditer(text or ""):
        owner, repo = match.group(1), match.group(2)
        if owner.lower() in GH_SKIP or repo.lower() in {"blob", "tree", "issues", "pull", "wiki"}:
            continue
        repo = repo.rstrip(".-")
        url = f"https://github.com/{owner}/{repo}"
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(url)
    return found


def extract_hf(text: str) -> list[str]:
    found = []
    seen = set()
    for match in HF_RE.finditer(text or ""):
        owner, repo = match.group(1), match.group(2)
        if owner.lower() in HF_SKIP:
            continue
        repo = repo.rstrip(".-")
        url = f"https://huggingface.co/{owner}/{repo}"
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(url)
    return found


def load_trend_terms() -> tuple[list[str], str]:
    try:
        xml_text = fetch(TRENDS_URL, retries=2, timeout=15)
    except Exception as exc:  # noqa: BLE001
        return [], f"unavailable ({exc})"
    titles = re.findall(r"<title>(.*?)</title>", xml_text, flags=re.I | re.S)
    terms = []
    for title in titles:
        cleaned = clean_text(re.sub(r"<[^>]+>", " ", title)).lower()
        if not cleaned or cleaned in {"daily search trends", "google trends"}:
            continue
        if any(hint in cleaned for hint in AI_TREND_HINTS):
            terms.append(cleaned)
    if terms:
        return list(dict.fromkeys(terms))[:20], "google-trends"
    return [], "google-trends-no-ai-matches"


def seo_score(title: str, abstract: str, extra_terms: list[str], has_code: bool) -> dict:
    title_l = title.lower()
    abstract_l = abstract.lower()
    blob = f"{title_l} {abstract_l}"
    matched = []
    score = 0
    weighted = dict(SEO_TERMS)
    for term in extra_terms:
        weighted[term] = max(weighted.get(term, 0), 9)
    for term, weight in weighted.items():
        if term in title_l:
            score += weight * 3
            matched.append(term)
        elif term in abstract_l:
            score += weight
            matched.append(term)
    words = [part for part in re.split(r"\s+", title) if part]
    if 6 <= len(words) <= 18:
        score += 2
    if has_code:
        score += 3
    if any(token in blob for token in ("we propose", "we introduce", "we present")):
        score += 1
    return {
        "score": score,
        "matched_terms": list(dict.fromkeys(matched))[:12],
        "passed": score >= 6,
    }


def parse_feed(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    papers = []
    for entry in root.findall("atom:entry", ATOM):
        raw_id = clean_text(entry.findtext("atom:id", default="", namespaces=ATOM))
        arxiv_id = normalize_arxiv_id(raw_id)
        if not arxiv_id:
            continue
        title = clean_text(entry.findtext("atom:title", default="", namespaces=ATOM))
        abstract = clean_text(entry.findtext("atom:summary", default="", namespaces=ATOM))
        published = clean_text(entry.findtext("atom:published", default="", namespaces=ATOM))
        updated = clean_text(entry.findtext("atom:updated", default="", namespaces=ATOM))
        comment = clean_text(entry.findtext("arxiv:comment", default="", namespaces=ATOM))
        authors = [
            clean_text(author.findtext("atom:name", default="", namespaces=ATOM))
            for author in entry.findall("atom:author", ATOM)
        ]
        categories = [
            node.get("term")
            for node in entry.findall("atom:category", ATOM)
            if node.get("term")
        ]
        primary = entry.find("arxiv:primary_category", ATOM)
        primary_cat = primary.get("term") if primary is not None else (categories[0] if categories else None)
        pdf_url = None
        for link in entry.findall("atom:link", ATOM):
            href = link.get("href") or ""
            if link.get("title") == "pdf" or href.endswith(".pdf") or "/pdf/" in href:
                pdf_url = href.replace("http://", "https://")
        blob = f"{title}\n{abstract}\n{comment}"
        papers.append(
            {
                "arxiv_id": arxiv_id,
                "title": title,
                "abstract": abstract,
                "published": published,
                "updated": updated or published,
                "authors": [name for name in authors if name][:12],
                "categories": categories,
                "primary_category": primary_cat,
                "comment": comment,
                "url": f"https://arxiv.org/abs/{arxiv_id}",
                "pdf_url": pdf_url or f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                "github": extract_github(blob),
                "huggingface": extract_hf(blob),
            }
        )
    return papers


def query_arxiv(search_query: str, max_results: int) -> list[dict]:
    params = urllib.parse.urlencode(
        {
            "search_query": search_query,
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    url = f"https://export.arxiv.org/api/query?{params}"
    return parse_feed(fetch(url, timeout=45))


def enrich_from_abs(paper: dict) -> dict:
    try:
        html = fetch(paper["url"], retries=3, timeout=25)
    except Exception:
        return paper
    github = list(dict.fromkeys((paper.get("github") or []) + extract_github(html)))
    huggingface = list(dict.fromkeys((paper.get("huggingface") or []) + extract_hf(html)))
    paper["github"] = github
    paper["huggingface"] = huggingface
    return paper


def select_papers(candidates: list[dict], extra_terms: list[str], seo_source: str) -> tuple[list[dict], dict]:
    scored = []
    for paper in candidates:
        seo = seo_score(
            paper.get("title") or "",
            paper.get("abstract") or "",
            extra_terms,
            bool(paper.get("github") or paper.get("huggingface")),
        )
        record = dict(paper)
        record["seo"] = seo
        scored.append(record)

    seo_available = seo_source.startswith("google-trends") or bool(SEO_TERMS)
    passed = [paper for paper in scored if paper["seo"]["passed"]]
    passed.sort(
        key=lambda paper: (
            paper["seo"]["score"],
            paper.get("published") or "",
        ),
        reverse=True,
    )
    selected = passed[:KEEP]
    fallback_used = False
    if len(selected) < KEEP:
        fallback_used = True
        chosen = {paper["arxiv_id"] for paper in selected}
        remainder = [paper for paper in scored if paper["arxiv_id"] not in chosen]
        remainder.sort(key=lambda paper: paper.get("published") or "", reverse=True)
        selected.extend(remainder[: KEEP - len(selected)])
    selected.sort(key=lambda paper: paper.get("published") or "", reverse=True)
    meta = {
        "seo_filter": "applied" if seo_available else "unavailable",
        "seo_source": seo_source if extra_terms else "keyword-intent",
        "trend_terms": extra_terms,
        "candidates": len(candidates),
        "seo_passed": len(passed),
        "kept": len(selected),
        "fallback_latest": fallback_used,
    }
    if not extra_terms:
        meta["seo_source"] = "keyword-intent"
        if seo_source.startswith("unavailable") or seo_source.endswith("no-ai-matches"):
            meta["seo_filter"] = "keyword-fallback"
    return selected[:KEEP], meta


def merge_papers(previous: list[dict], incoming: list[dict]) -> list[dict]:
    by_id: dict[str, dict] = {}
    for paper in previous + incoming:
        arxiv_id = normalize_arxiv_id(paper.get("arxiv_id") or paper.get("url"))
        if not arxiv_id:
            continue
        by_id[arxiv_id] = paper
    kept = []
    start = cutoff(NEWS_DAYS)
    for paper in by_id.values():
        published = parse_dt(paper.get("published") or paper.get("updated"))
        if published and published >= start:
            kept.append(paper)
    kept.sort(key=lambda paper: paper.get("published") or "", reverse=True)
    return kept


def main() -> None:
    extra_terms, seo_source = load_trend_terms()
    print(f"SEO source: {seo_source}", flush=True)
    candidates = query_arxiv(AI_QUERY, CANDIDATES)
    print(f"fetched {len(candidates)} latest AI papers from arXiv", flush=True)
    selected, seo_meta = select_papers(candidates, extra_terms, seo_source)
    enriched = []
    for index, paper in enumerate(selected, start=1):
        paper = enrich_from_abs(paper)
        paper["seo"] = seo_score(
            paper.get("title") or "",
            paper.get("abstract") or "",
            extra_terms,
            bool(paper.get("github") or paper.get("huggingface")),
        )
        enriched.append(paper)
        print(
            f"{index:02d}/{len(selected)} {paper['arxiv_id']} seo={paper['seo']['score']} {paper['title'][:72]}",
            flush=True,
        )
        time.sleep(0.35)

    previous = []
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text()).get("papers") or []
        except json.JSONDecodeError:
            previous = []
    papers = merge_papers(previous, enriched)
    latest_ids = {paper["arxiv_id"] for paper in enriched}
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "source": "arxiv",
        "query": AI_QUERY,
        "latest_count": len(enriched),
        "papers_kept": len(papers),
        "seo": seo_meta,
        "latest_ids": [paper["arxiv_id"] for paper in enriched],
        "papers": papers,
        "latest": [paper for paper in papers if paper.get("arxiv_id") in latest_ids][:KEEP],
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(
        f"kept {len(enriched)} latest papers after SEO filter"
        f" ({seo_meta['seo_passed']} passed, fallback={seo_meta['fallback_latest']})",
        flush=True,
    )


if __name__ == "__main__":
    main()
