#!/usr/bin/env python3
"""Append durable, revision-checked task checkpoints; never touch project files."""
import argparse
import json
import os
import re
import tempfile
import time
from pathlib import Path

STATES = ("planned", "in_progress", "verified", "paused", "complete", "recovery_required")
FIELDS = ("objective", "phase", "completed", "pending", "changes", "validation",
          "production_state", "rollback", "next_steps", "safe_stop_condition")


def task_dir(root, task):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", task):
        raise ValueError("Invalid task ID")
    return root / task


def latest(root, task):
    directory = task_dir(root, task)
    revisions = sorted(directory.glob("[0-9]" * 8 + ".json"))
    if not revisions:
        return None
    with revisions[-1].open(encoding="utf-8") as f:
        return json.load(f)


def append(root, task, expected, data):
    if type(expected) is not int or not 0 <= expected < 99999999:
        raise ValueError("Invalid expected revision")
    if not isinstance(data, dict) or data.get("state") not in STATES:
        raise ValueError("Invalid or missing state")
    if any(not isinstance(data.get(k), str) or not data[k].strip() for k in FIELDS):
        raise ValueError("All checkpoint text fields must be non-empty (use N/A with explanation)")
    if set(data) - (set(FIELDS) | {"state"}):
        raise ValueError("Unexpected fields; use the documented checkpoint schema")
    directory = task_dir(root, task)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    current = latest(root, task)
    actual = current["revision"] if current else 0
    if actual != expected:
        raise ValueError(f"Revision conflict: expected {expected}, found {actual}")
    record = dict(data, task=task, revision=actual + 1, timestamp_unix=int(time.time()))
    # Publish an immutable file with atomic no-overwrite link: concurrent writers
    # at the same revision cannot silently overwrite one another.
    target = directory / f"{actual + 1:08d}.json"
    fd, temp = tempfile.mkstemp(prefix=".pending-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, target)
        except FileExistsError:
            raise ValueError("Concurrent checkpoint conflict; reread latest and reconcile") from None
        if os.name == "posix":
            dfd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
    finally:
        os.unlink(temp)
    return record


def list_tasks(root):
    records = []
    if root.exists():
        for directory in sorted(root.iterdir()):
            if directory.is_dir() and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", directory.name):
                record = latest(root, directory.name)
                if record:
                    records.append({key: record[key] for key in
                                    ("task", "revision", "state", "phase", "timestamp_unix")})
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Trusted persistent private checkpoint directory")
    commands = parser.add_subparsers(dest="command", required=True)
    put = commands.add_parser("write")
    put.add_argument("task")
    put.add_argument("--expected-revision", required=True, type=int)
    put.add_argument("--file", required=True, type=Path)
    get = commands.add_parser("show")
    get.add_argument("task")
    commands.add_parser("list")
    args = parser.parse_args()
    try:
        if args.command == "write":
            with args.file.open(encoding="utf-8") as f:
                output = append(args.root, args.task, args.expected_revision, json.load(f))
        elif args.command == "show":
            output = latest(args.root, args.task)
            if output is None:
                raise ValueError("Checkpoint not found")
        else:
            output = list_tasks(args.root)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
