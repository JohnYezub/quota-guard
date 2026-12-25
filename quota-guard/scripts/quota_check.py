#!/usr/bin/env python3
"""Read Codex App Server or local Claude Code status line quota. No model turns, resets, or purchases."""
import argparse
import claude_status
import json
import math
import os
import queue
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

DURATIONS = {300: "five_hour", 10080: "weekly"}
APP_WINDOWS = {"5-hour limit": "five_hour", "Weekly · all models": "seven_day"}
EXIT = {"normal": 0, "conservative": 10, "finish_only": 20, "safe_stop": 30, "unknown": 40}


class ProbeError(Exception):
    pass


def read_rpc(binary, timeout):
    """Use a dedicated stdio process; never attach to or terminate the user's agent."""
    proc = subprocess.Popen([binary, "app-server", "--listen", "stdio://"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    messages = queue.Queue(maxsize=128)
    stopped = threading.Event()

    def reader():
        try:
            while not stopped.is_set():
                # Limit individual messages; never log raw account responses.
                line = proc.stdout.readline(2_000_001)
                if not line or len(line) > 2_000_000:
                    break
                messages.put(json.loads(line), timeout=1)
        except (ValueError, UnicodeError, OSError, queue.Full):
            pass
        finally:
            try:
                messages.put(None, timeout=1)
            except queue.Full:
                pass

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    deadline = time.monotonic() + timeout

    def send(message):
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()

    def wait_for(request_id):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProbeError("rpc_timeout")
            try:
                msg = messages.get(timeout=remaining)
            except queue.Empty:
                raise ProbeError("rpc_timeout") from None
            if msg is None:
                raise ProbeError("rpc_stream_closed")
            if not isinstance(msg, dict):
                continue
            if msg.get("id") == request_id and "method" not in msg:
                if "error" in msg or not isinstance(msg.get("result"), dict):
                    raise ProbeError("rpc_failed")
                return msg["result"]

    try:
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "quota_guard", "version": "1.0.0"}}})
        wait_for(1)
        send({"method": "initialized", "params": {}})
        send({"id": 2, "method": "account/rateLimits/read"})
        return wait_for(2)
    finally:
        stopped.set()
        try:
            proc.stdin.close()
        except OSError:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        thread.join(timeout=2)
        if not thread.is_alive():
            proc.stdout.close()


def read_app_usage(path, now):
    """Convert a saved Claude desktop app get_usage response. File age is its observation time."""
    observed = path.stat().st_mtime
    if not 0 <= now - observed < claude_status.MAX_AGE:
        raise ProbeError("claude_app_usage_stale")
    with path.open(encoding="utf-8") as stream:
        data = json.loads(stream.read(65536))
    plan = data.get("plan", data) if isinstance(data, dict) else None
    if not isinstance(plan, dict) or plan.get("status") != "ok" or not isinstance(plan.get("windows"), list):
        raise ProbeError("claude_app_usage_unavailable")
    limits, other = {}, False
    for window in plan["windows"]:
        label = window.get("label") if isinstance(window, dict) else None
        name = APP_WINDOWS.get(label) if isinstance(label, str) else None
        if name is None:
            other = True
            continue
        try:
            reset = datetime.fromisoformat(window["resetsAt"].replace("Z", "+00:00")).timestamp()
        except (KeyError, AttributeError, ValueError):
            reset = None
        limits[name] = {"used_percentage": window.get("percentUsed"), "resets_at": reset}
    return {"observed_at": int(observed), "rate_limits": limits}, other


def is_num(value):
    return type(value) in (int, float) and abs(value) <= 10**15 and math.isfinite(value)


