"""Run a snippet of the R5-CAPS tests in a child process with a limit on its CPU time.

The caps promise that sympy ends soon, so what counts is the CPU the child
uses, not the wall time, which a busy machine stretches several times over. The
kernel stops the child at the limit (``RLIMIT_CPU``) even inside one long C
call. (Not a test module: test_r5_caps_round3.py and ..._round4.py use it.)
"""

from __future__ import annotations

import resource
import subprocess
import sys

import pytest


def run_child(code: str, source: str, limit: int) -> tuple[str, float]:
    """The output of ``code`` with ``sys.argv[1] = source``, and the CPU seconds
    it took; the test fails if that is more than ``limit``."""
    head = f"import resource\nresource.setrlimit(resource.RLIMIT_CPU, ({limit}, {limit}))\n"
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        out = subprocess.run([sys.executable, "-c", head + code, source], capture_output=True,
                             text=True, timeout=20.0 * limit, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail(f"{source!r} did not finish within {20 * limit} s")
    if out.returncode < 0:
        pytest.fail(f"{source!r} did not finish within {limit} s of CPU: sympy hung")
    assert out.returncode == 0, out.stderr
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return out.stdout, after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
