# enter-the-wired

ACCELA — Steam depot downloader, ported to Windows.

GUI (PyQt6) and text-mode (urwid) client that fetches app manifests, downloads
depots through DepotDownloader, writes `appmanifest_*.acf` back into the Steam
library and wires the result into the wrapper stack.

## What works

- Manifest fetch (`--appid`, manifest `.zip`, or in-app search) and depot selection.
- Steam library auto-detection (registry `SteamPath` + `libraryfolders.vdf`), so
  downloads land in `steamapps/common/<game>` without a folder picker.
- Depot download via DepotDownloader, ACF/manifest writing, `up_to_date` status.
- GreenLuma 2026 integration: `AppList/AppList.ini` written in the current
  pool format, DLL injector used for every Steam launch path (in-app restart,
  Start Menu shortcut, Windows autostart, `steam://` handler).
- Goldberg applied to installed games automatically (setting `auto_apply_goldberg`).
- CLI mode with text menus for the same flows.

## Requirements

- Windows 10/11 x64
- Python 3.12
- .NET runtime (DepotDownloader)
- Steam installed

## Setup

```
python -m venv .venv
.venv\Scripts\pip install -r src\requirements.txt
```

Run: `ACCELA.bat` (GUI) or `python src/main.py --cli`.

## Third-party payloads (not redistributed)

- `src/deps/Goldberg/` — place the Goldberg emulator files here for automatic
  application. The game keeps its original `steam_api64.dll` as `.valve`.
- GreenLuma payload — place `GreenLuma0.dll`, `DLLInjector.exe` and
  `DLLInjector.ini` in `%APPDATA%\ACCELA\greenluma\`. The app writes
  `AppList.ini` there and launches Steam through the injector.

## Notes

- Downloads and library detection were validated on a real Steam install;
  Kingdom Two Crowns (701160) installs and runs from the exe.
- Wrapper unlock depends on the GreenLuma payload matching the installed Steam
  client build; a large client update may require a newer payload.

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE).

This port derives from [Accela](https://github.com/FaultyPacketOverflowVector/Accela)
(author unknown, no license published upstream). GPL-3.0 is applied here to match
the closest licensed fork, [niwia/ASSella](https://github.com/niwia/ASSella).
