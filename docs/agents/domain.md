# Domain docs

**Single context.** One `CONTEXT.md` at the repo root plus `docs/adr/`.

## Consumer rules

- Read `CONTEXT.md` before naming anything: interfaces, tests, CLI verbs, commit
  messages. If a term you need is missing, add it to the glossary in the same commit.
- Read every ADR under `docs/adr/` that touches the area you are changing. An ADR is
  binding until a newer ADR supersedes it, and a superseding ADR says so by number.
- Never introduce a second name for a concept that already has one here. "Screenshot"
  is a **Shot**; "window list" is **Windows**; "the tree" is the **Tree**.
- When a decision is hard to reverse and non-obvious, record it. Do not write ADRs for
  reversible details.

## Layout

```
CONTEXT.md          glossary + ubiquitous language
docs/adr/           NNNN-kebab-case-title.md
docs/agents/        issue tracker, triage labels, domain rules (this folder)
```