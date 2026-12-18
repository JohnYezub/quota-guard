# Verification scope

The local Linux container passed all 35 offline Python tests, including standalone installation checks for both clients. Coverage includes synthetic Codex App Server messages, thresholds, account mismatch, explicit denial, unknown buckets, parallel reserves, concurrent checkpoint writes, Claude Code status line ingestion, per-session isolation, expiration and spend limits.

The original package reported 28 passing tests under Python 3.12 on Linux. Its Codex CLI 0.172.0-alpha.2 schema check succeeded, but the live RPC stream closed and the checker returned unknown (40). No live reading was established.

The current changes were checked without a real account. Live provider behavior, real cross-device contention, Windows, GitHub-hosted jobs and production recovery remain unverified. The CI workflow runs offline tests on Linux and macOS.
