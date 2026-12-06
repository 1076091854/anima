# Start everything: kernel + public tunnel. Safe to run repeatedly.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

function Test-Port($port) {
    $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    return [bool]$c
}

if (-not (Test-Port 8000)) {
    Write-Host 'starting kernel...' -ForegroundColor DarkGray
    Start-Process -FilePath 'python' -ArgumentList '-m', 'app.main' -WorkingDirectory $root -WindowStyle Hidden
    Start-Sleep -Seconds 2
} else {
    Write-Host 'kernel already running'
}

$tunnelRunning = Get-CimInstance Win32_Process -Filter "Name = 'ssh.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*serveo.net*' }
if (-not $tunnelRunning) {
    Write-Host 'starting tunnel...' -ForegroundColor DarkGray
    Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', (Join-Path $PSScriptRoot 'tunnel.ps1') -WindowStyle Hidden
    Start-Sleep -Seconds 3
} else {
    Write-Host 'tunnel already running'
}

Write-Host ''
Write-Host '  Public: https://youlinggong.serveousercontent.com' -ForegroundColor Green
Write-Host '  Local : http://127.0.0.1:8000'
