param(
    [string]$Owner = "cj90301",
    [string]$Repo = "podcastTracker",
    [string]$StatusPath = "PROJECT_STATUS.md",
    [int]$StartIssueNumber = 0,
    [switch]$SkipLabels,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Import-DotEnvToken {
    if (-not (Test-Path ".env")) {
        return
    }

    foreach ($line in Get-Content ".env") {
        if ($line -match "^\s*#" -or $line -notmatch "=") {
            continue
        }

        $index = $line.IndexOf("=")
        $name = $line.Substring(0, $index).Trim()
        $value = $line.Substring($index + 1).Trim()
        if (($name -eq "GITHUB_TOKEN" -or $name -eq "GH_TOKEN") -and $value) {
            Set-Item -Path "Env:$name" -Value $value
        }
    }
}

function Invoke-GitHubApi {
    param(
        [string]$Method,
        [string]$Path,
        [object]$Body = $null
    )

    $token = $env:GITHUB_TOKEN
    if (-not $token) {
        $token = $env:GH_TOKEN
    }
    if (-not $token) {
        throw "Missing GITHUB_TOKEN or GH_TOKEN. Set one in the environment or .env."
    }

    $headers = @{
        Authorization          = "Bearer $token"
        Accept                 = "application/vnd.github+json"
        "X-GitHub-Api-Version" = "2022-11-28"
    }
    $uri = "https://api.github.com$Path"

    if ($null -eq $Body) {
        return Invoke-RestMethod -Method $Method -Uri $uri -Headers $headers
    }

    $json = $Body | ConvertTo-Json -Depth 10
    return Invoke-RestMethod -Method $Method -Uri $uri -Headers $headers -ContentType "application/json; charset=utf-8" -Body $json
}

function Ensure-Label {
    param(
        [string]$Name,
        [string]$Color,
        [string]$Description
    )

    if ($DryRun) {
        Write-Host "[dry-run] ensure label: $Name"
        return
    }

    if ($SkipLabels) {
        Write-Host "Skipping label: $Name"
        return
    }

    try {
        Invoke-GitHubApi -Method "GET" -Path "/repos/$Owner/$Repo/labels/$([uri]::EscapeDataString($Name))" | Out-Null
    }
    catch {
        Invoke-GitHubApi -Method "POST" -Path "/repos/$Owner/$Repo/labels" -Body @{
            name        = $Name
            color       = $Color
            description = $Description
        } | Out-Null
        Write-Host "Created label: $Name"
    }
}

function New-ProjectIssue {
    param(
        [string]$Title,
        [string[]]$Labels,
        [string]$Body
    )

    if ($DryRun) {
        Write-Host "[dry-run] create issue: $Title"
        return
    }

    $payload = @{
        title  = $Title
        body   = $Body
    }
    if (-not $SkipLabels) {
        $payload.labels = $Labels
    }

    $issue = Invoke-GitHubApi -Method "POST" -Path "/repos/$Owner/$Repo/issues" -Body $payload
    Write-Host "Created issue #$($issue.number): $Title"
}

function Set-ProjectIssueLabels {
    param(
        [int]$IssueNumber,
        [string[]]$Labels
    )

    if ($DryRun) {
        Write-Host "[dry-run] set labels on issue #$IssueNumber`: $($Labels -join ', ')"
        return
    }

    Invoke-GitHubApi -Method "PUT" -Path "/repos/$Owner/$Repo/issues/$IssueNumber/labels" -Body @{
        labels = $Labels
    } | Out-Null
    Write-Host "Updated labels on issue #$IssueNumber"
}

function Read-IssuesFromStatus {
    param([string]$Path)

    if (-not (Test-Path $Path)) {
        throw "Status file not found: $Path"
    }

    $content = Get-Content -Raw -Encoding UTF8 $Path
    $pattern = '(?ms)^### Issue \d+: (?<title>.+?)\r?\n\r?\n(?<labelLine>Labels[^\r\n]+)\r?\n\r?\n(?<body>.*?)(?=^### Issue \d+:|\z)'
    $matches = [regex]::Matches($content, $pattern)
    if ($matches.Count -eq 0) {
        throw "No issue blocks found in $Path"
    }

    foreach ($match in $matches) {
        $labelLine = $match.Groups["labelLine"].Value
        $colonIndex = $labelLine.IndexOf([char]0xFF1A)
        if ($colonIndex -lt 0) {
            $colonIndex = $labelLine.IndexOf(":")
        }
        if ($colonIndex -lt 0) {
            throw "Could not parse labels from line: $labelLine"
        }

        $labelText = $labelLine.Substring($colonIndex + 1)
        $labels = $labelText -split "," | ForEach-Object {
            $_.Trim().Trim([char]0x60).Trim("'")
        } | Where-Object { $_ }

        [pscustomobject]@{
            Title  = $match.Groups["title"].Value.Trim()
            Labels = [string[]]$labels
            Body   = $match.Groups["body"].Value.Trim()
        }
    }
}

Import-DotEnvToken

$labels = @(
    @{ Name = "stage-1"; Color = "0E8A16"; Description = "Stage 1 MVP validation work" },
    @{ Name = "stage-2"; Color = "1D76DB"; Description = "Stage 2 scaling and quality work" },
    @{ Name = "stage-3"; Color = "5319E7"; Description = "Stage 3 automation work" },
    @{ Name = "cli"; Color = "C2E0C6"; Description = "Command line workflow" },
    @{ Name = "mvp"; Color = "BFDADC"; Description = "Minimum viable product" },
    @{ Name = "cost"; Color = "FBCA04"; Description = "Cost tracking and optimization" },
    @{ Name = "notebooklm"; Color = "D4C5F9"; Description = "NotebookLM export support" },
    @{ Name = "config"; Color = "F9D0C4"; Description = "Configuration changes" },
    @{ Name = "prompt"; Color = "C5DEF5"; Description = "Prompt design and management" },
    @{ Name = "evaluation"; Color = "BFD4F2"; Description = "Quality and model evaluation" },
    @{ Name = "model"; Color = "D93F0B"; Description = "AI model selection" },
    @{ Name = "logging"; Color = "006B75"; Description = "Logging and diagnostics" },
    @{ Name = "automation"; Color = "5319E7"; Description = "Scheduled or unattended execution" },
    @{ Name = "windows"; Color = "0075CA"; Description = "Windows-specific workflow" },
    @{ Name = "email"; Color = "E99695"; Description = "Email delivery" },
    @{ Name = "docs"; Color = "0075CA"; Description = "Documentation" }
)

foreach ($label in $labels) {
    Ensure-Label -Name $label.Name -Color $label.Color -Description $label.Description
}

$issues = @(Read-IssuesFromStatus -Path $StatusPath)
for ($index = 0; $index -lt $issues.Count; $index++) {
    $issue = $issues[$index]
    if ($StartIssueNumber -gt 0) {
        Set-ProjectIssueLabels -IssueNumber ($StartIssueNumber + $index) -Labels $issue.Labels
    }
    else {
        New-ProjectIssue -Title $issue.Title -Labels $issue.Labels -Body $issue.Body
    }
}

Write-Host "Processed $($issues.Count) issue(s) for $Owner/$Repo."
