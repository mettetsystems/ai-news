#!/usr/bin/env python3
"""Clone GitHub or Hugging Face repos into the local downloads folder."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from settings import clone_dir
from tokens import auth_headers, load_tokens

UA = {"User-Agent": "ai-news-site/1.0"}
HF_MAX_WORKERS = 1
_PROGRESS = threading.local()
_SKIP = threading.local()
_PAUSE = threading.local()


class DownloadSkipped(Exception):
    """Raised when the current download is skipped."""


class DownloadPaused(Exception):
    """Raised when the current download is set aside for a smaller job."""

ROOT = Path("/home/ojoseph/ai-news")
DOWNLOADS = ROOT / "downloads"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def set_progress_hook(hook) -> None:
    _PROGRESS.hook = hook


def set_skip_check(check) -> None:
    _SKIP.check = check


def set_pause_check(check) -> None:
    _PAUSE.check = check


def check_skip() -> None:
    check = getattr(_SKIP, "check", None)
    if check and check():
        raise DownloadSkipped("download skipped")
    pause = getattr(_PAUSE, "check", None)
    if pause and pause():
        raise DownloadPaused("download paused")


def report_progress(done: int | None = None, total: int | None = None, message: str | None = None) -> None:
    check_skip()
    hook = getattr(_PROGRESS, "hook", None)
    if hook:
        hook(done=done, total=total, message=message)


class _QueueTqdm:
    """tqdm-compatible progress reporter for queued Hugging Face downloads."""

    _lock = None

    def __init__(self, iterable=None, *args, **kwargs):
        self.iterable = iterable
        self.total = kwargs.get("total")
        self.desc = kwargs.get("desc") or "Downloading files"
        self.n = kwargs.get("initial") or 0
        self.disable = bool(kwargs.get("disable"))
        report_progress(self.n, self.total, str(self.desc))

    @classmethod
    def get_lock(cls):
        if getattr(cls, "_lock", None) is None:
            cls._lock = threading.RLock()
        return cls._lock

    @classmethod
    def set_lock(cls, lock):
        cls._lock = lock

    def update(self, n=1):
        self.n += n or 0
        report_progress(self.n, self.total, str(self.desc))
        return True

    def close(self):
        report_progress(self.n, self.total if self.total is not None else self.n, str(self.desc))

    def set_description(self, desc=None, refresh=True):
        if desc:
            self.desc = desc
            report_progress(self.n, self.total, str(self.desc))

    def set_description_str(self, desc=None, refresh=True):
        self.set_description(desc, refresh=refresh)

    def set_postfix(self, *args, **kwargs):
        return None

    def set_postfix_str(self, *args, **kwargs):
        return None

    def refresh(self, *args, **kwargs):
        report_progress(self.n, self.total, str(self.desc))

    def clear(self, *args, **kwargs):
        return None

    def reset(self, total=None):
        self.n = 0
        if total is not None:
            self.total = total
        self.refresh()

    def __iter__(self):
        if self.iterable is None:
            return iter(())
        for item in self.iterable:
            yield item
            self.update(1)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def __len__(self):
        if self.total is not None:
            return int(self.total)
        if self.iterable is not None:
            try:
                return len(self.iterable)
            except TypeError:
                return 0
        return 0


def repo_from_url(url: str | None, host: str) -> str | None:
    if not url:
        return None
    marker = f"{host}/"
    if marker not in url:
        return None
    ident = url.split(marker, 1)[1].strip("/")
    parts = [part for part in ident.split("/") if part]
    if len(parts) < 2:
        return None
    repo = f"{parts[0]}/{parts[1]}"
    return repo if REPO_RE.match(repo) else None


def pull_target(item: dict) -> dict | None:
    hf_repo = repo_from_url(item.get("huggingface_url"), "huggingface.co")
    gh_repo = repo_from_url(item.get("github_url"), "github.com")
    if item.get("download_url"):
        download_hf = repo_from_url(item.get("download_url"), "huggingface.co")
        download_gh = repo_from_url(item.get("download_url"), "github.com")
        if download_hf:
            return {"kind": "huggingface", "repo": download_hf}
        if download_gh:
            return {"kind": "github", "repo": download_gh}
    if item.get("is_model") and hf_repo:
        return {"kind": "huggingface", "repo": hf_repo}
    if gh_repo:
        return {"kind": "github", "repo": gh_repo}
    if hf_repo:
        return {"kind": "huggingface", "repo": hf_repo}
    return None


def destination(kind: str, repo: str, base: Path | None = None) -> Path:
    owner, name = repo.split("/", 1)
    return (base or clone_dir()) / kind / owner / name


def zip_folder(kind: str, repo: str, base: Path | None = None) -> Path:
    owner, name = repo.split("/", 1)
    return (base or clone_dir()) / "zip" / kind / f"{owner}-{name}"


def zip_destination(kind: str, repo: str, base: Path | None = None) -> Path:
    owner, name = repo.split("/", 1)
    return zip_folder(kind, repo, base) / f"{owner}-{name}.zip"


def zip_part_path(kind: str, repo: str, base: Path | None = None) -> Path:
    dest = zip_destination(kind, repo, base)
    return dest.with_name(dest.name + ".part")


def legacy_zip_path(kind: str, repo: str, base: Path | None = None) -> Path:
    owner, name = repo.split("/", 1)
    return (base or clone_dir()) / "zip" / kind / f"{owner}-{name}.zip"


def staging_dir(kind: str, repo: str, base: Path | None = None) -> Path:
    owner, name = repo.split("/", 1)
    return (base or clone_dir()) / ".tmp" / kind / f"{owner}-{name}"


def valid_zip(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 4:
        return False
    with path.open("rb") as handle:
        if handle.read(2) != b"PK":
            return False
    return zipfile.is_zipfile(path)


def migrate_legacy_zip(kind: str, repo: str, base: Path | None = None) -> Path | None:
    dest = zip_destination(kind, repo, base)
    legacy = legacy_zip_path(kind, repo, base)
    if valid_zip(dest):
        return dest
    if valid_zip(legacy):
        dest.parent.mkdir(parents=True, exist_ok=True)
        legacy.replace(dest)
        return dest
    return dest if dest.exists() else None


def write_summary(folder: Path, title: str | None, summary: str | None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "summary.txt"
    heading = (title or folder.name).strip()
    body = (summary or "").strip()
    text = f"{heading}\n\n{body}\n" if body else f"{heading}\n"
    path.write_text(text, encoding="utf-8")
    return path


def _fetch_json(url: str):
    req = urllib.request.Request(url, headers={**UA, "Accept": "application/json", **auth_headers(url)})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _choose_zip(names: list[str]) -> str | None:
    zips = [name for name in names if name.lower().endswith(".zip")]
    if not zips:
        return None
    preferred = [
        name
        for name in zips
        if not any(skip in name.lower() for skip in ("dataset", "ablation", "tokenized"))
    ]
    pool = preferred or zips
    modelish = [name for name in pool if "model" in name.lower()]
    if modelish:
        return sorted(modelish, key=lambda name: (name.count("/"), len(name), name))[0]
    root = [name for name in pool if "/" not in name]
    if root:
        return sorted(root, key=lambda name: (len(name), name))[0]
    return sorted(pool, key=lambda name: (name.count("/"), len(name), name))[0]


def github_zip_url(repo: str) -> str:
    try:
        release = _fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
        assets = release.get("assets") or []
        zip_assets = [asset for asset in assets if str(asset.get("name") or "").lower().endswith(".zip")]
        if zip_assets:
            chosen = sorted(zip_assets, key=lambda asset: (0 if "model" in str(asset.get("name")).lower() else 1, asset.get("name") or ""))[0]
            return chosen.get("browser_download_url") or chosen.get("url")
    except Exception:
        pass
    return f"https://github.com/{repo}/archive/HEAD.zip"


def github_zip_urls(repo: str) -> list[str]:
    urls = []
    primary = github_zip_url(repo)
    urls.append(primary)
    for branch in ("HEAD", "main", "master"):
        candidate = f"https://github.com/{repo}/archive/refs/heads/{branch}.zip" if branch != "HEAD" else f"https://github.com/{repo}/archive/HEAD.zip"
        if candidate not in urls:
            urls.append(candidate)
    return urls


def huggingface_zip_url(repo: str) -> str | None:
    try:
        meta = _fetch_json(f"https://huggingface.co/api/models/{repo}?blobs=true")
    except Exception:
        return None
    names = [str(row.get("rfilename") or "") for row in meta.get("siblings") or []]
    chosen = _choose_zip(names)
    if not chosen:
        return None
    return f"https://huggingface.co/{repo}/resolve/main/{chosen}"


def resolve_zip_url(kind: str, repo: str) -> str | None:
    if kind == "github":
        return github_zip_url(repo)
    if kind == "huggingface":
        return huggingface_zip_url(repo)
    return None


def _zip_tree(source: Path, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w") as archive:
            for path in sorted(source.rglob("*")):
                check_skip()
                if not path.is_file():
                    continue
                relative = path.relative_to(source)
                if relative.parts and relative.parts[0] in {".cache", ".git"}:
                    continue
                compress = zipfile.ZIP_DEFLATED if path.stat().st_size < 1_000_000 else zipfile.ZIP_STORED
                archive.write(path, relative.as_posix(), compress_type=compress)
        tmp.replace(dest)
    except (DownloadSkipped, DownloadPaused):
        if tmp.exists():
            tmp.unlink()
        raise
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    with dest.open("rb") as handle:
        magic = handle.read(2)
    if dest.stat().st_size < 4 or magic != b"PK":
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"{dest} is not a zip file")


def pack_huggingface_zip(
    repo: str,
    base: Path | None = None,
    title: str | None = None,
    summary: str | None = None,
) -> dict:
    if not REPO_RE.match(repo):
        raise ValueError("invalid Hugging Face repo")
    folder = zip_folder("huggingface", repo, base)
    dest = zip_destination("huggingface", repo, base)
    folder.mkdir(parents=True, exist_ok=True)
    migrate_legacy_zip("huggingface", repo, base)
    if valid_zip(dest):
        summary_path = write_summary(folder, title or repo, summary)
        return {
            "ok": True,
            "kind": "huggingface",
            "repo": repo,
            "path": str(folder),
            "file": str(dest),
            "summary": str(summary_path),
            "action": "already downloaded",
            "format": "zip",
            "url": f"https://huggingface.co/{repo}",
        }
    stage = staging_dir("huggingface", repo, base)
    snapshot_dir = stage / "repo"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "repo_id.txt").write_text(repo + "\n", encoding="utf-8")
    token = load_tokens()["huggingface_token"] or None
    report_progress(message=f"Downloading {repo} files one at a time")
    _snapshot_huggingface(repo, snapshot_dir, token)
    report_progress(message=f"Packing {repo} into a zip")
    _zip_tree(snapshot_dir, dest)
    summary_path = write_summary(folder, title or repo, summary)
    shutil.rmtree(stage, ignore_errors=True)
    return {
        "ok": True,
        "kind": "huggingface",
        "repo": repo,
        "path": str(folder),
        "file": str(dest),
        "summary": str(summary_path),
        "action": "downloaded",
        "format": "zip",
        "url": f"https://huggingface.co/{repo}",
    }


def download_zip(
    kind: str,
    repo: str,
    url: str,
    base: Path | None = None,
    title: str | None = None,
    summary: str | None = None,
) -> dict:
    folder = zip_folder(kind, repo, base)
    dest = zip_destination(kind, repo, base)
    folder.mkdir(parents=True, exist_ok=True)
    migrate_legacy_zip(kind, repo, base)
    if valid_zip(dest):
        summary_path = write_summary(folder, title or repo, summary)
        return {
            "ok": True,
            "kind": kind,
            "repo": repo,
            "path": str(folder),
            "file": str(dest),
            "summary": str(summary_path),
            "action": "already downloaded",
            "format": "zip",
            "url": url,
        }
    tmp = zip_part_path(kind, repo, base)
    headers = {**UA, **auth_headers(url)}
    existing = tmp.stat().st_size if tmp.exists() else 0
    if existing:
        with tmp.open("rb") as handle:
            magic = handle.read(2)
        if magic != b"PK":
            tmp.unlink()
            existing = 0
        else:
            headers["Range"] = f"bytes={existing}-"
    req = urllib.request.Request(url, headers=headers)
    report_progress(existing, None, f"Downloading {repo}")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            status = getattr(resp, "status", 200)
            mode = "ab" if existing and status == 206 else "wb"
            if mode == "wb":
                existing = 0
            total = _content_total(resp, existing if mode == "ab" else 0)
            done = existing
            report_progress(done, total, f"Downloading {repo}")
            with tmp.open(mode) as handle:
                handle.seek(0, 2)
                while True:
                    check_skip()
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    report_progress(done, total, f"Downloading {repo}")
                handle.flush()
                os.fsync(handle.fileno())
        tmp.replace(dest)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and valid_zip(tmp):
            tmp.replace(dest)
        elif exc.code in {401, 403, 404}:
            if tmp.exists():
                tmp.unlink()
            raise
        else:
            raise
    except (DownloadSkipped, DownloadPaused):
        raise
    except Exception:
        raise
    if not valid_zip(dest):
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"{url} did not return a zip file")
    summary_path = write_summary(folder, title or repo, summary)
    return {
        "ok": True,
        "kind": kind,
        "repo": repo,
        "path": str(folder),
        "file": str(dest),
        "summary": str(summary_path),
        "action": "downloaded",
        "format": "zip",
        "url": url,
    }


def _content_total(resp, already: int) -> int | None:
    length = resp.headers.get("Content-Length")
    if not length:
        return None
    try:
        size = int(length)
    except ValueError:
        return None
    return already + size if already else size


def _snapshot_huggingface(repo: str, snapshot_dir: Path, token: str | None) -> None:
    from huggingface_hub import snapshot_download

    kwargs = {
        "repo_id": repo,
        "local_dir": str(snapshot_dir),
        "ignore_patterns": [".cache/**", ".git/**"],
        "max_workers": HF_MAX_WORKERS,
        "tqdm_class": _QueueTqdm,
    }
    check_skip()
    try:
        snapshot_download(token=token, **kwargs)
    except (DownloadSkipped, DownloadPaused):
        raise
    except Exception:
        if not token:
            raise
        check_skip()
        snapshot_download(token=None, **kwargs)


def _git_env(token: str | None) -> dict:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    if token:
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Bearer {token}"
    return env


def _run_git(args: list[str], token: str | None) -> None:
    proc = subprocess.Popen(
        args,
        env=_git_env(token),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=0.3)
                break
            except subprocess.TimeoutExpired:
                try:
                    check_skip()
                except (DownloadSkipped, DownloadPaused):
                    proc.kill()
                    proc.communicate()
                    raise
    except (DownloadSkipped, DownloadPaused):
        raise
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args, stdout, stderr)


def clone_github(repo: str, base: Path | None = None) -> dict:
    if not REPO_RE.match(repo):
        raise ValueError("invalid GitHub repo")
    dest = destination("github", repo, base)
    dest.parent.mkdir(parents=True, exist_ok=True)
    token = load_tokens()["github_token"] or None
    url = f"https://github.com/{repo}.git"
    updating = dest.exists() and (dest / ".git").exists()
    if dest.exists() and not updating:
        raise RuntimeError(f"{dest} exists and is not a git checkout")

    def run(auth_token: str | None) -> str:
        if updating:
            _run_git(["git", "-C", str(dest), "pull", "--ff-only"], auth_token)
            return "updated"
        if dest.exists():
            raise RuntimeError(f"{dest} exists and is not a git checkout")
        _run_git(["git", "clone", "--depth", "1", url, str(dest)], auth_token)
        return "cloned"

    try:
        action = run(token)
    except (DownloadSkipped, DownloadPaused):
        raise
    except subprocess.CalledProcessError as exc:
        if dest.exists() and not updating:
            subprocess.run(["rm", "-rf", str(dest)], check=False)
        if token:
            try:
                action = run(None)
            except (DownloadSkipped, DownloadPaused):
                raise
            except subprocess.CalledProcessError as retry_exc:
                detail = (retry_exc.stderr or retry_exc.stdout or str(retry_exc)).strip()
                raise RuntimeError(detail or f"git failed for {repo}") from retry_exc
        else:
            detail = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(detail or f"git failed for {repo}") from exc
    return {"ok": True, "kind": "github", "repo": repo, "path": str(dest), "action": action}


def download_huggingface(repo: str, base: Path | None = None) -> dict:
    if not REPO_RE.match(repo):
        raise ValueError("invalid Hugging Face repo")
    dest = destination("huggingface", repo, base)
    dest.parent.mkdir(parents=True, exist_ok=True)
    existed = dest.exists() and any(dest.iterdir())
    token = load_tokens()["huggingface_token"] or None
    report_progress(message=f"Pulling {repo} files one at a time")
    _snapshot_huggingface(repo, dest, token)
    action = "updated" if existed else "cloned"
    return {"ok": True, "kind": "huggingface", "repo": repo, "path": str(dest), "action": action}


def pull_repo(
    kind: str,
    repo: str,
    base: Path | None = None,
    prefer_zip: bool = False,
    zip_only: bool = False,
    title: str | None = None,
    summary: str | None = None,
) -> dict:
    if prefer_zip or zip_only:
        zip_urls = github_zip_urls(repo) if kind == "github" else [resolve_zip_url(kind, repo)]
        last_error = None
        for zip_url in zip_urls:
            if not zip_url:
                continue
            try:
                return download_zip(kind, repo, zip_url, base, title=title, summary=summary)
            except (DownloadSkipped, DownloadPaused):
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        if kind == "huggingface":
            try:
                return pack_huggingface_zip(repo, base, title=title, summary=summary)
            except (DownloadSkipped, DownloadPaused):
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        if zip_only:
            detail = f": {last_error}" if last_error else ""
            raise RuntimeError(
                f"no zip file is available for {repo}{detail}. Use Pull repo to clone the directory."
            )
    if kind == "github":
        return clone_github(repo, base)
    if kind == "huggingface":
        return download_huggingface(repo, base)
    raise ValueError("kind must be github or huggingface")
