param(
    [string]$Url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
)

$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = (Resolve-Path "$PSScriptRoot\..").Path
$ToolsDir = Join-Path $Root "tools"
$ZipPath = Join-Path $ToolsDir "ffmpeg-release-essentials.zip"
$ExtractDir = Join-Path $ToolsDir "ffmpeg-download"
$TargetDir = Join-Path $ToolsDir "ffmpeg"

New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null

Write-Host "Downloading ffmpeg..."
Invoke-WebRequest -Uri $Url -OutFile $ZipPath

if (Test-Path $ExtractDir) {
    Remove-Item -LiteralPath $ExtractDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $ExtractDir | Out-Null

Write-Host "Extracting ffmpeg..."
Expand-Archive -LiteralPath $ZipPath -DestinationPath $ExtractDir -Force

$FfmpegExe = Get-ChildItem -Path $ExtractDir -Recurse -Filter ffmpeg.exe | Select-Object -First 1
if (-not $FfmpegExe) {
    throw "ffmpeg.exe not found in downloaded archive."
}

$SourceRoot = Split-Path (Split-Path $FfmpegExe.FullName -Parent) -Parent
if (Test-Path $TargetDir) {
    Remove-Item -LiteralPath $TargetDir -Recurse -Force
}
Move-Item -LiteralPath $SourceRoot -Destination $TargetDir
Remove-Item -LiteralPath $ExtractDir -Recurse -Force
Remove-Item -LiteralPath $ZipPath -Force

$Installed = Join-Path $TargetDir "bin\ffmpeg.exe"
Write-Host "Installed ffmpeg to $Installed"
& $Installed -version | Select-Object -First 1
