# Installs the skills into OpenClaw with the correct Windows paths.
# Run from the job-agent folder:  powershell -ExecutionPolicy Bypass -File scripts\install_skills.ps1
param(
  [string]$Python = "$HOME\anaconda3\envs\job-agent\python.exe"
)
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path $Python)) { Write-Host "Python not found at $Python - pass -Python <path>"; exit 1 }
$dest = "$HOME\.openclaw\skills"
New-Item -ItemType Directory -Force $dest | Out-Null

Get-ChildItem "$root\skills" -Directory | ForEach-Object {
  $src = Join-Path $_.FullName "SKILL.md"
  $t = [IO.File]::ReadAllText($src)
  $t = $t -replace '\s*\(Windows: `[^`]*`\)', ''
  $t = $t.Replace('python3 ~/job-agent/scripts/', "$Python $root\scripts\")
  $t = $t.Replace('~/job-agent/config/', "$root\config\")
  $t = $t.Replace('~/job-agent/scripts/', "$root\scripts\")
  $t = $t.Replace('~/job-agent/prompts/', "$root\prompts\")
  $out = Join-Path $dest $_.Name
  New-Item -ItemType Directory -Force $out | Out-Null
  [IO.File]::WriteAllText((Join-Path $out "SKILL.md"), $t)   # UTF-8 without BOM
  Write-Host "Installed $($_.Name)"
}
Write-Host "Done. Now run: openclaw gateway restart"
