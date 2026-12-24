from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


def test_worksheet_behavior() -> None:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("Node.js is needed to check the worksheet.")
        pytest.skip("Node.js is not installed")
    script = Path(__file__).with_name("ui") / "worksheet.test.mjs"
    done = subprocess.run([node, "--test", str(script)], capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode == 0, done.stdout + done.stderr
