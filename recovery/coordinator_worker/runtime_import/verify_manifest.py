#!/usr/bin/env python3
"""Verify an extracted PKE runtime tree against the archived per-file SHA-256 manifest."""
from __future__ import annotations

import argparse
import hashlib
import stat
import sys
from pathlib import Path


MANIFEST = Path(__file__).with_name("PKE_RUNTIME_SHA256SUMS.txt")
EXPECTED_FILES = 72


def verify(root: Path, manifest: Path = MANIFEST) -> tuple[int, list[str]]:
    root = root.resolve(strict=True)
    failures: list[str] = []
    checked = 0
    seen: set[str] = set()
    for number, raw in enumerate(manifest.read_text(encoding="utf-8").splitlines(), 1):
        if not raw:
            continue
        try:
            expected, relative = raw.split("  ", 1)
        except ValueError:
            failures.append(f"line {number}: malformed manifest record")
            continue
        rel = Path(relative)
        if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
            failures.append(f"line {number}: invalid SHA-256")
            continue
        if rel.is_absolute() or ".." in rel.parts:
            failures.append(f"line {number}: unsafe relative path")
            continue
        if relative in seen:
            failures.append(f"line {number}: duplicate path")
            continue
        seen.add(relative)
        target = root
        unsafe_parent = False
        for component in rel.parts[:-1]:
            target = target / component
            if target.is_symlink():
                unsafe_parent = True
                break
        target = target / rel.name
        try:
            if unsafe_parent or target.is_symlink() or not stat.S_ISREG(target.lstat().st_mode):
                failures.append(f"{relative}: missing, non-regular, or symlinked")
                continue
            resolved = target.resolve(strict=True)
            if root not in resolved.parents:
                failures.append(f"{relative}: path escapes extracted root")
                continue
            actual = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError as exc:
            failures.append(f"{relative}: {type(exc).__name__}")
            continue
        checked += 1
        if actual != expected:
            failures.append(f"{relative}: SHA-256 mismatch")
    if len(seen) != EXPECTED_FILES:
        failures.append(f"manifest entries: expected {EXPECTED_FILES}, found {len(seen)}")
    if checked != EXPECTED_FILES:
        failures.append(f"manifest coverage: expected {EXPECTED_FILES}, checked {checked}")
    return checked, failures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("extracted_root", type=Path,
                        help="path to the extracted PKE_PROCESS_BOUNDARY directory")
    args = parser.parse_args(argv)
    try:
        checked, failures = verify(args.extracted_root)
    except (OSError, UnicodeError) as exc:
        print(f"manifest verification failed: {type(exc).__name__}", file=sys.stderr)
        return 2
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        print(f"FAILED: {checked} files checked; {len(failures)} issue(s)", file=sys.stderr)
        return 1
    print(f"PASS: {checked} archived runtime files match SHA-256 manifest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
