# Perawatan terjadwal: rekonsiliasi tier Qdrant + retensi audit.
#
#   powershell -ExecutionPolicy Bypass -File scripts\maintenance.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\maintenance.ps1 -FixTier -ApplyRetention
#
# Default aman: rekonsiliasi hanya melapor dan retensi hanya dry-run.
# -FixTier menyinkronkan payload Qdrant ke PostgreSQL.
# -ApplyRetention menghapus audit_event melewati AUDIT_RETENTION_DAYS.

param(
    [switch]$FixTier,
    [switch]$ApplyRetention,
    [int]$RetentionDays = 0,
    [string]$Tenant = "default"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "=== On-Prem AI maintenance ===" -ForegroundColor Cyan
Write-Host ("Mulai : {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))

$reconcileArgs = @("scripts\reconcile_tier.py", "--tenant", $Tenant)
if ($FixTier) { $reconcileArgs += "--fix" }
& python @reconcileArgs
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Rekonsiliasi tier selesai dengan kode $LASTEXITCODE (drift mungkin tersisa)."
}

$retentionArgs = @("-m", "onprem_ai", "maintenance", "audit-retention", "--tenant", $Tenant)
if ($RetentionDays -gt 0) { $retentionArgs += @("--days", $RetentionDays) }
if ($ApplyRetention) { $retentionArgs += "--apply" }
& python @retentionArgs
if ($LASTEXITCODE -ne 0) { throw "Retensi audit gagal dengan kode $LASTEXITCODE." }

Write-Host "Maintenance selesai."
