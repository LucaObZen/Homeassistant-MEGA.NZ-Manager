"""MEGA Manager: web UI + API (served through Home Assistant ingress)."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

import i18n
import store
from i18n import t
import tasks
import public_links
from quota import GIB, quota
from mega_session import FILE, FOLDER, MegaAuthError, MegaError, MegaSession, NotFound

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("server")

STATIC = os.path.join(os.path.dirname(__file__), "static")
app = Flask(__name__, static_folder=None)
session = MegaSession()
runner = store.JobRunner()
INGRESS_IPS = {"172.30.32.2", "127.0.0.1", "::1"}


def reload_session() -> dict[str, Any]:
    s = store.load_settings()
    session.configure(s["email"], s["password"])
    lim = s["limits"]
    quota.configure(
        lim.get("enabled", True),
        int(float(lim.get("download_gb", 4.9)) * GIB),
        int(float(lim.get("upload_gb", 4.9)) * GIB),
    )
    return s


reload_session()


@app.before_request
def only_ingress():
    i18n.set_hint(request.headers.get("Accept-Language"))
    if os.environ.get("MEGA_DEV") == "1":
        return None
    if request.remote_addr not in INGRESS_IPS:
        return jsonify(error="forbidden"), 403
    return None


@app.errorhandler(tasks.PathError)
def _path_error(err):
    return jsonify(error=str(err)), 400


@app.errorhandler(public_links.LinkError)
def _link_error(err):
    return jsonify(error=str(err)), 400


@app.errorhandler(NotFound)
def _not_found(err):
    return jsonify(error=str(err)), 404


@app.errorhandler(MegaAuthError)
def _auth_error(err):
    return jsonify(error=str(err)), 401


@app.errorhandler(MegaError)
def _mega_error(err):
    return jsonify(error=str(err)), 502


@app.errorhandler(Exception)
def _other(err):
    log.exception("unhandled error")
    return jsonify(error=f"{type(err).__name__}: {err}"), 500


@app.get("/api/i18n")
def api_i18n():
    return jsonify(lang=i18n.lang(), strings=i18n.ui_strings())


# ----------------------------------------------------------------------- pages
@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(STATIC, name)


# -------------------------------------------------------------------- settings
def _public_settings(s: dict[str, Any]) -> dict[str, Any]:
    out = dict(s)
    out["has_password"] = bool(s.get("password"))
    out["password"] = ""
    st = store.load_state()
    out["state"] = {k: v for k, v in st.items() if isinstance(v, (int, float))}
    out["allowed_roots"] = list(tasks.ALLOWED_ROOTS)
    return out


@app.get("/api/settings")
def get_settings():
    return jsonify(_public_settings(store.load_settings()))


@app.post("/api/settings")
def post_settings():
    body = request.get_json(force=True) or {}
    cur = store.load_settings()
    new = dict(cur)
    if "email" in body:
        new["email"] = str(body["email"]).strip().lower()
    if body.get("password"):
        new["password"] = str(body["password"])
    if "backup" in body:
        b = dict(cur["backup"])
        b.update(body["backup"])
        b["enabled"] = bool(b.get("enabled"))
        b["interval_hours"] = max(1, int(b.get("interval_hours") or 24))
        b["keep"] = max(0, int(b.get("keep") or 0))
        tasks.safe_local(b.get("source_dir") or "/backup")
        new["backup"] = b
    if "limits" in body:
        lm = dict(cur["limits"])
        lm.update(body["limits"])
        new["limits"] = {
            "enabled": bool(lm.get("enabled")),
            "download_gb": min(max(float(lm.get("download_gb") or 4.9), 0.1), 10000),
            "upload_gb": min(max(float(lm.get("upload_gb") or 4.9), 0.1), 10000),
        }
    if "sync" in body:
        clean = []
        for tk in body["sync"]:
            mode = "up" if tk.get("mode") == "up" else "down"
            tasks.safe_local(tk.get("local") or "")
            clean.append(
                {
                    "id": tk.get("id") or uuid.uuid4().hex[:8],
                    "name": str(tk.get("name") or t("sync_name_default")),
                    "mode": mode,
                    "remote": str(tk.get("remote") or ""),
                    "local": str(tk.get("local")),
                    "interval_min": max(0, int(tk.get("interval_min") or 0)),
                    "enabled": bool(tk.get("enabled")),
                }
            )
        new["sync"] = clean
    store.save_settings(new)
    reload_session()
    return jsonify(_public_settings(new))


@app.post("/api/login/test")
def login_test():
    body = request.get_json(force=True) or {}
    email = str(body.get("email") or "").strip().lower()
    password = body.get("password") or store.load_settings()["password"]
    probe = MegaSession()
    probe.configure(email, password)
    probe.login()
    return jsonify(ok=True, storage=probe.storage())


# ---------------------------------------------------------------------- remote
@app.get("/api/storage")
def storage():
    return jsonify(session.storage())


@app.get("/api/remote/list")
def remote_list():
    path = request.args.get("path", "")
    if request.args.get("refresh"):
        session.tree(force=True)
    handle, node = session.resolve(path)
    if node["t"] == FILE:
        raise NotFound(t("not_folder"))
    items = []
    base = "/".join(p for p in path.split("/") if p)
    hidden = [x for x in session.dropped() if x["parent"] == handle and x["reason"] != "name_unreadable"]
    kids = session.children(handle)
    seen: dict[tuple[str, bool], int] = {}
    for _, d in kids:
        key = (d["a"].get("n", ""), d["t"] == FOLDER)
        seen[key] = seen.get(key, 0) + 1
    for h, d in kids:
        name = d["a"].get("n", "")
        dup = seen[(name, d["t"] == FOLDER)] > 1
        seg = session.segment(name, h, dup)
        size = int(d.get("s", 0)) if d["t"] == FILE else (session.folder_size(h) if dup else None)
        items.append(
            {
                "name": name,
                "path": f"{base}/{seg}" if base else seg,
                "dup": dup,
                "handle": h,
                "type": "folder" if d["t"] == FOLDER else "file",
                "size": size,
                "ts": d.get("ts"),
                "locked": bool(d.get("unreadable")),
            }
        )
    return jsonify(path=base, items=items, hidden=hidden, dups=sum(1 for i in items if i["dup"]))


@app.get("/api/node-info")
def api_node_info():
    """Raw view of the current folder, its ancestors and the special folders."""
    path = request.args.get("path", "")
    session.tree(force=True)
    tree = session.tree()
    handle, node = session.resolve(path)

    def brief(h, d):
        return {
            "handle": h,
            "parent": d.get("p"),
            "type": {0: "file", 1: "folder", 2: "root", 3: "inbox", 4: "rubbish"}.get(d.get("t"), d.get("t")),
            "name": (d.get("a") or {}).get("n"),
            "size": d.get("s"),
            "ts": d.get("ts"),
        }

    chain, h, guard = [], handle, 0
    while h and guard < 50:
        d = tree.get(h)
        if not d:
            chain.append({"handle": h, "missing": True})
            break
        chain.append(brief(h, d))
        h, guard = d.get("p"), guard + 1
    special = [brief(h, d) for h, d in tree.items() if d.get("t") in (2, 3, 4)]
    bin_ids = {x["handle"] for x in special if x["type"] == "rubbish"}
    in_bin = [brief(h, d) for h, d in tree.items() if d.get("p") in bin_ids]
    kids = [brief(h, d) for h, d in session.children(handle)]
    return jsonify(folder=brief(handle, node), chain=chain, children=kids, special=special, rubbish=in_bin)


@app.get("/api/diagnostics")
def api_diagnostics():
    session.tree(force=True)
    dropped = session.dropped()
    counts: dict[str, int] = {}
    for d in dropped:
        counts[d["reason"]] = counts.get(d["reason"], 0) + 1
    return jsonify(counts=counts, nodes=dropped)


@app.post("/api/remote/mkdir")
def remote_mkdir():
    session.ensure_folder((request.get_json(force=True) or {}).get("path", ""))
    return jsonify(ok=True)


@app.post("/api/remote/delete")
def remote_delete():
    body = request.get_json(force=True) or {}
    handle, node = session.resolve(body.get("path", ""))
    if node["t"] not in (FILE, FOLDER):
        raise NotFound(t("not_deletable"))
    if body.get("permanent"):
        session.destroy(handle)
    else:
        session.trash(handle)
    return jsonify(ok=True)


@app.post("/api/remote/rename")
def remote_rename():
    body = request.get_json(force=True) or {}
    new = str(body.get("new_name") or "").strip()
    if not new or "/" in new:
        return jsonify(error=t("bad_name")), 400
    handle, node = session.resolve(body.get("path", ""))
    session.rename(handle, node, new)
    return jsonify(ok=True)


@app.post("/api/remote/link")
def remote_link():
    handle, _ = session.resolve((request.get_json(force=True) or {}).get("path", ""))
    return jsonify(url=session.export(handle))


# ----------------------------------------------------------------------- local
@app.get("/api/local/list")
def local_list():
    path = request.args.get("path", "")
    with_files = request.args.get("files") == "1"
    if not path:
        return jsonify(
            path="",
            items=[
                {"name": r, "path": r, "type": "folder"}
                for r in tasks.ALLOWED_ROOTS
                if os.path.isdir(r)
            ],
        )
    real = tasks.safe_local(path, must_exist=True)
    items = []
    for name in sorted(os.listdir(real), key=str.lower):
        full = os.path.join(real, name)
        if os.path.isdir(full):
            items.append({"name": name, "path": full, "type": "folder"})
        elif with_files and os.path.isfile(full):
            items.append(
                {"name": name, "path": full, "type": "file", "size": os.path.getsize(full)}
            )
    parent = os.path.dirname(real)
    ok_parent = parent if any(
        os.path.realpath(parent) == os.path.realpath(r)
        or os.path.realpath(parent).startswith(os.path.realpath(r) + os.sep)
        for r in tasks.ALLOWED_ROOTS
    ) else ""
    return jsonify(path=real, parent=ok_parent, items=items)


@app.post("/api/local/mkdir")
def local_mkdir():
    path = tasks.safe_local((request.get_json(force=True) or {}).get("path", ""))
    os.makedirs(path, exist_ok=True)
    return jsonify(ok=True)


# ------------------------------------------------------------------------ jobs
def _need_account():
    if not session.configured():
        raise MegaAuthError(t("no_account"))


@app.post("/api/download")
def api_download():
    _need_account()
    body = request.get_json(force=True) or {}
    remote, local = body.get("remote_path", ""), body.get("local_dir", "")
    tasks.safe_local(local)
    job = runner.submit(
        "download",
        t("job_download", remote=remote or "/"),
        lambda j: tasks.download(session, j, remote, local),
    )
    return jsonify(job=job.id)


@app.post("/api/upload")
def api_upload():
    _need_account()
    body = request.get_json(force=True) or {}
    local, remote = body.get("local_path", ""), body.get("remote_dir", "")
    tasks.safe_local(local, must_exist=True)
    job = runner.submit(
        "upload",
        t("job_upload", name=os.path.basename(local)),
        lambda j: tasks.upload(session, j, local, remote),
    )
    return jsonify(job=job.id)


@app.post("/api/link/info")
def api_link_info():
    body = request.get_json(force=True) or {}
    info = public_links.inspect(str(body.get("url", "")))
    return jsonify(info=info, quota=quota.snapshot())


@app.post("/api/link/download")
def api_link_download():
    body = request.get_json(force=True) or {}
    url, local = str(body.get("url", "")).strip(), body.get("local_dir", "")
    tasks.safe_local(local)
    public_links.parse_link(url)  # validate early
    job = runner.submit(
        "download",
        t("job_link", url=url[:80]),
        lambda j: tasks.download_link(j, url, local),
        key=url,
    )
    return jsonify(job=job.id)


def start_backup() -> store.Job | None:
    cfg = store.load_settings()["backup"]
    if runner.has_active("backup", "backup"):
        return None
    store.update_state("last_backup", time.time())
    return runner.submit(
        "backup", t("job_backup"), lambda j: tasks.run_backup(session, j, cfg), key="backup"
    )


def start_sync(task: dict[str, Any]) -> store.Job | None:
    key = f"sync_{task['id']}"
    if runner.has_active("sync", key):
        return None
    store.update_state(key, time.time())
    return runner.submit(
        "sync",
        t("job_sync", name=task["name"]),
        lambda j: tasks.run_sync(session, j, task),
        key=key,
    )


@app.post("/api/backup/run")
def api_backup_run():
    _need_account()
    job = start_backup()
    return jsonify(job=job.id if job else None)


@app.get("/api/backup/list")
def api_backup_list():
    cfg = store.load_settings()["backup"]
    local = []
    src = cfg.get("source_dir") or "/backup"
    if os.path.isdir(src):
        for n in sorted(os.listdir(src), reverse=True):
            p = os.path.join(src, n)
            if n.endswith(".tar") and os.path.isfile(p):
                local.append({"name": n, "size": os.path.getsize(p), "ts": os.path.getmtime(p)})
    remote = []
    if session.configured():
        try:
            fh, _ = session.resolve(cfg["remote_folder"])
            for h, d in session.children(fh):
                if d["t"] == FILE and d["a"].get("n", "").endswith(".tar"):
                    remote.append(
                        {"name": d["a"]["n"], "size": int(d.get("s", 0)), "ts": d.get("ts")}
                    )
            remote.sort(key=lambda r: r["ts"] or 0, reverse=True)
        except NotFound:
            pass
    return jsonify(local=local, remote=remote)


@app.post("/api/sync/run")
def api_sync_run():
    _need_account()
    tid = (request.get_json(force=True) or {}).get("id")
    for task in store.load_settings()["sync"]:
        if task["id"] == tid:
            job = start_sync(task)
            return jsonify(job=job.id if job else None)
    raise NotFound(t("unknown_sync"))


@app.get("/api/jobs")
def api_jobs():
    return jsonify(jobs=runner.list(), quota=quota.snapshot())


@app.post("/api/jobs/<job_id>/cancel")
def api_cancel(job_id):
    return jsonify(ok=runner.cancel(job_id))


# ------------------------------------------------------------------- scheduler
def scheduler_loop() -> None:
    time.sleep(20)
    while True:
        try:
            s = store.load_settings()
            if session.configured():
                st = store.load_state()
                now = time.time()
                b = s["backup"]
                if b["enabled"] and now - st.get("last_backup", 0) >= b["interval_hours"] * 3600:
                    start_backup()
                for task in s["sync"]:
                    if (
                        task["enabled"]
                        and task["interval_min"] > 0
                        and now - st.get(f"sync_{task['id']}", 0) >= task["interval_min"] * 60
                    ):
                        start_sync(task)
        except Exception:  # noqa: BLE001
            log.exception("scheduler error")
        time.sleep(30)


def main() -> None:
    threading.Thread(target=scheduler_loop, daemon=True, name="scheduler").start()
    from waitress import serve

    port = int(os.environ.get("MEGA_PORT", "8099"))
    log.info("MEGA Manager listening on :%s", port)
    serve(app, host="0.0.0.0", port=port, threads=8)


if __name__ == "__main__":
    main()
