"""P1-10: a deliberately wrong sign or unit in a test derivation fails ``physics-verify``.

Every case runs the CI job's entry point, ``python -m physics.sympy_harness verify``,
in a subprocess from the repository root. ``--registry FILE`` checks the derivations
of FILE alone; ``--also FILE`` adds them to the real ones, which is the CI job plus
one derivation. The derivation below is the conformal-time second derivative of the
scale factor, a″/a = a²(2H² + Ḣ); each case changes one line of it.
"""

from __future__ import annotations

import hashlib
import importlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
PHYSICS = REPO / "physics"
CITATIONS = "backend/tests/data/citations.json"

DERIVATION = '''
import sympy as sp
from physics.sympy_harness import Derivation, Recovery, Step

t, w = sp.symbols("t w", positive=True)
M = sp.Symbol("M", positive=True)
a = sp.Function("a", positive=True)(t)
rho = sp.Function("rho", positive=True)(t)
H = sp.Function("H", real=True)(t)
hubble = (sp.diff(a, t), a * H)

REGISTRY = [Derivation(
    name="test-scale-factor",
    title="a''/a in conformal time",
    dims={t: -1, w: 0, M: 1, a.func: 0, rho.func: 4, H.func: 1},
    steps=(
        Step("second-conformal-derivative",
             sp.diff(a * sp.diff(a, t), t),
             a**2 * (2 * H**2 + sp.diff(H, t)),
             given=(hubble,)),
        Step("friedmann-rate",
             sp.diff(rho / (3 * M**2), t), -3 * H**3 * (1 + w),
             given=((sp.diff(rho, t), -3 * H * rho * (1 + w)), (rho, 3 * M**2 * H**2))),
    ),
    recoveries=(
        Recovery("radiation-exponent", sp.Rational(2, 3) / (1 + w),
                 at=((w, sp.Rational(1, 3)),), locked="0907.5424/radiation_exponent"),
    ),
)]
'''


def verify(*args: str, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-m", "physics.sympy_harness", "verify", *args],
                          cwd=cwd, env=env, capture_output=True, text=True, timeout=900, check=False)


def _registry(tmp_path: Path, *changes: tuple[str, str]) -> Path:
    text = DERIVATION
    for old, new in changes:
        assert text.count(old) == 1, f"{old!r} must occur once"
        text = text.replace(old, new)
    path = tmp_path / "derivation.py"
    path.write_text(text, encoding="utf-8")
    return path


def _failed_invariants(out: str) -> set[str]:
    return set(re.findall(r"^FAIL\s+(INV-\d{3})", out, flags=re.MULTILINE))


def test_the_correct_derivation_passes(tmp_path: Path) -> None:
    run = verify("--registry", str(_registry(tmp_path)))
    assert run.returncode == 0, run.stdout + run.stderr
    assert "1 derivations, 2 steps, 1 recoveries" in run.stdout
    assert "0 failures" in run.stdout


# (what is wrong, the change, the invariant that names it, the step it names)
WRONG = [
    ("a flipped sign", ("(2 * H**2 + sp.diff(H, t))", "(2 * H**2 - sp.diff(H, t))"),
     "INV-081", "second-conformal-derivative"),
    ("a flipped overall sign", ("-3 * H**3 * (1 + w),", "3 * H**3 * (1 + w),"),
     "INV-081", "friedmann-rate"),
    ("a wrong number", ("2 * H**2 +", "3 * H**2 +"), "INV-081", "second-conformal-derivative"),
    ("a missing factor of H", ("-3 * H**3 * (1 + w),", "-3 * H**2 * (1 + w),"),
     "INV-080", "friedmann-rate"),
    ("a number in GeV where a mass is due", ("M: 1, a.func", "M: 0, a.func"),
     "INV-080", "friedmann-rate"),
    ("two terms of different dimension", ("(2 * H**2 + sp.diff(H, t))", "(2 * H + sp.diff(H, t))"),
     "INV-080", "second-conformal-derivative"),
    ("a wrong limit", ("sp.Rational(2, 3) / (1 + w)", "sp.Rational(2, 3) / (1 + 2 * w)"),
     "INV-082", "radiation-exponent"),
    ("a limit with the wrong sign", ("sp.Rational(2, 3) / (1 + w)", "-sp.Rational(2, 3) / (1 + w)"),
     "INV-082", "radiation-exponent"),
    ("a limit that takes no limit", ("sp.Rational(2, 3) / (1 + w)", "sp.Rational(1, 2)"),
     "INV-082", "radiation-exponent"),
]


