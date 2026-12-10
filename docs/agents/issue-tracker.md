# Issue tracker

**GitHub Issues** on `JonatanChinchilla/agent-cu`, driven by the `gh` CLI.

- Authenticate as `JonatanChinchilla` (`gh auth status`).
- Create: `gh issue create --title ... --body-file ...`
- Read: `gh issue view <n> --json title,body,labels,comments`
- List ready work: `gh issue list --label ready-for-agent --state open`
- Blocking edges are native GitHub links when they exist; otherwise the ticket body
  carries a `Blocked by: #n, #m` line.

**PRs as a request surface: off.** Only issues are triaged; pull requests are not
pulled into the triage queue.