# 构建有灵 Android APK（Windows）
# 依赖：JDK 17、Android SDK（platform-tools / platforms;android-34 / build-tools;34.0.0）
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$mobile = Join-Path $root 'mobile'
$android = Join-Path $mobile 'android'

if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'E:\Android\jdk17\jdk-17.0.21.1+2' }
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = 'E:\Android\sdk' }
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME

if (-not (Test-Path (Join-Path $env:JAVA_HOME 'bin\java.exe'))) {
    throw "找不到 JDK 17：$env:JAVA_HOME"
}
if (-not (Test-Path (Join-Path $env:ANDROID_HOME 'platforms\android-34'))) {
    throw "找不到 Android SDK platform 34：$env:ANDROID_HOME"
}

Write-Host '同步网页资源…' -ForegroundColor DarkGray
Push-Location $mobile
npx cap sync android
Pop-Location

Write-Host '开始构建…' -ForegroundColor DarkGray
Push-Location $android
& .\gradlew.bat assembleDebug --no-daemon
Pop-Location

$apk = Join-Path $android 'app\build\outputs\apk\debug\app-debug.apk'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$target = Join-Path $dist '有灵-debug.apk'
Copy-Item -LiteralPath $apk -Destination $target -Force

Write-Host ''
Write-Host "APK: $target" -ForegroundColor Green
Write-Host ("大小: {0:N2} MB" -f ((Get-Item $target).Length / 1MB))
