$ErrorActionPreference = 'Stop'

$dest = Join-Path $env:LOCALAPPDATA 'ACCELA'
$data = Join-Path $env:APPDATA 'ACCELA'
$legacyConf = Join-Path $env:APPDATA 'Tachibana Labs\ACCELA.conf'

Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -like "*$dest*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'ACCELA.lnk'
if (Test-Path $lnk) {
    Remove-Item $lnk -Force
    Write-Host "Removed $lnk" -ForegroundColor Green
}

foreach ($dir in @($dest, $data)) {
    if (Test-Path $dir) {
        Remove-Item -Recurse -Force $dir
        Write-Host "Removed $dir" -ForegroundColor Green
    }
}

if (Test-Path $legacyConf) {
    Remove-Item $legacyConf -Force
    Write-Host "Removed $legacyConf" -ForegroundColor Green
}

# QSettings("Tachibana Labs", "ACCELA") stores its values in this registry key.
$settingsKey = 'HKCU:\Software\Tachibana Labs\ACCELA'
if (Test-Path $settingsKey) {
    Remove-Item -Path $settingsKey -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Removed registry settings: $settingsKey" -ForegroundColor Green
}

Write-Host 'ACCELA removed.' -ForegroundColor Green
