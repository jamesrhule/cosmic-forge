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
from decimal import Decimal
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
    # hz-given-premise: the wrong sign holds when the step may assume it.
    (("             a**2 * (2 * H**2 + sp.diff(H, t)),\n             given=(hubble,)),",
      "             a**2 * (2 * H**2 - sp.diff(H, t)),\n             given=((2 * sp.diff(a * sp.diff(a, t), t), "
      "2 * a**2 * (2 * H**2 - sp.diff(H, t))),)),"), "is the conclusion"),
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

# What the CI job checked when this was written. Raise a number when checks are added;
# it never falls (R4). physics/checks.txt names the checks one by one.
FLOORS = {"derivations": 12, "steps": 66, "recoveries": 34, "engine checks": 58,
          "INV-080": 158, "INV-081": 66, "INV-082": 34, "INV-083": 65, "INV-084": 1}


def _below_floor(out: str) -> dict[str, int]:
    """The counts in ``verify``'s output that are under their own floor (0 when not printed)."""
    summary = "".join(re.findall(r"^physics-verify: .*$", out, re.MULTILINE))
    counts = {what: int(n) for n, what in re.findall(r"(\d+) (derivations|steps|recoveries|engine checks)", summary)}
    counts |= {inv: int(n) for inv, n in re.findall(r"^ok\s+(INV-\d{3}) .*\((\d+) checks\)$", out, re.MULTILINE)}
    return {what: counts.get(what, 0) for what, floor in FLOORS.items() if counts.get(what, 0) < floor}


def test_the_real_registry_passes_without_a_known_disagreement() -> None:
    """The command of the ``physics-verify`` job, as it runs there."""
    run = verify()
    assert run.returncode == 0, run.stdout + run.stderr
    assert "0 failures" in run.stdout
    assert _below_floor(run.stdout) == {}, run.stdout
    # The last one was n_L/s → η_B in the ULYSSES bridge, which P1-05 corrected.
    assert not [line for line in run.stdout.splitlines() if line.startswith("KNOWN")]
    assert "0 known disagreements" in run.stdout


def test_a_wrong_derivation_turns_the_ci_command_red(tmp_path: Path) -> None:
    wrong = _registry(tmp_path, ("(2 * H**2 + sp.diff(H, t))", "(2 * H**2 - sp.diff(H, t))"))
    run = verify("--also", str(wrong))
    assert run.returncode == 1, run.stdout + run.stderr
    assert _failed_invariants(run.stdout) == {"INV-081"}
    assert "FAIL  INV-081 test-scale-factor/second-conformal-derivative" in run.stdout


@pytest.mark.parametrize("lost", FLOORS)
def test_each_count_has_its_own_floor(lost: str) -> None:
    """A rise in one count hid a loss in another while two lists were compared: [12, 66, 0, 1] >= [12, 65, 33, 50]."""
    n = {what: floor - 1 if what == lost else floor + 1 for what, floor in FLOORS.items()}
    lines = [f"ok    {what} its text ({n[what]} checks)" for what in n if what.startswith("INV")]
    summary = ", ".join(f"{n[what]} {what}" for what in n if not what.startswith("INV"))
    assert _below_floor("\n".join([*lines, f"physics-verify: {summary}, 0 failures in 9 s"])) == {lost: n[lost]}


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
    # Relocked, it is not what the paper prints.
    _relock(copy)
    run = verify("--registry", reg, cwd=copy)
    assert run.returncode == 1 and "but the paper prints" in run.stdout, run.stdout
    # With the printed text changed too, the derivation itself disagrees with it.
    _edit(file, "a ∝ t^{1/2}", "a ∝ t^{1/3}")
    _relock(copy)
    run = verify("--registry", reg, cwd=copy)
    assert run.returncode == 1
    assert "FAIL  INV-082 test-scale-factor/radiation-exponent" in run.stdout


