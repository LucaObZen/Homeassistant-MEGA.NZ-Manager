"""Translations. The language follows the Home Assistant language."""

from __future__ import annotations

import logging
import os
import threading
import time

import requests

log = logging.getLogger("i18n")

SUPPORTED = ("en", "it")
DEFAULT = "en"
CACHE_TTL = 300

# --------------------------------------------------------------------------
# Strings: {key: (english, italian)}
# --------------------------------------------------------------------------
S: dict[str, tuple[str, str]] = {
    # ---- server / jobs
    "no_account": ("Set up your MEGA account in Settings first", "Configura prima l'account MEGA nelle Impostazioni"),
    "mfa": ("Two-factor authentication is not supported: use an account without 2FA", "Autenticazione a due fattori non supportata: usa un account senza 2FA"),
    "bad_creds": ("Invalid email or password", "Email o password non valide"),
    "not_found_mega": ("Not found on MEGA: {path}", "Non trovato su MEGA: {path}"),
    "path_abs": ("The local path must be absolute (e.g. /media/ssd2t/mega)", "Il percorso locale deve essere assoluto (es. /media/ssd2t/mega)"),
    "path_missing": ("Path does not exist: {path}", "Percorso inesistente: {path}"),
    "path_denied": ("Path not allowed: {path} (allowed: {roots})", "Percorso non consentito: {path} (ammessi: {roots})"),
    "not_folder": ("Not a folder", "Non è una cartella"),
    "not_deletable": ("Cannot be deleted", "Non eliminabile"),
    "bad_name": ("Invalid name", "Nome non valido"),
    "unknown_sync": ("Unknown sync task", "Sincronizzazione sconosciuta"),
    "dl_n": ("{n} files to download into {base}", "{n} file da scaricare in {base}"),
    "already": ("already present: {rel}", "già presente: {rel}"),
    "error_file": ("ERROR {rel}: {err}", "ERRORE {rel}: {err}"),
    "dl_done": ("Download complete", "Download completato"),
    "ul_n": ("{n} files to upload to MEGA:/{base}", "{n} file da caricare in MEGA:/{base}"),
    "ul_done": ("Upload complete", "Upload completato"),
    "skip_writing": ("skipped (still being written): {name}", "salto (ancora in scrittura): {name}"),
    "bk_new": ("{n} new backups to upload ({m} local)", "{n} backup nuovi da caricare ({m} locali)"),
    "bk_uploaded": ("uploaded: {name}", "caricato: {name}"),
    "bk_deleted": ("deleted on MEGA (more than {keep}): {name}", "eliminato su MEGA (oltre {keep}): {name}"),
    "bk_done": ("Backup complete", "Backup completato"),
    "sync_src_folder": ("The source of a sync must be a folder", "La sorgente di una sincronizzazione deve essere una cartella"),
    "sync_n": ("{n} files on MEGA, destination {base}", "{n} file su MEGA, destinazione {base}"),
    "sync_dl": ("downloaded: {rel}", "scaricato: {rel}"),
    "sync_done": ("Sync complete", "Sincronizzazione completata"),
    "cancelled": ("Cancelled", "Annullato"),
    "job_download": ("Download {remote}", "Scarica {remote}"),
    "job_upload": ("Upload {name}", "Carica {name}"),
    "job_backup": ("Backup to MEGA", "Backup su MEGA"),
    "job_sync": ("Sync: {name}", "Sync: {name}"),
    "sync_name_default": ("Sync", "Sincronizzazione"),
    # ---- UI
    "tab_browse": ("Browse", "Sfoglia"),
    "tab_backup": ("Backup", "Backup"),
    "tab_sync": ("Sync", "Sincronizza"),
    "tab_jobs": ("Activity", "Attività"),
    "tab_settings": ("Settings", "Impostazioni"),
    "pk_this_folder": ("Choose this folder", "Scegli questa cartella"),
    "pk_upload_folder": ("Upload this folder", "Carica questa cartella"),
    "pk_new_folder": ("＋ New folder", "＋ Nuova cartella"),
    "cancel": ("Cancel", "Annulla"),
    "roots": ("(roots)", "(radici)"),
    "empty": ("Empty", "Vuota"),
    "new_folder_prompt": ("New folder name", "Nome della nuova cartella"),
    "need_account": ("Set up your MEGA account in {link} first.", "Configura prima l’account nelle {link}."),
    "loading": ("Loading…", "Caricamento…"),
    "cannot_read": ("Cannot read MEGA. Check the Settings.", "Impossibile leggere MEGA. Controlla le Impostazioni."),
    "storage": ("Storage: {used} / {total}", "Spazio: {used} / {total}"),
    "btn_upload": ("⬆️ Upload from Home Assistant", "⬆️ Carica da Home Assistant"),
    "btn_folder": ("＋ Folder", "＋ Cartella"),
    "btn_dl_folder": ("⬇️ Download this folder", "⬇️ Scarica questa cartella"),
    "col_name": ("Name", "Nome"),
    "col_size": ("Size", "Dimensione"),
    "col_modified": ("Modified", "Modificato"),
    "folder_empty": ("Empty folder", "Cartella vuota"),
    "tt_download": ("Download", "Scarica"),
    "tt_link": ("Public link", "Link pubblico"),
    "tt_rename": ("Rename", "Rinomina"),
    "tt_delete": ("Delete", "Elimina"),
    "link_prompt": ("Public link (copy it):", "Link pubblico (copialo):"),
    "new_name": ("New name", "Nuovo nome"),
    "confirm_trash": ("Move \"{name}\" to the MEGA rubbish bin?", "Spostare \"{name}\" nel cestino di MEGA?"),
    "pick_dest": ("Choose the destination folder", "Scegli la cartella di destinazione"),
    "dl_started": ("Download started (see Activity)", "Download avviato (vedi Attività)"),
    "pick_upload": ("Choose the file or folder to upload", "Scegli il file o la cartella da caricare"),
    "ul_started": ("Upload started (see Activity)", "Caricamento avviato (vedi Attività)"),
    "bk_title": ("Automatic backups to MEGA", "Backup automatici su MEGA"),
    "bk_desc": ("Uploads the .tar archives created by Home Assistant (Settings → System → Backups) and keeps only the latest N.", "Carica su MEGA gli archivi .tar creati da Home Assistant (Impostazioni → Sistema → Backup) e ne tiene solo gli ultimi N."),
    "bk_enable": ("Enable automatic upload", "Abilita caricamento automatico"),
    "bk_local_folder": ("Local backup folder", "Cartella dei backup locali"),
    "choose_btn": ("Choose…", "Scegli…"),
    "bk_remote_folder": ("MEGA folder", "Cartella su MEGA"),
    "bk_every": ("Check every (hours)", "Controlla ogni (ore)"),
    "bk_keep": ("How many to keep on MEGA (0 = all)", "Quanti tenerne su MEGA (0 = tutti)"),
    "save": ("Save", "Salva"),
    "run_now": ("Run now", "Esegui ora"),
    "last_check": ("Last check: {when}", "Ultimo controllo: {when}"),
    "on_mega": ("On MEGA ({n})", "Su MEGA ({n})"),
    "on_ha": ("In Home Assistant ({n})", "In Home Assistant ({n})"),
    "no_backups": ("No backups", "Nessun backup"),
    "saved": ("Saved", "Salvato"),
    "bk_started": ("Backup started (see Activity)", "Backup avviato (vedi Attività)"),
    "sync_title": ("Sync tasks", "Sincronizzazioni"),
    "sync_desc": ("Copies only missing files or files of a different size; it never deletes anything. <b>MEGA → Home Assistant</b> downloads the contents of the MEGA folder; <b>Home Assistant → MEGA</b> uploads the contents of the local folder.", "Copia solo i file mancanti o di dimensione diversa; non cancella mai nulla. <b>MEGA → Home Assistant</b> scarica il contenuto della cartella MEGA; <b>Home Assistant → MEGA</b> carica il contenuto della cartella locale."),
    "sync_add": ("＋ New sync", "＋ Nuova sincronizzazione"),
    "sync_new_name": ("New sync", "Nuova sincronizzazione"),
    "active": ("active", "attiva"),
    "direction": ("Direction", "Direzione"),
    "dir_down": ("MEGA → Home Assistant", "MEGA → Home Assistant"),
    "dir_up": ("Home Assistant → MEGA", "Home Assistant → MEGA"),
    "every_min": ("Every (minutes, 0 = manual only)", "Ogni (minuti, 0 = solo manuale)"),
    "remote_folder": ("MEGA folder", "Cartella su MEGA"),
    "remote_ph": ("empty = whole account", "vuoto = tutto l'account"),
    "local_folder": ("Local folder", "Cartella locale"),
    "last": ("Last: {when}", "Ultima: {when}"),
    "sync_started": ("Sync started", "Sincronizzazione avviata"),
    "confirm_del_sync": ("Delete this sync? (files are not touched)", "Eliminare questa sincronizzazione? (i file non vengono toccati)"),
    # ---- limits / links
    "quota_wait": ("{direction} limit reached, waiting until {when}", "Limite {direction} raggiunto, in attesa fino alle {when}"),
    "dir_down": ("download", "download"),
    "dir_up": ("upload", "upload"),
    "st_waiting": ("waiting for quota", "in attesa del limite"),
    "resume_at": ("resumes {when}", "riprende {when}"),
    "lim_title": ("Transfer limits (24 hours)", "Limiti di trasferimento (24 ore)"),
    "lim_desc": ("Maximum data downloaded and uploaded in any rolling 24 hours. When the limit is reached, jobs wait and resume by themselves.", "Massimo di dati scaricati e caricati in qualsiasi finestra di 24 ore. Raggiunto il limite i lavori restano in attesa e riprendono da soli."),
    "lim_enable": ("Enable limits", "Abilita i limiti"),
    "lim_down": ("Download limit (GB / 24h)", "Limite download (GB / 24h)"),
    "lim_up": ("Upload limit (GB / 24h)", "Limite upload (GB / 24h)"),
    "lim_usage": ("Last 24h: download {down} of {dlim}, upload {up} of {ulim}", "Ultime 24h: download {down} su {dlim}, upload {up} su {ulim}"),
    "lim_off": ("Limits disabled. Last 24h: download {down}, upload {up}", "Limiti disattivati. Ultime 24h: download {down}, upload {up}"),
    "tab_link": ("Link", "Link"),
    "lk_title": ("Download a shared MEGA link", "Scarica un link condiviso di MEGA"),
    "lk_desc": ("Paste a public file or folder link (no account needed). Links protected by a password are not supported.", "Incolla un link pubblico di file o cartella (non serve l'account). I link protetti da password non sono supportati."),
    "lk_url": ("MEGA link", "Link MEGA"),
    "lk_analyze": ("Analyze", "Analizza"),
    "lk_download": ("Download…", "Scarica…"),
    "lk_found": ("{kind}: {name} · {files} file · {size}", "{kind}: {name} · {files} file · {size}"),
    "lk_file": ("File", "File"),
    "lk_folder": ("Folder", "Cartella"),
    "lk_remaining": ("Download quota left in 24h: {left}", "Quota download residua nelle 24h: {left}"),
    "lk_big": ("Larger than the quota left: it will wait and start when allowed.", "Più grande della quota residua: attenderà e partirà quando consentito."),
    "lk_dl_n": ("{n} files to download from the link into {base}", "{n} file da scaricare dal link in {base}"),
    "job_link": ("Link {url}", "Link {url}"),
    "link_bad": ("Not a valid MEGA link", "Non è un link MEGA valido"),
    "link_pw": ("Password-protected links are not supported", "I link protetti da password non sono supportati"),
    "link_gone": ("The link does not exist anymore or was removed", "Il link non esiste più o è stato rimosso"),
    "link_overquota": ("MEGA refused the transfer: its own download quota for your IP is exhausted. Try again later.", "MEGA ha rifiutato il trasferimento: la sua quota di download per il tuo IP è esaurita. Riprova più tardi."),
    "link_error": ("Link error: {err}", "Errore sul link: {err}"),
    "warn_dup": ("{n} items in this folder share the same name with another item. They are marked with their MEGA code (ID) and size; check which one is the right one before downloading or deleting.", "{n} elementi in questa cartella hanno lo stesso nome di un altro elemento. Sono contrassegnati con il codice MEGA (ID) e la dimensione: controlla quale è quello giusto prima di scaricare o eliminare."),
    "dup_tag": ("duplicate · ID {id}", "duplicato · ID {id}"),
    "btn_diag": ("Diagnostics", "Diagnostica"),
    "diag_title": ("Raw MEGA data for this folder", "Dati grezzi di MEGA per questa cartella"),
    "st_queued": ("queued", "in coda"),
    "st_running": ("running", "in corso"),
    "st_done": ("done", "finito"),
    "st_error": ("error", "errore"),
    "st_cancelled": ("cancelled", "annullato"),
    "files_line": ("{done}/{total} files · {bytes}", "{done}/{total} file · {bytes}"),
    "details": ("Details", "Dettagli"),
    "no_jobs": ("No activity.", "Nessuna attività."),
    "s_account": ("MEGA account", "Account MEGA"),
    "email": ("Email", "Email"),
    "password": ("Password", "Password"),
    "pw_saved": ("(saved — leave empty to keep it)", "(salvata — lascia vuoto per non cambiarla)"),
    "test_login": ("Test login", "Prova il login"),
    "s_note": ("Credentials are stored only in this app's private data. Accounts with two-factor authentication are not supported.", "Le credenziali sono salvate solo nei dati privati di questo add-on. Gli account con autenticazione a due fattori non sono supportati."),
    "s_folders": ("Accessible folders", "Cartelle accessibili"),
    "s_folders_desc": ("The app can read and write only in: {list}.", "L’add-on può leggere e scrivere solo in: {list}."),
    "trying_login": ("Trying login…", "Provo il login…"),
    "login_ok": ("Login OK — {used} used of {total}", "Login riuscito — spazio usato {used} di {total}"),
    "warn_hidden": ("{n} item(s) in this folder cannot be read by the MEGA library and are not shown. Details:", "{n} elemento/i in questa cartella non possono essere letti dalla libreria MEGA e non vengono mostrati. Dettagli:"),
    "warn_locked": ("Items marked 🔒 have a name the library cannot decode; their content can still be opened.", "Gli elementi con 🔒 hanno un nome che la libreria non riesce a decifrare; il contenuto si può comunque aprire."),
    "err_status": ("Error {status}", "Errore {status}"),
}

