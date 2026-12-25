import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "quota-guard" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import claude_status
import quota_check
from test_guard import payload, evaluate


class CodexSafety(unittest.TestCase):
    def test_denied_on_different_account_stops_without_reporting_its_quota(self):
        data = payload()
        data["ordinaryUsageAllowed"] = False
        result = evaluate(data, expected_account="different")
        self.assertEqual(result["status"], "safe_stop")
        self.assertEqual(result["windows"], {})
        self.assertIsNone(result["effective_remaining_percent"])

    def test_unresolved_buckets_prevent_normal(self):
        data = payload()
        data["rateLimitsByLimitId"] = {"codex": data["rateLimits"], "extra": {}}
        self.assertEqual(evaluate(data)["status"], "conservative")

    def test_malformed_map_or_reset_cannot_pass_preflight(self):
        for data in (dict(payload(), rateLimitsByLimitId=True), payload()):
            if "rateLimitsByLimitId" not in data:
                data["rateLimits"]["primary"]["resetsAt"] = "yesterday"
            self.assertEqual(evaluate(data)["status"], "unknown")

    def test_codex_probe_never_launches_claude_inside_claude_code(self):
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="s"), \
                mock.patch.object(sys, "argv", ["q", "--provider", "codex"]), \
                mock.patch.object(quota_check.subprocess, "Popen", side_effect=OSError) as popen, \
                contextlib.redirect_stdout(io.StringIO()):
            quota_check.main()
        self.assertEqual(popen.call_args.args[0][0], "codex")


class ClaudeTests(unittest.TestCase):
    def test_policy(self):
        for limits, status in [
            ({}, "unknown"),
            ({"five_hour": {"used_percentage": 98}}, "safe_stop"),
            ({"five_hour": {"used_percentage": True}}, "unknown"),
            ({"five_hour": {"used_percentage": 25, "resets_at": 900},
              "seven_day": {"used_percentage": 20}}, "unknown"),
        ]:
            with self.subTest(limits=limits):
                result = quota_check.evaluate({"rate_limits": limits}, provider="claude",
                                              now=1000, parallel_agents=1)
                self.assertEqual(result["status"], status)

    def test_snapshot_expires_and_rejects_clock_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot"
            claude_status.save(path, {}, 1000)
            for now in (999, 1300):
                with self.assertRaises(ValueError):
                    claude_status.load(path, now)

    def test_statusline_and_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, HOME=folder, CLAUDE_CODE_SESSION_ID="private-session",
                       QUOTA_GUARD_ACCOUNT_ID="codex-only")
            def run(script, *args, data=None):
                return subprocess.run([sys.executable, str(SCRIPTS / script), *args],
                                      input=json.dumps(data), env=env, text=True,
                                      capture_output=True, timeout=5)

            def check(code, status):
                proc = run("quota_check.py", "--provider", "claude", "--parallel-agents", "1")
                self.assertEqual(proc.returncode, code, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["status"], status)
                self.assertFalse(report["eligible_for_production_preflight"])
                return report

            limits = {"five_hour": {"used_percentage": 20}, "seven_day": {"used_percentage": 40}}
            data = {"session_id": "private-session", "cwd": "private-path", "rate_limits": limits}
            check(40, "unknown")
            proc = run("claude_status.py", data=data)
            self.assertIn("60% left", proc.stdout)
            files = list(Path(folder).rglob("*.json"))
            self.assertEqual(len(files), 1)
            self.assertNotIn("private", files[0].name + files[0].read_text())
            self.assertEqual(check(10, "conservative")["windows"]["claude/weekly"]["remaining_percent"], 60)
            env["CLAUDE_CODE_SESSION_ID"] = "another"
            check(40, "unknown")
            env["CLAUDE_CODE_SESSION_ID"] = "private-session"
            limits["spend_limit"] = {"used_percentage": 87}
            run("claude_status.py", data=data)
            check(20, "finish_only")
            limits.clear()
            run("claude_status.py", data=data)
            check(40, "unknown")


class AppUsageTests(unittest.TestCase):
    def test_saved_app_usage_is_read_and_expires(self):
        # Shape of the desktop app get_usage response.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "usage.json"
            for used, age, status in ((62, 0, "conservative"), (80, 0, "finish_only"),
                                      (62, 600, "unknown")):
                with self.subTest(used=used, age=age):
                    path.write_text(json.dumps({"plan": {"status": "ok", "windows": [
                        {"label": "5-hour limit", "percentUsed": used,
                         "resetsAt": "2099-01-01T00:00:00.000Z"},
                        {"label": "Weekly · all models", "percentUsed": 10,
                         "resetsAt": "2099-01-01T00:00:00.000Z"}]}}), encoding="utf-8")
                    if age:
                        old = path.stat().st_mtime - age
                        os.utime(path, (old, old))
                    proc = subprocess.run(
                        [sys.executable, str(SCRIPTS / "quota_check.py"), "--provider", "claude",
                         "--parallel-agents", "1", "--app-usage", str(path)],
                        capture_output=True, text=True, timeout=5)
                    report = json.loads(proc.stdout)
                    self.assertEqual(report["status"], status, proc.stderr)
                    self.assertEqual(report["source"], "claude-app-usage")


class InstallationTests(unittest.TestCase):
    def test_both_standalone_installations_run_documented_example(self):
        import shutil
        root = SCRIPTS.parents[1]
        for host, provider, fixture in ((".agents", "codex", "quota-fixture.json"),
                                        (".claude", "claude", "claude-fixture.json")):
            with self.subTest(host=host), tempfile.TemporaryDirectory() as home:
                skill = Path(home) / host / "skills" / "quota-guard"
                shutil.copytree(SCRIPTS.parent, skill)
                proc = subprocess.run(
                    [sys.executable, str(skill / "scripts" / "quota_check.py"),
                     "--provider", provider, "--input", str(root / "examples" / fixture),
                     "--parallel-agents", "2"],
                    cwd=home, env={"HOME": home, "PATH": os.defpath},
                    capture_output=True, text=True, timeout=5)
                self.assertEqual(proc.returncode, 20, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["effective_remaining_percent"], 13)
                self.assertFalse(report["eligible_for_production_preflight"])
