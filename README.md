# Quota Guard

![Quota Guard banner](assets/banner.png)

Plan work around five-hour and weekly usage limits in **Codex** and **Claude Code**. Save a checkpoint before a risky step and resume from verified project state after an interruption.

One portable skill, Python 3.9+ and the standard library. No background service. Quota Guard gives advice. It cannot reserve capacity, guarantee completion, stop other agents or authorize a deployment.

## Try it offline

From the repository root, run either command. Neither needs a login.

```sh
python3 quota-guard/scripts/quota_check.py --provider codex --input examples/quota-fixture.json --parallel-agents 2
python3 quota-guard/scripts/quota_check.py --provider claude --input examples/claude-fixture.json --parallel-agents 2
```

With no account pin set, both examples return **finish_only** (exit 20). The smaller remaining allowance is 18%. Two agents leave a five-point buffer, so the effective amount is **13%**. Finish validation, record progress and defer the next feature. Read the JSON even on a nonzero exit.

## Install one or both clients

Copy the inner `quota-guard/` folder, including scripts and references. Run the desired block from this repository root. These commands skip existing installations. For project-only use, substitute the project's root for `$HOME`. Review code before installing.

### Codex

```sh
mkdir -p "$HOME/.agents/skills"
test ! -e "$HOME/.agents/skills/quota-guard" && cp -R quota-guard "$HOME/.agents/skills/"
```

Start a new session and ask `$quota-guard plan the next refactor and save a checkpoint before editing.` The [optional instruction template](AGENTS.md) can be merged into your existing instructions after review. Keep your existing rules.

The [Codex App Server](https://developers.openai.com/codex/app-server) probe needs a trusted, authenticated local CLI. Run it from a trusted directory. It starts a separate process and reads the CLI account's limits. Confirm that this is the account used for your work. **The original cloud probe returned unknown. Successful live retrieval remains unverified.**

```sh
python3 ~/.agents/skills/quota-guard/scripts/quota_check.py --provider codex
```

Use `--parallel-agents N` only for a known account-wide count including yourself. Repeat `--extra-bucket ID` for confirmed additional limits. Set `QUOTA_GUARD_ACCOUNT_ID` only to an independently verified account ID. Never supply a token. Only a matching live Codex reading with all required signals can qualify for the separate [production checklist](quota-guard/references/production.md). See [protocol and limitations](quota-guard/references/protocol.md).

### Claude Code

```sh
mkdir -p "$HOME/.claude/skills"
test ! -e "$HOME/.claude/skills/quota-guard" && cp -R quota-guard "$HOME/.claude/skills/"
```

Invoke `/quota-guard plan the next refactor and checkpoint the current state`. The skill works with unknown quota by default. For automatic readings, follow the [optional status line setup](quota-guard/references/claude.md). This changes your visible status line and writes a minimal local snapshot per session.

```sh
python3 ~/.claude/skills/quota-guard/scripts/quota_check.py --provider claude
```

In the desktop app, where the status line may not run, the skill can instead [pass the app's usage reading](quota-guard/references/claude.md#desktop-app-fallback) with `--app-usage`.

Run this inside the current Claude Code Bash session. Missing session data, unavailable limits or a snapshot aged five minutes or more yield unknown unless a valid low reading calls for stopping. The best possible Claude status is conservative because the status line cannot verify account identity or ordinary usage permission. Production preflight stays disabled. Live integration remains unverified.

## Interpret the result

| Exit | Status | Effective remaining | Next step |
|---:|---|---|---|
| 0 | normal | ≥ 50% with complete signals | Start one bounded phase |
| 10 | conservative | 25% to below 50%, or limited confidence | Keep changes small and reversible |
| 20 | finish_only | 10% to below 25% | Validate the current increment and hand off |
| 30 | safe_stop | Below 10% or an explicit block | Preserve state and stop new work |
| 40 | unknown | Insufficient reliable data | Use short reversible steps and checkpoint often |

The minimum known allowance includes relevant windows and reported spend caps. The heuristic reserve is five percentage points per additional agent (up to 25), or ten for unknown concurrency. Unresolved Codex buckets, unknown concurrency or missing usage permission prevent normal status. Known low readings take precedence over missing windows. A mismatched account hides percentages. Explicit denial still stops work. Usage can change between samples.

## Save and resume

Use a private persistent directory outside version control. Try this once from the repository root with a new task ID.

```sh
STATE="$HOME/.local/state/quota-guard/checkpoints"
python3 quota-guard/scripts/checkpoint.py --root "$STATE" write demo --expected-revision 0 --file examples/checkpoint.json
python3 quota-guard/scripts/checkpoint.py --root "$STATE" show demo
python3 quota-guard/scripts/checkpoint.py --root "$STATE" list
```

For real work, fill in the [checkpoint fields](quota-guard/references/checkpoints.md) without secrets. Compare the latest revision with the actual branch, diff, tests and running jobs before resuming. Supply the current revision for the next write. Concurrent writes conflict instead of overwriting progress. Use a filesystem that supports hard links. A checkpoint cannot restore lost source files.

## Verification

Run `python3 -m unittest discover -s tests -v`. Tests use simulated RPC, synthetic status line data and temporary files. See [verification scope](TEST-REPORT.md) and [contributing](CONTRIBUTING.md).

## AI Detox Toolkit

Each project works independently. [Productive Burn](https://github.com/JohnYezub/productive-burn) selects useful backlog work. [AI Sabbath](https://github.com/JohnYezub/ai-sabbath) prepares a handoff before a break. [Hard Lock](https://github.com/JohnYezub/hard-lock) adds an optional local CLI gate.

Independent community project. No affiliation with OpenAI or Anthropic.
