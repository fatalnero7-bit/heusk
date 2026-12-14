# Heusk architecture decisions

The full picture (modules, data flows, isolation) is on the Claude Whiteboard "Heusk architecture".

## Stage 2 (core application)
- **Python 3.12 + PySide6**, built into Windows executables by GitHub Actions (PyInstaller) and
  packaged with Inno Setup. Per-user install in `%LOCALAPPDATA%\Programs\Heusk`, no admin rights.
- **Versioned install**: `Heusk.exe` (launcher) starts `app\<version>\HeuskCore.exe`. An update is
  unpacked next to the running version and `current.txt` is switched atomically. If the new version
  fails to start 3 times, the launcher returns to the previous one.
- **Updates**: GitHub Releases (public repo, no token). Packages are accepted only with a valid
  ed25519 signature (public key in `heusk/core/update_check.py`, private key = Actions secret).
  The updater is a windowless exe: no console ever appears.
- **Focus**: the main window uses `WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW` and is brought to the
  front with `SetWindowPos(..., SWP_NOACTIVATE)`. It never calls activation APIs. Only windows the
  user opens by clicking (Settings, Replay editor) may take focus.
- **Storage**: settings in `%APPDATA%\Heusk\settings.json`, logs in `%LOCALAPPDATA%\Heusk\logs`.
  Both folders are private to the Windows account by default. Sensitive data (Stage 3 voice
  recordings) is additionally encrypted with DPAPI (`heusk/core/secure.py`).
- **Logs**: rotated (5 × 2 MB). Lines carrying user content are marked `sensitive` and dropped unless
  detailed debug is on (RAM-only flag, off after restart).
- **Single instance**: a second launch asks the running Heusk to show its window, then exits.

Known limitation: the launcher and updater themselves are only replaced by a new installer, not by
self-update (they rarely change).
