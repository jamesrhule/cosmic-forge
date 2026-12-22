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

SENTINEL = '''
def test_the_path_skips_when_the_sdk_is_absent() -> None:
    """Lands later."""
    pytest.importorskip("quimb")
'''


def sentinels(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test"):
            body = [n.value for n in node.body if isinstance(n, ast.Expr)]
            calls = [n for n in body if not isinstance(n, ast.Constant)]
            if len(body) == len(node.body) and calls and all(
                isinstance(n, ast.Call) and ast.unparse(n.func).endswith("importorskip") for n in calls
            ):
                found.append(node.name)
    return found


def test_no_test_only_asks_whether_a_package_is_installed() -> None:
    assert sentinels(SENTINEL) == ["test_the_path_skips_when_the_sdk_is_absent"]
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "*test_*.py"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert len(listed) > 100
    files = [REPO / name for name in listed if (REPO / name).is_file()]
    found = {str(p.relative_to(REPO)): names for p in files if (names := sentinels(p.read_text(encoding="utf-8")))}
    assert found == {}
