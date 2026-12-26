#!/usr/bin/env python3
"""Run model downloads and repo pulls one job at a time, smallest remaining first."""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from clone_repo import DownloadPaused, DownloadSkipped, pull_repo, set_pause_check, set_progress_hook, set_skip_check
from download_recovery import recover_one, scan_downloads, skip_download, skipped_keys, unskip_download
from download_size import estimate_job
from settings import clone_dir

ROOT = Path("/home/ojoseph/ai-news")
QUEUE_PATH = ROOT / "data" / "download_queue.json"
UNKNOWN_SIZE = 1 << 62
PREEMPT_MIN_REMAINING = 64 * 1024 * 1024
PREEMPT_RATIO = 0.5


class DownloadQueue:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ready = threading.Condition(self._lock)
        self._jobs: list[dict] = []
        self._pending: deque[str] = deque()
        self._paused = True
        self._load()
        self._worker = threading.Thread(target=self._run, name="download-queue", daemon=True)
        self._worker.start()

    def start(self) -> dict:
        with self._ready:
            if not self._pending and not any(job["status"] == "running" for job in self._jobs):
                raise RuntimeError("queue is empty")
            self._sort_pending()
            self._refresh_positions()
            self._paused = False
            self._persist_unlocked()
            self._ready.notify()
        return self.snapshot()

    def pause(self) -> dict:
        with self._ready:
            self._paused = True
            self._persist_unlocked()
        return self.snapshot()

    def enqueue_pull(
        self,
        *,
        kind: str,
        repo: str,
        action: str,
        title: str | None = None,
        summary: str | None = None,
        item_i=None,
    ) -> dict:
        unskip_download(kind, repo)
        return self._enqueue(
            {
                "type": "pull",
                "kind": kind,
                "repo": repo,
                "action": action,
                "title": title,
                "summary": summary,
                "i": item_i,
                "name": title or repo,
            }
        )

    def enqueue_recover(
        self,
        *,
        kind: str,
        repo: str,
        title: str | None = None,
        item_i=None,
    ) -> dict:
        unskip_download(kind, repo)
        return self._enqueue(
            {
                "type": "recover",
                "kind": kind,
                "repo": repo,
                "action": "recover",
                "title": title,
                "summary": None,
                "i": item_i,
                "name": title or repo,
            }
        )

    def enqueue_recover_all(self, items: list[dict] | None = None) -> dict:
        scan = scan_downloads(clone_dir(), items)
        queued = []
        skipped = []
        for row in scan.get("incomplete") or []:
            if not row.get("recoverable"):
                skipped.append({**row, "error": "; ".join(row.get("issues") or ["not recoverable"])})
                continue
            queued.append(
                self.enqueue_recover(
                    kind=row["kind"],
                    repo=row["repo"],
                    title=row.get("name"),
                    item_i=row.get("i"),
                )
            )
        return {
            "ok": True,
            "queued": queued,
            "skipped": skipped,
            "queue": self.snapshot(),
        }

    def cancel(self, job_id: str) -> dict:
        with self._ready:
            job = self._job(job_id)
            if job is None:
                raise KeyError("job not found")
            if job["status"] != "queued":
                raise RuntimeError("only queued jobs can be cancelled")
            job["status"] = "cancelled"
            job["finished"] = time.time()
            job["message"] = "Cancelled"
            try:
                self._pending.remove(job_id)
            except ValueError:
                pass
            self._refresh_positions()
            self._persist_unlocked()
            return dict(job)

    def skip(self, job_id: str) -> dict:
        with self._ready:
            job = self._job(job_id)
            if job is None:
                raise KeyError("job not found")
            if job["status"] == "queued":
                job["status"] = "skipped"
                job["finished"] = time.time()
                job["message"] = "Skipped"
                job["error"] = None
                try:
                    self._pending.remove(job_id)
                except ValueError:
                    pass
                skip_download(job["kind"], job["repo"], job.get("name"))
                self._refresh_positions()
                self._persist_unlocked()
                return dict(job)
            if job["status"] != "running":
                raise RuntimeError("only queued or running jobs can be skipped")
            job["skip_requested"] = True
            job["pause_requested"] = False
            job["message"] = "Skipping"
            skip_download(job["kind"], job["repo"], job.get("name"))
            self._persist_unlocked()
            return dict(job)

    def snapshot(self) -> dict:
        with self._lock:
            jobs = [self._public(job) for job in self._jobs]
            active = [job for job in jobs if job["status"] in {"queued", "running"}]
            running = next((job for job in jobs if job["status"] == "running"), None)
            queued_jobs = [self._job(job_id) for job_id in self._pending]
            ordered = []
            if running:
                ordered.append(self._public(running))
            for job in queued_jobs:
                if job and job["status"] == "queued":
                    ordered.append(self._public(job))
            finished = [job for job in jobs if job["status"] not in {"queued", "running"}]
            return {
                "ok": True,
                "paused": self._paused,
                "running": running,
                "queued": sum(1 for job in jobs if job["status"] == "queued"),
                "active": len(active),
                "order": "smallest-remaining-first",
                "jobs": (ordered + finished)[-40:],
            }

    def job(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._job(job_id)
            return self._public(job) if job else None

    def restore_jobs(self, rows: list[dict], paused: bool = True) -> dict:
        for row in rows:
            payload = {
                "type": row.get("type") or ("recover" if row.get("action") == "recover" else "pull"),
                "kind": row.get("kind"),
                "repo": row.get("repo"),
                "action": row.get("action") or "zip",
                "title": row.get("title") or row.get("name"),
                "summary": row.get("summary"),
                "i": row.get("i"),
                "name": row.get("name") or row.get("repo"),
            }
            if payload["kind"] and payload["repo"]:
                self._enqueue(payload)
        with self._ready:
            self._paused = paused
            self._sort_pending()
            self._refresh_positions()
            self._persist_unlocked()
            if not paused:
                self._ready.notify()
        return self.snapshot()

    def _enqueue(self, payload: dict) -> dict:
        with self._ready:
            existing = self._active_match(payload)
            if existing:
                return self._public(existing)
            job = {
                "id": uuid.uuid4().hex[:12],
                "status": "queued",
                "created": time.time(),
                "started": None,
                "finished": None,
                "position": 0,
                "bytes_done": 0,
                "bytes_total": None,
                "bytes_estimate": None,
                "bytes_saved": 0,
                "bytes_remaining": None,
                "message": "Queued",
                "result": None,
                "error": None,
                "deferred": False,
                **payload,
            }
            self._jobs.append(job)
            self._pending.append(job["id"])
            self._sort_pending()
            self._refresh_positions()
            self._maybe_preempt(job)
            self._persist_unlocked()
            job_id = job["id"]
            public = self._public(job)
        threading.Thread(target=self._estimate_and_resort, args=(job_id,), daemon=True).start()
        return public

    def _run(self) -> None:
        while True:
            with self._ready:
                while self._paused or not self._pending:
                    self._ready.wait()
                self._sort_pending()
                job_id = self._pending.popleft()
                job = self._job(job_id)
                if job is None or job["status"] != "queued":
                    continue
                if f"{job['kind']}:{job['repo']}" in skipped_keys():
                    job["status"] = "skipped"
                    job["finished"] = time.time()
                    job["message"] = "Skipped"
                    job["error"] = None
                    self._refresh_positions()
                    self._persist_unlocked()
                    continue
                job["status"] = "running"
                job["started"] = time.time()
                job["position"] = 0
                job["pause_requested"] = False
                job["message"] = "Starting"
                self._refresh_positions()
                self._persist_unlocked()
                current = dict(job)
            if current.get("bytes_estimate") is None:
                self._estimate_and_resort(current["id"], resort_pending=False)
                with self._lock:
                    refreshed = self._job(current["id"])
                    if refreshed:
                        current = dict(refreshed)
            self._execute(current)

    def _execute(self, job: dict) -> None:
        def progress(done=None, total=None, message=None) -> None:
            with self._lock:
                current = self._job(job["id"])
                if not current or current["status"] != "running":
                    return
                if done is not None:
                    current["bytes_done"] = int(done)
                if total is not None:
                    current["bytes_total"] = int(total)
                    current["bytes_estimate"] = int(total)
                if current.get("bytes_total"):
                    current["bytes_remaining"] = max(int(current["bytes_total"]) - int(current.get("bytes_done") or 0), 0)
                if message:
                    current["message"] = message

        def skip_requested() -> bool:
            with self._lock:
                current = self._job(job["id"])
                return bool(current and current.get("skip_requested"))

        def pause_requested() -> bool:
            with self._lock:
                current = self._job(job["id"])
                if not current or current.get("skip_requested"):
                    return False
                if self._packing(current):
                    return False
                return bool(current.get("pause_requested"))

        set_progress_hook(progress)
        set_skip_check(skip_requested)
        set_pause_check(pause_requested)
        try:
            if job["type"] == "recover":
                result = recover_one(job["kind"], job["repo"], clone_dir())
            else:
                result = pull_repo(
                    job["kind"],
                    job["repo"],
                    clone_dir(),
                    prefer_zip=job["action"] == "zip",
                    zip_only=job["action"] == "zip",
                    title=job.get("title"),
                    summary=job.get("summary"),
                )
            with self._lock:
                current = self._job(job["id"])
                if current:
                    if current.get("skip_requested"):
                        current["status"] = "skipped"
                        current["finished"] = time.time()
                        current["message"] = "Skipped"
                        current["error"] = None
                    else:
                        current["status"] = "done"
                        current["finished"] = time.time()
                        current["result"] = result
                        current["message"] = result.get("action") or "Downloaded"
                        current["error"] = None
                        current["bytes_remaining"] = 0
        except DownloadPaused:
            with self._ready:
                current = self._job(job["id"])
                if current:
                    current["status"] = "queued"
                    current["started"] = None
                    current["pause_requested"] = False
                    current["deferred"] = True
                    current["message"] = "Set aside · will resume the same file"
                    current["error"] = None
                    if current["id"] not in self._pending:
                        self._pending.append(current["id"])
                    self._sort_pending()
                    self._refresh_positions()
        except DownloadSkipped:
            with self._lock:
                current = self._job(job["id"])
                if current:
                    current["status"] = "skipped"
                    current["finished"] = time.time()
                    current["message"] = "Skipped"
                    current["error"] = None
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                current = self._job(job["id"])
                if current:
                    if current.get("skip_requested"):
                        current["status"] = "skipped"
                        current["finished"] = time.time()
                        current["message"] = "Skipped"
                        current["error"] = None
                    elif current.get("pause_requested"):
                        current["status"] = "queued"
                        current["started"] = None
                        current["pause_requested"] = False
                        current["deferred"] = True
                        current["message"] = "Set aside · will resume the same file"
                        current["error"] = None
                        if current["id"] not in self._pending:
                            self._pending.append(current["id"])
                        self._sort_pending()
                    else:
                        current["status"] = "error"
                        current["finished"] = time.time()
                        current["error"] = str(exc)
                        current["message"] = str(exc)
        finally:
            set_progress_hook(None)
            set_skip_check(None)
            set_pause_check(None)
            with self._lock:
                if not self._pending:
                    self._paused = True
                self._sort_pending()
                self._refresh_positions()
                self._trim_finished()
                self._persist_unlocked()

    def _estimate_and_resort(self, job_id: str, resort_pending: bool = True) -> None:
        with self._lock:
            job = self._job(job_id)
            if not job or job["status"] not in {"queued", "running"}:
                return
            kind, repo, action = job["kind"], job["repo"], job["action"]
        try:
            estimate = estimate_job(kind, repo, "zip" if action == "recover" else action, clone_dir())
        except Exception:
            estimate = {}
        with self._ready:
            job = self._job(job_id)
            if not job or job["status"] not in {"queued", "running"}:
                return
            if estimate.get("bytes_estimate") is not None:
                job["bytes_estimate"] = estimate["bytes_estimate"]
            if estimate.get("bytes_saved") is not None:
                job["bytes_saved"] = estimate["bytes_saved"]
                if not job.get("bytes_done"):
                    job["bytes_done"] = estimate["bytes_saved"]
            remaining = estimate.get("bytes_remaining")
            saved = estimate.get("bytes_saved") or job.get("bytes_done") or 0
            estimated = estimate.get("bytes_estimate")
            if remaining is None and estimated is not None and saved < estimated:
                remaining = max(int(estimated) - int(saved), 0)
            job["bytes_remaining"] = remaining
            if resort_pending and job["status"] == "queued":
                self._sort_pending()
                self._refresh_positions()
            if job["status"] == "queued":
                self._maybe_preempt(job)
            self._persist_unlocked()

    def _maybe_preempt(self, candidate: dict) -> None:
        running = next((job for job in self._jobs if job["status"] == "running"), None)
        if not running or running["id"] == candidate.get("id"):
            return
        if running.get("action") == "clone" or running.get("skip_requested"):
            return
        if self._packing(running):
            return
        running_left = self._remaining(running)
        candidate_left = self._remaining(candidate)
        if running_left is None or candidate_left is None:
            return
        if running_left < PREEMPT_MIN_REMAINING:
            return
        if candidate_left >= running_left * PREEMPT_RATIO:
            return
        running["pause_requested"] = True
        running["message"] = "Setting aside for a smaller download"

    def _remaining(self, job: dict) -> int | None:
        total = job.get("bytes_total") or job.get("bytes_estimate")
        done = job.get("bytes_done") or job.get("bytes_saved") or 0
        if total is not None and done and int(done) >= int(total):
            return None
        if job.get("bytes_remaining") is not None:
            return int(job["bytes_remaining"])
        if total is None:
            return None
        return max(int(total) - int(done), 0)

    def _sort_key(self, job: dict) -> tuple:
        remaining = self._remaining(job)
        size = remaining if remaining is not None else UNKNOWN_SIZE
        return (size, job.get("created") or 0)

    def _sort_pending(self) -> None:
        jobs = []
        for job_id in self._pending:
            job = self._job(job_id)
            if job and job["status"] == "queued":
                jobs.append(job)
        jobs.sort(key=self._sort_key)
        self._pending = deque(job["id"] for job in jobs)

    def _packing(self, job: dict) -> bool:
        message = str(job.get("message") or "").lower()
        return message.startswith("packing")

    def _active_match(self, payload: dict) -> dict | None:
        for job in self._jobs:
            if job["status"] not in {"queued", "running"}:
                continue
            if (
                job.get("type") == payload.get("type")
                and job.get("kind") == payload.get("kind")
                and job.get("repo") == payload.get("repo")
                and job.get("action") == payload.get("action")
            ):
                return job
        return None

    def _job(self, job_id: str) -> dict | None:
        for job in self._jobs:
            if job["id"] == job_id:
                return job
        return None

    def _refresh_positions(self) -> None:
        for job in self._jobs:
            if job["status"] == "running":
                job["position"] = 0
            elif job["status"] != "queued":
                job["position"] = None
        position = 1
        for job_id in self._pending:
            job = self._job(job_id)
            if job and job["status"] == "queued":
                job["position"] = position
                position += 1

    def _trim_finished(self) -> None:
        finished = [job for job in self._jobs if job["status"] in {"done", "error", "cancelled", "skipped"}]
        if len(finished) <= 20:
            return
        keep_ids = {job["id"] for job in finished[-20:]}
        self._jobs = [
            job
            for job in self._jobs
            if job["status"] in {"queued", "running"} or job["id"] in keep_ids
        ]

    def _public(self, job: dict) -> dict:
        return {
            "id": job["id"],
            "type": job["type"],
            "kind": job["kind"],
            "repo": job["repo"],
            "action": job["action"],
            "name": job.get("name") or job["repo"],
            "title": job.get("title"),
            "summary": job.get("summary"),
            "i": job.get("i"),
            "status": job["status"],
            "position": job.get("position"),
            "bytes_done": job.get("bytes_done") or 0,
            "bytes_total": job.get("bytes_total") or job.get("bytes_estimate"),
            "bytes_estimate": job.get("bytes_estimate"),
            "bytes_saved": job.get("bytes_saved") or 0,
            "bytes_remaining": self._remaining(job),
            "deferred": bool(job.get("deferred")),
            "message": job.get("message"),
            "error": job.get("error"),
            "result": job.get("result"),
            "created": job.get("created"),
            "started": job.get("started"),
            "finished": job.get("finished"),
        }

    def _persist_unlocked(self) -> None:
        rows = []
        for job in self._jobs:
            if job["status"] not in {"queued", "running"}:
                continue
            rows.append(
                {
                    "type": job.get("type"),
                    "kind": job.get("kind"),
                    "repo": job.get("repo"),
                    "action": job.get("action"),
                    "title": job.get("title") or job.get("name"),
                    "summary": job.get("summary"),
                    "i": job.get("i"),
                    "name": job.get("name"),
                    "status": "queued",
                }
            )
        QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
        QUEUE_PATH.write_text(json.dumps({"paused": self._paused, "jobs": rows}, indent=2) + "\n")

    def _load(self) -> None:
        if not QUEUE_PATH.exists():
            return
        try:
            payload = json.loads(QUEUE_PATH.read_text())
        except json.JSONDecodeError:
            return
        rows = payload.get("jobs") if isinstance(payload, dict) else payload
        for row in rows or []:
            if not isinstance(row, dict) or not row.get("kind") or not row.get("repo"):
                continue
            job = {
                "id": uuid.uuid4().hex[:12],
                "status": "queued",
                "created": time.time(),
                "started": None,
                "finished": None,
                "position": 0,
                "bytes_done": 0,
                "bytes_total": None,
                "bytes_estimate": None,
                "bytes_saved": 0,
                "bytes_remaining": None,
                "message": "Queued",
                "result": None,
                "error": None,
                "deferred": False,
                "type": row.get("type") or ("recover" if row.get("action") == "recover" else "pull"),
                "kind": row.get("kind"),
                "repo": row.get("repo"),
                "action": row.get("action") or "zip",
                "title": row.get("title") or row.get("name"),
                "summary": row.get("summary"),
                "i": row.get("i"),
                "name": row.get("name") or row.get("repo"),
            }
            if self._active_match(job):
                continue
            if f"{job['kind']}:{job['repo']}" in skipped_keys():
                continue
            self._jobs.append(job)
            self._pending.append(job["id"])
        self._paused = True
        self._sort_pending()
        self._refresh_positions()
        for job in list(self._jobs):
            if job["status"] == "queued":
                threading.Thread(target=self._estimate_and_resort, args=(job["id"],), daemon=True).start()


QUEUE = DownloadQueue()
