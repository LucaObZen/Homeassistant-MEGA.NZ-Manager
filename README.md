# MEGA Manager

Web interface (in the Home Assistant sidebar) to use MEGA.nz:

- **Browse**: explore MEGA, download files or whole folders, upload files/folders from Home Assistant, create/rename/delete, public links.
- **Backup**: upload Home Assistant `.tar` backups to MEGA with periodic checks and rotation (keeps the latest N).
- **Sync**: automatic MEGA → Home Assistant or Home Assistant → MEGA copy (only missing files, never deletes).
- **Activity**: progress, log and cancel.
- **Settings**: MEGA email and password, login test.

The interface language follows the Home Assistant language (English and Italian; other languages fall back to English).

Accessible folders: `/media`, `/share`, `/backup`.

Notes: unofficial MEGA library (mega.py); no two-factor authentication; the password is stored in plain text in the app's private data.
