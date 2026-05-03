# AGENTS.md

## Project overview

- `profile_migrator/`: Python + PyQt6 GUI app for Windows profile backup/restore.
- No build system, no tests yet. Run directly with `python main.py`.
- Windows-only (relies on `C:\Users`, `reg.exe`, and Windows paths).

## Quickstart

```bash
cd profile_migrator
pip install -r requirements.txt
python main.py
```

Or on Windows, double-click `launch.bat` after installing dependencies.

## Structure

- `main.py` — Entry point.
- `gui.py` — PyQt6 UI (Backup & Restore tabs).
- `core.py` — Compression, exclusion logic, registry export, file collection, offline validation.
- `requirements.txt` — Only `PyQt6>=6.0`.
- `launch.bat` — Convenience launcher for Windows.

## Key behavior

- Scans `C:\Users` for profiles (excludes `Public`, `Default`, `All Users`).
- Backup supports `zip` and `tar.gz`, with configurable compression level for ZIP.
- Default exclusions skip temp files, caches, `Thumbs.db`, and locked registry hives.
- Optional HKCU registry export via `reg.exe` (saved as `Registry/HKCU.reg` inside the archive).
- Restore extracts `Profile/` and `Registry/` contents into the selected target profile folder.
- Progress and logs are emitted via Qt signals to avoid blocking the UI.

## Offline profile rescue

- A checkbox in the Backup tab switches to **offline mode** for systems that do not boot or disks attached externally.
- The agent must select the profile folder manually (e.g., `D:\Users\Juan`).
- A lightweight heuristic (`validate_profile_folder`) checks for `NTUSER.DAT`, `AppData`, `Desktop`, or `Documents` to warn if the folder does not look like a Windows profile.
- **Username** and **Domain** fields must be filled by the user; they are embedded into `ProfileInfo.json` inside the backup.
- In offline mode the HKCU registry export is automatically disabled because the live registry belongs to the running system, not the offline profile.
- Offline mode allows manually selecting the `NTUSER.DAT` hive from the profile folder; it is stored inside the archive as `Registry/NTUSER.DAT`.
- During restore, if the backup contains `Registry/NTUSER.DAT`, a checkbox appears to **replace the target profile's `NTUSER.DAT`** with the backed-up hive. This requires the target user to be logged out; otherwise the app logs a permission error and manual copy instructions.

## Constraints / gotchas

- Must run on Windows to function correctly; profile discovery and `reg.exe` are Windows-specific.
- Files locked by other processes are skipped with a log message (no VSS integration).
- Restore overwrites existing files without further prompts after the initial confirmation dialog.
- `ProfileInfo.json` is generated on every backup and preserved inside the archive for traceability; restore skips it during extraction but displays its contents (username, domain, source path, timestamp) in the Restore tab when a backup is selected.
