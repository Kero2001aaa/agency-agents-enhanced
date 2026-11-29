#!/usr/bin/env python3
"""Verify that the pinned upstream source files have not been modified."""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / "SOURCE_PINNED.json"
MANIFEST = ROOT / "source-integrity.sha256"

def main() -> int:
    try:
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        rows = [line.rstrip("\n") for line in MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read source pin or manifest: {exc}", file=sys.stderr)
        return 2
    failures: list[str] = []
    total_bytes = 0
    for row in rows:
        try:
            digest, size_text, rel = row.split(maxsplit=2)
            expected_size = int(size_text.strip())
        except ValueError:
            failures.append(f"malformed manifest row: {row}")
            continue
        path = (ROOT / rel).resolve()
        if ROOT not in path.parents or not path.is_file():
            failures.append(f"missing or unsafe source path: {rel}")
            continue
        data = path.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        total_bytes += len(data)
        if len(data) != expected_size or actual != digest:
            failures.append(f"modified source file: {rel}")
    if len(rows) != pin.get("source_file_count"):
        failures.append(f"manifest has {len(rows)} files; pin expects {pin.get('source_file_count')}")
    if total_bytes != pin.get("source_uncompressed_bytes"):
        failures.append(f"source bytes total {total_bytes}; pin expects {pin.get('source_uncompressed_bytes')}")
    if failures:
        for item in failures[:50]:
            print(f"FAIL: {item}", file=sys.stderr)
        print(f"FAILED: {len(failures)} integrity issue(s)", file=sys.stderr)
        return 1
    print(f"PASS: {len(rows)} pinned upstream files; {total_bytes:,} bytes; SHA-256 verified")
    print(f"Source commit: {pin['commit']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
