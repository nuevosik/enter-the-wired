param([switch]$All)

$ErrorActionPreference = 'Stop'

$dest = Join-Path $env:LOCALAPPDATA 'ACCELA'
$data = Join-Path $env:APPDATA 'ACCELA'

Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -like "*$dest*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'ACCELA.lnk'
if (Test-Path $lnk) { Remove-Item $lnk -Force }

if (Test-Path $dest) {
    Remove-Item -Recurse -Force $dest
    Write-Host "Removed $dest" -ForegroundColor Green
} else {
    Write-Host 'ACCELA is not installed' -ForegroundColor Yellow
}

if ($All) {
    if (Test-Path $data) {
        Remove-Item -Recurse -Force $data
        Write-Host "Removed $data" -ForegroundColor Green
    }
} elseif (Test-Path $data) {
    Write-Host "Kept $data" -ForegroundColor Yellow
    Write-Host 'Use -All to delete settings, logs and the GreenLuma payload.' -ForegroundColor Yellow
}

Write-Host 'Start Menu shortcut removed.'
