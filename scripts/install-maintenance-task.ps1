# Pasang tugas harian Windows untuk scripts\maintenance.ps1.
# Jalankan sekali (sebagai pengguna yang akan menjalankan tugas):
#
#   powershell -ExecutionPolicy Bypass -File scripts\install-maintenance-task.ps1
#   ... -ApplyRetention     (izinkan penghapusan audit lewat retensi)
#   ... -Hour 2 -Minute 30
#
# Hapus tugas:
#   Unregister-ScheduledTask -TaskName "OnPremAI Maintenance" -Confirm:$false

param(
    [int]$Hour = 2,
    [int]$Minute = 15,
    [switch]$ApplyRetention
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$script = Join-Path $root "scripts\maintenance.ps1"
$taskName = "OnPremAI Maintenance"

$arguments = "-ExecutionPolicy Bypass -File `"$script`" -FixTier"
if ($ApplyRetention) { $arguments += " -ApplyRetention" }

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At ("{0:D2}:{1:D2}" -f $Hour, $Minute)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null

Write-Host "Tugas '$taskName' dipasang setiap hari pukul {0:D2}:{1:D2}." -f $Hour, $Minute
Write-Host "Periksa: Get-ScheduledTask -TaskName '$taskName'"
