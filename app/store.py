"""Persistent settings/state (JSON files in /data) and the job queue."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid

from i18n import t
from typing import Any, Callable

DATA_DIR = os.environ.get("MEGA_DATA_DIR", "/data")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
STATE_FILE = os.path.join(DATA_DIR, "state.json")

DEFAULT_SETTINGS: dict[str, Any] = {
    "email": "",
    "password": "",
    "backup": {
        "enabled": False,
        "source_dir": "/backup",
        "remote_folder": "Home Assistant Backups",
        "interval_hours": 24,
        "keep": 7,
    },
    "sync": [],  # list of sync tasks, see tasks.py
}

_lock = threading.RLock()


def _read(path: str, default: Any) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_settings() -> dict[str, Any]:
    with _lock:
        stored = _read(SETTINGS_FILE, {})
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        merged.update({k: v for k, v in stored.items() if k != "backup"})
        merged["backup"].update(stored.get("backup", {}))
        return merged


def save_settings(settings: dict[str, Any]) -> None:
    with _lock:
        _write(SETTINGS_FILE, settings)


def load_state() -> dict[str, Any]:
    with _lock:
        return _read(STATE_FILE, {})


def update_state(key: str, value: Any) -> None:
    with _lock:
        st = _read(STATE_FILE, {})
        st[key] = value
        _write(STATE_FILE, st)


class Job:
    def __init__(self, kind: str, title: str) -> None:
        self.id = uuid.uuid4().hex[:8]
        self.kind = kind
        self.title = title
        self.key = title
        self.status = "queued"  # queued|running|done|error|cancelled
        self.created = time.time()
        self.started: float | None = None
        self.ended: float | None = None
        self.files_total = 0
        self.files_done = 0
        self.bytes_done = 0
        self.current = ""
        self.current_pct = 0
        self.log: list[str] = []
        self.cancel_requested = False

    def say(self, line: str) -> None:
        self.log.append(f"{time.strftime('%H:%M:%S')} {line}")
        del self.log[:-200]

    def cancelled(self) -> bool:
        return self.cancel_requested

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "status": self.status,
            "created": self.created,
            "started": self.started,
            "ended": self.ended,
            "files_total": self.files_total,
            "files_done": self.files_done,
            "bytes_done": self.bytes_done,
            "current": self.current,
            "current_pct": self.current_pct,
            "log": self.log[-30:],
        }


class JobRunner:
    """Runs jobs one at a time (the MEGA session is not parallel-friendly)."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._queue: list[tuple[Job, Callable[[Job], None]]] = []
        self._cv = threading.Condition()
        threading.Thread(target=self._loop, daemon=True, name="jobs").start()

    def submit(
        self, kind: str, title: str, func: Callable[[Job], None], key: str | None = None
    ) -> Job:
        job = Job(kind, title)
        job.key = key or title
        with self._cv:
            self._jobs[job.id] = job
            self._order.append(job.id)
            for old in self._order[:-50]:
                if self._jobs[old].status not in ("queued", "running"):
                    self._jobs.pop(old, None)
            self._order = [i for i in self._order if i in self._jobs]
            self._queue.append((job, func))
            self._cv.notify()
        return job

    def has_active(self, kind: str, key: str) -> bool:
        return any(
            j.kind == kind and j.key == key and j.status in ("queued", "running")
            for j in self._jobs.values()
        )

    def list(self) -> list[dict[str, Any]]:
        return [self._jobs[i].as_dict() for i in reversed(self._order) if i in self._jobs]

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.status not in ("queued", "running"):
            return False
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"
            job.ended = time.time()
        return True

    def _loop(self) -> None:
        while True:
            with self._cv:
                while not self._queue:
                    self._cv.wait()
                job, func = self._queue.pop(0)
            if job.status == "cancelled":
                continue
            job.status = "running"
            job.started = time.time()
            try:
                func(job)
                job.status = "cancelled" if job.cancel_requested else "done"
            except InterruptedError:
                job.status = "cancelled"
                job.say(t("cancelled"))
            except Exception as err:  # noqa: BLE001
                job.status = "error"
                job.say(f"ERRORE: {err}")
            job.ended = time.time()
