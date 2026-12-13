$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$repo = 'nuevosik/enter-the-wired'
$dest = Join-Path $env:LOCALAPPDATA 'ACCELA'
$zip = Join-Path $env:TEMP 'enter-the-wired-main.zip'
$tmp = Join-Path $env:TEMP 'enter-the-wired-main'

function Find-Python {
    $exe = Get-Command python -ErrorAction SilentlyContinue
    if ($exe) { return @{ File = $exe.Source; Args = @() } }
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { return @{ File = $launcher.Source; Args = @('-3') } }
    throw 'Python 3.12+ is required: https://www.python.org/downloads/'
}

$py = Find-Python
& $py.File @($py.Args + @('-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'))
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12+ is required' }

Write-Host "Downloading $repo..." -ForegroundColor Cyan
Invoke-WebRequest "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile $zip
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Expand-Archive -Path $zip -DestinationPath $tmp -Force
$src = Get-ChildItem $tmp -Directory | Select-Object -First 1

if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
Move-Item $src.FullName $dest

Write-Host 'Creating venv and installing dependencies...' -ForegroundColor Cyan
& $py.File @($py.Args + @('-m', 'venv', (Join-Path $dest '.venv')))
$pipLog = & (Join-Path $dest '.venv\Scripts\python.exe') -m pip install --disable-pip-version-check --no-cache-dir -r (Join-Path $dest 'src\requirements.txt') 2>&1
if ($LASTEXITCODE -ne 0) {
    $pipLog | Select-Object -Last 12
    throw 'Dependency install failed'
}

$launcher = @'
@echo off
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\main.py"
'@
Set-Content -Path (Join-Path $dest 'ACCELA.bat') -Value $launcher -Encoding ASCII

Remove-Item -Recurse -Force $tmp, $zip

Write-Host ''
Write-Host "Installed to $dest" -ForegroundColor Green
Write-Host "Run: $dest\ACCELA.bat" -ForegroundColor Green
