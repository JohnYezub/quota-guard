# Codex telemetry

Reviewed 2026-12-17:
- Official App Server docs: https://developers.openai.com/codex/app-server
- Rust account response and window types: https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/src/protocol/v2/account.rs
- Generated response schema: https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/schema/typescript/v2/GetAccountRateLimitsResponse.ts
- Upstream tests: https://github.com/openai/codex/blob/main/codex-rs/app-server/tests/suite/v2/rate_limits.rs
- Global instructions: https://developers.openai.com/codex/guides/agents-md
- Skill discovery: https://developers.openai.com/codex/skills

A separate stdio App Server connection sends initialize, initialized, then account/rateLimits/read. No thread, turn, login, token scraping, reset, purchase, or private HTTP API is used. The official CLI manages its own existing authentication; launching it can load its normal configuration and perform normal auth refresh. No account identifiers/raw responses are printed. Use a trusted installed CLI and configuration.

The multi-bucket view is preferred, with legacy fallback. Identify five-hour and weekly windows by 300 and 10080 minutes, not their primary/secondary positions. Read usedPercent, subtract from 100 (clamp overage), preserve resetsAt as Unix seconds. The Rust implementation rounds usage to whole percentages; exact token count and future consumption are not available. Reset clocks never increase reported remaining usage. The newest schema exposes ordinaryUsageAllowed; false blocks even if numeric quota appears high. Null/missing is not evidence of recovery. Explicit backend reached/spend-control signals take precedence. Legacy clients without the flag remain conservative and cannot pass production preflight.

The script checks codex plus explicitly supplied extra buckets; other buckets are reported as unresolved and limit work to conservative or stricter. Explicit denial stops work even on account mismatch. A mismatch hides numeric quota. If codex is absent, data incomplete, account pin mismatched, or a reset timestamp already elapsed, use conservative/unknown or stricter known-low policy. There is no assumption that a model uses a particular additional bucket. The script does not read or infer which credentials the running parent agent uses. Supply QUOTA_GUARD_ACCOUNT_ID only from independently trusted active-account information; omission means account identity is not pinned and production is ineligible. Never share credentials or paste tokens.

The App Server may not be available in ChatGPT cloud sandboxes, API-key-only sessions, or older Codex distributions. A fresh read from the local CLI is a point snapshot for its authenticated account, not a reservation or a guarantee of global consistency. The reader probes only at phase boundaries and exits; it does not subscribe to notifications or control external agents. On error it produces unknown rather than scraping undocumented endpoints.
