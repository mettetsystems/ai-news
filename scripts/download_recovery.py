#!/usr/bin/env python3
"""Find interrupted downloads and resume or repair them."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from clone_repo import (
    legacy_zip_path,
    migrate_legacy_zip,
    pull_repo,
    pull_target,
    staging_dir,
    valid_zip,
    write_summary,
    zip_destination,
    zip_folder,
    zip_part_path,
)
from settings import clone_dir

ROOT = Path("/home/ojoseph/ai-news")
SITE_DATA = ROOT / "site" / "data.json"
SKIPPED_PATH = ROOT / "data" / "skipped_downloads.json"


def _skip_key(kind: str, repo: str) -> str:
    return f"{kind}:{repo}"


def load_skipped() -> list[dict]:
    if not SKIPPED_PATH.exists():
        return []
    try:
        payload = json.loads(SKIPPED_PATH.read_text())
    except json.JSONDecodeError:
        return []
    rows = payload.get("items") if isinstance(payload, dict) else payload
    skipped = []
    seen = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "").strip()
        repo = str(row.get("repo") or "").strip()
        if not kind or not repo:
            continue
        key = _skip_key(kind, repo)
        if key in seen:
            continue
        seen.add(key)
        skipped.append({"kind": kind, "repo": repo, "name": row.get("name") or repo})
    return skipped


def save_skipped(rows: list[dict]) -> list[dict]:
    SKIPPED_PATH.parent.mkdir(parents=True, exist_ok=True)
    SKIPPED_PATH.write_text(json.dumps({"items": rows}, indent=2) + "\n")
    return rows


def skipped_keys() -> set[str]:
    return {_skip_key(row["kind"], row["repo"]) for row in load_skipped()}


def skip_download(kind: str, repo: str, name: str | None = None) -> dict:
    kind = str(kind or "").strip()
    repo = str(repo or "").strip()
    if not kind or not repo:
        raise ValueError("kind and repo are required")
    rows = load_skipped()
    key = _skip_key(kind, repo)
    if key not in {_skip_key(row["kind"], row["repo"]) for row in rows}:
        rows.append({"kind": kind, "repo": repo, "name": name or repo})
        save_skipped(rows)
    return {"ok": True, "kind": kind, "repo": repo, "skipped": rows}


def unskip_download(kind: str, repo: str) -> dict:
    kind = str(kind or "").strip()
    repo = str(repo or "").strip()
    rows = [row for row in load_skipped() if not (row["kind"] == kind and row["repo"] == repo)]
    save_skipped(rows)
    return {"ok": True, "kind": kind, "repo": repo, "skipped": rows}


def restore_skipped() -> dict:
    save_skipped([])
    return {"ok": True, "skipped": []}


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def delete_download(kind: str, repo: str, base: Path | None = None) -> dict:
    kind = str(kind or "").strip()
    repo = str(repo or "").strip()
    if not kind or not repo or "/" not in repo:
        raise ValueError("kind and repo are required")
    if _skip_key(kind, repo) not in skipped_keys():
        raise ValueError("only skipped downloads can be deleted")
    root = (base or clone_dir()).resolve()
    targets = [
        zip_folder(kind, repo, root),
        zip_part_path(kind, repo, root),
        legacy_zip_path(kind, repo, root),
        staging_dir(kind, repo, root),
    ]
    removed = []
    for path in targets:
        if not path.exists():
            continue
        if not _inside(root, path):
            raise RuntimeError(f"refusing to delete path outside the download directory: {path}")
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(str(path))
    unskip_download(kind, repo)
    return {
        "ok": True,
        "kind": kind,
        "repo": repo,
        "removed": removed,
        "skipped": load_skipped(),
    }


def load_items() -> list[dict]:
    if not SITE_DATA.exists():
        return []
    payload = json.loads(SITE_DATA.read_text())
    return payload.get("items") or []


def folder_key(repo: str) -> str:
    owner, name = repo.split("/", 1)
    return f"{owner}-{name}"


def catalog_index(items: list[dict] | None = None) -> dict[tuple[str, str], dict]:
    index = {}
    for item in items or load_items():
        target = pull_target(item)
        if target:
            index[(target["kind"], folder_key(target["repo"]))] = item
        repo = item.get("repo")
        if isinstance(repo, str) and "/" in repo:
            if item.get("huggingface_url") or (item.get("pull") or {}).get("kind") == "huggingface":
                index.setdefault(("huggingface", folder_key(repo)), item)
            index.setdefault(("github", folder_key(repo)), item)
            if item.get("pull"):
                index.setdefault((item["pull"]["kind"], folder_key(item["pull"]["repo"])), item)
    return index


def dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total


def identify_hf_repo(snapshot_dir: Path, items: list[dict]) -> str | None:
    marker = snapshot_dir.parent / "repo_id.txt"
    if marker.exists():
        value = marker.read_text(encoding="utf-8").strip()
        if "/" in value:
            return value
    names = " ".join(path.name.lower() for path in snapshot_dir.rglob("*") if path.is_file())
    readme = snapshot_dir / "README.md"
    text = names
    if readme.exists():
        text += " " + readme.read_text(encoding="utf-8", errors="replace").lower()
    repos = []
    for item in items:
        target = pull_target(item)
        repo = None
        if target and target["kind"] == "huggingface":
            repo = target["repo"]
        elif item.get("huggingface_url") and item.get("repo"):
            repo = item["repo"]
        if repo and "/" in repo and repo not in repos:
            repos.append(repo)
    matches = []
    for repo in repos:
        token = repo.split("/", 1)[1].lower()
        if token and token in text:
            matches.append((len(token), repo))
            continue
        parts = [part for part in token.replace("_", "-").split("-") if part]
        for length in range(len(parts), 0, -1):
            prefix = "-".join(parts[:length])
            if len(prefix) < 4:
                continue
            owners = [candidate for candidate in repos if prefix in candidate.split("/", 1)[1].lower()]
            if prefix in text and len(owners) == 1:
                matches.append((len(prefix), repo))
                break
    if not matches:
        return None
    matches.sort(reverse=True)
    return matches[0][1]


def adopt_leftover_staging(base: Path | None = None, items: list[dict] | None = None) -> list[dict]:
    root = (base or clone_dir()) / ".tmp"
    adopted = []
    if not root.exists():
        return adopted
    catalog = items or load_items()
    for child in sorted(root.iterdir()):
        snapshot = child / "repo"
        if not child.is_dir() or not snapshot.is_dir():
            continue
        if child.parent.name == ".tmp" and child.name in {"github", "huggingface"}:
            continue
        repo = identify_hf_repo(snapshot, catalog)
        if not repo:
            continue
        dest = staging_dir("huggingface", repo, base)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            continue
        child.replace(dest)
        (dest / "repo_id.txt").write_text(repo + "\n", encoding="utf-8")
        adopted.append({"kind": "huggingface", "repo": repo, "path": str(dest)})
    hf_root = root / "huggingface"
    if hf_root.exists():
        for child in sorted(hf_root.iterdir()):
            if child.is_dir():
                repo_id = child / "repo_id.txt"
                repo = repo_id.read_text(encoding="utf-8").strip() if repo_id.exists() else None
                if not repo:
                    repo = identify_hf_repo(child / "repo", catalog)
                if repo:
                    adopted.append({"kind": "huggingface", "repo": repo, "path": str(child)})
    return adopted


def inspect_target(kind: str, repo: str, item: dict | None, base: Path | None = None) -> dict:
    folder = zip_folder(kind, repo, base)
    dest = zip_destination(kind, repo, base)
    part = zip_part_path(kind, repo, base)
    legacy = legacy_zip_path(kind, repo, base)
    stage = staging_dir(kind, repo, base)
    summary = folder / "summary.txt"
    issues = []
    recoverable = True
    if valid_zip(dest) and summary.exists():
        status = "complete"
    else:
        status = "incomplete"
        if legacy.exists() and not dest.exists():
            issues.append("zip is outside its folder")
        if dest.exists() and not valid_zip(dest):
            issues.append("zip file is incomplete or corrupt")
        if not dest.exists() and not legacy.exists():
            issues.append("zip file is missing")
        if part.exists():
            issues.append("partial zip download can be resumed")
        if stage.exists():
            issues.append("partial model files can be resumed")
        if folder.exists() and not summary.exists():
            issues.append("summary.txt is missing")
        if not folder.exists() and not legacy.exists() and not stage.exists() and not part.exists():
            status = "missing"
    if status != "complete" and (item is None or not pull_target(item)):
        recoverable = bool(valid_zip(dest) or valid_zip(legacy))
        if not recoverable:
            issues.append("the original download source is no longer available")
    bytes_saved = 0
    if dest.exists():
        bytes_saved = dest.stat().st_size
    elif part.exists():
        bytes_saved = part.stat().st_size
    elif stage.exists():
        bytes_saved = dir_size(stage)
    elif legacy.exists():
        bytes_saved = legacy.stat().st_size
    return {
        "kind": kind,
        "repo": repo,
        "name": (item or {}).get("name") or repo,
        "i": (item or {}).get("i"),
        "status": status,
        "recoverable": recoverable and status != "complete",
        "issues": issues,
        "bytes_saved": bytes_saved,
        "path": str(folder),
        "file": str(dest) if dest.exists() else None,
    }


def scan_downloads(base: Path | None = None, items: list[dict] | None = None) -> dict:
    root = base or clone_dir()
    catalog = items or load_items()
    adopt_leftover_staging(root, catalog)
    index = catalog_index(catalog)
    found: dict[tuple[str, str], dict] = {}

    zip_root = root / "zip"
    if zip_root.exists():
        for kind_dir in sorted(zip_root.iterdir()):
            if not kind_dir.is_dir() or kind_dir.name not in {"github", "huggingface"}:
                continue
            kind = kind_dir.name
            for child in sorted(kind_dir.iterdir()):
                key = child.name[:-4] if child.is_file() and child.name.endswith(".zip") else child.name
                item = index.get((kind, key))
                repo = None
                if item:
                    target = pull_target(item)
                    repo = (target or {}).get("repo") or item.get("repo")
                if not repo:
                    repo = key.replace("-", "/", 1)
                found[(kind, repo)] = inspect_target(kind, repo, item, root)

    tmp_root = root / ".tmp"
    for kind in ("github", "huggingface"):
        kind_dir = tmp_root / kind
        if not kind_dir.exists():
            continue
        for child in sorted(kind_dir.iterdir()):
            if not child.is_dir():
                continue
            repo_id = child / "repo_id.txt"
            repo = repo_id.read_text(encoding="utf-8").strip() if repo_id.exists() else child.name.replace("-", "/", 1)
            item = index.get((kind, folder_key(repo))) if "/" in repo else None
            found[(kind, repo)] = inspect_target(kind, repo, item, root)

    records = list(found.values())
    skipped = skipped_keys()
    incomplete = [
        row
        for row in records
        if row["status"] != "complete" and _skip_key(row["kind"], row["repo"]) not in skipped
    ]
    skipped_rows = [
        row
        for row in records
        if row["status"] != "complete" and _skip_key(row["kind"], row["repo"]) in skipped
    ]
    seen = {_skip_key(row["kind"], row["repo"]) for row in skipped_rows}
    for row in load_skipped():
        key = _skip_key(row["kind"], row["repo"])
        if key in seen:
            continue
        item = index.get((row["kind"], folder_key(row["repo"]))) if "/" in row["repo"] else None
        inspected = inspect_target(row["kind"], row["repo"], item, root)
        if inspected["status"] == "complete":
            continue
        skipped_rows.append({**inspected, "name": row.get("name") or inspected["name"]})
        seen.add(key)
    return {
        "path": str(root),
        "complete": sum(1 for row in records if row["status"] == "complete"),
        "incomplete": incomplete,
        "skipped": skipped_rows,
        "items": records,
    }


def recover_one(
    kind: str,
    repo: str,
    base: Path | None = None,
    items: list[dict] | None = None,
) -> dict:
    root = base or clone_dir()
    catalog = items or load_items()
    adopt_leftover_staging(root, catalog)
    index = catalog_index(catalog)
    item = index.get((kind, folder_key(repo)))
    migrate_legacy_zip(kind, repo, root)
    dest = zip_destination(kind, repo, root)
    folder = zip_folder(kind, repo, root)
    title = (item or {}).get("name") or repo
    summary = (item or {}).get("description")
    if valid_zip(dest):
        folder.mkdir(parents=True, exist_ok=True)
        summary_path = write_summary(folder, title, summary)
        return {
            "ok": True,
            "kind": kind,
            "repo": repo,
            "path": str(folder),
            "file": str(dest),
            "summary": str(summary_path),
            "action": "repaired",
            "format": "zip",
        }
    if not item or not pull_target(item):
        raise RuntimeError(f"no live download source is available for {repo}")
    target = pull_target(item)
    result = pull_repo(
        target["kind"],
        target["repo"],
        root,
        prefer_zip=True,
        zip_only=True,
        title=title,
        summary=summary,
    )
    result["action"] = "recovered" if result.get("action") != "already downloaded" else result["action"]
    return result


def recover_all(base: Path | None = None, items: list[dict] | None = None) -> dict:
    scan = scan_downloads(base, items)
    recovered = []
    failed = []
    for row in scan["incomplete"]:
        if not row.get("recoverable"):
            failed.append({**row, "error": "; ".join(row.get("issues") or ["not recoverable"])})
            continue
        try:
            recovered.append(recover_one(row["kind"], row["repo"], base, items))
        except Exception as exc:  # noqa: BLE001
            failed.append({**row, "error": str(exc)})
    return {
        "ok": not failed,
        "recovered": recovered,
        "failed": failed,
        "scan": scan_downloads(base, items),
    }
