# enter-the-wired

ACCELA — Steam depot downloader for Windows.

- Fetches manifests (`--appid`, `.zip`, or in-app search) and picks depots.
- Downloads through DepotDownloader into the detected Steam library and writes the ACF.
- Writes GreenLuma 2026 `AppList.ini` and launches Steam through its injector on every path.
- Applies Goldberg to installed games.

## Install

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/install.ps1 | iex
```

Installs to `%LOCALAPPDATA%\ACCELA`; run `ACCELA.bat` there.
Needs Windows x64, Python 3.12+, .NET runtime, Steam.

## Repair

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/fix-deps.ps1 | iex
```

## Remove

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/remove.ps1 | iex
```

Keeps `%APPDATA%\ACCELA` (settings, logs, GreenLuma payload). Delete it too:

```powershell
iex "& { $(irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/remove.ps1) } -All"
```

## Not bundled

- Goldberg → `src\deps\Goldberg\`
- GreenLuma (`GreenLuma0.dll`, `DLLInjector.exe`, `DLLInjector.ini`) → `%APPDATA%\ACCELA\greenluma\`

The injector only matches the Steam client build it was made for; a large update needs a newer payload.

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
