<#
.SYNOPSIS
    Nyalakan PostgreSQL portable (bila perlu), migrasi, lalu jalankan API.

.DESCRIPTION
    Satu perintah untuk lingkungan pengembangan Windows:
      1. cek port 5432; kalau mati, jalankan pg_ctl
      2. python -m onprem_ai db migrate
      3. (opsional) bangun ulang koleksi Qdrant
      4. python -m onprem_ai serve

    Lokasi binaries/data bisa dioverride lewat PG_BIN dan PGDATA.

.PARAMETER RebuildQdrant
    Bangun ulang koleksi Qdrant dari index.joblib. API harus berhenti dulu.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/dev_up.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/dev_up.ps1 -RebuildQdrant
#>
param(
    [switch]$RebuildQdrant,
    [string]$PgBin = $env:PG_BIN,
    [string]$PgData = $env:PGDATA
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

function Test-Port([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

if (-not $PgBin) {
    $kandidat = @(
        (Join-Path $HOME "pgsql\pgsql\bin"),
        (Join-Path $HOME "pgsql\bin"),
        "C:\pgsql\bin"
    )
    foreach ($k in $kandidat) {
        if (Test-Path (Join-Path $k "pg_ctl.exe")) { $PgBin = $k; break }
    }
}
if (-not $PgBin) {
    $cmd = Get-Command pg_ctl -ErrorAction SilentlyContinue
    if ($cmd) { $PgBin = Split-Path -Parent $cmd.Source }
}

if (-not $PgData) {
    $kandidat = @(
        (Join-Path $HOME "pgdata"),
        (Join-Path $repo "pgdata")
    )
    foreach ($k in $kandidat) {
        if (Test-Path (Join-Path $k "PG_VERSION")) { $PgData = $k; break }
    }
}

if (-not (Test-Port 5432)) {
    if (-not $PgBin -or -not $PgData) {
        throw "PostgreSQL tidak berjalan dan pg_ctl/pgdata tidak ditemukan. Set PG_BIN dan PGDATA."
    }
    $log = Join-Path $PgData "server.log"
    Write-Host "Menyalakan PostgreSQL dari $PgData ..."
    $argumen = "-D `"$PgData`" -l `"$log`" -o `"-p 5432 -c listen_addresses=127.0.0.1`" start"
    Start-Process -FilePath (Join-Path $PgBin "pg_ctl.exe") `
        -ArgumentList $argumen -WindowStyle Hidden
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-Port 5432) { break }
        Start-Sleep -Seconds 1
    }
    if (-not (Test-Port 5432)) {
        throw "PostgreSQL gagal menyala. Cek $log."
    }
}

Write-Host "Migrasi skema ..."
python -m onprem_ai db migrate
if ($LASTEXITCODE -ne 0) { throw "Migrasi gagal." }

if ($RebuildQdrant) {
    if (Test-Port 8788) {
        throw "API sedang berjalan. Hentikan dulu sebelum -RebuildQdrant."
    }
    Write-Host "Membangun ulang Qdrant ..."
    python -m onprem_ai ingest --qdrant --paksa
    if ($LASTEXITCODE -ne 0) { throw "Ingest gagal." }
}

Write-Host ""
Write-Host "Demo    : http://127.0.0.1:8788/"
Write-Host "Swagger : http://127.0.0.1:8788/docs"
Write-Host "Health  : http://127.0.0.1:8788/health"
Write-Host ""
python -m onprem_ai serve
