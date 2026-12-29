# MEGA Manager

Web interface (in the Home Assistant sidebar) to use MEGA.nz:

- **Browse**: explore MEGA, download files or whole folders, upload files/folders from Home Assistant, create/rename/delete, public links.
- **Backup**: upload Home Assistant `.tar` backups to MEGA with periodic checks and rotation (keeps the latest N).
- **Sync**: automatic MEGA → Home Assistant or Home Assistant → MEGA copy (only missing files, never deletes).
- **Link**: download a public MEGA link (file or folder) without logging in; password-protected links are not supported.
- **Transfer limits**: by default at most 4.9 GB downloaded and 4.9 GB uploaded in any rolling 24 hours (configurable in Settings). When the limit is reached, jobs show "waiting" and resume automatically; a file is never started if it would exceed the limit (a single file bigger than the whole limit only starts when nothing was transferred in the last 24 h).
- **Duplicate names**: if a MEGA folder contains several items with the same name, the Browse tab marks them with their MEGA ID (and the size for folders) so you can open the right one.
- **Activity**: progress, log and cancel.
- **Settings**: MEGA email and password, login test.

The interface language follows the Home Assistant language (English and Italian; other languages fall back to English).

Accessible folders: `/media`, `/share`, `/backup`.

Notes: unofficial MEGA library (mega.py); no two-factor authentication; the password is stored in plain text in the app's private data.
