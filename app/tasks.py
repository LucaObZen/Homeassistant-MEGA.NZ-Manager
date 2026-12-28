"""Job bodies: download, upload, backup upload and folder sync."""

from __future__ import annotations

import os
import time
from typing import Any

from i18n import t
from mega_session import FILE, FOLDER, MegaSession, NotFound, safe_name, split_path
from quota import QuotaWait, quota
from store import Job

ALLOWED_ROOTS = ("/media", "/share", "/backup")
BACKUP_IDLE_SECONDS = 90  # ignore archives still being written


class PathError(Exception):
    pass


def safe_local(path: str, *, must_exist: bool = False) -> str:
    """Resolve `path` and make sure it lives under one of the allowed roots."""
    if not path or not path.startswith("/"):
        raise PathError(t("path_abs"))
    real = os.path.realpath(path)
    for root in ALLOWED_ROOTS:
        root_real = os.path.realpath(root)
        if real == root_real or real.startswith(root_real + os.sep):
            if must_exist and not os.path.exists(real):
                raise PathError(t("path_missing", path=path))
            return real
    raise PathError(t("path_denied", path=path, roots=", ".join(ALLOWED_ROOTS)))


def _gate(direction: str, size: int) -> None:
    """Raise QuotaWait when a file of `size` bytes would exceed the 24h limit."""
    ok, resume_at = quota.check(direction, size)
    if not ok:
        raise QuotaWait(direction, resume_at or time.time() + 60)


def _progress(job: Job, name: str, direction: str = "down"):
    job.current = name
    job.current_pct = 0
    last = [0]

    def cb(done: int, total: int) -> None:
        job.current_pct = int(done * 100 / total) if total else 100
        quota.add(direction, max(done - last[0], 0))
        last[0] = done

    return cb


def _same_size(path: str, size: int) -> bool:
    try:
        return os.path.getsize(path) == size
    except OSError:
        return False


# --------------------------------------------------------------------- download
def download(s: MegaSession, job: Job, remote_path: str, local_dir: str) -> None:
    local_dir = safe_local(local_dir)
    s.tree(force=True)
    handle, node = s.resolve(remote_path)
    if node["t"] == FILE:
        files = [(node["a"]["n"], handle, node)]
        base = local_dir
        overwrite = True
    else:
        name = safe_name(node["a"].get("n") or "mega")
        base = os.path.join(local_dir, name)
        files = list(s.walk(handle))
        overwrite = False
        os.makedirs(base, exist_ok=True)
    job.files_total = len(files)
    job.say(t("dl_n", n=len(files), base=base))
    for rel, h, n in files:
        if job.cancelled():
            raise InterruptedError
        parts = [safe_name(p) for p in rel.split("/")]
        dest_dir = os.path.join(base, *parts[:-1])
        dest = os.path.join(dest_dir, parts[-1])
        size = int(n.get("s", 0))
        if not overwrite and _same_size(dest, size):
            job.say(t("already", rel=rel))
        else:
            _gate("down", size)
            cb = _progress(job, rel, "down")
            try:
                s.download_node(h, n, dest_dir, parts[-1], progress_cb=cb, cancel_cb=job.cancelled)
            except InterruptedError:
                raise
            except Exception as err:  # noqa: BLE001
                job.say(t("error_file", rel=rel, err=err))
                continue
            job.bytes_done += size
        job.files_done += 1
    job.current = ""
    job.say(t("dl_done"))


# ----------------------------------------------------------------------- upload
def _local_files(path: str) -> list[tuple[str, str]]:
    """(relative path, absolute path) for a file or every file in a folder."""
    if os.path.isfile(path):
        return [(os.path.basename(path), path)]
    out = []
    for dirpath, _dirs, names in os.walk(path):
        for n in sorted(names):
            full = os.path.join(dirpath, n)
            if os.path.isfile(full) and not n.endswith(".part"):
                out.append((os.path.relpath(full, path).replace(os.sep, "/"), full))
    return sorted(out)


def upload(
    s: MegaSession, job: Job, local_path: str, remote_dir: str, wrap: bool = True
) -> None:
    local_path = safe_local(local_path, must_exist=True)
    if os.path.isdir(local_path) and wrap:
        remote_base = "/".join(split_path(remote_dir) + [os.path.basename(local_path)])
    else:
        remote_base = "/".join(split_path(remote_dir))
    files = _local_files(local_path)
    job.files_total = len(files)
    job.say(t("ul_n", n=len(files), base=remote_base))
    s.tree(force=True)
    for rel, full in files:
        if job.cancelled():
            raise InterruptedError
        if os.path.isdir(local_path):
            sub = rel.rsplit("/", 1)[0] if "/" in rel else ""
            rdir = "/".join(split_path(remote_base) + split_path(sub))
        else:
            rdir = remote_base
        name = os.path.basename(full)
        existing = _remote_lookup(s, rdir, name)
        size = os.path.getsize(full)
        if existing is not None and int(existing.get("s", -1)) == size:
            job.say(t("already", rel=rel))
        else:
            _gate("up", size)
            cb = _progress(job, rel, "up")
            try:
                s.upload_file(full, rdir, name, progress_cb=cb, cancel_cb=job.cancelled)
            except InterruptedError:
                raise
            except Exception as err:  # noqa: BLE001
                job.say(t("error_file", rel=rel, err=err))
                continue
            job.bytes_done += size
        job.files_done += 1
    job.current = ""
    job.say(t("ul_done"))


