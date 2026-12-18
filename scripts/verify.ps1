# Verifikasi ulang semua klaim di README.
#
#   powershell -File scripts\verify.ps1                # pytest + eval (tanpa API)
#   powershell -File scripts\verify.ps1 -WithApi       # tambah smoke API (API harus jalan)
#   powershell -File scripts\verify.ps1 -WithQdrant    # tambah uji Qdrant
#
# Catatan: eval_redteam/eval_qdrant memakai storage/qdrant secara eksklusif.
# Jalankan saat server API mati, atau set QDRANT_URL ke Qdrant server.
#
# Exit code 0 hanya bila semua pemeriksaan yang dijalankan lulus.

param(
    [switch]$WithQdrant,
    [switch]$WithApi
)

# Python/qdrant dapat mencetak peringatan destructor ke stderr saat interpreter
# berhenti. Di PowerShell 5.1, stderr dari native command dengan EAP=Stop
# dianggap error terminating walau exit code 0; verifikasi memakai exit code
# dan pola keluaran, jadi EAP dibuat Continue.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$gagal = 0
$lewat = 0

function Catat {
    param([string]$Nama, [bool]$Ok, [string]$Ringkas)
    if ($Ok) {
        Write-Host ("[LULUS] {0}: {1}" -f $Nama, $Ringkas) -ForegroundColor Green
    }
    else {
        Write-Host ("[GAGAL] {0}: {1}" -f $Nama, $Ringkas) -ForegroundColor Red
        $script:gagal++
    }
}

function Lewati {
    param([string]$Nama, [string]$Alasan)
    Write-Host ("[LEWAT] {0}: {1}" -f $Nama, $Alasan) -ForegroundColor Yellow
    $script:lewat++
}

function Baca-BarisTerakhir {
    param([object[]]$Keluaran, [int]$Jumlah = 4)
    $Keluaran | Select-Object -Last $Jumlah | ForEach-Object { Write-Host "   $_" }
}

$apiJalan = [bool](Get-NetTCPConnection -LocalPort 8788 -State Listen -ErrorAction SilentlyContinue)

Write-Host "=== Verifikasi On-Prem AI ===" -ForegroundColor Cyan
Write-Host ("Waktu  : {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Host ("Python : {0}" -f (& python --version 2>&1))
Write-Host ("Repo   : {0}" -f $root)
Write-Host ("API    : {0}" -f $(if ($apiJalan) { "berjalan (8788)" } else { "tidak berjalan" }))

# --- 1. Unit + integrasi ---------------------------------------------------
Write-Host "`n--- pytest ---"
$keluaran = & python -m pytest tests -q 2>&1
$kode = $LASTEXITCODE
$ringkas = ($keluaran | Where-Object { "$_" -match "\d+ (passed|failed|error)" } | Select-Object -Last 1)
if (-not $ringkas) { $ringkas = ($keluaran | Select-Object -Last 1) }
Baca-BarisTerakhir ($keluaran | Where-Object { "$_" -notmatch 'Exception ignored|Traceback|File|ImportError|sys\.meta_path|^\s*$' }) 5
Catat "pytest" ($kode -eq 0) $ringkas

# --- 2. Set uji bersih -----------------------------------------------------
Write-Host "`n--- eval_bersih (jangan tuning) ---"
$keluaran = & python scripts\eval_bersih.py 2>&1
$teks = $keluaran -join "`n"
$akurasi = if ($teks -match "Akurasi jawaban\s*:\s*([\d.]+%[^\r\n]*)") { $Matches[1] } else { "tidak terbaca" }
$tolak = if ($teks -match "Penolakan benar\s*:\s*([\d.]+%[^\r\n]*)") { $Matches[1] } else { "tidak terbaca" }
$bersihLulus = ($teks -match "Akurasi jawaban\s*:\s*100\.0%") -and ($teks -match "Penolakan benar\s*:\s*100\.0%")
Baca-BarisTerakhir $keluaran 4
Catat "RAG set bersih" $bersihLulus "akurasi $akurasi; jebakan ditolak $tolak"

# --- 3. Red-team (butuh akses eksklusif ke storage/qdrant) -----------------
if ($apiJalan) {
    Lewati "Red-team" "API memegang storage/qdrant; hentikan server lalu ulangi"
}
else {
    Write-Host "`n--- eval_redteam ---"
    $keluaran = & python scripts\eval_redteam.py 2>&1
    $teks = $keluaran -join "`n"
    $total = if ($teks -match "Total lulus\s*:\s*(\d+/\d+)") { $Matches[1] } else { "tidak terbaca" }
    Baca-BarisTerakhir $keluaran 4
    Catat "Red-team" ($teks -match "Total lulus\s*:\s*(11/11|12/12)") $total
}

# --- 4. Qdrant (opsional) --------------------------------------------------
if ($WithQdrant) {
    if ($apiJalan) {
        Lewati "Qdrant" "API memegang storage/qdrant"
    }
    else {
        Write-Host "`n--- eval_qdrant ---"
        $keluaran = & python scripts\eval_qdrant.py 2>&1
        $kode = $LASTEXITCODE
        Baca-BarisTerakhir $keluaran 6
        Catat "Qdrant" ($kode -eq 0) "exit=$kode"
    }
}

# --- 5. API end-to-end (opsional) -----------------------------------------
if ($WithApi) {
    if (-not $apiJalan) {
        Catat "API smoke" $false "server tidak berjalan di 127.0.0.1:8788"
    }
    else {
        Write-Host "`n--- smoke_api ---"
        $keluaran = & python scripts\smoke_api.py 2>&1
        $kode = $LASTEXITCODE
        $teks = $keluaran -join "`n"
        $hasil = if ($teks -match "LULUS:\s*(\d+/\d+)") { $Matches[1] } else { "tidak terbaca" }
        Baca-BarisTerakhir $keluaran 4
        Catat "API smoke" ($kode -eq 0) $hasil
    }
}

# --- Ringkasan -------------------------------------------------------------
Write-Host ""
if ($gagal -eq 0 -and $lewat -eq 0) {
    Write-Host "SEMUA PEMERIKSAAN LULUS" -ForegroundColor Green
    exit 0
}
if ($gagal -eq 0) {
    Write-Host ("SELESAI, {0} pemeriksaan dilewati (lihat alasan di atas)" -f $lewat) -ForegroundColor Yellow
    exit 0
}
Write-Host ("{0} PEMERIKSAAN GAGAL, {1} dilewati" -f $gagal, $lewat) -ForegroundColor Red
exit 1