def evaluate(result, *, now=None, parallel_agents=None, expected_account=None,
             live=True, extra_buckets=(), provider="codex"):
    claude = provider == "claude"
    now = time.time() if now is None else now
    reasons, windows = [], {}
    blocked, incomplete = False, False
    all_remaining = []
    if not isinstance(result, dict):
        result = {}
    if claude:
        limits = claude_status.normalize(result)
        bucket = {}
        for key, name in (("primary", "five_hour"), ("secondary", "seven_day")):
            if name in limits:
                bucket[key] = {"usedPercent": limits[name]["used_percentage"],
                               "windowDurationMins": claude_status.LIMITS[name],
                               "resetsAt": limits[name]["resets_at"]}
        if "spend_limit" in limits:
            spend = limits["spend_limit"]
            used = spend["used_percentage"]
            if used is not None:
                all_remaining.append(max(0, 100 - used))
            if used is None or (spend["resets_at"] is not None and spend["resets_at"] <= now):
                incomplete = True
                reasons.append("spend_limit_unknown_or_expired")
        result = {"rateLimits": bucket}
        reasons.append("claude_account_unverified")
    ordinary = result.get("ordinaryUsageAllowed")
    if ordinary is False:
        blocked = True
        reasons.append("ordinary_usage_denied")
    elif ordinary is not True:
        reasons.append("ordinary_usage_permission_unavailable")
    account_match = expected_account is None or result.get("accountId") == expected_account
    if not account_match:
        incomplete = True
        reasons.append("account_mismatch_or_unavailable")
    buckets = result.get("rateLimitsByLimitId")
    legacy = result.get("rateLimits")
    chosen = {}
    if buckets is not None and not isinstance(buckets, dict):
        incomplete = True
        reasons.append("invalid_bucket_map")
    if isinstance(buckets, dict) and buckets:
        # The named mapping is authoritative; do not double-count legacy alias.
        chosen = {"codex": buckets.get("codex")}
        for name in extra_buckets:
            chosen[name] = buckets.get(name)
        # Other metered buckets cannot confidently be assigned to the current model.
        if set(buckets) - set(chosen):
            reasons.append("other_buckets_present_not_evaluated")
    else:
        if isinstance(legacy, dict) and legacy.get("limitId") in (None, "codex"):
            chosen["codex"] = legacy
        for name in extra_buckets:
            if name != "codex":
                chosen[name] = None
    if not chosen:
        incomplete = True
        reasons.append("codex_bucket_missing")
    for name, bucket in chosen.items():
        if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, name):
            incomplete = True
            reasons.append("requested_bucket_missing_or_conflicting")
            continue
        if bucket.get("rateLimitReachedType") is not None or bucket.get("spendControlReached") is True:
            blocked = True
            reasons.append("server_limit_indicator")
        individual = bucket.get("individualLimit")
        if individual is not None and not isinstance(individual, dict):
            incomplete = True
            reasons.append("individual_limit_unknown")
        if isinstance(individual, dict) and individual.get("limit") != "unlimited":
            val = individual.get("remainingPercent")
            if is_num(val) and 0 <= val <= 100:
                all_remaining.append(val)
            else:
                incomplete = True
                reasons.append("individual_limit_unknown")
        found = set()
        for key in ("primary", "secondary"):
            window = bucket.get(key)
            if window is None:
                continue
            if not isinstance(window, dict):
                incomplete = True
                continue
            used, duration, reset = (window.get(k) for k in
                                      ("usedPercent", "windowDurationMins", "resetsAt"))
            if not is_num(used) or used < 0 or not is_num(duration) or duration <= 0:
                incomplete = True
                reasons.append("invalid_window")
                continue
            remaining = max(0, 100 - used)
            all_remaining.append(remaining)
            label = DURATIONS.get(duration, f"window_{duration:g}m")
            if label in found:
                incomplete = True
                reasons.append("duplicate_window_duration")
            found.add(label)
            if reset is not None and not is_num(reset):
                incomplete = True
                reasons.append("invalid_reset")
            prefix = "claude" if claude else name
            windows[f"{prefix}/{label}"] = {
                "remaining_percent": remaining, "duration_minutes": duration,
                "resets_at_unix": reset if is_num(reset) else None}
            if is_num(reset) and reset <= now:
                incomplete = True
                reasons.append("reset_timestamp_elapsed_refresh_required")
        if name == "codex" and not {"five_hour", "weekly"} <= found:
            incomplete = True
            reasons.append("five_hour_or_weekly_missing")
        if not found:
            incomplete = True
    minimum = min(all_remaining) if all_remaining else None
    # An unknown count never makes a new large phase safe. Known parallelism adds
    # heuristic safety margin, not a reservation or a token forecast.
    margin = min(25, 5 * (parallel_agents - 1)) if parallel_agents else 10
    effective = max(0, minimum - margin) if minimum is not None else None
    if not account_match:
        windows, minimum, effective = {}, None, None
    if blocked:
        status = "safe_stop"
    elif not account_match:
        status = "unknown"
    elif effective is not None and effective < 10:
        status = "safe_stop"
    elif effective is not None and effective < 25:
        status = "finish_only"
    elif incomplete or minimum is None:
        status = "unknown"
    elif (effective < 50 or parallel_agents is None or ordinary is not True
          or "other_buckets_present_not_evaluated" in reasons):
        status = "conservative"
    else:
        status = "normal"
    if parallel_agents is None:
        reasons.append("parallel_agent_count_unknown")
    if not live:
        reasons.append("offline_fixture_not_authoritative")
    # Merely eligible for separate production safety preflight, never deploy permission.
    production = (live and status == "normal" and ordinary is True and
                  expected_account is not None and account_match and
                  parallel_agents is not None and
                  "other_buckets_present_not_evaluated" not in reasons)
    return {"provider": provider, "status": status, "observed_at_unix": int(now),
            "source": "offline-fixture" if not live else ("claude-statusline" if claude else "app-server"),
            "windows": windows, "minimum_remaining_percent": minimum,
            "parallel_agents_including_self": parallel_agents,
            "parallel_margin_percent": margin, "effective_remaining_percent": effective,
            "ordinary_usage_allowed": ordinary if type(ordinary) is bool else None,
            "account_pin_verified": expected_account is not None and account_match,
            "eligible_for_production_preflight": production,
            "reasons": sorted(set(reasons))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("codex", "claude"), default="claude" if os.getenv("CLAUDE_CODE_SESSION_ID") else "codex")
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument("--timeout", type=float, default=12)
    parser.add_argument("--parallel-agents", type=int, help="Account-wide active agents including self; omit if unknown")
    parser.add_argument("--extra-bucket", action="append", default=[])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, help="Offline Codex response or Claude status line JSON")
    source.add_argument("--app-usage", type=Path,
                        help="Claude only: freshly saved desktop app get_usage JSON")
    args = parser.parse_args()
    if not 0 < args.timeout <= 120 or (args.parallel_agents is not None and args.parallel_agents < 1):
        parser.error("timeout must be 0–120 seconds and agent count >=1")
    claude = args.provider == "claude"
    if claude and args.extra_bucket:
        parser.error("--extra-bucket applies only to Codex")
    if args.app_usage and not claude:
        parser.error("--app-usage applies only to Claude")
    options = dict(provider=args.provider, parallel_agents=args.parallel_agents,
                   live=not args.input, extra_buckets=args.extra_bucket,
                   expected_account=None if claude else os.getenv("QUOTA_GUARD_ACCOUNT_ID") or None)
    other_windows = False
    try:
        if args.app_usage:
            result, other_windows = read_app_usage(args.app_usage, time.time())
        elif args.input:
            with args.input.open(encoding="utf-8") as file:
                payload = json.load(file)
            result = payload.get("result", payload) if isinstance(payload, dict) else payload
        elif claude:
            session = os.getenv("CLAUDE_CODE_SESSION_ID")
            if not session:
                raise ProbeError("claude_session_missing")
            try:
                result = claude_status.load(claude_status.snapshot_path(session), time.time())
            except FileNotFoundError:
                raise ProbeError("claude_snapshot_missing") from None
            except ValueError:
                raise ProbeError("claude_snapshot_stale_or_invalid") from None
        else:
            result = read_rpc(args.codex_bin, args.timeout)
        report = evaluate(result, **options)
        if claude and not args.input:
            report["observed_at_unix"] = result["observed_at"]
        if other_windows:
            report["reasons"].append("other_windows_present_not_evaluated")
    except (ProbeError, OSError, ValueError, RecursionError, subprocess.SubprocessError) as exc:
        report = evaluate({}, **options)
        report["reasons"].append(str(exc) if isinstance(exc, ProbeError) else type(exc).__name__)
    if args.app_usage:
        report["source"] = "claude-app-usage"
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return EXIT[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
