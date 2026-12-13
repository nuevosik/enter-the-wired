# enter-the-wired

ACCELA — Steam depot downloader for Windows. PyQt6 GUI, urwid CLI.

## Install

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/install.ps1 | iex
```

Installs to `%LOCALAPPDATA%\ACCELA` with its own venv and writes `ACCELA.bat` there.

## Run from source

```bat
python -m venv .venv
.venv\Scripts\pip install -r src\requirements.txt
ACCELA.bat
```

CLI: `python src\main.py --cli`

## Requires

Windows 10/11 x64 · Python 3.12 · .NET runtime · Steam

## Does

- Fetches manifests (`--appid`, `.zip`, or in-app search) and lets you pick depots.
- Downloads through DepotDownloader into the detected Steam library and writes the ACF.
- Writes GreenLuma 2026 `AppList.ini` and launches Steam through its injector on every path: in-app restart, Start Menu, autostart, `steam://`.
- Applies Goldberg to installed games (`auto_apply_goldberg`).

## Not bundled

- Goldberg → `src\deps\Goldberg\`
- GreenLuma (`GreenLuma0.dll`, `DLLInjector.exe`, `DLLInjector.ini`) → `%APPDATA%\ACCELA\greenluma\`

## Notes

- The wrapper only matches the Steam client build it was made for; a large client update needs a newer payload.

## Release

```bat
python -m build
git tag vX.Y.Z
git push origin vX.Y.Z
gh release create vX.Y.Z dist/* --generate-notes
```

## License

GPL-3.0 — see [LICENSE](LICENSE). Derived from
[Accela](https://github.com/FaultyPacketOverflowVector/Accela) (no upstream license);
GPL-3.0 taken from [niwia/ASSella](https://github.com/niwia/ASSella).
