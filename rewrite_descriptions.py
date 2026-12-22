#!/usr/bin/env python3
"""Rewrite classified items into clean three-sentence descriptions."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
items = json.loads((ROOT / "classified_ai_tools.json").read_text())

JUNK = [
    "contribute to", "skip to", "navigation menu", "sign in", "copilot",
    "github repository hosting", "download, explore files", "paste one of these prompts",
    "explore our next generation", "made in notion", "who we are", "your browser does not support",
    "opens in a new window", "try chatgpt", "log in", "research products business",
    "ctrl k", "preparing the studio", "loading", "all features", "see all industries",
]

CURATED = {
    24: "OpenAI Beal’s Conjecture is a mathematical preprint in OpenAI’s public math repository. It presents a machine-assisted argument about Beal’s conjecture and primes of order three. The write-up and supporting files are published in openai/math under Apache 2.0.",
    25: "OpenAI Arithmetic Tensor Geometry is a mathematical preprint released in OpenAI’s public math repository. It develops an arithmetic-geometry argument with formal supporting materials. The files are published in openai/math under Apache 2.0.",
    30: "DeepSeek-V4.1-Flash-1214 is DeepSeek’s open multimodal model for image and text understanding and generation. The 763B-parameter checkpoint is published on Hugging Face for download and local or hosted inference. The model card lists the MIT license.",
    41: "GPT-6.3 Astra is OpenAI’s flagship model for difficult reasoning, coding, and professional work. It is offered through ChatGPT and OpenAI’s API rather than as downloadable weights. The model is closed-source.",
    76: "OpenAI Math — Exotic Four-Spheres is a mathematical result documented in OpenAI’s public math history. It records a machine-assisted advance on exotic four-sphere constructions. The supporting materials live in openai/math under Apache 2.0.",
    83: "HY3D 3.6 is Tencent’s latest model for professional 3D asset generation. It is aimed at creating production-ready 3D objects from prompts or images. Tencent announced the release publicly; a confirmed MIT or Apache license was not attached to this listing.",
    146: "Open-H3-Regenerate-2K IC is an open video-refinement system that upscales low-resolution H3 drafts toward 2K and 4K. It uses a few-step diffusion pass, latent upscaling, and faster VAE decoding as a replacement for a closed regenerate API. The implementation is published with NVIDIA’s Sana / SoL-Engine research code.",
    178: "Open-H3-Regenerate-2K is an open high-resolution video refinement model. It regenerates low-resolution H3 drafts into sharper video with a short diffusion pass. The code is released with NVIDIA’s Sana research repository under Apache 2.0.",
    249: "OpenAI math breakthroughs is the public collection of OpenAI’s machine-assisted mathematical preprints and formalizations. It gathers papers, Lean files, and supporting notes in one repository. The collection is published under Apache 2.0.",
    305: "Aikido Altar is a compressed open-weight model for sovereign security work. It is built to run on-premises or air-gapped for pentesting and security analysis. The public materials describe open weights, but a confirmed MIT or Apache license was not attached to this listing.",
    337: "AuK is an open-source foundation model for speech generation and editing. It unifies speech synthesis, content editing, and related voice controls in one model. The project page describes it as open source; a confirmed MIT or Apache license was not attached to this listing.",
}


def clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def is_junk(text: str) -> bool:
    low = text.lower()
    return any(token in low for token in JUNK) or len(text) < 28


def split_sents(text: str) -> list[str]:
    text = clean(text)
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    seen = set()
    for part in parts:
        part = part.strip(" -|:;")
        if is_junk(part):
            continue
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        if not part.endswith((".", "!", "?")):
            part += "."
        out.append(part)
    return out


def availability(item: dict) -> str:
    category = item["category"]
    repo = item.get("repo")
    license_name = item.get("license")
    if category == "research":
        if repo and license_name:
            return f"It is a research project, with public code at {repo} under {license_name}."
        if repo:
            return f"It is a research project, with public code at {repo}."
        return "It is a research result or project page rather than a packaged commercial application."
    if category == "open":
        if repo and license_name:
            return f"It is an open-source or open-weight application from {repo}, published under {license_name}."
        if repo:
            return f"It is an open-source or open-weight application from {repo}."
        return "It is an open-source or open-weight application that can be downloaded and run outside a vendor-only service."
    return "It is a closed-source product, hosted model, or commercial system without a public source release."


def rewrite(item: dict) -> str:
    if item["i"] in CURATED:
        return CURATED[item["i"]]
    # Keep previously curated descriptions that are already clean.
    existing = item.get("description") or ""
    if existing.count(".") >= 3 and "Contribute to" not in existing and "navigation Menu" not in existing and ": is " not in existing:
        # Still rewrite auto-generated ones that start awkwardly.
        if not existing.startswith(item["name"] + ":") and " is a " in existing[:80]:
            return existing

    name = item["name"]
    title = clean(item.get("title") or "")
    snippet = clean(item.get("snippet") or "")
    sents = split_sents(snippet)
    # Prefer a sentence that actually describes the system.
    chosen = []
    for sent in sents:
        if name.lower() in sent.lower() or any(word in sent.lower() for word in ["model", "system", "tool", "framework", "robot", "paper", "introduc", "release", "generat", "edit", "translat"]):
            chosen.append(sent)
        if len(chosen) == 2:
            break
    if not chosen:
        chosen = sents[:2]
    if chosen:
        first = chosen[0]
        if name.lower() not in first.lower():
            first = f"{name} {first[0].lower() + first[1:]}" if first[:1].isupper() else f"{name}: {first}"
        if first.lower().startswith(name.lower() + ": is "):
            first = name + " is " + first.split(": is ", 1)[1]
        if first.lower().startswith(name.lower() + " is a ") or first.lower().startswith(name.lower() + " is an "):
            pass
        elif not first.lower().startswith(name.lower()):
            first = f"{name} is {first[0].lower() + first[1:]}"
    elif title and title not in {"X", "Notion"}:
        first = f"{name} is {title.rstrip('.')}."
    else:
        first = f"{name} is an AI system from the source list."
    if len(chosen) > 1:
        second = chosen[1]
    elif item["category"] == "research":
        second = "The public materials focus on the method, results, and examples."
    elif item["category"] == "open":
        second = "The public release is meant to be downloaded, run, or adapted outside a vendor-only product."
    else:
        second = "People use it through the vendor's product, API, or hardware."
    return " ".join([first, second, availability(item)])


for item in items:
    item["description"] = rewrite(item)
    # MAGI-2 Apache applies to Preview weights, not automatically to the full 480B launch.
    if item["i"] == 109:
        item["mit_or_apache"] = False
        item["license"] = "Apache-2.0 for MAGI-2 Preview; full MAGI-2 license not confirmed"
    if item["i"] in {146, 178}:
        item["repo"] = "NVlabs/Sana"
        item["license"] = "Apache-2.0"
        item["mit_or_apache"] = True
        item["active"] = True
        item["updated"] = item.get("updated") or "2026-12-17"

(ROOT / "classified_ai_tools.json").write_text(json.dumps(items, indent=2, ensure_ascii=False))

# Rebuild markdown
from collections import Counter
research = [x for x in items if x["category"] == "research"]
closed = [x for x in items if x["category"] == "closed"]
opened = [x for x in items if x["category"] == "open"]
mit_apache = [x for x in items if x["mit_or_apache"]]
active_oss = [x for x in items if x["category"] == "open" and x["active"]]
active_research = [x for x in items if x["category"] == "research" and x["active"]]

def section(title, rows):
    lines = [f"## {title}", ""]
    for row in rows:
        lines += [f"### {row['name']}", "", row["description"], ""]
        meta = [f"Source: {row['url']}"]
        if row.get("repo"):
            meta.append(f"Repo/model: {row['repo']}")
        if row.get("license"):
            meta.append(f"License: {row['license']}")
        if row.get("updated"):
            meta.append(f"Last update: {row['updated']}")
        lines += [" · ".join(meta), ""]
    return "\n".join(lines)

md = [
    "# Classified AI tools from AI New Isolation",
    "",
    f"Source list: {len(items)} items. Classified on 2026-12-20.",
    "",
    "Categories:",
    "- Research: papers, methods, scientific results, and academic project pages.",
    "- Closed-source applications: commercial products, hosted models, hardware, or APIs without public weights.",
    "- Open-source applications: usable public tools, models, or apps with downloadable code or weights.",
    "",
    f"Counts: {len(research)} research, {len(closed)} closed-source, {len(opened)} open-source.",
    f"MIT or Apache 2.0: {len(mit_apache)}. Active open-source applications: {len(active_oss)}.",
    "Active means a public repo or model card with a recorded update on or after 2026-06-20.",
    "",
    section("Research", research),
    section("Closed-source applications", closed),
    section("Open-source applications", opened),
    section("MIT or Apache 2.0", mit_apache),
    section("Still-active open-source applications", active_oss),
    section("Still-active research projects with public code", active_research),
]
(ROOT / "classified_ai_tools.md").write_text("\n".join(md))
print("rewrote", len(items))
print("mit", len(mit_apache), "active open", len(active_oss))
for i in [2, 8, 14, 24, 30, 41, 83, 109, 146, 184, 250, 305]:
    print("\n", items[i-1]["name"])
    print(items[i-1]["description"])
