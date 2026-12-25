# Claude Code

Use only the current Claude Code session. Run the checker with `--provider claude` from a Claude Code Bash tool that supplies `CLAUDE_CODE_SESSION_ID`. If unavailable, follow unknown policy. Never search other sessions for data.

## Desktop app fallback

The desktop app may not run the status line, which leaves `claude_snapshot_missing`. If the session has the app's `get_usage` tool (`mcp__ccd_session_mgmt__get_usage`), call it, save its JSON response unchanged to a new private temporary file, and run:

```sh
python3 <skill>/scripts/quota_check.py --provider claude --app-usage <file>
```

Call the tool anew for each gate. The checker treats the file's modification time as the observation time and rejects files aged 300 seconds or more, so never rewrite or touch an old response. Only the "5-hour limit" and "Weekly · all models" windows are evaluated. Other windows, such as per-model weekly limits, are reported as `other_windows_present_not_evaluated`; read them in the response and apply the stricter policy yourself. The best status remains conservative. Never construct or edit the numbers by hand.

## Optional setup by the user

For a personal skill installation, the following entry in `~/.claude/settings.json` connects the [Claude Code status line](https://code.claude.com/docs/en/statusline). Merge only if desired. This replaces the visible status line. Preserve your previous configuration and restore it to disable the integration. Never install or modify settings automatically.

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 \"$HOME/.claude/skills/quota-guard/scripts/claude_status.py\""
  }
}
```

The command consumes JSON on stdin. It writes only numeric percentages, reset times and local observation time to a private file under `~/.quota-guard/claude/`, named by a hash of the session ID. Files remain until removed by the user. Missing limits on a valid session update replace the previous reading. The checker rejects future timestamps and samples aged 300 seconds or more. An update records when the status line ran. Upstream values can be older. After an account change, start a new session.

Claude Code can omit limits depending on plan, client and session state. Never send a model request to populate them. Both five-hour and seven-day windows are required for a complete reading. A reported spend cap can lower the result. The account and ordinary usage permission cannot be verified here, so the best status is conservative. Production preflight is always disabled.
