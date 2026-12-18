# Checkpoint contract

Create a unique ID per writer and logical task, e.g. tideapi-release-20261217-a. Use a private durable directory, optionally shared by agents on one machine, e.g. ~/.local/state/codex-quota-guard/checkpoints. It must be writable in the agent's actual environment and survive session termination. In cloud/ephemeral workspaces prefer an approved persistent project-local location or external artifact storage that future agents can access; never claim persistence just because a file exists. Do not commit or upload sensitive records automatically.

Use the following record shape. Every text field must be nonempty. State labels: planned, in_progress, verified, paused, complete, recovery_required. Only use verified/complete with actual evidence. Use recovery_required whenever safety cannot be established. Record exact branch/commit, file names, commands and exit codes where applicable, never secrets.

```json
{
  "state": "planned",
  "objective": "Refactor API serializer",
  "phase": "1: add isolated serializer tests",
  "completed": "Read existing tests; no changes",
  "pending": "Add cases and run suite",
  "changes": "Branch feature/serializer, base HEAD <sha>",
  "validation": "Not yet run; acceptance: serializer tests pass",
  "production_state": "Untouched; local work only",
  "rollback": "Revert own isolated patch if needed; preserve existing user edits",
  "next_steps": "Add tests in tests/test_serializer.py",
  "safe_stop_condition": "No production modifications; working diff and test status recorded"
}
```

Records are append-only numbered JSON files, atomically published with a no-overwrite hard link on the same filesystem. A competing writer gets a conflict. This needs a filesystem with working hard links; do not silently downgrade to unsafe writes. A failed write or power loss may require rereading latest. Directory fsync is performed on POSIX; durability also depends on the filesystem and external storage. Use `list` to see local task states, but these records are not an account-wide agent roster or a deployment lock. No automatic cleanup of active tasks; stale records require manual state reconciliation. A checkpoint can be lost if the execution environment is destroyed; store critical execution evidence on the deployment system or approved remote storage as well.
