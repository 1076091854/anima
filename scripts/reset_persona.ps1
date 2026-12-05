# 把「有灵」重置到 t=0：只保留人格种子与出生记忆
#
# 会先自动停掉正在运行的内核服务（只匹配 `python -m app.main`），
# 备份现有数据库，然后重建一个空白人格。
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host '停止内核服务…' -ForegroundColor DarkGray
Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*app.main*' } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "  已停止 PID $($_.ProcessId)"
    }
Start-Sleep -Seconds 1

$db = Join-Path $root 'data\anima.db'
$backupDir = Join-Path $root 'data\backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

if (Test-Path $db) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backup = Join-Path $backupDir "anima-$stamp.db"
    Copy-Item -LiteralPath $db -Destination $backup -Force
    Write-Host "已备份: $backup" -ForegroundColor DarkGray
}

Remove-Item "$db*" -Force -ErrorAction SilentlyContinue

& python -c "import sys; sys.path.insert(0,'.'); from app import db; db.init(); print('OK')"
if ($LASTEXITCODE -ne 0) { throw '重建失败' }

Write-Host ''
Write-Host '她回到了 t=0。' -ForegroundColor Green
Write-Host '只有：人格种子 + 3 条出生记忆。没有对话，没有训练。' -ForegroundColor Green
Write-Host '重新启动：.\scripts\run_server.ps1'
