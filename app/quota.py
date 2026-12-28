"""Rolling 24 hour transfer quota, counted separately for each direction.

Usage is kept in one-minute buckets and saved to /data/usage.json, so it
survives restarts.  Jobs call check() before every file and add() while the
file is transferred; when the limit is reached a job raises QuotaWait and the
runner re-runs it automatically once enough old usage has expired.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

DATA_DIR = os.environ.get("MEGA_DATA_DIR", "/data")
USAGE_FILE = os.path.join(DATA_DIR, "usage.json")
WINDOW = 24 * 3600
BUCKET = 60
GIB = 1024**3
DIRECTIONS = ("down", "up")


class QuotaWait(Exception):
    """Raised by a job that must wait for quota; carries when to retry."""

    def __init__(self, direction: str, resume_at: float) -> None:
        super().__init__(f"{direction} quota reached")
        self.direction = direction
        self.resume_at = resume_at


class Quota:
    def __init__(self, path: str = USAGE_FILE) -> None:
        self._path = path
        self._lock = threading.RLock()
        self.enabled = True
        self.limit = {"down": int(4.9 * GIB), "up": int(4.9 * GIB)}
        self._data: dict[str, dict[int, int]] = {d: {} for d in DIRECTIONS}
        self._dirty = False
        self._last_flush = 0.0
        self._load()

    # ------------------------------------------------------------ storage
    def _load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                raw = json.load(fh)
            for d in DIRECTIONS:
                self._data[d] = {int(k): int(v) for k, v in raw.get(d, {}).items()}
        except (OSError, ValueError, AttributeError):
            pass

    def flush(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            try:
                os.makedirs(os.path.dirname(self._path), exist_ok=True)
                tmp = self._path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({d: {str(k): v for k, v in self._data[d].items()} for d in DIRECTIONS}, fh)
                os.replace(tmp, self._path)
                self._dirty = False
            except OSError:
                pass
            self._last_flush = time.monotonic()

    def _prune(self, now: float) -> None:
        for d in DIRECTIONS:
            self._data[d] = {
                ts: b for ts, b in self._data[d].items() if ts + BUCKET + WINDOW > now
            }

    # ---------------------------------------------------------------- api
    def configure(self, enabled: bool, down_bytes: int, up_bytes: int) -> None:
        with self._lock:
            self.enabled = bool(enabled)
            self.limit = {"down": int(down_bytes), "up": int(up_bytes)}

    def used(self, direction: str) -> int:
        with self._lock:
            self._prune(time.time())
            return sum(self._data[direction].values())

    def add(self, direction: str, nbytes: int) -> None:
        if nbytes <= 0:
            return
        with self._lock:
            now = time.time()
            bucket = int(now // BUCKET) * BUCKET
            self._data[direction][bucket] = self._data[direction].get(bucket, 0) + int(nbytes)
            self._dirty = True
            if time.monotonic() - self._last_flush > 5:
                self._prune(now)
                self.flush()

    def check(self, direction: str, size: int) -> tuple[bool, float | None]:
        """Can a file of `size` bytes start now?  Returns (ok, resume_at).

        A file larger than the whole limit is allowed only when nothing was
        transferred in the last 24 hours (otherwise it could never run).
        """
        with self._lock:
            if not self.enabled:
                return True, None
            now = time.time()
            self._prune(now)
            entries = sorted(self._data[direction].items())
            used = sum(b for _, b in entries)
            limit = self.limit[direction]
            if used == 0 or used + size <= limit:
                return True, None
            need = used + size - limit
            freed = 0
            for ts, b in entries:
                freed += b
                if freed >= need:
                    return False, ts + BUCKET + WINDOW
            return False, entries[-1][0] + BUCKET + WINDOW

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            self._prune(now)
            out: dict[str, Any] = {"enabled": self.enabled}
            for d in DIRECTIONS:
                entries = sorted(self._data[d].items())
                out[d] = {
                    "used": sum(b for _, b in entries),
                    "limit": self.limit[d],
                    "oldest": entries[0][0] if entries else None,
                }
            return out


quota = Quota()
