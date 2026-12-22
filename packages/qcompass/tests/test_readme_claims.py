"""r2-capabilities-17: the PyPI page calls no domain delivered before its verdict.

At 9f0c97e the README, which is the package's PyPI description, listed all
eight domains under "DELIVERED domains (Phase-3 verdict cut)", and the
one-line summary said "DELIVERED qfull-* plugins". The verdict pipeline marks
none of them DELIVERED (PLAN R18).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from qcompass_bench import run_verdict

PACKAGE = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((PACKAGE / "pyproject.toml").read_text(encoding="utf-8"))["project"]
README = (PACKAGE / PROJECT["readme"]).read_text(encoding="utf-8")


def _included() -> dict[str, str]:
    """domain -> its line in the "Included domains" section."""
    section = README.split("## Included domains", 1)[1].split("\n## ", 1)[0]
    return {m[1]: m[0] for m in re.finditer(r"^- `([\w.]+)`.*$", section, re.MULTILINE)}


def test_no_domain_is_called_delivered_before_its_verdict() -> None:
    delivered = {v.domain for v in run_verdict().by_status("DELIVERED")}
    if not delivered:
        assert "DELIVERED" not in PROJECT["description"]
        for heading in re.findall(r"^#+ .*$", README, re.MULTILINE):
            assert "deliver" not in heading.lower(), heading
    for domain, line in _included().items():
        if domain not in delivered:
            assert "verdict pending" in line and "deliver" not in line.lower(), line


def test_the_included_domains_are_the_ones_the_package_installs() -> None:
    plugins = {re.split(r"[<>=~]", d)[0] for d in PROJECT["dependencies"] if d.startswith("qfull-")}
    assert len(plugins) == 7
    assert {f"qfull-{domain}" for domain in _included()} == plugins
