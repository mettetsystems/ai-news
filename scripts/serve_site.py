#!/usr/bin/env python3
"""Serve the local AI News Desk and persist tokens or clone repos."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
SITE = ROOT / "site"
sys.path.insert(0, str(SCRIPTS))

from clone_repo import pull_target  # noqa: E402
from download_queue import QUEUE  # noqa: E402
from download_recovery import delete_download, restore_skipped, scan_downloads, skip_download  # noqa: E402
from settings import clone_dir, load_settings, save_settings  # noqa: E402
from tokens import save_tokens, token_status  # noqa: E402

HOST = "127.0.0.1"
PORT = 8765
PIPER_BIN = ROOT / ".venv-tts" / "bin" / "piper"
PIPER_MODEL = ROOT / "data" / "tts" / "en_US-ljspeech-medium.onnx"
PIPER_CONFIG = ROOT / "data" / "tts" / "en_US-ljspeech-medium.onnx.json"


def piper_ready() -> bool:
    return PIPER_BIN.exists() and PIPER_MODEL.exists() and PIPER_CONFIG.exists()


def synthesize_speech(text: str) -> bytes:
    if piper_ready():
        spoken = subprocess.run(
            [
                str(PIPER_BIN),
                "-m",
                str(PIPER_MODEL),
                "-c",
                str(PIPER_CONFIG),
                "-f",
                "-",
            ],
            input=text.encode("utf-8"),
            capture_output=True,
            check=False,
            timeout=60,
        )
        if spoken.returncode == 0 and spoken.stdout.startswith(b"RIFF"):
            return spoken.stdout
        detail = spoken.stderr.decode("utf-8", "replace").strip() or "Piper speech synthesis failed"
        raise RuntimeError(detail)
    engine = shutil.which("espeak-ng") or shutil.which("espeak")
    if not engine:
        raise RuntimeError("no local speech engine is installed")
    spoken = subprocess.run(
        [engine, "--stdout", "-s", "155", "-v", "en-us"],
        input=text.encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    if spoken.returncode or not spoken.stdout.startswith(b"RIFF"):
        detail = spoken.stderr.decode("utf-8", "replace").strip() or "speech synthesis failed"
        raise RuntimeError(detail)
    return spoken.stdout


def load_items() -> list[dict]:
    path = SITE / "data.json"
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    return payload.get("items") or []


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SITE), **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/tokens":
            self._json(200, {**token_status(), **load_settings(), "downloads": str(clone_dir())})
            return
        if path == "/api/settings":
            self._json(200, load_settings())
            return
        if path == "/api/recovery":
            self._json(200, scan_downloads(clone_dir(), load_items()))
            return
        if path == "/api/queue":
            self._json(200, QUEUE.snapshot())
            return
        if path.startswith("/api/queue/"):
            job = QUEUE.job(path.rsplit("/", 1)[-1])
            if not job:
                self._json(404, {"ok": False, "error": "job not found"})
                return
            self._json(200, {"ok": True, **job})
            return
        if path == "/api/downloads":
            items = []
            downloads = clone_dir()
            if downloads.exists():
                for kind_dir in sorted(downloads.iterdir()):
                    if not kind_dir.is_dir():
                        continue
                    for owner_dir in sorted(kind_dir.iterdir()):
                        if not owner_dir.is_dir():
                            continue
                        for repo_dir in sorted(owner_dir.iterdir()):
                            if repo_dir.is_dir():
                                items.append(
                                    {
                                        "kind": kind_dir.name,
                                        "repo": f"{owner_dir.name}/{repo_dir.name}",
                                        "path": str(repo_dir),
                                    }
                                )
            self._json(200, {"downloads": items, "path": str(downloads)})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
        except json.JSONDecodeError:
            self._json(400, {"ok": False, "error": "invalid JSON"})
            return

        if path == "/api/tokens":
            status = save_tokens(
                github_token=payload.get("github_token"),
                huggingface_token=payload.get("huggingface_token"),
                clear_github=bool(payload.get("clear_github")),
                clear_huggingface=bool(payload.get("clear_huggingface")),
            )
            self._json(200, {"ok": True, **status, **load_settings(), "downloads": str(clone_dir())})
            return

        if path == "/api/settings":
            try:
                settings = save_settings(clone_dir=payload.get("clone_dir"))
            except Exception as exc:  # noqa: BLE001
                self._json(400, {"ok": False, "error": str(exc)})
                return
            self._json(200, {"ok": True, **settings})
            return

        if path == "/api/recover":
            try:
                if payload.get("all"):
                    result = QUEUE.enqueue_recover_all(load_items())
                    self._json(200, result)
                    return
                kind = str(payload.get("kind") or "").strip()
                repo = str(payload.get("repo") or "").strip()
                if not kind or not repo:
                    self._json(400, {"ok": False, "error": "kind and repo are required"})
                    return
                item = next(
                    (
                        row
                        for row in load_items()
                        if (pull_target(row) or {}).get("kind") == kind
                        and (pull_target(row) or {}).get("repo") == repo
                    ),
                    None,
                )
                job = QUEUE.enqueue_recover(
                    kind=kind,
                    repo=repo,
                    title=(item or {}).get("name") or repo,
                    item_i=(item or {}).get("i"),
                )
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._json(200, {"ok": True, "queued": True, "job": job, "queue": QUEUE.snapshot()})
            return

        if path == "/api/queue/start":
            try:
                queue = QUEUE.start()
            except RuntimeError as exc:
                self._json(409, {"ok": False, "error": str(exc)})
                return
            self._json(200, queue)
            return

        if path == "/api/queue/pause":
            self._json(200, QUEUE.pause())
            return

        if path == "/api/queue/cancel":
            job_id = str(payload.get("id") or "").strip()
            if not job_id:
                self._json(400, {"ok": False, "error": "id is required"})
                return
            try:
                job = QUEUE.cancel(job_id)
            except KeyError:
                self._json(404, {"ok": False, "error": "job not found"})
                return
            except RuntimeError as exc:
                self._json(409, {"ok": False, "error": str(exc)})
                return
            self._json(200, {"ok": True, "job": job, "queue": QUEUE.snapshot()})
            return

        if path == "/api/queue/skip":
            job_id = str(payload.get("id") or "").strip()
            if not job_id:
                self._json(400, {"ok": False, "error": "id is required"})
                return
            try:
                job = QUEUE.skip(job_id)
            except KeyError:
                self._json(404, {"ok": False, "error": "job not found"})
                return
            except RuntimeError as exc:
                self._json(409, {"ok": False, "error": str(exc)})
                return
            self._json(200, {"ok": True, "job": job, "queue": QUEUE.snapshot()})
            return

        if path == "/api/recovery/skip":
            kind = str(payload.get("kind") or "").strip()
            repo = str(payload.get("repo") or "").strip()
            if not kind or not repo:
                self._json(400, {"ok": False, "error": "kind and repo are required"})
                return
            try:
                result = skip_download(kind, repo, payload.get("name"))
                for job in QUEUE.snapshot().get("jobs") or []:
                    if (
                        job.get("kind") == kind
                        and job.get("repo") == repo
                        and job.get("status") in {"queued", "running"}
                    ):
                        QUEUE.skip(job["id"])
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._json(200, {**result, "recovery": scan_downloads(clone_dir(), load_items()), "queue": QUEUE.snapshot()})
            return

        if path == "/api/recovery/restore":
            result = restore_skipped()
            self._json(200, {**result, "recovery": scan_downloads(clone_dir(), load_items())})
            return

        if path == "/api/recovery/delete":
            kind = str(payload.get("kind") or "").strip()
            repo = str(payload.get("repo") or "").strip()
            if not kind or not repo:
                self._json(400, {"ok": False, "error": "kind and repo are required"})
                return
            try:
                for job in QUEUE.snapshot().get("jobs") or []:
                    if (
                        job.get("kind") == kind
                        and job.get("repo") == repo
                        and job.get("status") in {"queued", "running"}
                    ):
                        raise RuntimeError("stop or skip the queued job before deleting its files")
                result = delete_download(kind, repo, clone_dir())
            except ValueError as exc:
                self._json(400, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._json(200, {**result, "recovery": scan_downloads(clone_dir(), load_items())})
            return

        if path == "/api/speak":
            text = str(payload.get("text") or "").strip()
            if not text:
                self._json(400, {"ok": False, "error": "text is required"})
                return
            if len(text) > 4000:
                self._json(400, {"ok": False, "error": "text is too long"})
                return
            try:
                audio = synthesize_speech(text)
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(audio)
            return

        if path == "/api/clone":
            item = None
            item_id = payload.get("i")
            if item_id is not None:
                item = next((row for row in load_items() if row.get("i") == item_id), None)
            target = pull_target(item) if item else None
            if not target and payload.get("kind") and payload.get("repo"):
                target = {"kind": payload["kind"], "repo": payload["repo"]}
                allowed = False
                for row in load_items():
                    candidate = pull_target(row)
                    if candidate and candidate["kind"] == target["kind"] and candidate["repo"] == target["repo"]:
                        allowed = True
                        item = row
                        break
                if not allowed:
                    self._json(403, {"ok": False, "error": "repo is not in the current catalog"})
                    return
            if not target:
                self._json(400, {"ok": False, "error": "no GitHub or Hugging Face repo for this card"})
                return
            try:
                action = str(payload.get("action") or "").strip().lower()
                if action not in {"zip", "clone"}:
                    action = "zip" if item and item.get("download_url") else "clone"
                job = QUEUE.enqueue_pull(
                    kind=target["kind"],
                    repo=target["repo"],
                    action=action,
                    title=(item or {}).get("name"),
                    summary=(item or {}).get("description"),
                    item_i=(item or {}).get("i"),
                )
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._json(200, {"ok": True, "queued": True, "job": job, "queue": QUEUE.snapshot()})
            return

        self._json(404, {"ok": False, "error": "not found"})


def main() -> None:
    destination = clone_dir()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"AI News Desk at http://{HOST}:{PORT}", flush=True)
    print(f"Downloads go to {destination}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
