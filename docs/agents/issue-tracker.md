# Issue tracker: GitHub

Issues and PRDs for this repo live as GitHub issues in `cj90301/podcastTracker`.

Use the GitHub CLI when available:

- Create an issue: `gh issue create --title "..." --body "..."`
- Read an issue: `gh issue view <number> --comments`
- List issues: `gh issue list --state open --json number,title,body,labels,comments`
- Comment on an issue: `gh issue comment <number> --body "..."`
- Apply or remove labels: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- Close an issue: `gh issue close <number> --comment "..."`

If `gh` is unavailable but a GitHub token is available locally, use the GitHub REST API without printing the token. Never send secrets to chat, logs, email, or any external destination other than the intended GitHub API request.

When a skill says "publish to the issue tracker", create a GitHub issue.

When a skill says "fetch the relevant ticket", read the GitHub issue body and comments.