@pytest.mark.parametrize(("file", "old", "new"), [
    ("0907.5424.yaml", 'value: "1/2"', 'value: "1/3"'),
    ("1702.07689.yaml", 'value: "-28/79"', 'value: "28/97"'),
    ("1702.07689.yaml", 'value: "2.207e-9"', 'value: "2.207e-8"'),
    ("2007.08029.yaml", 'value: "-10"', 'value: "10"\n    unit_was: "-10"'),
    ("2412.09490.yaml", 'value: "1/384"', 'value: "1/96"'),
    # A reading in words is for 0 and 1 only.
    ("2007.08029.yaml", 'value: "1"\n', 'value: "2"\n'),
])
def test_a_locked_value_must_be_what_the_paper_prints(copy: Path, file: str, old: str, new: str) -> None:
    """hz-printed-value: a slip, relocked, used to pass where no derivation recovers the value."""
    _edit(copy / "physics/reference_values/locked" / file, old, new)
    _relock(copy)
    run = verify("--registry", str(_registry(copy)), cwd=copy)
    assert run.returncode == 1
    assert "but the paper prints" in run.stdout or "exactly the fields" in run.stdout, run.stdout


def test_printed_numbers(harness: object) -> None:
    from physics.sympy_harness.references import printed_numbers

    for text, numbers in {
        "1.3 × 10⁻¹⁶": {"1.3e-16"}, "− 10 log(2Λ/H)": {"-10", "10", "2"}, "9–21 meV": {"9", "21"},
        "N_χ/(24(4π)²)": {"24", "4", "384"}, "a ∝ t^{1/2}": {"1", "2"}, "(Λ/H)⁴": set(),
        "1/(2048 π⁴) (H/M_Pl)²": {"1", "2048"},
    }.items():
        assert printed_numbers(text) == {Decimal(n) for n in numbers}, text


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


def test_a_check_that_disappears_fails_the_ci_command(copy: Path) -> None:
    """R4 for the harness itself: everything left passes, and the run still fails and names what is gone."""
    with (copy / "physics/sympy_harness/derivations/__init__.py").open("a", encoding="utf-8") as registry:
        registry.write("\nfrom dataclasses import replace\n\nREGISTRY = [replace(d, steps=d.steps[1:], "
                       "engine=d.engine[1:]) if d.name == 'klein-gordon' else d for d in REGISTRY]\n")
    conventions = copy / "physics/conventions.md"
    _edit(conventions, """  - name: N_CHI
    says: left-handed minus right-handed light lepton species
    value: 3
    engine: ucgle_f1.m4_anomaly.v4_route:N_CHI
""", "")
    _edit(conventions, "    locked: 1702.07689/decay_constant\n", "")
    run = verify("--only", "klein-gordon", "--only", "conventions", cwd=copy)
    assert run.returncode == 1, run.stdout + run.stderr
    gone = re.findall(r"^FAIL\s+(INV-\d{3} [^:]*): physics/checks\.txt lists", run.stdout, re.MULTILINE)
    assert gone == ["INV-083 conventions/KK_F_A", "INV-083 conventions/N_CHI", "INV-083 klein-gordon/M2 H",
                    "INV-081 klein-gordon/wave-operator"], run.stdout


def test_the_memo_must_be_what_the_engine_computes(copy: Path) -> None:
    memo = copy / "physics/memos/kawai-kim-natural.md"
    text = memo.read_text(encoding="utf-8")
    assert text.count("0.0864") >= 1
    memo.write_text(text.replace("0.0864", "0.0364"), encoding="utf-8")
    run = verify("--only", "memos", cwd=copy)
    assert run.returncode == 1
    assert _failed_invariants(run.stdout) == {"INV-084"}, run.stdout


