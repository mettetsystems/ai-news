#!/usr/bin/env python3
"""Open GitHub URLs in headless Firefox and keep only live repository pages."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from github_links import STATUS_PATH, canonical_github_url, load_status, status_for

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
FIREFOX = shutil.which("firefox") or "/usr/bin/firefox"
MAX_AGE = timedelta(hours=20)
DEAD_TITLES = ("page not found", "repository unavailable")
DEAD_MARKERS = (
    "this is not the web page you are looking for",
    "page not found",
    "repository unavailable due to dmca",
)
UNKNOWN_MARKERS = (
    "whoa there",
    "too many requests",
    "rate limit",
    "access denied",
    "verify you are a human",
)


def load_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return None


def collect_urls() -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(value: str | None) -> None:
        canonical = canonical_github_url(value)
        if not canonical:
            return
        key = canonical.lower()
        if key in seen:
            return
        seen.add(key)
        found.append(canonical)

    harvest = load_json(DATA / "harvest.json") or {}
    for video in harvest.get("videos") or []:
        for link in (video.get("links") or {}).get("github") or []:
            add(link)

    arxiv = load_json(DATA / "arxiv.json") or {}
    for paper in (arxiv.get("latest") or arxiv.get("papers") or []):
        if not isinstance(paper, dict):
            continue
        for link in paper.get("github") or []:
            add(link)

    catalog = load_json(DATA / "catalog.json") or load_json(ROOT / "classified_ai_tools.json") or []
    hf_ids = {
        str(row.get("id")).lower()
        for row in (load_json(DATA / "hf_meta.json") or [])
        if isinstance(row, dict) and row.get("id")
    }
    for item in catalog:
        if not isinstance(item, dict):
            continue
        add(item.get("github_url"))
        add(item.get("url"))
        repo = item.get("repo")
        hf_url = item.get("huggingface_url") or ""
        if repo and str(repo).lower() not in hf_ids and "huggingface.co" not in str(hf_url).lower():
            add(repo)

    site = load_json(ROOT / "site" / "data.json") or {}
    for item in site.get("items") or []:
        if isinstance(item, dict):
            add(item.get("github_url"))
            add(item.get("url"))

    for row in load_json(DATA / "discovered_gh.json") or []:
        if isinstance(row, dict):
            add(row.get("repo"))

    for row in load_json(DATA / "page_meta.json") or []:
        if not isinstance(row, dict):
            continue
        add(row.get("url"))
        add(row.get("final"))
        for link in row.get("github") or []:
            add(link)

    return found


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class Marionette:
    def __init__(self, port: int):
        self.port = port
        self.sock: socket.socket | None = None
        self.msg_id = 0

    def connect(self, timeout: float = 30) -> None:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                sock = socket.create_connection(("127.0.0.1", self.port), timeout=2)
                sock.settimeout(30)
                hello = self._recv(sock)
                if not isinstance(hello, dict) or hello.get("marionetteProtocol") is None:
                    sock.close()
                    raise RuntimeError(f"unexpected marionette hello: {hello}")
                self.sock = sock
                self.command("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"browserName": "firefox"}}})
                self.command("WebDriver:SetTimeouts", {"pageLoad": 25000, "script": 15000, "implicit": 0})
                return
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(0.3)
        raise RuntimeError(f"marionette did not start: {last}")

    def close(self) -> None:
        if not self.sock:
            return
        try:
            self.command("WebDriver:DeleteSession", {})
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass
        self.sock = None

    def command(self, name: str, params: dict | None = None):
        if not self.sock:
            raise RuntimeError("marionette is not connected")
        self.msg_id += 1
        payload = json.dumps([0, self.msg_id, name, params or {}]).encode()
        self.sock.sendall(f"{len(payload)}:".encode() + payload)
        reply = self._recv(self.sock)
        if not isinstance(reply, list) or len(reply) < 4:
            raise RuntimeError(f"bad marionette reply: {reply}")
        if reply[2]:
            raise RuntimeError(f"{name}: {reply[2]}")
        result = reply[3]
        if isinstance(result, dict) and "value" in result and len(result) == 1:
            return result["value"]
        return result

    @staticmethod
    def _recv(sock: socket.socket):
        buf = b""
        while b":" not in buf:
            chunk = sock.recv(1)
            if not chunk:
                raise RuntimeError("marionette closed")
            buf += chunk
        length_text, rest = buf.split(b":", 1)
        length = int(length_text)
        while len(rest) < length:
            chunk = sock.recv(length - len(rest))
            if not chunk:
                raise RuntimeError("marionette closed")
            rest += chunk
        return json.loads(rest.decode())


class HeadlessFirefox:
    def __init__(self):
        self.profile = Path(tempfile.mkdtemp(prefix="ai-news-gh-"))
        self.port = free_port()
        self.proc: subprocess.Popen | None = None
        self.client: Marionette | None = None

    def __enter__(self):
        (self.profile / "user.js").write_text(
            "\n".join(
                [
                    f'user_pref("marionette.port", {self.port});',
                    'user_pref("marionette.enabled", true);',
                    'user_pref("browser.shell.checkDefaultBrowser", false);',
                    'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
                    'user_pref("toolkit.telemetry.enabled", false);',
                    "",
                ]
            )
        )
        env = os.environ.copy()
        env["MOZ_HEADLESS"] = "1"
        env["MOZ_MARIONETTE"] = "1"
        self.proc = subprocess.Popen(
            [
                FIREFOX,
                "--headless",
                "--marionette",
                "--new-instance",
                "--profile",
                str(self.profile),
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self.client = Marionette(self.port)
        self.client.connect()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.client:
            self.client.close()
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        shutil.rmtree(self.profile, ignore_errors=True)
        return False

    def inspect(self, url: str) -> dict:
        assert self.client is not None
        self.client.command("WebDriver:Navigate", {"url": url})
        title = str(self.client.command("WebDriver:GetTitle", {}) or "")
        final_url = str(self.client.command("WebDriver:GetCurrentURL", {}) or url)
        body = str(
            self.client.command(
                "WebDriver:ExecuteScript",
                {
                    "script": "return document.body ? document.body.innerText.slice(0, 2500) : ''",
                    "args": [],
                },
            )
            or ""
        )
        return classify(url, title, final_url, body)


def classify(url: str, title: str, final_url: str, body: str) -> dict:
    title_l = title.lower()
    body_l = body.lower()
    final = canonical_github_url(final_url)
    if any(marker in title_l for marker in DEAD_TITLES) or any(marker in body_l for marker in DEAD_MARKERS):
        status = "dead"
    elif final and (title_l.startswith("github -") or "repository navigation" in body_l):
        status = "live"
    elif any(marker in title_l for marker in UNKNOWN_MARKERS) or any(marker in body_l for marker in UNKNOWN_MARKERS):
        status = "unknown"
    else:
        status = "unknown"
    return {
        "url": url,
        "status": status,
        "ok": status == "live",
        "title": title,
        "final_url": final or final_url,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "browser": "firefox-headless",
    }


def inspect_with_retry(browser: HeadlessFirefox, url: str) -> dict:
    last = None
    for attempt in range(2):
        try:
            result = browser.inspect(url)
            if result["status"] != "unknown" or attempt == 1:
                return result
            last = result
        except Exception as exc:  # noqa: BLE001
            last = {
                "url": url,
                "status": "unknown",
                "ok": False,
                "title": "",
                "final_url": url,
                "error": str(exc),
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "browser": "firefox-headless",
            }
        time.sleep(1.2 * (attempt + 1))
    return last or {
        "url": url,
        "status": "unknown",
        "ok": False,
        "title": "",
        "final_url": url,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "browser": "firefox-headless",
    }


def needs_check(url: str, results: dict) -> bool:
    record = status_for(url, {"results": results})
    if not record or record.get("status") not in {"live", "dead"}:
        return True
    checked = record.get("checked_at")
    if not checked:
        return True
    try:
        stamped = datetime.fromisoformat(checked)
    except ValueError:
        return True
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - stamped > MAX_AGE


def main() -> None:
    urls = collect_urls()
    previous = load_status()
    results = dict(previous.get("results") or {})
    pending = [url for url in urls if needs_check(url, results)]
    print(
        f"validating {len(pending)} GitHub URLs with headless Firefox"
        f" ({len(urls) - len(pending)} cached)",
        flush=True,
    )
    live = dead = unknown = 0
    if pending:
        with HeadlessFirefox() as browser:
            for index, url in enumerate(pending, start=1):
                record = inspect_with_retry(browser, url)
                results[url] = record
                final = canonical_github_url(record.get("final_url"))
                if final:
                    results[final] = {**record, "url": final}
                if record["status"] == "live":
                    mark = "LIVE"
                elif record["status"] == "dead":
                    mark = "DEAD"
                else:
                    mark = "UNKN"
                print(
                    f"{mark} {index}/{len(pending)} {url} · {record.get('title') or record.get('error') or ''}",
                    flush=True,
                )
    for url in urls:
        record = status_for(url, {"results": results}) or {}
        status = record.get("status")
        if status == "live":
            live += 1
        elif status == "dead":
            dead += 1
        else:
            unknown += 1
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "browser": "firefox-headless",
        "checked": len(urls),
        "live": live,
        "dead": dead,
        "unknown": unknown,
        "results": results,
    }
    STATUS_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {STATUS_PATH}", flush=True)
    print(f"live {live} dead {dead} unknown {unknown}", flush=True)
    if unknown and not live:
        raise SystemExit("headless GitHub validation produced no live pages")


if __name__ == "__main__":
    main()
