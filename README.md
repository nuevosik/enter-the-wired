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

## Repair

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/fix-deps.ps1 | iex
```

## Remove

```powershell
irm https://raw.githubusercontent.com/nuevosik/enter-the-wired/main/remove.ps1 | iex
```

## Not bundled

- Goldberg → `src\deps\Goldberg\`
- GreenLuma (`GreenLuma0.dll`, `DLLInjector.exe`, `DLLInjector.ini`) → `%APPDATA%\ACCELA\greenluma\`

The injector only matches the Steam client build it was made for; a large update needs a newer payload.
