# Backup PostgreSQL dari container Compose ke berkas .dump (format kustom).
#   powershell -ExecutionPolicy Bypass -File scripts\backup_postgres.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\backup_postgres.ps1 -OutputDir D:\backup

param(
    [string]$OutputDir = "",
    [string]$Database = $(if ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { "onprem_ai" }),
    [string]$User = $(if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { "onprem" }),
    [string]$Container = "onprem-ai-db"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (& docker ps --format "{{.Names}}" | Select-String -SimpleMatch $Container)) {
    throw "Container $Container tidak berjalan. Jalankan: docker compose up -d postgres"
}

if (-not $OutputDir) {
    $OutputDir = Join-Path $root "backups"
}
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$name = "onprem_ai_$stamp.dump"
$target = Join-Path $OutputDir $name
$containerPath = "/tmp/$name"

& docker exec $Container pg_dump -U $User -d $Database -Fc -f $containerPath
if ($LASTEXITCODE -ne 0) { throw "pg_dump gagal." }

& docker cp "${Container}:$containerPath" $target
& docker exec $Container rm -f $containerPath

$item = Get-Item $target
if ($item.Length -lt 1024) { throw "Berkas backup mencurigakan: $($item.Length) byte." }

& docker cp $target "${Container}:/tmp/$name.verify" | Out-Null
& docker exec $Container pg_restore -l "/tmp/$name.verify" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Verifikasi pg_restore -l gagal." }
& docker exec $Container rm -f "/tmp/$name.verify"

Write-Host "Backup selesai: $target ($($item.Length) byte)"
