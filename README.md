# MEGA Manager for Home Assistant

A Home Assistant app (add-on) with a web interface to use [MEGA.nz](https://mega.nz): browse your account, download and upload files or whole folders, upload Home Assistant backups and keep folders in sync.

> **Status:** version 0.1.0, experimental. It relies on an unofficial MEGA library (`mega.py`). Try it with a test account first and always keep a copy of important data.

## Features

- **Browse**: explore your MEGA folders, download files or whole folders, upload files or folders from Home Assistant, create, rename and delete (to the MEGA rubbish bin), generate public links, see used storage.
- **Backup**: upload the `.tar` archives created by Home Assistant to MEGA, with periodic checks and rotation (keeps the latest N).
- **Sync**: automatic MEGA → Home Assistant or Home Assistant → MEGA copy. It only copies missing files or files with a different size and never deletes anything.
- **Link**: download a public MEGA link (file or folder) without logging in; password-protected links are not supported.
- **Transfer limits**: by default at most 4.9 GB downloaded and 4.9 GB uploaded in any rolling 24 hours (configurable in Settings). When the limit is reached, jobs show "waiting" and resume automatically; a file is never started if it would exceed the limit (a single file bigger than the whole limit only starts when nothing was transferred in the last 24 h).
- **Activity**: progress, detailed log and a cancel button.
- **Settings**: MEGA email and password with a login test, accessible folders.

The interface language follows the Home Assistant language (English and Italian; any other language falls back to English).

Folders the app can access: `/media` (including mounted disks, for example `/media/ssd2t`), `/share` and `/backup`.

## Requirements

- Home Assistant OS or Supervised (the Supervisor is needed for the app store).
- `amd64` or `aarch64` architecture.
- A MEGA account **without two-factor authentication** (the library does not support it). A dedicated account is recommended for backups.
- Internet access during installation: the image is built on your Home Assistant.

## Installation

### Method A: from this GitHub repository (recommended)

1. In Home Assistant go to **Settings → Apps → Install app** (the store).
2. Open the **⋮ → Repositories** menu at the top right.
3. Add this address and press **Add**:

   ```
   https://github.com/LucaObZen/Homeassistant-MEGA.NZ-Manager
   ```

4. Close the dialog and reload the page (F5). **MEGA Manager** appears at the bottom of the store, in the section for this repository.
5. Open it, press **Install** and wait: the first time it builds the image, which can take a few minutes.
6. Press **Start** and enable **Show in sidebar**.

The repository must have `repository.yaml` in its root with the `mega_manager/` folder next to it.

> Depending on your Home Assistant version, "Apps" may still be called "Add-ons".

### Method B: manual copy (local app)

1. Download this repository (**Code → Download ZIP**) and unzip it on your computer.
2. Copy the `mega_manager` folder into the local apps folder of Home Assistant. From a Linux/macOS terminal:

   ```bash
   scp -r mega_manager root@YOUR_HOME_ASSISTANT_IP:/local_apps/
   ```

   You need the **Terminal & SSH** app running and the `root` user. Alternatively, use the Samba share for local apps (if enabled) and copy the `mega_manager` folder there.

   > On older Home Assistant versions the folder is called `/addons` instead of `/local_apps`.

3. If `scp` warns that the host key has changed and you are on your own home network, remove the old key and try again:

   ```bash
   ssh-keygen -R YOUR_HOME_ASSISTANT_IP
   ```

4. In the Home Assistant terminal, check the copy and reload the store:

   ```bash
   ls -l /local_apps/mega_manager
   ha store reload
   ```

   You should see `config.yaml`, `Dockerfile` and the `app` folder.

5. Go to **Settings → Apps → Install app** and look at the bottom for the **Local apps** section, then open **MEGA Manager**.
6. Press **Install**, then **Start**, and enable **Show in sidebar**.

## First use

1. Open **MEGA** from the sidebar.
2. Go to **Settings**, enter your email and password and press **Test login**. If it works, press **Save**.
3. Go to **Browse** to see your files.

### Backing up to MEGA

1. In Home Assistant create backups from **Settings → System → Backups** (or with a schedule).
2. In the **Backup** tab of the app, enable automatic upload, choose the MEGA folder, how often to check and how many backups to keep.
3. Press **Save** and then **Run now** to try it.

Archives that are still being written (modified less than 90 seconds ago) are skipped and picked up at the next check.

### Downloading a shared link

Open the **Link** tab, paste a `mega.nz/file/…` or `mega.nz/folder/…` link, press **Analyze** to see name, number of files and size, then **Download…** and choose the destination folder. A folder link creates a subfolder with the shared folder's name. Files already present with the same size are skipped.

### Transfer limits

**Settings → Transfer limits** sets the maximum GB downloaded and uploaded in any rolling 24 hours (default 4.9 GB each, 1 GB = 1024³ bytes). The **Activity** tab shows current usage; jobs that reach the limit wait and resume by themselves.

### Syncing a folder

In the **Sync** tab create a sync task, choose the direction, the MEGA folder and the local folder (for example `/media/ssd2t/mega`). Set an interval in minutes, or `0` to run it manually only.

## Troubleshooting

| Problem | What to do |
|---|---|
| The app does not show up in the store | Check that `/local_apps/mega_manager/config.yaml` exists, run `ha store reload` and reload the page. |
| Login fails | Check your email and password on the MEGA website. If the account has 2FA, use an account without it. Check the app's **Log** tab. |
| Error at start-up after installing | Open the app's **Log** tab and read the last lines. |
| Local folder not allowed | Only paths under `/media`, `/share` and `/backup` are allowed. |
| Disk not visible | Make sure the disk is mounted in **Settings → System → Storage** and appears under `/media`. |

## Known limitations

- Unofficial, no longer maintained library: it may stop working if MEGA changes its protocol.
- No support for two-factor authentication.
- The password is stored in plain text in the app's private data (`/data`), which only this app can access.
- Very large files are slow to transfer.
- Operations run one at a time.
- Jobs waiting for the transfer limit are lost if the app restarts (scheduled backups/syncs start again on their own; the 24 h usage counter is kept).
- Public folder links are downloaded file by file; they are not imported into your MEGA account.
- MEGA may apply its own bandwidth quota to anonymous downloads (per IP): if it refuses, the job reports it and you can retry later.

## License

The `mega_manager/app/megalib` folder is derived from [mega.py](https://github.com/odwyersoftware/mega.py) by O'Dwyer Software, with its `LICENSE` file included (Apache 2.0). The original package metadata, however, mentions a non-commercial license: if you use the app in a business setting, check the license first.