def test_the_memos_refusal_is_about_the_memos_configuration(
    harness: object, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """hz-memo-config: the engine was asked about another configuration (ξ = 0.0085, θ_grav = 0.78)."""
    from physics.sympy_harness import memo
    from ucgle_f1.m7_infer import pipeline

    asked = []

    def refusal(pr: pipeline.PipelineResult) -> str:
        asked.append(pr.config)
        return "ΔN_L is not converged in the UV"

    monkeypatch.setattr(pipeline, "eta_B_refusal", refusal)
    values = memo.benchmark_memo().values
    (cfg,) = asked
    assert cfg.couplings.xi == 0.0 and cfg.potential.params["f_a"] == 8.7
    assert cfg.couplings.theta_grav / cfg.couplings.f_a * 2.4352e18 == pytest.approx(-0.5, rel=1e-12)
    # hz-memo-digits: as the paper and the experiment print them, and not a literal in the memo.
    assert (values["A_s"], values["half_life"]) == ("2.207 × 10⁻⁹", "1.3 × 10²⁸")
    monkeypatch.setattr(pipeline, "eta_B_refusal", lambda pr: "a ghost")
    with pytest.raises(ValueError, match="a ghost"):
        memo.benchmark_memo()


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


def test_the_list_of_checks_is_the_registry(harness: object) -> None:
    """checks.txt names every check: a lost one and an unlisted one both fail, whatever the others do."""
    from physics.sympy_harness.conventions import conventions
    from physics.sympy_harness.registry import coverage

    registry, constants = harness.load_registry(), conventions().constants  # type: ignore[attr-defined]
    assert coverage(registry, constants) == []
    # A whole derivation: every one of its checks is named.
    for gone in registry:
        lost = sorted(f.where for f in coverage([d for d in registry if d is not gone], constants))
        assert lost == sorted(f"{gone.name}/{c.name}" for c in (*gone.steps, *gone.recoveries, *gone.engine))
    # 5 of the 58 engine checks and 12 of the 34 recoveries left, which used to pass.
    thin = [replace(d, engine=d.engine[:1] if i < 5 else (), recoveries=[r for r in d.recoveries if r.at][:1])
            for i, d in enumerate(registry)]
    assert len(coverage(thin, constants)) == 53 + 22
    # The same name, compared with another published value.
    d = registry[0]
    other = replace(d, recoveries=(replace(d.recoveries[0], locked=d.recoveries[1].locked), *d.recoveries[1:]))
    assert len(coverage([other, *registry[1:]], constants)) == 2
    # Added and not listed: otherwise it could go again unseen.
    new = replace(gone, steps=(*gone.steps, replace(gone.steps[0], name="new")))
    found = coverage([new if d is gone else d for d in registry], constants)
    assert [(f.status, f.where) for f in found] == [("fail", f"{gone.name}/new")]
    assert f"add the line 'step {gone.name}/new'" in found[0].message


def test_the_whole_run_reads_the_list(harness: object, monkeypatch: pytest.MonkeyPatch,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    """``verify`` without arguments, as in CI: with every other check passing, a lost one is exit 1."""
    from physics.sympy_harness import __main__ as cli

    registry = harness.load_registry()  # type: ignore[attr-defined]
    monkeypatch.setattr(cli, "check_derivation", lambda d: [])
    monkeypatch.setattr("physics.sympy_harness.memo.check_memos", lambda: [])
    assert cli.main(["verify"]) == 0, capsys.readouterr().out
    d = next(d for d in registry if d.name == "lepton-number")
    fewer = [replace(d, engine=d.engine[:-1]) if e is d else e for e in registry]
    monkeypatch.setattr(cli, "load_registry", lambda path: fewer)
    capsys.readouterr()
    assert cli.main(["verify"]) == 1
    assert f"FAIL  INV-083 lepton-number/{d.engine[-1].name}: physics/checks.txt lists" in capsys.readouterr().out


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


def test_each_helicity_is_bound_on_its_own(harness: object, monkeypatch: pytest.MonkeyPatch) -> None:
    """hz-minus-helicity: a wrong λ = −1 in A, B, C or in M3's equation used to pass."""
    from ucgle_f1.m3_modes import chiral
    from ucgle_f1.m7_infer.couplings import CouplingProfile

    registry = {d.name: d for d in harness.load_registry()}  # type: ignore[attr-defined]

    def failing(derivation: str) -> set[str]:
        d = registry[derivation]
        return {c.name for c in d.engine if c.name.startswith(("M7 A", "M7 B", "M7 C", "M3 d"))
                and harness.check_engine(d, c).status == "fail"}  # type: ignore[attr-defined]

    assert failing("tensor-mode-equation") == failing("bogoliubov-coefficients") == set()
    for name, check in (("A_of_tau", "M7 A_−"), ("B_of_tau", "M7 B, λ = −1"), ("C_of_tau", "M7 C, λ = −1")):
        right = getattr(CouplingProfile, name)
        with monkeypatch.context() as patch:
            patch.setattr(CouplingProfile, name, lambda self, t, right=right: right(self, t) * [1.0, -1.0])
            assert failing("tensor-mode-equation") == {check}
    right_rhs = chiral._ode_rhs
    monkeypatch.setattr(chiral, "_ode_rhs", lambda *args: right_rhs(*args) * [1.0, 1.0, -1.0, -1.0])
    assert failing("bogoliubov-coefficients") == {f"M3 d{n}/dτ, λ = −1" for n in ("Re α", "Im α", "Re β", "Im β")}


def test_the_coupling_coefficients_have_dimensions(harness: object) -> None:
    """hz-empty-dimensions: their symbols were all declared pure numbers, so INV-080 said nothing."""
    from physics.sympy_harness.core import check_dimensions

    d = next(d for d in harness.load_registry() if d.name == "tensor-mode-equation")  # type: ignore[attr-defined]
    m_pl = harness.M_PL  # type: ignore[attr-defined]
    for check in (c for c in d.engine if c.name.startswith(("M7 A", "M7 B", "M7 C"))):
        assert m_pl in check.derived.free_symbols, check.name
        for wrong in (replace(check, dimension=check.dimension + 1), replace(check, derived=check.derived * m_pl),
                      replace(check, derived=check.derived.subs(m_pl, 1))):
            found = check_dimensions(replace(d, steps=(), recoveries=(), engine=(wrong,)))
            assert [f.status for f in found] == ["fail"], (check.name, wrong.dimension)


def test_the_known_disagreement_must_be_removed_when_it_is_fixed(
    harness: object, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1-05's own entry, over the formula it was for and over the corrected engine."""
    from ucgle_f1.m5_boltzmann import ulysses_bridge as bridge

    d = next(d for d in harness.load_registry() if d.name == "sphaleron-conversion")  # type: ignore[attr-defined]
    check = next(c for c in d.engine if c.name == "M5 η_B from n_L/s")
    assert check.known is None and harness.check_engine(d, check).status == "ok"  # type: ignore[attr-defined]
    known = harness.KnownDisagreement(owner="P1-05", ratio=-49.557, why="(28/79) Y_L/7.04")  # type: ignore[attr-defined]
    recorded = replace(check, rtol=1e-3, known=known)
    fixed = harness.check_engine(d, recorded)  # type: ignore[attr-defined]
    assert fixed.status == "fail" and "delete" in fixed.message
    # The old formula: known while the entry is there, a failure without it.
    monkeypatch.setattr(bridge, "eta_B_from_delta_N_L", lambda inp: 28.0 / 79.0 * inp.delta_N_L / 7.04)
    assert harness.check_engine(d, recorded).status == "known"  # type: ignore[attr-defined]
    assert harness.check_engine(d, check).status == "fail"  # type: ignore[attr-defined]
    monkeypatch.setattr(bridge, "eta_B_from_delta_N_L", lambda inp: 28.0 / 79.0 * inp.delta_N_L)
    other = harness.check_engine(d, recorded)  # type: ignore[attr-defined]
    assert other.status == "fail" and "P1-05" in other.message
