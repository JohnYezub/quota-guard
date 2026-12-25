---
name: quota-guard
description: Plan interruption-safe Codex and Claude Code work using five-hour and weekly quota signals, small verified phases, parallel-agent coordination and durable recovery checkpoints. Use for multi-stage implementation, refactoring, migrations, deployment, production operations, long-running tasks, low or unknown quota, or resuming interrupted work.
---

# Quota Guard

Use the bundled scripts relative to this skill directory with Python 3.9+. Do not install dependencies or alter account settings. Skip probes for trivial read-only tasks. This is an advisory guard, not a hard runtime quota reservation.

## Start and gate each phase

1. Read project instructions, identify scope and existing changes, and distinguish read-only, reversible mutation and production-critical phases.
2. Choose a trusted persistent private checkpoint directory (outside the tracked source tree if possible) and a unique stable task ID. Check for existing checkpoints and confirm the current working tree/branch or deployment target. Avoid storing secrets, tokens, personal data or raw auth/usage responses.
3. Choose the provider from the current host. In Codex run `python3 <skill>/scripts/quota_check.py --provider codex`. In Claude Code use `python3 <skill>/scripts/quota_check.py --provider claude` with the optional [status line](references/claude.md); in the desktop app without a snapshot, use the [app usage fallback](references/claude.md#desktop-app-fallback). Never substitute one account or provider for another. If the host is unclear, use unknown. Check at task start, before each material phase/delegation or production preflight, and after a quota warning. Where the account-wide count is genuinely known, pass `--parallel-agents N` (including self). For Codex only, include known relevant model buckets via `--extra-bucket ID`. Do not repeatedly poll or wait for resets inside an interactive task. Read JSON even when exit is nonzero.
4. Follow the most restrictive status. Counts and buffers are heuristics; other devices and tasks may consume quota between probes. The parent coordinates delegated work, assigns disjoint write scopes, and stops launching new agents when not normal; every agent uses the same policy.
5. For every phase record objective, acceptance checks, safe boundary, recovery plan and next action before mutating. Keep each phase independently useful and small enough to verify promptly. Never use a quota cutoff as an excuse to skip required validation.

## Interpret status

Use the checker's status. For orientation, subtract five percentage points per additional agent (maximum 25), or ten if concurrency is unknown, from the smallest reported allowance. Below 10% means safe_stop, below 25% finish_only, below 50% conservative. Missing signals can restrict work further. Never upgrade a status by hand. Claude Code cannot exceed conservative or qualify for production preflight. Unknown quota also forbids new delegation.

- `normal`: work one bounded phase at a time; refresh before a material transition.
- `conservative`: small reversible changes only, no new parallel work or production mutation.
- `finish_only`: no new features or phases; complete minimal validation of the ongoing increment or revert only own changes when safe; record handoff.
- `safe_stop`: stop new work; make only necessary, authorized safe-state/recovery actions; persist state and return.
- `unknown`: do not claim remaining capacity. Short reversible phases, checkpoint often; no production mutation or new parallel work. If known usage is already low, obey the stricter stop signal.
- Offline fixture output is never live evidence. If a probe fails, use unknown policy, not repeated retries or a guessed number.
- If the user requests continuing despite low quota, explain the risk; do not bypass production safeguards or use paid credits automatically.

## Persistent checkpoint workflow

Use `checkpoint.py --root <dir> show <task>` or `list` to inspect. Write a JSON record matching [checkpoint schema](references/checkpoints.md), then run:
`python3 <skill>/scripts/checkpoint.py --root <dir> write <task> --expected-revision <n> --file <record.json>`
Use revision 0 for a new task. An append conflict requires rereading and reconciling; never overwrite another writer. Make progress durable before returning to a long operation, not only at the end. If persistence fails, do not start a risky phase. The checkpoint is a record, not a backup or a proof of actual health.

## Production

Read [production safety](references/production.md) before any production mutation. Require explicit authorization, fresh live eligibility, an independently verified autonomous executor and recovery path. No direct sequence of agent-dependent SSH stop/build/start commands. If any precondition is absent, prepare and validate offline only, then hand off. If already in flight, use independent job status and recovery procedures; do not start a second job or terminate a live job blindly.

## Resume

Read latest checkpoint, inspect the actual diff, tests, job status and health, re-probe quota, and reconcile any uncertainty before resuming. Do not assume the recorded phase completed. Report verified accomplishments, unresolved risks, checkpoint ID/revision and exact next safe step.
