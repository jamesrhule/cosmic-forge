#!/usr/bin/env python3
"""Where the build loop stands (docs/build/LOOP.md §7).

Reads docs/build/PROGRESS.md and git, prints the status block and exits:
0 for LOOP-COMPLETE, 1 for LOOP-RUNNING, 2 when PROGRESS.md cannot be trusted
(its ticket table is not exactly PLAN's 77 tickets).

    scripts/loop_status.py                  print only
    scripts/loop_status.py --end-iteration  also advance the stall counter
                                            (docs/build/LOOP-STATE.json)

What it parses in PROGRESS.md:
- ticket rows ``| W1 | P3-01 | DONE | evidence | notes |``;
- gate rows ``| Gate 0 | PASSED ... | merged into main @ `sha` |``;
- ``## Open findings``: ``| id | HIGH | finding | owner | OPEN |``;
- ``## Residuals``: ``| id | LOW | residual | owner | OPEN |``.
A finding or residual counts until its state is FIXED, REFUTED or CLOSED.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

TICKETS = 77
STALL_LIMIT = 3
_CLOSED_STATES = {"FIXED", "REFUTED", "CLOSED"}


class ProgressError(ValueError):
    """PROGRESS.md does not say what the loop needs it to say."""


@dataclass
class Status:
    tickets: dict[str, tuple[int, str]]
    gates: dict[int, tuple[str, str]]
    findings: dict[str, str]
    residuals: list[str]
    unmerged_gates: list[int] = field(default_factory=list)
    report_committed: bool = False

    def count(self, prefix: str) -> int:
        return sum(1 for _wave, state in self.tickets.values() if state.startswith(prefix))

    @property
    def closed(self) -> int:
        return self.count("DONE") + self.count("OPEN-WITH-GAP") + self.count("BLOCKED-ON-JAMES")

    @property
    def wave(self) -> int:
        """The first wave with an open ticket or a gate that has not passed."""
        for n in range(6):
            open_ticket = any(
                wave == n and not _is_closed(state) for wave, state in self.tickets.values()
            )
            if open_ticket or not self.gate_passed(n):
                return n
        return 5

    def gate_passed(self, n: int) -> bool:
        return self.gates.get(n, ("OPEN", ""))[0].startswith("PASSED")

    @property
    def complete(self) -> bool:
        return (
            self.closed == TICKETS
            and all(self.gate_passed(n) for n in range(6))
            and not self.unmerged_gates
            and not self.findings
            and not self.residuals
            and self.report_committed
        )


def _is_closed(state: str) -> bool:
    return state.startswith(("DONE", "OPEN-WITH-GAP", "BLOCKED-ON-JAMES"))


def plan_tickets(plan: str) -> list[str]:
    return re.findall(r"^\*\*(P\d-\d\d)\b", plan, re.M)


def _section(text: str, title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\b.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1) if match else ""


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _open_rows(section: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("|") or re.match(r"^\|[\s:|-]+\|$", line):
            continue
        cells = _cells(line)
        if cells[0].lower() == "id":
            continue
        if len(cells) != 5:
            raise ProgressError(f"not a 5-column row: {line[:120]}")
        if cells[4].split()[0].upper() not in _CLOSED_STATES:
            rows.append(cells)
    return rows


def parse(progress: str, plan: str) -> Status:
    rows = re.findall(r"^\| W(\d) \| (P\d-\d\d) \| ([^|]*?) *\|", progress, re.M)
    ids, wanted = [r[1] for r in rows], plan_tickets(plan)
    if len(wanted) != TICKETS or len(set(wanted)) != TICKETS:
        raise ProgressError(f"PLAN.md lists {len(set(wanted))} tickets, not {TICKETS}")
    if sorted(ids) != sorted(wanted):
        missing, extra = sorted(set(wanted) - set(ids)), sorted(set(ids) - set(wanted))
        twice = sorted({i for i in ids if ids.count(i) > 1})
        raise ProgressError(
            f"the ticket table is not PLAN's {TICKETS}: missing {missing}, extra {extra}, twice {twice}",
        )
    gates = {
        int(n): (state.strip(), rest)
        for n, state, rest in re.findall(r"^\| Gate (\d) \| ([^|]*)\|(.*)$", progress, re.M)
    }
    if sorted(gates) != list(range(6)):
        raise ProgressError(f"the gate table lists gates {sorted(gates)}, not 0 to 5")
    findings = {r[0]: r[1].upper() for r in _open_rows(_section(progress, "Open findings"))}
    residuals = [r[0] for r in _open_rows(_section(progress, "Residuals"))]
    return Status({i: (int(w), s) for w, i, s in rows}, gates, findings, residuals)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def add_git_facts(status: Status, root: Path) -> None:
    """A PASSED gate must name a merge that is on main; the report must be committed."""
    main = next(
        (
            r
            for r in ("origin/main", "main")
            if _git(root, "rev-parse", "-q", "--verify", r).returncode == 0
        ),
        None,
    )
    for n, (state, rest) in status.gates.items():
        if not state.startswith("PASSED"):
            continue
        sha = re.search(r"main @ `([0-9a-f]{7,40})`", rest)
        merged = (
            bool(sha and main)
            and _git(root, "merge-base", "--is-ancestor", sha.group(1), main).returncode == 0
        )
        if not merged:
            status.unmerged_gates.append(n)
    status.report_committed = (
        _git(root, "cat-file", "-e", "HEAD:docs/build/FINAL-REPORT.md").returncode == 0
    )


def evidence_hash(root: Path) -> str:
    digest = hashlib.sha256()
    base = root / "docs/build/evidence"
    for path in sorted(p for p in base.rglob("*") if p.is_file()):
        digest.update(
            str(path.relative_to(base)).encode()
            + b"\0"
            + hashlib.sha256(path.read_bytes()).digest()
        )
    return digest.hexdigest()


def next_state(old: dict[str, object], status: Status, evidence: str) -> dict[str, object]:
    """The stall counter: iterations in a row with nothing closed, found, fixed or proven."""
    now = {
        "closed": status.closed,
        "openFindings": sorted([*status.findings, *status.residuals]),
        "evidence": evidence,
    }
    same = all(old.get(k) == v for k, v in now.items())
    return {**now, "stall": int(str(old.get("stall", 0))) + 1 if same else 0}


def render(status: Status, stall: int) -> str:
    severities = list(status.findings.values())
    gates = " · ".join(
        f"G{n} {'PASSED' if status.gate_passed(n) else 'OPEN'}{' (not on main)' if n in status.unmerged_gates else ''}"
        for n in range(6)
    )
    return "\n".join(
        [
            f"tickets: {status.closed}/{TICKETS} (DONE {status.count('DONE')}, OPEN-WITH-GAP "
            f"{status.count('OPEN-WITH-GAP')}, BLOCKED {status.count('BLOCKED-ON-JAMES')}), "
            f"open {TICKETS - status.closed}",
            f"gates: {gates}",
            f"wave: W{status.wave}, findings: HIGH {severities.count('HIGH')}, MEDIUM {severities.count('MEDIUM')}, "
            f"residuals {len(status.residuals)}",
            f"stall: {stall}/{STALL_LIMIT}",
            "LOOP-COMPLETE" if status.complete else "LOOP-RUNNING",
        ]
    )


def main(argv: list[str], root: Path | None = None) -> int:
    root = root or Path(__file__).resolve().parents[1]
    build = root / "docs/build"
    try:
        status = parse((build / "PROGRESS.md").read_text(), (build / "PLAN.md").read_text())
    except (ProgressError, OSError) as exc:
        print(f"loop_status: {exc}", file=sys.stderr)
        return 2
    add_git_facts(status, root)
    state_file = build / "LOOP-STATE.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if "--end-iteration" in argv:
        state = next_state(state, status, evidence_hash(root))
        state_file.write_text(json.dumps(state, indent=2) + "\n")
    print(render(status, int(str(state.get("stall", 0)))))
    return 0 if status.complete else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
