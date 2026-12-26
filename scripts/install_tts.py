#!/usr/bin/env python3
"""Install the local Piper voice used to read New summaries."""

from __future__ import annotations

import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
VENV = ROOT / ".venv-tts"
VOICE_DIR = ROOT / "data" / "tts"
VOICE = "en_US-ljspeech-medium"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ljspeech/medium"


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def main() -> None:
    if not (VENV / "bin" / "python").exists():
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    pip = VENV / "bin" / "pip"
    subprocess.run([str(pip), "install", "--upgrade", "pip"], check=True)
    subprocess.run([str(pip), "install", "piper-tts"], check=True)
    model = VOICE_DIR / f"{VOICE}.onnx"
    config = VOICE_DIR / f"{VOICE}.onnx.json"
    if not config.exists():
        download(f"{BASE}/{VOICE}.onnx.json", config)
    if not model.exists():
        download(f"{BASE}/{VOICE}.onnx", model)
    print(f"Piper ready: {VENV / 'bin' / 'piper'}")
    print(f"Voice ready: {model}")


if __name__ == "__main__":
    main()
