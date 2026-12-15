$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$repo = 'nuevosik/enter-the-wired'
$dest = Join-Path $env:LOCALAPPDATA 'ACCELA'
$stage = "$dest.new"
$backup = "$dest.old"
$zip = Join-Path $env:TEMP 'enter-the-wired-main.zip'
$tmp = Join-Path $env:TEMP 'enter-the-wired-main'

function Test-AccelaInstall {
    param([Parameter(Mandatory)][string]$Path)
    return (Test-Path (Join-Path $Path 'src\main.py')) -and
        (Test-Path (Join-Path $Path '.venv\Scripts\pythonw.exe'))
}

function Restore-AccelaBackup {
    param([Parameter(Mandatory)][string]$Dest, [Parameter(Mandatory)][string]$Backup)

    if (-not (Test-Path $Backup)) { return }

    if (-not (Test-Path $Dest)) {
        if (Test-AccelaInstall $Backup) {
            Rename-Item -Path $Backup -NewName (Split-Path $Dest -Leaf) -ErrorAction Stop
            Write-Host "Recovered previous installation from $Backup" -ForegroundColor Yellow
        }
    } elseif (Test-AccelaInstall $Dest) {
        Remove-Item -Recurse -Force $Backup -ErrorAction SilentlyContinue
    } elseif (Test-AccelaInstall $Backup) {
        Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue
        Rename-Item -Path $Backup -NewName (Split-Path $Dest -Leaf) -ErrorAction Stop
        Write-Host "Recovered previous installation from $Backup" -ForegroundColor Yellow
    }
}

function Publish-AccelaStage {
    param(
        [Parameter(Mandatory)][string]$Stage,
        [Parameter(Mandatory)][string]$Dest,
        [Parameter(Mandatory)][string]$Backup,
        [scriptblock]$Prepare = $null
    )

    $hadOld = Test-Path $Dest
    if ($hadOld -and (Test-Path $Backup)) {
        # Startup recovery only leaves a backup here if it was unusable.
        Remove-Item -Recurse -Force $Backup -ErrorAction SilentlyContinue
    }

    if ($hadOld) {
        Rename-Item -Path $Dest -NewName (Split-Path $Backup -Leaf) -ErrorAction Stop
    }

    try {
        Move-Item -Path $Stage -Destination $Dest -ErrorAction Stop
        if ($Prepare) {
            & $Prepare $Dest
        }
        if (-not (Test-AccelaInstall $Dest)) {
            throw "Installed files failed validation at $Dest"
        }
    } catch {
        if (Test-Path $Dest) {
            Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue
        }
        if ($hadOld -and (Test-Path $Backup)) {
            Rename-Item -Path $Backup -NewName (Split-Path $Dest -Leaf) -ErrorAction Stop
        }
        throw
    }

    # Backup is only discarded after the new destination validates.
    if (Test-Path $Backup) {
        Remove-Item -Recurse -Force $Backup -ErrorAction SilentlyContinue
    }
}

function Find-Python {
    $exe = Get-Command python -ErrorAction SilentlyContinue
    if ($exe) { return @{ File = $exe.Source; Args = @() } }
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { return @{ File = $launcher.Source; Args = @('-3') } }
    throw 'Python 3.12+ is required: https://www.python.org/downloads/'
}

function Invoke-AccelaInstall {
    Restore-AccelaBackup -Dest $dest -Backup $backup

    $py = Find-Python
    & $py.File @($py.Args + @('-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'))
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12+ is required' }

    try {
        Write-Host "Downloading $repo..." -ForegroundColor Cyan
        Invoke-WebRequest "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile $zip
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        Expand-Archive -Path $zip -DestinationPath $tmp -Force
        $src = Get-ChildItem $tmp -Directory | Select-Object -First 1

        if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
        Move-Item $src.FullName $stage

        if (-not (Test-Path (Join-Path $stage 'src\main.py'))) {
            throw 'Downloaded archive does not contain src\main.py'
        }

        # Preserve the user-provided Goldberg payload, which is not bundled.
        $oldGoldberg = Join-Path $dest 'src\deps\Goldberg'
        $newGoldberg = Join-Path $stage 'src\deps\Goldberg'
        if (Test-Path $oldGoldberg) {
            if (Test-Path $newGoldberg) { Remove-Item -Recurse -Force $newGoldberg }
            Copy-Item -Recurse -Force $oldGoldberg $newGoldberg
        }

        Write-Host 'Creating venv and installing dependencies...' -ForegroundColor Cyan
        $prepare = {
            param([string]$Target)
            $venvDir = Join-Path $Target '.venv'
            & $py.File @($py.Args + @('-m', 'venv', $venvDir))
            if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
            $targetPy = Join-Path $venvDir 'Scripts\python.exe'
            $pipLog = & $targetPy -m pip install --disable-pip-version-check --no-cache-dir -r (Join-Path $Target 'src\requirements.txt') 2>&1
            if ($LASTEXITCODE -ne 0) {
                $pipLog | Select-Object -Last 12
                throw 'Dependency install failed'
            }

            $launcher = @'
@echo off
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\main.py"
'@
            Set-Content -Path (Join-Path $Target 'ACCELA.bat') -Value $launcher -Encoding ASCII

            $icon = Join-Path $Target 'src\res\logo\icon.ico'
            try {
                & $targetPy -c "from PIL import Image; Image.open(r'$Target\src\res\logo\accela.png').save(r'$icon', sizes=[(256,256),(48,48),(32,32),(16,16)])"
            } catch {}
        }.GetNewClosure()

        # The venv is created at the final path so Scripts\pip.exe does not embed
        # the staging directory name.
        Publish-AccelaStage -Stage $stage -Dest $dest -Backup $backup -Prepare $prepare

        $finalIcon = Join-Path $dest 'src\res\logo\icon.ico'
        $ws = New-Object -ComObject WScript.Shell
        $lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'ACCELA.lnk'))
        $lnk.TargetPath = Join-Path $dest '.venv\Scripts\pythonw.exe'
        $lnk.Arguments = '"' + (Join-Path $dest 'src\main.py') + '"'
        $lnk.WorkingDirectory = Join-Path $dest 'src'
        if (Test-Path $finalIcon) { $lnk.IconLocation = "$finalIcon,0" }
        $lnk.Description = 'ACCELA - Steam depot downloader'
        $lnk.Save()

        Write-Host ''
        Write-Host "Installed to $dest" -ForegroundColor Green
        Write-Host "Run: $dest\ACCELA.bat" -ForegroundColor Green
    } finally {
        Remove-Item -Recurse -Force $tmp, $zip -ErrorAction SilentlyContinue
        if (Test-Path $stage) { Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    Invoke-AccelaInstall
}
