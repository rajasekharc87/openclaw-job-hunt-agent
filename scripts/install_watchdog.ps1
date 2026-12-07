# Creates (or replaces) a scheduled task that runs watchdog.ps1 every 10 minutes while you're logged in.
# Run from the job-agent folder:  powershell -ExecutionPolicy Bypass -File scripts\install_watchdog.ps1
# Remove later with:              Unregister-ScheduledTask -TaskName "OpenClaw Watchdog" -Confirm:$false
$oc = (Get-Command openclaw -ErrorAction Stop).Source
$script = Join-Path $PSScriptRoot "watchdog.ps1"
$taskArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -OpenClaw `"$oc`""

$action   = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $taskArgs
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 9) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "OpenClaw Watchdog" -Action $action -Trigger $trigger -Settings $settings `
  -Description "Restarts the OpenClaw gateway if it stops responding (job-agent)" -Force | Out-Null

Write-Host "Watchdog installed. It checks the gateway every 10 minutes using: $oc"
Write-Host "Log file: $(Join-Path (Split-Path -Parent $PSScriptRoot) 'data\watchdog.log') (written only when something happens)"
