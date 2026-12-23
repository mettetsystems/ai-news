#!/usr/bin/env python3
"""Resolve channels if needed, harvest descriptions, and rebuild the site data."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
SCRIPTS = ROOT / "scripts"


def run(script: str) -> None:
    print(f"==> {script}", flush=True)
    subprocess.run([sys.executable, str(SCRIPTS / script)], check=True)


def main() -> None:
    channels = ROOT / "data" / "channels.json"
    if not channels.exists():
        run("resolve_channels.py")
    run("harvest_descriptions.py")
    run("harvest_arxiv.py")
    run("validate_github_links.py")
    run("update_catalog.py")
    run("enrich_links.py")
    print("site updated", flush=True)


if __name__ == "__main__":
    main()
