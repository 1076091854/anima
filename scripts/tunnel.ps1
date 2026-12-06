# Public tunnel for Anima (fixed subdomain).
# Keeps reconnecting; the subdomain is registered so the URL never changes.
$key = Join-Path $env:USERPROFILE '.ssh\id_ed25519'
if (-not (Test-Path $key)) {
    throw "missing SSH key: $key"
}

Write-Host 'tunnel: https://youlinggong.serveousercontent.com' -ForegroundColor Green

while ($true) {
    ssh -i $key -o IdentitiesOnly=yes `
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=NUL `
        -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes `
        -R youlinggong:80:localhost:8000 serveo.net
    Write-Host '[tunnel] disconnected, retrying in 5s...'
    Start-Sleep -Seconds 5
}
