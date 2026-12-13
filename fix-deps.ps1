param()

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$dest = Join-Path $env:LOCALAPPDATA 'ACCELA'
$venv = Join-Path $dest '.venv'
$venvPy = Join-Path $venv 'Scripts\python.exe'
$req = Join-Path $dest 'src\requirements.txt'
$check = 'import PyQt6.QtWidgets, urwid, requests, psutil, steam, vdf, gevent, numpy, PIL, cryptography, Cryptodome, just_playback, tinytag, google.protobuf, zstandard'

if (-not (Test-Path $dest)) {
    throw "ACCELA is not installed at $dest. Run the installer first."
}

function Find-Python {
    $exe = Get-Command python -ErrorAction SilentlyContinue
    if ($exe) { return @{ File = $exe.Source; Args = @() } }
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { return @{ File = $launcher.Source; Args = @('-3') } }
    throw 'Python 3.12+ is required: https://www.python.org/downloads/'
}

function New-Venv {
    $py = Find-Python
    if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }
    & $py.File @($py.Args + @('-m', 'venv', $venv))
    if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
}

function Test-Env {
    if (-not (Test-Path $venvPy)) { return $false }
    & $venvPy -c $check *> $null
    return ($LASTEXITCODE -eq 0)
}

Write-Host 'Checking dependencies...' -ForegroundColor Cyan

if (-not (Test-Path $venvPy)) { New-Venv }

& $venvPy -m pip install --disable-pip-version-check --no-cache-dir -q -r $req
if ($LASTEXITCODE -ne 0 -or -not (Test-Env)) {
    Write-Host 'Rebuilding venv...' -ForegroundColor Yellow
    New-Venv
    & $venvPy -m pip install --disable-pip-version-check --no-cache-dir -r $req
    if ($LASTEXITCODE -ne 0 -or -not (Test-Env)) { throw 'Dependency repair failed' }
}

$launcher = @'
@echo off
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\main.py"
'@
Set-Content -Path (Join-Path $dest 'ACCELA.bat') -Value $launcher -Encoding ASCII

$icon = Join-Path $dest 'src\res\logo\icon.ico'
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'ACCELA.lnk'))
$lnk.TargetPath = Join-Path $venv 'Scripts\pythonw.exe'
$lnk.Arguments = '"' + (Join-Path $dest 'src\main.py') + '"'
$lnk.WorkingDirectory = Join-Path $dest 'src'
if (Test-Path $icon) { $lnk.IconLocation = "$icon,0" }
$lnk.Description = 'ACCELA - Steam depot downloader'
$lnk.Save()

Write-Host "Repaired: $dest" -ForegroundColor Green
Write-Host "Run: $dest\ACCELA.bat" -ForegroundColor Green