def _remote_lookup(s: MegaSession, folder: str, name: str) -> dict | None:
    try:
        fh, fn = s.resolve(folder)
    except NotFound:
        return None
    if fn["t"] == FILE:
        return None
    found = s.find_child(fh, name)
    return found[1] if found and found[1]["t"] == FILE else None


# ----------------------------------------------------------------------- backup
def run_backup(s: MegaSession, job: Job, cfg: dict[str, Any]) -> None:
    src = safe_local(cfg.get("source_dir") or "/backup", must_exist=True)
    remote = cfg.get("remote_folder") or "Home Assistant Backups"
    keep = int(cfg.get("keep") or 0)
    s.tree(force=True)
    now = time.time()
    local = sorted(
        (
            (os.path.getmtime(p), p)
            for p in (os.path.join(src, n) for n in os.listdir(src))
            if p.endswith(".tar") and os.path.isfile(p)
        )
    )
    todo = []
    for mtime, p in local:
        if now - mtime < BACKUP_IDLE_SECONDS:
            job.say(t("skip_writing", name=os.path.basename(p)))
            continue
        ex = _remote_lookup(s, remote, os.path.basename(p))
        if ex is not None and int(ex.get("s", -1)) == os.path.getsize(p):
            continue
        todo.append(p)
    job.files_total = len(todo)
    job.say(t("bk_new", n=len(todo), m=len(local)))
    for p in todo:
        if job.cancelled():
            raise InterruptedError
        name = os.path.basename(p)
        _gate("up", os.path.getsize(p))
        cb = _progress(job, name, "up")
        s.upload_file(p, remote, name, progress_cb=cb, cancel_cb=job.cancelled)
        job.bytes_done += os.path.getsize(p)
        job.files_done += 1
        job.say(t("bk_uploaded", name=name))
    job.current = ""
    if keep > 0:
        s.tree(force=True)
        try:
            fh, _ = s.resolve(remote)
        except NotFound:
            return
        archives = [
            (d.get("ts", 0), h, d["a"]["n"])
            for h, d in s.children(fh)
            if d["t"] == FILE and d["a"].get("n", "").endswith(".tar")
        ]
        archives.sort()
        for _ts, h, name in archives[: max(len(archives) - keep, 0)]:
            s.destroy(h)
            job.say(t("bk_deleted", keep=keep, name=name))
    job.say(t("bk_done"))


# ------------------------------------------------------------------------- sync
def run_sync(s: MegaSession, job: Job, task: dict[str, Any]) -> None:
    mode = task.get("mode", "down")
    remote = task.get("remote", "")
    local = task.get("local", "")
    if mode == "down":
        download_sync(s, job, remote, local)
    else:
        upload(s, job, local, remote, wrap=False)


def download_sync(s: MegaSession, job: Job, remote: str, local: str) -> None:
    """Mirror the *contents* of `remote` into `local` (no extra top folder)."""
    base = safe_local(local)
    s.tree(force=True)
    handle, node = s.resolve(remote)
    if node["t"] != FOLDER and node["t"] != 2:
        raise PathError(t("sync_src_folder"))
    files = list(s.walk(handle))
    job.files_total = len(files)
    job.say(t("sync_n", n=len(files), base=base))
    for rel, h, n in files:
        if job.cancelled():
            raise InterruptedError
        parts = [safe_name(p) for p in rel.split("/")]
        dest_dir = os.path.join(base, *parts[:-1])
        dest = os.path.join(dest_dir, parts[-1])
        size = int(n.get("s", 0))
        if not _same_size(dest, size):
            _gate("down", size)
            cb = _progress(job, rel, "down")
            try:
                s.download_node(h, n, dest_dir, parts[-1], progress_cb=cb, cancel_cb=job.cancelled)
                job.bytes_done += size
                job.say(t("sync_dl", rel=rel))
            except InterruptedError:
                raise
            except Exception as err:  # noqa: BLE001
                job.say(t("error_file", rel=rel, err=err))
                continue
        job.files_done += 1
    job.current = ""
    job.say(t("sync_done"))


# ------------------------------------------------------------------ public link
def download_link(job: Job, url: str, local_dir: str) -> None:
    import public_links

    public_links.download_link(job, url, local_dir, _progress, _gate)
