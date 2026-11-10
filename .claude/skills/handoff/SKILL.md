---
name: handoff
description: Write the prompt the next agent or teammate starts from. Use when asked for a prompt, a handoff or "the next agent", when usage is running out, or when the work moves to another tool (Codex, Cursor, Claude), session or person.
---

## Is a handoff the right move?

At the boundary between two phases, the first yes wins:

1. **Continue** if the next phase needs this one verbatim and the context still has room.
2. **`/clear`** if nothing here matters to what is next.
3. **Handoff** if the work moves: to another tool, another teammate, or a fresh session. This skill.
4. **Subagent** if the task is tight enough to run unattended and report back.
5. **`/compact`** otherwise, with an instruction about what to keep.

## Where

**Inline, in the reply**, so it can be pasted. Never committed to the repo. Work that outlives the
session goes into the PR description, `docs/logs/` or `docs/team/action-tracker.md`, not the
handoff.

## The prompt

Plain prose and short lists, no XML scaffolding. Point to files and PRs instead of copying them.

```md
# <Slice>: <the next piece>

## Goal
<what done looks like, in one or two sentences, and the commands that prove it>

## Where things stand
- Branch: <name>; PR: <link or "none yet">
- Committed: <short hashes and one line each>
- Uncommitted: <paths>
- Decided: <D-0xx rows and architecture / eval-plan sections that settle the design>

## Next
1. <step> → verify: <command>
2. …

## Read first
AGENTS.md, then <the package README, the skills to load by path, the files>.
```

Redact every secret and personal datum. Leave out what the next agent can read from git or the
docs.
