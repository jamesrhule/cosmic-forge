"""The one way to use a GPL tool: another process, checked, timed and labelled.

The runner here is a stand-in without any GPL code. It uses the repository's own
``gpl-runners/runner_io.py``, so both sides of the protocol are the real ones.
``gpl-runners/healpy`` has the test with a real tool (CI job ``gpl runners``).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from qcompass_core.gpl_runner import (
    RUNNERS_DIR,
    Fallback,
    GplTool,
    GplToolError,
    GplToolMissing,
    run_gpl_tool,
)

RUNNER_IO = Path(__file__).resolve().parents[3] / "gpl-runners" / "runner_io.py"
TOOL = GplTool("stand-in", {"stand-in": "1.0"})

SCRIPT = f"""
import os, subprocess, sys, time
sys.path += [{str(RUNNER_IO.parent)!r}, os.path.dirname(__file__)]
import runner_io

def double(x):
    print("a library's chatter on stdout")
    return 2 * x

def environment():
    return dict(os.environ)

def hang(pid_file):
    child = subprocess.Popen(["sleep", "600"])
    with open(pid_file, "w") as file:
        file.write(str(child.pid))
    time.sleep(600)

def crash():
    sys.stderr.write("out of memory")
    sys.stderr.flush()
    os._exit(3)

def fail():
    raise ValueError("no such model")

def not_a_number():
    return float("nan")

def minimise(points):
    return min(points, key=lambda x: runner_io.call("objective", x=x))

runner_io.serve(
    {{f.__name__: f for f in (double, environment, hang, crash, fail, not_a_number, minimise)}},
    packages=["stand-in"],
)
"""


@pytest.fixture
def runners(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "stand-in"
    (home / ".venv" / "bin").mkdir(parents=True)
    (home / ".venv" / "bin" / "python").symlink_to(sys.executable)
    (home / "stand_in-1.0.dist-info").mkdir()
    (home / "stand_in-1.0.dist-info" / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: stand-in\nVersion: 1.0\n"
    )
    (home / "run.py").write_text(SCRIPT)
    monkeypatch.setenv(RUNNERS_DIR, str(tmp_path))
    return tmp_path


@pytest.mark.usefixtures("runners")
def test_the_answer_says_what_computed_it() -> None:
    answer = run_gpl_tool(TOOL, "double", {"x": 21}, timeout=30)
    assert answer.output == 42
    assert answer.computed_by == "stand-in 1.0 (separate process)"
    assert not answer.is_fallback


@pytest.mark.parametrize("missing", ["variable", "runner", "environment"])
def test_a_missing_tool_is_answered_by_the_labelled_fallback_or_refused(
    runners: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    if missing == "variable":
        monkeypatch.delenv(RUNNERS_DIR)
    elif missing == "runner":
        (runners / "stand-in" / "run.py").unlink()
    else:
        (runners / "stand-in" / ".venv" / "bin" / "python").unlink()
    answer = run_gpl_tool(
        TOOL, "double", {"x": 21}, timeout=30, fallback=Fallback("closed form", lambda: 42)
    )
    assert answer.output == 42 and answer.is_fallback
    assert answer.computed_by.startswith("closed form (without stand-in: ")
    with pytest.raises(GplToolMissing, match="separate process and is missing"):
        run_gpl_tool(TOOL, "double", {"x": 21}, timeout=30)


@pytest.mark.usefixtures("runners")
def test_another_version_is_refused_and_no_fallback_hides_it(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    other = GplTool("stand-in", {"stand-in": "1.1"})
    with pytest.raises(GplToolError, match=r"needs \{'stand-in': '1.1'\}.*'1.0'"):
        run_gpl_tool(
            other, "hang", {"pid_file": str(ran)}, timeout=30, fallback=Fallback("none", list)
        )
    assert not ran.exists(), "the operation started before the versions were compared"


def _assert_it_ends(pid: str) -> None:
    child = Path("/proc") / pid
    deadline = time.monotonic() + 10
    # A killed child nobody has reaped yet still has its entry, as a zombie.
    while child.exists() and "\nState:\tZ" not in (child / "status").read_text():
        assert time.monotonic() < deadline, "the tool's child is still running"
        time.sleep(0.05)


@pytest.mark.usefixtures("runners")
def test_a_tool_out_of_time_is_stopped_with_its_children(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    start = time.monotonic()
    with pytest.raises(GplToolError, match="did not finish within 3 s"):
        run_gpl_tool(TOOL, "hang", {"pid_file": str(pid_file)}, timeout=3)
    assert time.monotonic() - start < 30
    _assert_it_ends(pid_file.read_text())


@pytest.mark.usefixtures("runners")
def test_a_killed_client_leaves_no_tool_behind(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    client = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys; from qcompass_core.gpl_runner import GplTool, run_gpl_tool;"
            "run_gpl_tool(GplTool('stand-in', {'stand-in': '1.0'}), 'hang',"
            " {'pid_file': sys.argv[1]}, timeout=600)",
            str(pid_file),
        ]
    )
    try:
        deadline = time.monotonic() + 60
        while not (pid_file.exists() and pid_file.read_text()):
            assert client.poll() is None and time.monotonic() < deadline, "the tool did not start"
            time.sleep(0.05)
    finally:
        client.send_signal(signal.SIGKILL)
        client.wait()
    _assert_it_ends(pid_file.read_text())


def test_a_relative_runners_directory_works(runners: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(runners.parent)
    monkeypatch.setenv(RUNNERS_DIR, runners.name)
    assert run_gpl_tool(TOOL, "double", {"x": 21}, timeout=30).output == 42


@pytest.mark.parametrize("content", ["#!/no/such/interpreter\n", ""])
def test_an_interpreter_that_cannot_run_is_an_error_with_its_reason(
    runners: Path, content: str
) -> None:
    python = runners / "stand-in" / ".venv" / "bin" / "python"
    python.unlink()
    python.write_text(content)
    python.chmod(0o755)
    with pytest.raises(GplToolError, match=r"(?s)stand-in double: .*Error: .*bin/python"):
        run_gpl_tool(TOOL, "double", {"x": 21}, timeout=30, fallback=Fallback("none", list))


@pytest.mark.usefixtures("runners")
@pytest.mark.parametrize(
    ("operation", "message"),
    [
        ("crash", r"without an answer \(exit code 3\): .*out of memory"),
        ("fail", "ValueError: no such model"),
        ("not_a_number", "ValueError"),
        ("no_such_operation", "KeyError"),
    ],
)
def test_a_failure_is_an_error_with_its_reason(operation: str, message: str) -> None:
    with pytest.raises(GplToolError, match=message):
        run_gpl_tool(TOOL, operation, {}, timeout=30, fallback=Fallback("none", list))


@pytest.mark.usefixtures("runners")
def test_the_tool_may_call_back_only_for_what_the_caller_offers() -> None:
    points = {"points": [-3.0, 1.0, 2.0]}
    answer = run_gpl_tool(
        TOOL, "minimise", points, timeout=30, callbacks={"objective": lambda x: (x - 1.5) ** 2}
    )
    assert answer.output == 1.0
    with pytest.raises(GplToolError, match="called back for 'objective', which it may not"):
        run_gpl_tool(TOOL, "minimise", points, timeout=30)


@pytest.mark.usefixtures("runners")
def test_no_secret_reaches_the_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONQ_API_KEY", "not-a-key")
    seen = run_gpl_tool(TOOL, "environment", {}, timeout=30).output
    assert "IONQ_API_KEY" not in seen and RUNNERS_DIR not in seen
    assert seen["HOME"] == seen["TMPDIR"] != os.environ.get("HOME")
