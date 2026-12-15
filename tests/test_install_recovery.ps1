$ErrorActionPreference = 'Stop'

$installScript = Join-Path $PSScriptRoot '..\install.ps1'
. $installScript

function New-FakeInstall([string]$Path) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Path 'src'), (Join-Path $Path '.venv\Scripts') | Out-Null
    Set-Content -Path (Join-Path $Path 'src\main.py') -Value '# fake'
    Set-Content -Path (Join-Path $Path '.venv\Scripts\pythonw.exe') -Value 'fake'
}

function Assert-True($condition, [string]$message) {
    if (-not $condition) { throw "FAIL: $message" }
    Write-Host "PASS: $message"
}

$root = Join-Path ([System.IO.Path]::GetTempPath()) ("accela-recovery-test-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $root | Out-Null
try {
    $dest = Join-Path $root 'ACCELA'
    $backup = "$dest.old"
    $stage = "$dest.new"

    # 1. Interrupted after renaming dest -> backup: next run recovers backup.
    New-FakeInstall $backup
    Restore-AccelaBackup -Dest $dest -Backup $backup
    Assert-True (Test-Path (Join-Path $dest 'src\main.py')) 'backup restored when destination is missing'
    Assert-True (-not (Test-Path $backup)) 'backup consumed after restore'

    # 2. Both exist and dest is valid: stale backup is removed.
    New-FakeInstall $backup
    Restore-AccelaBackup -Dest $dest -Backup $backup
    Assert-True (Test-Path (Join-Path $dest 'src\main.py')) 'valid destination preserved'
    Assert-True (-not (Test-Path $backup)) 'stale backup cleaned when destination is valid'

    # 3. Both exist and dest is incomplete: valid backup wins.
    Remove-Item (Join-Path $dest 'src\main.py') -Force
    New-FakeInstall $backup
    Restore-AccelaBackup -Dest $dest -Backup $backup
    Assert-True (Test-Path (Join-Path $dest 'src\main.py')) 'valid backup restored over incomplete destination'
    Assert-True (-not (Test-Path $backup)) 'backup consumed after replacing incomplete destination'

    # 4. Stage without venv is prepared at the final path; backup removed after validation.
    New-Item -ItemType Directory -Force -Path (Join-Path $stage 'src') | Out-Null
    Set-Content -Path (Join-Path $stage 'src\main.py') -Value '# fake'
    Set-Content -Path (Join-Path $dest 'old.marker') -Value 'old'
    $prepareOk = {
        param([string]$Target)
        New-Item -ItemType Directory -Force -Path (Join-Path $Target '.venv\Scripts') | Out-Null
        Set-Content -Path (Join-Path $Target '.venv\Scripts\pythonw.exe') -Value 'fake'
    }
    Publish-AccelaStage -Stage $stage -Dest $dest -Backup $backup -Prepare $prepareOk
    Assert-True (Test-Path (Join-Path $dest '.venv\Scripts\pythonw.exe')) 'stage prepared at final destination'
    Assert-True (-not (Test-Path (Join-Path $dest 'old.marker'))) 'old install replaced'
    Assert-True (-not (Test-Path $backup)) 'backup removed only after validation'

    # 5. Invalid stage rolls back to previous install.
    $marker = Join-Path $dest 'keep.marker'
    Set-Content -Path $marker -Value 'keep'
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Set-Content -Path (Join-Path $stage 'unrelated.txt') -Value 'bad'
    $failed = $false
    try {
        Publish-AccelaStage -Stage $stage -Dest $dest -Backup $backup
    } catch {
        $failed = $true
    }
    Assert-True $failed 'invalid stage throws'
    Assert-True (Test-Path $marker) 'previous install restored after failed validation'
    Assert-True (-not (Test-Path $backup)) 'rollback moved backup back to destination'

    # 6. Failure while preparing the final destination restores the previous install.
    New-Item -ItemType Directory -Force -Path (Join-Path $stage 'src') | Out-Null
    Set-Content -Path (Join-Path $stage 'src\main.py') -Value '# fake'
    $prepareFail = { param([string]$Target) throw 'prepare failed' }
    $failed = $false
    try {
        Publish-AccelaStage -Stage $stage -Dest $dest -Backup $backup -Prepare $prepareFail
    } catch {
        $failed = $true
    }
    Assert-True $failed 'prepare failure throws'
    Assert-True (Test-Path $marker) 'previous install restored after prepare failure'
    Assert-True (-not (Test-Path $backup)) 'rollback moved backup back after prepare failure'

    Write-Host 'All recovery tests passed.'
} finally {
    Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
}
