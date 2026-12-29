"""Thread-safe MEGA session with a cached node tree."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable, Iterator

from i18n import t
from megalib import Mega
from megalib.errors import RequestError

log = logging.getLogger("mega")

FILE, FOLDER, ROOT, INBOX, TRASH = 0, 1, 2, 3, 4
TREE_TTL = 60


class MegaError(Exception):
    pass


class MegaAuthError(MegaError):
    pass


class NotFound(MegaError):
    pass


def split_path(path: str) -> list[str]:
    return [p for p in str(path or "").replace("\\", "/").split("/") if p]


def safe_name(name: str) -> str:
    """Make a remote name safe to use as a single local path component."""
    name = (name or "unnamed").replace("/", "_").replace("\\", "_").replace("\0", "")
    if name in ("", ".", ".."):
        name = "_" + name
    return name


def load_tree(m: Mega) -> tuple[dict[str, dict], list[dict]]:
    """Like Mega.get_files(), but reports the nodes it cannot decode.

    mega.py silently drops every node whose attributes it cannot decrypt, so a
    whole folder can vanish without any message.  Here such nodes are either
    kept with a placeholder name (when their key is known, so they stay
    navigable) or listed in `dropped` with the reason.
    """
    raw = m._api_request({"a": "f", "c": 1, "r": 1})
    shared: dict = {}
    m._init_shared_keys(raw, shared)
    tree: dict[str, dict] = {}
    dropped: list[dict] = []
    for f in raw["f"]:
        info = {
            "handle": f.get("h"),
            "parent": f.get("p"),
            "type": "folder" if f.get("t") == FOLDER else "file",
            "size": f.get("s"),
            "ts": f.get("ts"),
        }
        had_key = bool(f.get("k"))
        try:
            node = m._process_file(f, shared)
        except Exception as err:  # noqa: BLE001
            dropped.append({**info, "reason": f"error: {type(err).__name__}"})
            continue
        attrs = node.get("a")
        if isinstance(attrs, dict) and attrs:
            tree[f["h"]] = node
        elif f.get("t") not in (FILE, FOLDER):
            continue
        elif attrs is False and had_key and node.get("k") is not None and not isinstance(node.get("k"), str):
            # key known, name not decodable: keep it reachable
            node["a"] = {"n": f"\U0001f512 {f['h']}"}
            node["unreadable"] = True
            tree[f["h"]] = node
            dropped.append({**info, "reason": "name_unreadable"})
        else:
            reason = "no_key" if isinstance(attrs, str) else "no_access"
            dropped.append({**info, "reason": reason})
    return tree, dropped


class MegaSession:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mega: Mega | None = None
        self._email = ""
        self._password = ""
        self._tree: dict[str, dict] | None = None
        self._tree_time = 0.0
        self._dropped: list[dict] = []

    # ------------------------------------------------------------------ auth
    def configure(self, email: str, password: str) -> None:
        with self._lock:
            if (email, password) != (self._email, self._password):
                self._email, self._password = email, password
                self._mega = None
                self._tree = None

    def configured(self) -> bool:
        return bool(self._email and self._password)

    def login(self) -> None:
        with self._lock:
            if not self.configured():
                raise MegaAuthError(t("no_account"))
            try:
                m = Mega()
                m.login(self._email, self._password)
                self._mega = m
                self._tree = None
            except RequestError as err:
                if err.code == -26:
                    raise MegaAuthError(t("mfa")) from err
                if err.code in (-9, -15):
                    raise MegaAuthError(t("bad_creds")) from err
                raise MegaError(str(err)) from err
            except Exception as err:  # noqa: BLE001
                log.exception("MEGA login failed")
                raise MegaError(f"{type(err).__name__}: {err}") from err

    def _api(self) -> Mega:
        if self._mega is None:
            self.login()
        assert self._mega is not None
        return self._mega

    def call(self, func: Callable[[Mega], Any]) -> Any:
        """Run func(mega) under the lock; re-login once on expired session."""
        with self._lock:
            try:
                return func(self._api())
            except RequestError as err:
                if err.code == -15:
                    self.login()
                    return func(self._api())
                raise MegaError(str(err)) from err
            except (MegaError, InterruptedError):
                raise
            except Exception as err:  # noqa: BLE001
                raise MegaError(f"{type(err).__name__}: {err}") from err

    # ------------------------------------------------------------------ tree
    def invalidate(self) -> None:
        with self._lock:
            self._tree = None

    def tree(self, force: bool = False) -> dict[str, dict]:
        with self._lock:
            if (
                force
                or self._tree is None
                or time.monotonic() - self._tree_time > TREE_TTL
            ):
                self._tree, self._dropped = self.call(load_tree)
                self._tree_time = time.monotonic()
                if self._dropped:
                    counts: dict[str, int] = {}
                    for d in self._dropped:
                        counts[d["reason"]] = counts.get(d["reason"], 0) + 1
                    log.warning("MEGA nodes that could not be decoded: %s", counts)
            return self._tree

    def dropped(self) -> list[dict]:
        self.tree()
        return list(self._dropped)

    def root_id(self) -> str:
        self.tree()
        return self._api().root_id

    def children(self, parent: str) -> list[tuple[str, dict]]:
        out = []
        for h, d in self.tree().items():
            if d.get("p") == parent and d.get("a") and d.get("t") in (FILE, FOLDER):
                out.append((h, d))
        out.sort(key=lambda hd: (hd[1]["t"] != FOLDER, hd[1]["a"].get("n", "").lower()))
        return out

    def segment(self, name: str, handle: str, dup: bool) -> str:
        """Path segment for a child: `name`, or `name#handle` when the name is not unique."""
        return f"{name}#{handle}" if dup else name

    def match(self, parent: str, seg: str) -> tuple[str, dict] | None:
        """Find a child by `name#handle` (exact) or, failing that, by name (first one)."""
        kids = self.children(parent)
        if "#" in seg:
            name, _, hh = seg.rpartition("#")
            for h, d in kids:
                if h == hh and d["a"].get("n") == name:
                    return h, d
        for h, d in kids:
            if d["a"].get("n") == seg:
                return h, d
        return None

    def resolve(self, path: str) -> tuple[str, dict]:
        tree = self.tree()
        parent = self.root_id()
        node = (parent, tree[parent])
        for name in split_path(path):
            nxt = self.match(parent, name)
            if nxt is None:
                raise NotFound(t("not_found_mega", path=path))
            node = nxt
            parent = nxt[0]
        return node

    def find_child(self, parent: str, name: str) -> tuple[str, dict] | None:
        for h, d in self.children(parent):
            if d["a"].get("n") == name:
                return h, d
        return None

    def folder_size(self, handle: str) -> int:
        return sum(int(d.get("s", 0)) for _, _, d in self.walk(handle))

    def walk(self, handle: str, prefix: str = "") -> Iterator[tuple[str, str, dict]]:
        """Yield (relative_path, handle, node) for every file below `handle`."""
        for h, d in self.children(handle):
            rel = f"{prefix}{d['a'].get('n')}"
            if d["t"] == FOLDER:
                yield from self.walk(h, rel + "/")
            else:
                yield rel, h, d

    # ------------------------------------------------------------ operations
    def storage(self) -> dict[str, int]:
        q = self.call(lambda m: m.get_storage_space())
        used, total = int(q["used"]), int(q["total"])
        return {"used": used, "total": total, "free": max(total - used, 0)}

    def ensure_folder(self, path: str) -> str:
        with self._lock:
            parent = self.root_id()
            for name in split_path(path):
                found = self.match(parent, name)
                if found is None or found[1]["t"] != FOLDER:
                    res = self.call(lambda m: m._mkdir(name=name, parent_node_id=parent))
                    new = res["f"][0]["h"]
                    self.tree(force=True)
                    parent = new
                else:
                    parent = found[0]
            return parent

    def download_node(
        self,
        handle: str,
        node: dict,
        dest_dir: str,
        dest_name: str | None = None,
        progress_cb=None,
        cancel_cb=None,
    ) -> str:
        os.makedirs(dest_dir, exist_ok=True)
        return str(
            self.call(
                lambda m: m.download(
                    (handle, node),
                    dest_path=dest_dir,
                    dest_filename=safe_name(dest_name or node["a"].get("n")),
                    progress_cb=progress_cb,
                    cancel_cb=cancel_cb,
                )
            )
        )

    def upload_file(
        self,
        local_path: str,
        remote_dir: str,
        remote_name: str | None = None,
        progress_cb=None,
        cancel_cb=None,
    ) -> None:
        dest = self.ensure_folder(remote_dir)
        self.call(
            lambda m: m.upload(
                local_path,
                dest,
                remote_name or os.path.basename(local_path),
                progress_cb=progress_cb,
                cancel_cb=cancel_cb,
            )
        )
        self.invalidate()

    def trash(self, handle: str) -> None:
        self.call(lambda m: m.move(handle, 4))
        self.invalidate()

    def destroy(self, handle: str) -> None:
        self.call(lambda m: m.destroy(handle))
        self.invalidate()

    def rename(self, handle: str, node: dict, new_name: str) -> None:
        self.call(lambda m: m.rename((handle, node), new_name))
        self.invalidate()

    def export(self, handle: str) -> str:
        url = self.call(lambda m: m.export(node_id=handle))
        self.invalidate()
        return url
