"""``ucgle-f1 gpu-check`` (P1-13): what it passes and what it stops. The runs here are at
``fast``, on scipy; ``test_m3_diffrax.py`` has the ``high`` one."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_m3_convergence import _FIXTURE

from ucgle_f1 import cli
from ucgle_f1.domain import RunConfig
from ucgle_f1.m7_infer import gpu_check
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline


def _fast() -> RunConfig:
    return gpu_check.v2_config().model_copy(update={"precision": "fast"})


@pytest.fixture(scope="module")
def once() -> PipelineResult:
    return RunPipeline().run(_fast())


def _reuse(monkeypatch: pytest.MonkeyPatch, once: PipelineResult, factor: float = 1.0) -> None:
    """Every run returns ``once``; one with M3 on JAX has a mode that is off by ``factor``."""

    def run(self: RunPipeline, *_: Any, **__: Any) -> PipelineResult:
        result = copy.deepcopy(once)
        if self.modes_on_jax:
            result.modes.beta_minus[3] *= factor  # type: ignore[attr-defined]
        return result

    monkeypatch.setattr(RunPipeline, "run", run)


def test_it_runs_v2_at_high() -> None:
    cfg = gpu_check.v2_config()
    assert cfg.precision == "high"
    v2 = RunConfig.model_validate({**json.loads(_FIXTURE.read_text(encoding="utf-8"))["config"], "agent": None})
    assert (cfg.couplings, cfg.reheating) == (v2.couplings, v2.reheating)
    got, want = cfg.potential.engine().params, v2.potential.engine().params
    assert got == pytest.approx(want, rel=1e-6)


def test_a_run_inside_the_limit_passes_and_says_what_it_measured() -> None:
    report = gpu_check.check(_fast(), limit_seconds=600.0)
    assert report["problems"] == []
    assert (report["m3_solver"], report["m3_device"], report["modes"]) == ("scipy DOP853", "cpu", 8)
    assert set(report["module_seconds"]) == {"M1", "M2", "M3", "M4", "M5", "M6"}
    assert 0.0 < sum(report["module_seconds"].values()) <= report["wall_seconds"] + 0.1
    # It "completes": V2's η_B stays refused, and the report says so (Decision 23).
    assert report["eta_B_refusal"] and "eta_B" not in report


def test_a_slow_run_and_a_missing_gpu_are_problems(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], once: PipelineResult,
) -> None:
    _reuse(monkeypatch, once)
    cfg = _fast()
    monkeypatch.setattr(gpu_check, "v2_config", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["ucgle-f1", "gpu-check", "--require-gpu", "--limit", "0", "--no-compare"])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    slow, no_gpu = json.loads(capsys.readouterr().out)["problems"]
    assert "0 s are allowed" in slow and "M3 ran on cpu with scipy DOP853, not on a GPU" in no_gpu


@pytest.mark.parametrize(("factor", "problem"), [(1.0 + 0.5e-6, False), (1.0 + 2.0e-6, True), (float("nan"), True)])
def test_a_mode_that_differs_from_scipy_is_a_problem(
    monkeypatch: pytest.MonkeyPatch, once: PipelineResult, factor: float, problem: bool,
) -> None:
    _reuse(monkeypatch, once, factor)
    problems = [p for p in gpu_check.check(_fast())["problems"] if "differs from scipy" in p]
    assert len(problems) == problem


@pytest.mark.parametrize(("text", "driver"), [
    ("NVRM version: NVIDIA UNIX x86_64 Kernel Module  535.216.03  Fri Oct 25 22:43:06 UTC 2024\n", "535.216.03"),
    ("NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  580.95.05  Release Build  (dvs-builder)\n",
     "580.95.05"),
    (None, None),
])
def test_the_driver_is_read_from_the_kernel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str | None, driver: str | None,
) -> None:
    file = tmp_path / "version"
    if text is not None:
        file.write_text(text)
    monkeypatch.setattr(gpu_check, "_DRIVER", file)
    assert gpu_check.nvidia_driver() == driver
