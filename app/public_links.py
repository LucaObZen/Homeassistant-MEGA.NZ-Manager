"""Download public MEGA links (single files and folders) without logging in."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import unquote

from i18n import t
from megalib import Mega
from megalib.crypto import base64_to_a32, base64_url_decode, decrypt_attr, decrypt_key
from megalib.errors import RequestError
from quota import quota
from mega_session import safe_name


class LinkError(Exception):
    """Problem with a link, the message is already translated."""


_ID = r"([A-Za-z0-9_-]{8})"
_KEY = r"([A-Za-z0-9_-]{22,86})"
_NEW = re.compile(
    r"(?:mega\.nz|mega\.io|mega\.co\.nz)/(file|folder)/" + _ID + r"#" + _KEY
    + r"(?:/(file|folder)/" + _ID + r")?"
)
_OLD_FILE = re.compile(r"#!" + _ID + r"!" + _KEY)
_OLD_FOLDER = re.compile(r"#F!" + _ID + r"!" + _KEY + r"(?:[!?]" + _ID + r")?")


def parse_link(url: str) -> dict[str, Any]:
    """Return {kind: file|folder, id, key, sub, sub_kind}."""
    url = unquote((url or "").strip())
    if "#P!" in url or "/#P!" in url:
        raise LinkError(t("link_pw"))
    m = _NEW.search(url)
    if m:
        kind, hid, key, sk, sub = m.groups()
        return {"kind": kind, "id": hid, "key": key, "sub": sub, "sub_kind": sk}
    m = _OLD_FOLDER.search(url)
    if m:
        hid, key, sub = m.groups()
        return {"kind": "folder", "id": hid, "key": key, "sub": sub, "sub_kind": None}
    m = _OLD_FILE.search(url)
    if m:
        hid, key = m.groups()
        return {"kind": "file", "id": hid, "key": key, "sub": None, "sub_kind": None}
    raise LinkError(t("link_bad"))


def _wrap(err: Exception) -> LinkError:
    if isinstance(err, RequestError):
        code = getattr(err, "code", None)
        text = str(err)
        if code in (-9, -8, -16) or "ENOENT" in text or "EBLOCKED" in text:
            return LinkError(t("link_gone"))
        if code == -17 or "EOVERQUOTA" in text:
            return LinkError(t("link_overquota"))
    return LinkError(t("link_error", err=err))


def _file_key(key_b64: str) -> tuple:
    k = base64_to_a32(key_b64)
    if len(k) < 8:
        raise LinkError(t("link_bad"))
    return k


def _list_folder(m: Mega, link: dict[str, Any]) -> dict[str, dict]:
    """Decrypt a public folder; returns {handle: node} (node['a'] is the attrs dict)."""
    root = link["id"]
    fkey = base64_to_a32(link["key"])
    if len(fkey) != 4:
        raise LinkError(t("link_bad"))
    m.api_params = {"n": root}
    try:
        raw = m._api_request({"a": "f", "c": 1, "r": 1})
    except Exception as err:  # noqa: BLE001
        raise _wrap(err) from err
    if not isinstance(raw, dict) or "f" not in raw:
        raise LinkError(t("link_gone"))
    nodes: dict[str, dict] = {}
    for f in raw["f"]:
        if f.get("t") not in (0, 1) or not f.get("k"):
            continue
        parts = dict(p.split(":", 1) for p in f["k"].split("/") if ":" in p)
        enc = parts.get(root) or (list(parts.values())[-1] if parts else None)
        if not enc:
            continue
        try:
            key = decrypt_key(base64_to_a32(enc), fkey)
            if f["t"] == 0:
                if len(key) < 8:
                    continue
                k = (key[0] ^ key[4], key[1] ^ key[5], key[2] ^ key[6], key[3] ^ key[7])
                f["iv"] = key[4:6] + (0, 0)
                f["meta_mac"] = key[6:8]
            else:
                k = key
            attrs = decrypt_attr(base64_url_decode(f["a"]), k)
        except Exception:  # noqa: BLE001
            continue
        if not attrs:
            continue
        f["k"] = k
        f["a"] = attrs
        nodes[f["h"]] = f
    return nodes


def _walk(nodes: dict[str, dict], top: str) -> list[tuple[str, dict]]:
    kids: dict[str, list[dict]] = {}
    for n in nodes.values():
        kids.setdefault(n.get("p"), []).append(n)
    out: list[tuple[str, dict]] = []

    def rec(handle: str, prefix: str) -> None:
        for n in sorted(kids.get(handle, []), key=lambda x: x["a"].get("n", "")):
            name = safe_name(n["a"].get("n"))
            rel = f"{prefix}{name}"
            if n["t"] == 0:
                out.append((rel, n))
            else:
                rec(n["h"], rel + "/")

    rec(top, "")
    return out


def inspect(url: str) -> dict[str, Any]:
    """Return what the link contains, without downloading anything."""
    link = parse_link(url)
    m = Mega()
    if link["kind"] == "file":
        try:
            info = m.get_public_file_info(link["id"], link["key"])
        except Exception as err:  # noqa: BLE001
            raise _wrap(err) from err
        if not info:
            raise LinkError(t("link_bad"))
        return {"kind": "file", "name": info["name"], "files": 1, "size": int(info["size"])}
    nodes = _list_folder(m, link)
    root = link["sub"] if link["sub"] and link["sub"] in nodes else link["id"]
    if root not in nodes:
        raise LinkError(t("link_gone"))
    rn = nodes[root]
    if rn["t"] == 0:
        return {"kind": "file", "name": rn["a"]["n"], "files": 1, "size": int(rn.get("s", 0))}
    files = _walk(nodes, root)
    return {
        "kind": "folder",
        "name": rn["a"].get("n", "MEGA"),
        "files": len(files),
        "size": sum(int(n.get("s", 0)) for _, n in files),
    }


def download_link(job, url: str, local_dir: str, progress_factory, gate) -> None:
    """Job body: download the link into local_dir (a folder gets its own subfolder)."""
    from tasks import safe_local  # local import: tasks imports this module's users

    local_dir = safe_local(local_dir)
    link = parse_link(url)
    m = Mega()
    if link["kind"] == "file":
        files = [(None, link)]
        try:
            info = m.get_public_file_info(link["id"], link["key"])
        except Exception as err:  # noqa: BLE001
            raise _wrap(err) from err
        if not info:
            raise LinkError(t("link_bad"))
        job.files_total = 1
        job.say(t("lk_dl_n", n=1, base=local_dir))
        name = safe_name(info["name"])
        dest = os.path.join(local_dir, name)
        size = int(info["size"])
        if _same(dest, size):
            job.say(t("already", rel=name))
        else:
            gate("down", size)
            cb = progress_factory(job, name, "down")
            try:
                m._download_file(
                    file_handle=link["id"], file_key=link["key"], dest_path=local_dir,
                    dest_filename=name, is_public=True, progress_cb=cb,
                    cancel_cb=job.cancelled,
                )
            except InterruptedError:
                raise
            except Exception as err:  # noqa: BLE001
                raise _wrap(err) from err
            job.bytes_done += size
        job.files_done = 1
    else:
        nodes = _list_folder(m, link)
        root = link["sub"] if link["sub"] and link["sub"] in nodes else link["id"]
        if root not in nodes:
            raise LinkError(t("link_gone"))
        rn = nodes[root]
        if rn["t"] == 0:
            entries = [(safe_name(rn["a"]["n"]), rn)]
            base = local_dir
        else:
            entries = _walk(nodes, root)
            base = os.path.join(local_dir, safe_name(rn["a"].get("n") or "mega"))
            os.makedirs(base, exist_ok=True)
        job.files_total = len(entries)
        job.say(t("lk_dl_n", n=len(entries), base=base))
        for rel, n in entries:
            if job.cancelled():
                raise InterruptedError
            parts = rel.split("/")
            dest_dir = os.path.join(base, *parts[:-1])
            dest = os.path.join(dest_dir, parts[-1])
            size = int(n.get("s", 0))
            if _same(dest, size):
                job.say(t("already", rel=rel))
            else:
                gate("down", size)
                os.makedirs(dest_dir, exist_ok=True)
                cb = progress_factory(job, rel, "down")
                try:
                    m.download((n["h"], n), dest_path=dest_dir, dest_filename=parts[-1],
                               progress_cb=cb, cancel_cb=job.cancelled)
                except InterruptedError:
                    raise
                except Exception as err:  # noqa: BLE001
                    job.say(t("error_file", rel=rel, err=_wrap(err)))
                    continue
                job.bytes_done += size
            job.files_done += 1
    job.current = ""
    job.say(t("dl_done"))


def _same(path: str, size: int) -> bool:
    try:
        return os.path.getsize(path) == size
    except OSError:
        return False
