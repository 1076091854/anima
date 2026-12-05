# 启动公网隧道：固定子域名 youlinggong
#
# 前提：
#   1. 内核服务已启动（scripts/run_server.ps1，端口 8000）
#   2. 本机 SSH key 已在 serveo 注册（.%USERPROFILE%\.ssh\id_ed25519）
#
# 地址：https://youlinggong.serveousercontent.com
$ErrorActionPreference = 'Stop'
$key = Join-Path $env:USERPROFILE '.ssh\id_ed25519'
if (-not (Test-Path $key)) {
    throw "找不到 SSH key：$key。先生成：ssh-keygen -t ed25519 -f `"$key`""
}

Write-Host ''
Write-Host '  公网地址：https://youlinggong.serveousercontent.com' -ForegroundColor Green
Write-Host '  （子域名已注册，断线重连后地址不变）'
Write-Host ''

ssh -i $key -o IdentitiesOnly=yes `
    -o StrictHostKeyChecking=no -o UserKnownHostsFile=NUL `
    -o ServerAliveInterval=20 `
    -R youlinggong:80:localhost:8000 serveo.net
