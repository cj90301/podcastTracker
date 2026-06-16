param(
    [string]$TaskName = "Podcast Finance Digest",
    [string]$PythonPath = "",
    [string]$Time = "21:30"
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
$Action = New-ScheduledTaskAction -Execute $PythonPath -Argument "`"$ScriptPath`"" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Daily Podcast finance digest email" -Force
Write-Host "Registered scheduled task '$TaskName' at $Time."
