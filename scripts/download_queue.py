#!/usr/bin/env python3
"""Run model downloads and repo pulls one job at a time."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque

from clone_repo import pull_repo, set_progress_hook
from download_recovery import recover_one, scan_downloads
from settings import clone_dir


class DownloadQueue:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ready = threading.Condition(self._lock)
        self._jobs: list[dict] = []
        self._pending: deque[str] = deque()
        self._paused = True
        self._worker = threading.Thread(target=self._run, name="download-queue", daemon=True)
        self._worker.start()

    def start(self) -> dict:
        with self._ready:
            if not self._pending and not any(job["status"] == "running" for job in self._jobs):
                raise RuntimeError("queue is empty")
            self._paused = False
            self._ready.notify()
        return self.snapshot()

    def pause(self) -> dict:
        with self._ready:
            self._paused = True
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
            return dict(job)

    def snapshot(self) -> dict:
        with self._lock:
            jobs = [self._public(job) for job in self._jobs]
            active = [job for job in jobs if job["status"] in {"queued", "running"}]
            running = next((job for job in jobs if job["status"] == "running"), None)
            return {
                "ok": True,
                "paused": self._paused,
                "running": running,
                "queued": sum(1 for job in jobs if job["status"] == "queued"),
                "active": len(active),
                "jobs": jobs[-40:],
            }

    def job(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._job(job_id)
            return self._public(job) if job else None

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
                "message": "Queued",
                "result": None,
                "error": None,
                **payload,
            }
            self._jobs.append(job)
            self._pending.append(job["id"])
            self._refresh_positions()
            return self._public(job)

    def _run(self) -> None:
        while True:
            with self._ready:
                while self._paused or not self._pending:
                    self._ready.wait()
                job_id = self._pending.popleft()
                job = self._job(job_id)
                if job is None or job["status"] != "queued":
                    continue
                job["status"] = "running"
                job["started"] = time.time()
                job["position"] = 0
                job["message"] = "Starting"
                self._refresh_positions()
                current = dict(job)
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
                if message:
                    current["message"] = message

        set_progress_hook(progress)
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
                    current["status"] = "done"
                    current["finished"] = time.time()
                    current["result"] = result
                    current["message"] = result.get("action") or "Downloaded"
                    current["error"] = None
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                current = self._job(job["id"])
                if current:
                    current["status"] = "error"
                    current["finished"] = time.time()
                    current["error"] = str(exc)
                    current["message"] = str(exc)
        finally:
            set_progress_hook(None)
            with self._lock:
                if not self._pending:
                    self._paused = True
                self._refresh_positions()
                self._trim_finished()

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
        position = 1
        running = any(job["status"] == "running" for job in self._jobs)
        if running:
            position = 1
        for job in self._jobs:
            if job["status"] == "running":
                job["position"] = 0
            elif job["status"] == "queued":
                job["position"] = position
                position += 1
            else:
                job["position"] = None

    def _trim_finished(self) -> None:
        finished = [job for job in self._jobs if job["status"] in {"done", "error", "cancelled"}]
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
            "i": job.get("i"),
            "status": job["status"],
            "position": job.get("position"),
            "bytes_done": job.get("bytes_done") or 0,
            "bytes_total": job.get("bytes_total"),
            "message": job.get("message"),
            "error": job.get("error"),
            "result": job.get("result"),
            "created": job.get("created"),
            "started": job.get("started"),
            "finished": job.get("finished"),
        }


QUEUE = DownloadQueue()