@pytest.mark.parametrize(("change", "invariant", "where"), [c[1:] for c in WRONG], ids=[c[0] for c in WRONG])
def test_a_wrong_derivation_fails(tmp_path: Path, change: tuple[str, str], invariant: str,
                                  where: str) -> None:
    run = verify("--registry", str(_registry(tmp_path, change)))
    assert run.returncode == 1, run.stdout + run.stderr
    assert re.search(rf"^FAIL\s+{invariant}\s+test-scale-factor/{where}\b", run.stdout, re.MULTILINE), run.stdout


@pytest.mark.parametrize(("change", "message"), [
    # The same expression on both sides proves nothing.
    (("a**2 * (2 * H**2 + sp.diff(H, t)),", "sp.diff(a * sp.diff(a, t), t),"), "identical"),
    # A term that is zero whatever its sign cannot be checked.
    (("a**2 * (2 * H**2 + sp.diff(H, t)),",
      "a**2 * (2 * H**2 + sp.diff(H, t)) + H * (sp.diff(a, t) - a * H),"), "never contributes"),
    (("    recoveries=(", "    recoveries=() and ("), "no recovery"),
])
def test_a_check_that_cannot_fail_is_refused(tmp_path: Path, change: tuple[str, str], message: str) -> None:
    run = verify("--registry", str(_registry(tmp_path, change)))
    assert run.returncode == 1, run.stdout + run.stderr
    assert message in run.stdout


def test_an_empty_registry_fails(tmp_path: Path) -> None:
    path = tmp_path / "empty.py"
    path.write_text("REGISTRY = []\n", encoding="utf-8")
    run = verify("--registry", str(path))
    assert run.returncode == 1, run.stdout + run.stderr
    assert "no derivations" in run.stdout


# ── The CI job itself ─────────────────────────────────────────────────


def test_the_real_registry_passes_and_reports_the_known_disagreement() -> None:
    """The command of the ``physics-verify`` job, as it runs there."""
    run = verify()
    assert run.returncode == 0, run.stdout + run.stderr
    assert "0 failures" in run.stdout
    counts = re.search(r"(\d+) derivations, (\d+) steps, (\d+) recoveries, (\d+) engine checks", run.stdout)
    assert counts, run.stdout
    # Raise these when derivations are added; they never fall (R4).
    assert [int(n) for n in counts.groups()] >= [12, 65, 33, 50]
    for inv in ("INV-080", "INV-081", "INV-082", "INV-083", "INV-084"):
        assert re.search(rf"^ok\s+{inv}", run.stdout, re.MULTILINE), run.stdout
    # n_L/s → η_B in the ULYSSES bridge: P1-05 owns the fix. The harness says so
    # on every run, with the measured ratio, until that fix lands.
    known = [line for line in run.stdout.splitlines() if line.startswith("KNOWN")]
    assert len(known) == 1 and "P1-05" in known[0] and "-49.56" in known[0], known


def test_a_wrong_derivation_turns_the_ci_command_red(tmp_path: Path) -> None:
    wrong = _registry(tmp_path, ("(2 * H**2 + sp.diff(H, t))", "(2 * H**2 - sp.diff(H, t))"))
    run = verify("--also", str(wrong))
    assert run.returncode == 1, run.stdout + run.stderr
    assert _failed_invariants(run.stdout) == {"INV-081"}
    assert "FAIL  INV-081 test-scale-factor/second-conformal-derivative" in run.stdout


