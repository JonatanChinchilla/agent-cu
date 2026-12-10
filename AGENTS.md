# Agent skills

This repo is configured for the engineering skills in `~/.pi/agent/skills`
(grilling → to-spec → to-tickets → implement/tdd → code-review).

- Issue tracker: GitHub Issues on `JonatanChinchilla/agent-cu` — see `docs/agents/issue-tracker.md`.
- Triage labels: the five canonical roles — see `docs/agents/triage-labels.md`.
- Domain docs: single context. Glossary in `CONTEXT.md`, decisions in `docs/adr/` — see `docs/agents/domain.md`.

## Domain language

Speak in the project's vocabulary (`CONTEXT.md`): **Session**, **Window**,
**Element**, **Pointer**, **Keyboard**, **Shot**, **Capability**. Do not call
these "helper functions" or "wrappers"; they are the seams of the module.

## Hard constraints (do not regress)

- Wayland/Hyprland only. No X11 assumptions; `xdotool` is never a dependency.
- No root, no daemon: pointer injection uses `/dev/uinput` ACLs, not `ydotool`.
- Every backend is an adapter behind `Session`; tests never touch the real desktop
  unless marked `@pytest.mark.integration`.
- `cu` must degrade, not crash: a missing capability is reported by `cu doctor`
  and the affected command fails with an actionable message.