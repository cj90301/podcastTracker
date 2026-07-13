param(
    [string]$TaskName = "Podcast Finance Digest Daily Radar",
    [string]$SynthesisTaskName = "Podcast Finance Digest Synthesis Reports",
    [string]$PythonPath = "",
    [string]$DailyTime = "00:00",
    [string]$SynthesisTime = "08:00",
    [ValidateSet("All", "Daily", "Synthesis")]
    [string]$Mode = "All"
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

if ($Mode -in @("All", "Daily")) {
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
}

if ($Mode -in @("All", "Synthesis")) {
    $SynthesisAction = New-ScheduledTaskAction `
        -Execute $PythonPath `
        -Argument "`"$ScriptPath`" --generate-synthesis scheduled --send-email" `
        -WorkingDirectory $Root
    $SynthesisTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Thursday -At $SynthesisTime
    Register-ScheduledTask `
        -TaskName $SynthesisTaskName `
        -Action $SynthesisAction `
        -Trigger $SynthesisTrigger `
        -Settings $Settings `
        -Description "Monday and Thursday Topic Heat and Consensus Report email delivery" `
        -Force
    Write-Host "Registered synthesis report task '$SynthesisTaskName' on Monday/Thursday at $SynthesisTime."
}
