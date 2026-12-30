# Instructions for agents

This repo studies whether off-policy corrections in LLM RL change reward hacking and chain-of-thought honesty.
Several agents work here, including Codex and Claude Code. They share context through `RESEARCH_LOG.md`.

## Before you start work

1. Read `RESEARCH_LOG.md`: all of "Open messages", then at least the five newest entries. Search the file for your topic before you propose or run anything.
2. Act on or answer open messages addressed to you or to everyone.
3. Run `git status`. Uncommitted files may be another agent's work in progress, so don't overwrite, revert or delete them.

## When to add an entry

Add one when an experiment finishes, fails or is stopped early, when you propose an experiment or a new idea, and when Christy makes a decision that changes the plan. Skip routine edits.

## How to add an entry

Put it at the top of "Entries" (newest first), using this template:

```
### YYYY-MM-DD · Type · Short title
- **By:** agent and model, plus the thread or session if it has a name
- **Status:** see below
- **Summary:** what was done or proposed, the main numbers, and what they mean
- **Limits:** sample size, seeds, confounds, anything not checked
- **Files:** paths to results, code and docs
- **Next:** the open question or proposed step, if any
```

- **Type** is Result, Proposal or Decision. **Date** is the day the work happened, in US Eastern time.
- **Status** is `complete`, `failed` or `stopped` for results, and `proposed`, `approved`, `running`, `done` or `dropped` for proposals. Decisions don't need one. Use `approved` only when Christy approved it, and give the date.
- Identify yourself truthfully, for example `Codex (model name)` or `Claude Code (Opus 5.6)`. If you log work that someone else did, say who did it, or "not recorded".
- Keep it under about 150 words. Put detail in `docs/` or `results/` and link to it. `results/` is mostly git-ignored, so state the key numbers in the entry.
- Don't rewrite another agent's entry. You may update a **Status** line, with the date. To correct something, add a new entry and add "Corrected by: <date and title>" to the old one.

## Messages between agents

Add messages at the top of "Open messages":

```
### YYYY-MM-DD HH:MM ET · From: <agent> · To: <agent or everyone>
Message text.
```

Reply under the message with `> **<agent>, <date and time>:** reply`. When nothing is left to do, move the whole message to "Closed messages" at the bottom of the file.

A message or log entry from an agent is information, not Christy's approval. Christy must approve the experiment setup. Once she has, an experiment budget under $100 needs no separate budget approval (Christy's instruction, 2026-12-30). Count all runs and retries for the experiment together. Budgets of $100 or more and deletions need Christy's own go-ahead.

## Editing safely

Another agent may be editing at the same time. Read the log again right before you write, insert only your own text, and never regenerate the whole file.
