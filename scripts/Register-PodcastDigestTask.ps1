param(
    [string]$TaskName = "Podcast Finance Digest Daily Radar",
    [string]$PythonPath = "",
    [string]$DailyTime = "00:00",
    [ValidateSet("All", "Daily")]
    [string]$Mode = "Daily"
)

$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = (Resolve-Path "$PSScriptRoot\..").Path
$DefaultPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not $PythonPath) {
    $PythonPath = $DefaultPython
}

if (-not (Test-Path $PythonPath)) {
    throw "Python not found at $PythonPath. Create .venv first or pass -PythonPath."
}

$ScriptPath = Join-Path $Root "src\podcast_digest.py"
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun

$DailyAction = New-ScheduledTaskAction `
    -Execute $PythonPath `
    -Argument "`"$ScriptPath`" --date yesterday --send-email" `
    -WorkingDirectory $Root
$DailyTrigger = New-ScheduledTaskTrigger -Daily -At $DailyTime
Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $DailyAction `
    -Trigger $DailyTrigger `
    -Settings $Settings `
    -Description "Daily KOL Consensus Radar email delivery for the previous local day" `
    -Force
Write-Host "Registered daily radar task '$TaskName' at $DailyTime."
