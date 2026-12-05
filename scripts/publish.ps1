#Requires -Version 5.1
<#
.SYNOPSIS
  在 GitHub 创建 有灵 / Anima 仓库，并推送本地提交与标签。

.DESCRIPTION
  运行前提：
    1. 本机可以访问 api.github.com（若 hosts 把 github.com 指向 127.0.0.1，需先修复）
    2. 有 GitHub token（classic PAT，勾选 repo 权限），或本机 Git Credential Manager 已登录

  脚本不会把 token 写入任何文件或 git config：token 只通过一次性的 HTTP 头传给 git。

.EXAMPLE
  .\scripts\publish.ps1 -Owner 1076091854 -Repo anima

.EXAMPLE
  $env:GITHUB_TOKEN = 'ghp_xxx'; .\scripts\publish.ps1 -Owner 1076091854 -Repo anima
#>
param(
    [Parameter(Mandatory = $true)][string]$Owner,
    [string]$Repo = 'anima',
    [string]$Description = '有灵：一个有历史、有偏好、有不愿意的数字人格，性格 ← 记忆 → 行为',
    [switch]$Public,
    [string]$Token = $env:GITHUB_TOKEN
)

$ErrorActionPreference = 'Stop'
$api = 'https://api.github.com'
$headers = @{
    'User-Agent' = 'love-bootstrap'
    'Accept'     = 'application/vnd.github+json'
}

function Get-StoredToken {
    $gcm = 'C:\Program Files\Git\mingw64\bin\git-credential-manager.exe'
    if (-not (Test-Path $gcm)) { return $null }
    $env:GCM_INTERACTIVE = 'never'
    $out = "protocol=https`nhost=github.com`n`n" | & $gcm get 2>$null
    foreach ($line in $out) {
        if ($line -match '^password=(.+)$') { return $Matches[1] }
    }
    return $null
}

if (-not $Token) {
    Write-Host '未提供 token，尝试从 Windows 凭据管理器读取…' -ForegroundColor DarkGray
    $Token = Get-StoredToken
}
if (-not $Token) {
    $sec = Read-Host '请输入 GitHub Personal Access Token（输入不回显）' -AsSecureString
    $Token = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

$headers['Authorization'] = "Bearer $Token"

# 0. 连通性检查
try {
    Invoke-RestMethod -Uri "$api/zen" -Headers $headers -TimeoutSec 15 | Out-Null
}
catch {
    throw @"
无法访问 GitHub API。请先确认：
  - hosts 中不应有 github.com / api.github.com 指向 127.0.0.1
  - 如使用代理，请先开启
原始错误：$($_.Exception.Message)
"@
}

# 1. 确认身份
$me = Invoke-RestMethod -Uri "$api/user" -Headers $headers
Write-Host "已连接：$($me.login)" -ForegroundColor Green

# 2. 创建仓库（已存在则跳过）
$repoUrl = "$api/repos/$Owner/$Repo"
$exists = $false
try { Invoke-RestMethod -Uri $repoUrl -Headers $headers | Out-Null; $exists = $true } catch { }

if (-not $exists) {
    $body = @{
        name        = $Repo
        description = $Description
        private     = (-not $Public)
        has_issues  = $true
        has_wiki    = $false
        auto_init   = $false
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "$api/user/repos" -Headers $headers -Body $body -ContentType 'application/json' | Out-Null
    Write-Host "已创建：https://github.com/$Owner/$Repo（私有：$(-not $Public)）" -ForegroundColor Green
}
else {
    Write-Host "仓库已存在，跳过创建：https://github.com/$Owner/$Repo" -ForegroundColor Yellow
}

# 3. 推送
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $remote = "https://github.com/$Owner/$Repo.git"
    $existing = git remote get-url origin 2>$null
    if ($existing) { git remote set-url origin $remote } else { git remote add origin $remote }

    $branch = git branch --show-current
    if (-not $branch) { $branch = 'main' }

    # 本机若装了 Steam++（Watt Toolkit）的 GitHub 加速，它会用自签 CA 做 MITM；
    # git 的 schannel 后端在该环境下可能失败，改用 OpenSSL 并显式信任这张证书。
    $gitArgs = @()
    $steamCa = Join-Path $env:LOCALAPPDATA 'Steam++\SteamTools.Certificate.cer'
    if (Test-Path $steamCa) {
        Write-Host "检测到 Steam++ 证书，使用 OpenSSL 后端并信任它" -ForegroundColor DarkGray
        $gitArgs += @('-c', 'http.sslBackend=openssl', '-c', "http.sslCAInfo=$steamCa")
        # Steam++ 的本地反代对 HTTP/2 与 Expect: 100-continue 兼容性差，会直接断开连接
        $gitArgs += @('-c', 'http.version=HTTP/1.1', '-c', 'http.extraHeader=Expect:')
    }

    $basic = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("x-access-token:$Token"))
    $gitArgs += @('-c', "http.extraHeader=AUTHORIZATION: basic $basic")

    git @gitArgs push -u origin $branch
    if ($LASTEXITCODE -ne 0) { throw '推送失败' }

    git @gitArgs push origin --tags
    Write-Host "完成：https://github.com/$Owner/$Repo" -ForegroundColor Green
}
finally {
    Pop-Location
}
