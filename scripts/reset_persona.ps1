# Reset Anima to t=0: keep only the persona seed and birth memories.
# English-only output on purpose: Windows PowerShell 5.1 reads UTF-8 scripts
# without a BOM as ANSI and breaks on Chinese punctuation.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host 'Stopping kernel...' -ForegroundColor DarkGray
Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*app.main*' } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "  stopped PID $($_.ProcessId)"
    }
Start-Sleep -Seconds 1

$db = Join-Path $root 'data\anima.db'
$backupDir = Join-Path $root 'data\backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

if (Test-Path $db) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backup = Join-Path $backupDir "anima-$stamp.db"
    Copy-Item -LiteralPath $db -Destination $backup -Force
    Write-Host "backup: $backup" -ForegroundColor DarkGray
}

Remove-Item "$db*" -Force -ErrorAction SilentlyContinue

& python -c "import sys; sys.path.insert(0,'.'); from app import db; db.init(); print('OK')"
if ($LASTEXITCODE -ne 0) { throw 'reinit failed' }

Write-Host ''
Write-Host 'Done. She is back at t=0.' -ForegroundColor Green
Write-Host 'Only the persona seed and 3 birth memories remain.' -ForegroundColor Green
Write-Host 'Restart: .\scripts\run_server.ps1'
