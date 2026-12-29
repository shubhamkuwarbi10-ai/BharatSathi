"""Runs the frontend checks from pytest: a syntax check of every frontend module and the Node unit
tests in tests/frontend/ (labels, speech text, listening, the Piper clip, scroll motion, section-tint
contrast, source rules).

The app itself needs no Node. Node is only a test tool here: without it these tests are skipped.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed (only needed for the frontend tests)")


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([NODE, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)


@pytest.mark.parametrize("path", sorted((ROOT / "frontend" / "js").rglob("*.js")), ids=lambda p: p.name)
def test_frontend_module_parses(path):
    result = run("--check", str(path))
    assert result.returncode == 0, result.stderr


def test_frontend_unit_tests_pass():
    result = run("--test", "tests/frontend/")
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