_lock = threading.Lock()
_ha_lang: str | None = None
_ha_time = float("-inf")
_hint: str | None = None


def normalize(code: str | None) -> str | None:
    if not code:
        return None
    primary = code.replace("_", "-").split("-")[0].lower()
    return primary if primary in SUPPORTED else None


def set_hint(accept_language: str | None) -> None:
    """Remember the browser language, used only if Home Assistant's is unknown."""
    global _hint
    if accept_language:
        _hint = normalize(accept_language.split(",")[0].strip())


def _fetch_ha_language() -> str | None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    try:
        r = requests.get(
            "http://supervisor/core/api/config",
            headers={"Authorization": f"Bearer {token}"},
            timeout=5,
        )
        r.raise_for_status()
        raw = r.json().get("language")
        return normalize(raw) or DEFAULT
    except Exception as err:  # noqa: BLE001
        log.warning("Cannot read the Home Assistant language: %s", err)
        return None


def lang() -> str:
    global _ha_lang, _ha_time
    with _lock:
        if time.monotonic() - _ha_time > CACHE_TTL:
            found = _fetch_ha_language()
            if found:
                _ha_lang = found
            _ha_time = time.monotonic()
        if _ha_lang:
            return _ha_lang
    return normalize(os.environ.get("MEGA_LANG")) or _hint or DEFAULT


def t(key: str, **kw) -> str:
    en, it = S[key]
    text = it if lang() == "it" else en
    return text.format(**kw) if kw else text


def ui_strings() -> dict[str, str]:
    idx = 1 if lang() == "it" else 0
    return {k: v[idx] for k, v in S.items()}
