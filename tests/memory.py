"""Measures how much memory one step needs. The small server has 2 GB for everything."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = """
import resource, sys
from pathlib import Path
{imports}
UNIT = 1e6 if sys.platform == "darwin" else 1e3
def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / UNIT
data = Path(sys.argv[1]).read_bytes()
before = peak()
{action}
print(peak() - before)
"""


def megabytes_needed(photo: Path, imports: str, action: str) -> float:
    """What `action` adds to a fresh Python process at its highest point. `data` holds the photo's bytes."""
    command = [sys.executable, "-c", SCRIPT.format(imports=imports, action=action), str(photo)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode == 0, done.stderr
    return float(done.stdout)
