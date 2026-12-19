"""Regression tests for the Hugging Face publication mode (no network)."""
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("value", "dry_run"),
    [(None, True), ("", True), ("0", True), ("false", True),
     ("true", True), ("2", True), ("11", True), ("1 0", True),
     ("1 1", True), ("1", False), (" 1 ", False)],
)
def test_hf_publish_requires_explicit_one(value, dry_run):
    if shutil.which("make") is None:
        pytest.skip("GNU Make is required")
    env = os.environ.copy()
    for key in ("PUBLISH", "MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEOVERRIDES"):
        env.pop(key, None)
    cmd = ["make", "-n", "physics-hf-pr", "RECORDS=records.jsonl", "PY=python3"]
    if value is not None:
        cmd.append(f"PUBLISH={value}")
    result = subprocess.run(cmd, cwd=ROOT, env=env, check=True,
                            capture_output=True, text=True)
    lines = result.stdout.replace("\\\n", " ").splitlines()
    publisher, = [shlex.split(line) for line in lines
                  if line.startswith("python3 physics-dataset-competition/src/physics_ds/publish/hf.py ")]
    assert ("--dry-run" in publisher) is dry_run
