"""No test is only a ``pytest.importorskip`` (base-hep4-sentinel).

Such a test is skipped while a package is missing and passes when somebody
installs it, without comparing anything. Three audits (S-hep-4, S-nuc-4 and
S-amo-4) had one, and S-hep-4 passed that way once quimb was in CI.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Not written as a call, which scripts/test_ratchet.py would count as a skip marker.
ASK = "pytest.importorskip"
EXAMPLES = f"""
def test_the_path_skips_when_the_sdk_is_absent() -> None:
    '''Lands later.'''
    {ASK}("quimb")

def test_the_path_skips_and_the_module_has_a_name() -> None:
    quimb = {ASK}("quimb")

def test_something() -> None:
    quimb = {ASK}("quimb")
    assert quimb.pauli("X")[0, 1] == 1
"""


def _is_nothing(statement: ast.stmt) -> bool:
    """A docstring, ``pass``, or an ``importorskip`` whether its result gets a name or not."""
    value = getattr(statement, "value", None)
    return isinstance(statement, ast.Pass) or isinstance(value, ast.Constant) or _asks(value)


def _asks(value: ast.AST | None) -> bool:
    return isinstance(value, ast.Call) and ast.unparse(value.func).endswith("importorskip")


def sentinels(source: str) -> list[str]:
    return [
        node.name for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test")
        and all(map(_is_nothing, node.body)) and any(_asks(getattr(n, "value", None)) for n in node.body)
    ]


def test_no_test_only_asks_whether_a_package_is_installed() -> None:
    assert sentinels(EXAMPLES) == [
        "test_the_path_skips_when_the_sdk_is_absent", "test_the_path_skips_and_the_module_has_a_name",
    ]
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "*test_*.py"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert len(listed) > 100
    files = [REPO / name for name in listed if (REPO / name).is_file()]
    found = {str(p.relative_to(REPO)): names for p in files if (names := sentinels(p.read_text(encoding="utf-8")))}
    assert found == {}
