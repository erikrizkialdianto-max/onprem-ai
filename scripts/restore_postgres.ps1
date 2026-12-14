# Pulihkan PostgreSQL dari berkas .dump hasil backup_postgres.ps1.
# Perintah ini DESTRUKTIF: pg_restore --clean menghapus objek yang ada di
# dump sebelum memulihkannya.
#
#   powershell -ExecutionPolicy Bypass -File scripts\restore_postgres.ps1 `
#       -File backups\onprem_ai_20261214-120000.dump
#   ... -Force       (lewati prompt konfirmasi)

param(
    [Parameter(Mandatory = $true)][string]$File,
    [switch]$Force,
    [string]$Database = $(if ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { "onprem_ai" }),
    [string]$User = $(if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { "onprem" }),
    [string]$Container = "onprem-ai-db"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $File)) { throw "Berkas tidak ditemukan: $File" }
if (-not (& docker ps --format "{{.Names}}" | Select-String -SimpleMatch $Container)) {
    throw "Container $Container tidak berjalan. Jalankan: docker compose up -d postgres"
}

if (-not $Force) {
    $answer = Read-Host "Restore '$File' akan MENIMPA database '$Database'. Ketik RESTORE untuk lanjut"
    if ($answer -ne "RESTORE") { throw "Dibatalkan." }
}

& docker compose --profile full stop api 2>$null
& docker cp $File "${Container}:/tmp/onprem-ai-restore.dump"
if ($LASTEXITCODE -ne 0) { throw "Gagal menyalin berkas ke container." }

& docker exec $Container pg_restore `
    -U $User -d $Database --clean --if-exists --no-owner --exit-on-error `
    /tmp/onprem-ai-restore.dump
$code = $LASTEXITCODE
& docker exec $Container rm -f /tmp/onprem-ai-restore.dump

if ($code -ne 0) { throw "pg_restore gagal dengan kode $code." }
Write-Host "Restore selesai. Jalankan: python -m onprem_ai db migrate"
Write-Host "Lalu hidupkan API: docker compose --profile full up -d api"
