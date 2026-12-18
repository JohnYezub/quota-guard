"""Claude Code status line. Persist only whitelisted numeric quota fields."""
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

MAX_AGE = 300
LIMITS = {"five_hour": 300, "seven_day": 10080, "spend_limit": None}


def number(value):
    return type(value) in (float, int) and 0 <= value <= 10**15 and math.isfinite(value)


def normalize(data):
    limits = data.get("rate_limits") if isinstance(data, dict) else None
    if not isinstance(limits, dict):
        return {}
    result = {}
    for name in LIMITS:
        if name not in limits:
            continue
        obj = limits[name]
        obj = obj if isinstance(obj, dict) else {}
        used, reset = obj.get("used_percentage"), obj.get("resets_at")
        result[name] = {
            "used_percentage": used if number(used) else None,
            "resets_at": reset if number(reset) else None,
        }
    return result


def snapshot_path(session):
    if not isinstance(session, str) or not session.strip():
        raise ValueError("missing_session")
    key = hashlib.sha256(session.encode()).hexdigest()
    return Path.home() / ".quota-guard" / "claude" / (key + ".json")


def save(path, data, now):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"observed_at": now, "rate_limits": normalize(data)}, stream)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load(path, now):
    with path.open(encoding="utf-8") as stream:
        record = json.loads(stream.read(8192))
    stamp = record.get("observed_at") if isinstance(record, dict) else None
    if not number(stamp) or not 0 <= now - stamp < MAX_AGE:
        raise ValueError("stale_snapshot")
    return record


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(2_000_001))
        if not isinstance(data, dict):
            raise ValueError("invalid_input")
        save(snapshot_path(data.get("session_id")), data, int(time.time()))
        parts = []
        for name, obj in normalize(data).items():
            used = obj["used_percentage"]
            if used is not None:
                parts.append(f"{name} {max(0, 100-used):g}% left")
        print("QG " + (" | ".join(parts) or "unknown"))
    except (OSError, ValueError, RecursionError):
        print("QG unknown")


if __name__ == "__main__":
    main()