# ── Conventions, locked values and the memo ───────────────────────────


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """``physics/`` and the citation record in a scratch root, to be damaged."""
    shutil.copytree(PHYSICS, tmp_path / "physics", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / CITATIONS).parent.mkdir(parents=True)
    shutil.copy(REPO / CITATIONS, tmp_path / CITATIONS)
    return tmp_path


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{path.name}: {old!r} occurs {text.count(old)} times"
    path.write_text(text.replace(old, new), encoding="utf-8")


def _relock(root: Path) -> None:
    locked = root / "physics/reference_values/locked"
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(locked.glob("*.yaml"))]
    (locked / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def test_a_changed_locked_value_fails_until_it_is_relocked(copy: Path) -> None:
    file = copy / "physics/reference_values/locked/0907.5424.yaml"
    _edit(file, 'value: "1/2"', 'value: "1/3"')
    reg = str(_registry(copy))
    run = verify("--registry", reg, cwd=copy)
    assert run.returncode == 1
    assert "0907.5424.yaml" in run.stdout and "SHA256SUMS" in run.stdout
    # Relocked, the derivation itself disagrees with it.
    _relock(copy)
    run = verify("--registry", reg, cwd=copy)
    assert run.returncode == 1
    assert "FAIL  INV-082 test-scale-factor/radiation-exponent" in run.stdout


def test_a_locked_tolerance_cannot_be_widened(copy: Path) -> None:
    _edit(copy / "physics/reference_values/locked/1702.07689.yaml", "tolerance: 5.18e-5", "tolerance: 1.0e-2")
    _relock(copy)
    run = verify("--registry", str(_registry(copy)), cwd=copy)
    assert run.returncode == 1
    assert "wider than half of its last digit" in run.stdout


@pytest.mark.parametrize(("old", "new", "derivation"), [
    ("metric: [-1, 1, 1, 1]", "metric: [1, -1, -1, -1]", "klein-gordon"),
    ("epsilon_lower_0123: 1", "epsilon_lower_0123: -1", "chern-simons-action"),
    ("\ngauss_bonnet_action: -1/2", "\ngauss_bonnet_action: 1/2", "gauss-bonnet-action"),
    ("helicity_right: 1", "helicity_right: -1", "chern-simons-action"),
])
def test_another_sign_convention_does_not_give_the_engine(copy: Path, old: str, new: str,
                                                          derivation: str) -> None:
    _edit(copy / "physics/conventions.md", old, new)
    run = verify("--only", derivation, cwd=copy)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "INV-081" in _failed_invariants(run.stdout), run.stdout


def test_a_constant_the_engine_does_not_use_fails(copy: Path) -> None:
    _edit(copy / "physics/conventions.md", "value: 2.4352e+18", "value: 2.4353e+18")
    run = verify("--only", "conventions", cwd=copy)
    assert run.returncode == 1
    assert re.search(r"^FAIL\s+INV-083 .*M_PL_GEV", run.stdout, re.MULTILINE), run.stdout


def test_the_memo_must_be_what_the_engine_computes(copy: Path) -> None:
    memo = copy / "physics/memos/kawai-kim-natural.md"
    text = memo.read_text(encoding="utf-8")
    assert text.count("0.0864") >= 1
    memo.write_text(text.replace("0.0864", "0.0364"), encoding="utf-8")
    run = verify("--only", "memos", cwd=copy)
    assert run.returncode == 1
    assert _failed_invariants(run.stdout) == {"INV-084"}, run.stdout


def test_the_memo_says_what_the_model_does_not_predict() -> None:
    text = " ".join((PHYSICS / "memos/kawai-kim-natural.md").read_text(encoding="utf-8").split())
    legend = text[text.index("### LEGEND-1000"):text.index("### CMB-S4")]
    assert "No prediction" in legend and "neither confirms nor excludes" in legend
    s4 = text[text.index("### CMB-S4"):]
    assert "cancelled" in s4 and "published forecast" in s4
    # Decision 23: the observed asymmetry and a cutoff are never predictions.
    assert "6.1e-10" not in text and "6.1 × 10⁻¹⁰" not in text


# ── The checks of the real registry can fail ──────────────────────────


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> object:
    monkeypatch.syspath_prepend(str(REPO))
    import physics.sympy_harness as h

    return h


def test_flipping_any_step_of_the_real_registry_fails_it(harness: object) -> None:
    """Mutation check: each step with its right-hand side negated, or with one
    term of a vanishing left-hand side negated, is caught by the numeric test."""
    survivors = []
    for d in harness.load_registry():  # type: ignore[attr-defined]
        for step in d.steps:
            bad = replace(step, rhs=-step.rhs) if step.rhs != 0 else harness.flip_one_term(step)  # type: ignore[attr-defined]
            if not harness.numerically_different(d, bad):  # type: ignore[attr-defined]
                survivors.append(f"{d.name}/{step.name}")
    assert survivors == []


@pytest.mark.parametrize(("derivation", "check", "module", "function"), [
    ("natural-inflation", "natural_mass", "m2_scalar.natural", "natural_mass"),
    ("kawai-kim-coupling", "kawai_kim_equivalents xi", "m7_infer.couplings", "kawai_kim_equivalents"),
    ("tensor-mode-equation", "M7 ½y″ + ℋy′", "m7_infer.couplings", "_op"),
    ("lepton-number", "M4 Σ_λ B_λ", "m4_anomaly.physical", "_odd_bracket"),
])
def test_an_engine_function_with_a_flipped_sign_fails(
    harness: object, monkeypatch: pytest.MonkeyPatch, derivation: str, check: str, module: str, function: str,
) -> None:
    """The binding goes to the engine's own function, not to a copy of its formula."""
    engine = importlib.import_module(f"ucgle_f1.{module}")
    d = next(d for d in harness.load_registry() if d.name == derivation)  # type: ignore[attr-defined]
    c = next(c for c in d.engine if c.name == check)
    assert harness.check_engine(d, c).status == "ok"  # type: ignore[attr-defined]
    right = getattr(engine, function)

    def wrong(*args: object, **kwargs: object) -> object:
        out = right(*args, **kwargs)
        return tuple(-v for v in out) if isinstance(out, tuple) else -out

    monkeypatch.setattr(engine, function, wrong)
    found = harness.check_engine(d, c)  # type: ignore[attr-defined]
    assert found.status == "fail" and found.invariant == "INV-083", found


def test_the_known_disagreement_must_be_removed_when_it_is_fixed(
    harness: object, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When P1-05 corrects the bridge, the entry fails until someone deletes it."""
    from ucgle_f1.m5_boltzmann import ulysses_bridge as bridge

    d = next(d for d in harness.load_registry() if d.name == "sphaleron-conversion")  # type: ignore[attr-defined]
    check = next(c for c in d.engine if c.known is not None)
    assert harness.check_engine(d, check).status == "known"  # type: ignore[attr-defined]
    monkeypatch.setattr(bridge, "eta_B_from_delta_N_L", lambda inp: -28.0 / 79.0 * 7.04 * inp.delta_N_L)
    fixed = harness.check_engine(d, check)  # type: ignore[attr-defined]
    assert fixed.status == "fail" and "delete" in fixed.message
    monkeypatch.setattr(bridge, "eta_B_from_delta_N_L", lambda inp: 28.0 / 79.0 * inp.delta_N_L)
    other = harness.check_engine(d, check)  # type: ignore[attr-defined]
    assert other.status == "fail" and "P1-05" in other.message
