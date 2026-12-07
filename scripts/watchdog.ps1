# OpenClaw gateway watchdog: checks the gateway and restarts it only if it fails two checks in a row.
# Installed as a Windows scheduled task by install_watchdog.ps1 (runs every 10 minutes).
param(
  [string]$OpenClaw = "openclaw"
)
$root = Split-Path -Parent $PSScriptRoot
$log = Join-Path $root "data\watchdog.log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null

function Write-Log($msg) {
  $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $log -Value $line
  # keep the log small: last 500 lines
  $all = Get-Content $log
  if ($all.Count -gt 500) { $all | Select-Object -Last 500 | Set-Content $log }
}

function Test-Gateway {
  $out = & $OpenClaw gateway probe 2>&1 | Out-String
  return ($out -match "Connect:\s*ok")
}

if (Test-Gateway) { exit 0 }                      # healthy: stay silent

Write-Log "Probe failed once - checking again in 150 s"
Start-Sleep -Seconds 150
if (Test-Gateway) { Write-Log "Recovered on its own - no restart"; exit 0 }

Write-Log "Probe failed twice - restarting gateway"
& $OpenClaw gateway stop 2>&1 | Out-Null
Start-Sleep -Seconds 5
# stop only the leftover OpenClaw gateway process, not other Node programs
Get-CimInstance Win32_Process -Filter "Name='node.exe'" |
  Where-Object { $_.CommandLine -match "openclaw" -and $_.CommandLine -match "gateway" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Log "Stopped stuck process $($_.ProcessId)" }
& $OpenClaw gateway start 2>&1 | Out-Null
Start-Sleep -Seconds 120

if (Test-Gateway) { Write-Log "Restart OK - gateway reachable" }
else { Write-Log "Restart FAILED - run 'openclaw gateway restart' manually and check 'openclaw logs'" }
