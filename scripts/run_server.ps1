# 启动有灵的内核服务（Windows，零依赖）
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' } |
        Select-Object -First 1).IPAddress
if (-not $ip) { $ip = '本机IP' }

Write-Host ''
Write-Host '  有灵 正在启动' -ForegroundColor Magenta
Write-Host "  手机浏览器打开：http://${ip}:8000" -ForegroundColor Green
Write-Host '  （手机与电脑需在同一 Wi-Fi；首次可能需要在防火墙放行 8000 端口）'
Write-Host ''

& python -m app.main
