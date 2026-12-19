# Dang ky Windows Task Scheduler chay sync_and_ingest.ps1 moi 1 gio.
# Chay mot lan:  powershell -ExecutionPolicy Bypass -File .\register_hourly_task.ps1
# Go bo:         Unregister-ScheduledTask -TaskName "CapNhatTauMoiGio" -Confirm:$false
$script = Join-Path $PSScriptRoot "sync_and_ingest.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`"" `
    -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) `
    -RepetitionInterval (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "CapNhatTauMoiGio" -Action $action -Trigger $trigger `
    -Description "Dong bo JSON tau tu GitHub va nap vao database local moi gio" -Force
Write-Host "Da dang ky task CapNhatTauMoiGio chay moi 1 gio."
