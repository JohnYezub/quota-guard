# Production safety (mandatory preflight)

No quota reading guarantees continued execution. The skill must not be the only recovery mechanism.

Before mutation:
- Obtain explicit target and change authorization; identify service, release digest, current version, health baseline, timeout and blast radius.
- Require a fresh live `eligible_for_production_preflight: true` from the intended account, explicit account-wide parallel count, and known relevant buckets. This flag is necessary under this policy but is never sufficient to deploy.
- Use an existing, tested autonomous deployment job (CI runner, server-side systemd unit/job, equivalent). It must continue after loss of agent, terminal, SSH, laptop or network connection. A background shell, tmux or nohup alone is not a verified recovery mechanism.
- Verify exclusive lock on the deployment target (across all writers), durable job ID/logs, preflight and postflight checks, bounded timeouts, known-good immutable release, prepared rollback, and any required database backups and tested restore. For irreversible data migrations use a separately approved migration/recovery design (expand/contract where feasible); reverting an image may not revert data.
- Build and validate before cutover. Prefer atomic switch or compatible rolling update. Do not stop healthy production merely to prepare replacement. Verify that the old version can safely coexist where required.
- The independent executor must have explicit success/failure criteria, autonomous safe rollback or operator escalation, and observable final state. Health checks verify the real service, not just container liveness. Never claim rollback succeeded without validation.
- Persist preflight checklist and job/release IDs in a checkpoint before/at submission. If any required capability is absent, stop at preparation and ask for a separate authorized rollout plan.

If the agent disappears, the executor owns deployment completion or recovery. On resume query durable job status, actual version, logs and health independently before deciding on next action. Do not resubmit a possibly-running job. If production cannot be verified, record recovery_required and report the exact uncertainty.

Examples for a Docker Compose VPS: prepare immutable image, verify compose configuration, prevent competing release jobs with a server-side lock, start preconfigured independent job, test service endpoints, restore previous image/config if needed, record terminal status. This package intentionally supplies no generic deploy commands: real rollback/health semantics depend on the project.
