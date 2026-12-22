"""``python -m physics.sympy_harness``: verify (the ``physics-verify`` CI job), memo, lock."""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from .core import Derivation, Finding, check_derivation
from .references import MANIFEST, ROOT, manifest_problems, manifest_text
from .registry import coverage, load_registry

PARTS = ("conventions", "memos")
INVARIANTS = {
    "INV-080": "every term has its mass dimension",
    "INV-081": "every step holds, by simplify and at random points",
    "INV-082": "every limit recovers its locked published value",
    "INV-083": "the engine uses these conventions and computes these results",
    "INV-084": "every memo prediction is testable, cited and current",
}


def _guarded(invariant: str, where: str, check: Callable[[], list[Finding]]) -> list[Finding]:
    """A check that raises is a failure with a name, not a traceback."""
    try:
        return check()
    except Exception as exc:
        return [Finding(invariant, where, "fail", f"{type(exc).__name__}: {exc}")]


def verify(args: argparse.Namespace) -> int:
    start = time.perf_counter()
    findings: list[Finding] = []
    derivations: list[Derivation] = []

    def load(path: Path | None) -> list[Finding]:
        derivations.extend(load_registry(path))
        return []

    if not (args.only and set(args.only) <= set(PARTS)):
        findings += _guarded("INV-081", "registry", lambda: load(args.registry))
        if not derivations and not findings:
            findings.append(Finding("INV-081", "registry", "fail", "no derivations to verify"))
    if args.registry is None and not findings:
        from .conventions import conventions

        findings += _guarded("INV-081", "physics/checks.txt",
                             lambda: coverage(derivations, conventions().constants, args.only or ()))
    if args.also is not None:
        findings += _guarded("INV-081", "registry", lambda: load(args.also))
    if args.only:
        unknown = set(args.only) - {d.name for d in derivations} - set(PARTS)
        findings += [Finding("INV-081", name, "fail", "nothing to verify has this name") for name in sorted(unknown)]
        derivations = [d for d in derivations if d.name in args.only]
    findings += [Finding("INV-081", name, "fail", "two derivations have this name")
                 for name, n in Counter(d.name for d in derivations).items() if n > 1]
    findings += [Finding("INV-082", "locked-values", "fail", p) for p in manifest_problems()]
    for d in derivations:
        found = _guarded("INV-081", d.name, lambda d=d: check_derivation(d))  # type: ignore[misc]
        findings += found
        bad = sum(f.status == "fail" for f in found)
        print(f"{'ok  ' if not bad else 'FAIL'}  {d.name}: {len(d.steps)} steps, {len(d.recoveries)} recoveries, "
              f"{len(d.engine)} engine checks")
    # The conventions and the memos belong to the real registry.
    parts = [p for p in PARTS if p in args.only] if args.only else list(PARTS) if args.registry is None else []
    if "conventions" in parts:
        from .conventions import check_constants
        from .memo import check_locked

        findings += _guarded("INV-083", "conventions", check_constants)
        findings += _guarded("INV-082", "locked-values", check_locked)
    if "memos" in parts:
        from .memo import check_memos

        findings += _guarded("INV-084", "memos", check_memos)

    failures = [f for f in findings if f.status == "fail"]
    known = [f for f in findings if f.status == "known"]
    print()
    for f in findings:
        if f.message and f.status == "ok" and (args.verbose or f.where.startswith(("conventions/", "memos/"))):
            print(f"      {f.invariant} {f.where}: {f.message}")
    print()
    for invariant, text in INVARIANTS.items():
        mine = [f for f in findings if f.invariant == invariant]
        if mine and not any(f.status == "fail" for f in mine):
            print(f"ok    {invariant} {text} ({len(mine)} checks)")
    for f in known:
        print(f"KNOWN {f.invariant} {f.where}: {f.message}")
    for f in failures:
        print(f"FAIL  {f.invariant} {f.where}: {f.message}")
    print(f"physics-verify: {len(derivations)} derivations, {sum(len(d.steps) for d in derivations)} steps, "
          f"{sum(len(d.recoveries) for d in derivations)} recoveries, "
          f"{sum(len(d.engine) for d in derivations)} engine checks, {len(known)} known disagreements, "
          f"{len(failures)} failures in {time.perf_counter() - start:.0f} s")
    return 1 if failures else 0


def memo(_: argparse.Namespace) -> int:
    from .memo import MEMOS, benchmark_memo, render

    m = benchmark_memo()
    path = MEMOS / f"{m.name}.md"
    MEMOS.mkdir(exist_ok=True)
    path.write_text(render(m), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")
    return 0


def lock(_: argparse.Namespace) -> int:
    MANIFEST.write_text(manifest_text(), encoding="utf-8")
    print(f"wrote {MANIFEST.relative_to(ROOT)}: a changed value also needs a ledger entry")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m physics.sympy_harness", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    v = commands.add_parser("verify", help="check everything; exit 1 on any failure")
    v.add_argument("--registry", type=Path, help="check the REGISTRY of this file instead of the real one")
    v.add_argument("--also", type=Path, help="check the REGISTRY of this file as well as the real one")
    v.add_argument("--only", action="append", metavar="NAME", help="check only this derivation, or 'conventions' or 'memos' (repeatable)")
    v.add_argument("--verbose", action="store_true", help="print what each check found")
    v.set_defaults(run=verify)
    commands.add_parser("memo", help="write physics/memos/ from the engine").set_defaults(run=memo)
    commands.add_parser("lock", help="write SHA256SUMS of the locked values").set_defaults(run=lock)
    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main())
