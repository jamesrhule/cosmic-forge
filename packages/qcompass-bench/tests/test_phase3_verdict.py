"""Phase-3 verdict pipeline tests (PROMPT 10 v2 §D)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from qcompass_core.report_seal import seal_state

from qcompass_bench.phase3_verdict import (
    render_markdown,
    render_yaml,
    run_verdict,
    write_report,
)


@pytest.fixture
def fake_repo(tmp_path: Path) -> Path:
    """Build a tiny fake repo root with the structure the verdict reads."""
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("# fake\n")
    (tmp_path / "acceptance").mkdir()
    (tmp_path / "acceptance" / "sprint1-baseline.log").write_text(
        "PROMPT 0..10 v2 — chemistry / cosmology / hep / nuclear all green.\n",
    )
    (tmp_path / "docs" / "qcompass").mkdir(parents=True)
    (tmp_path / "docs" / "qcompass" / "references.bib").write_text(
        "@article{qcompass-chemistry-h2-2024, title={H2 ref}}\n"
        "@article{qcompass-hep-schwinger-2024, title={Schwinger ref}}\n",
    )
    return tmp_path


@pytest.fixture
def fake_artifacts(tmp_path: Path) -> Path:
    root = tmp_path / "artifacts" / "qcompass"
    root.mkdir(parents=True)
    return root


def _seed_provenance(
    artifacts_root: Path, domain: str, *, n: int, seed: str = "deadbeef",
) -> None:
    domain_dir = artifacts_root / domain
    domain_dir.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        sidecar = domain_dir / f"qc_{domain}_{i:04d}.provenance.json"
        sidecar.write_text(json.dumps({
            "schemaVersion": 1,
            "runId": f"qc_{domain}_{i:04d}",
            "domain": domain,
            "manifest": {},
            "provenance": {
                "classical_reference_hash": f"{seed}{i:04d}",
                "calibration_hash": None,
                "error_mitigation": None,
            },
        }))


def test_pending_verdict_when_no_artifacts(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    report = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    assert len(report.verdicts) == 1
    v = report.verdicts[0]
    assert v.domain == "chemistry"
    assert v.status in {"PENDING", "FAILED"}
    assert any("≥3" in c.name for c in v.criteria)


def test_delivered_verdict_when_all_criteria_met(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    _seed_provenance(fake_artifacts, "chemistry", n=4)
    # Force the audit-green anchor to be > 30 days old by predating
    # the baseline log.
    log = fake_repo / "acceptance" / "sprint1-baseline.log"
    old = (datetime.now(UTC) - timedelta(days=45)).timestamp()
    log.write_text("chemistry green for 45+ days\n")
    import os
    os.utime(log, (old, old))
    report = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
        quantum_advantage_overrides={"chemistry": True},
    )
    v = report.verdicts[0]
    assert v.status == "DELIVERED", v.criteria


def test_failed_verdict_when_past_cutoff(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    log = fake_repo / "acceptance" / "sprint1-baseline.log"
    old = (datetime.now(UTC) - timedelta(days=400)).timestamp()
    log.write_text("nuclear was green long ago\n")
    import os
    os.utime(log, (old, old))
    report = run_verdict(
        cutoff_days=90,
        domains=["nuclear"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    v = report.verdicts[0]
    assert v.status == "FAILED"


def test_render_yaml_emits_canonical_keys(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    report = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    yaml_text = render_yaml(report)
    for needle in ("generated_at:", "cutoff_days:", "verdicts:", "status:"):
        assert needle in yaml_text


def test_render_markdown_lists_per_domain(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    report = run_verdict(
        cutoff_days=90,
        domains=["chemistry", "hep"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    md = render_markdown(report)
    assert "# Phase-3 Verdict" in md
    assert "## chemistry" in md
    assert "## hep" in md


def test_write_report_creates_both_files(
    fake_repo: Path, fake_artifacts: Path, tmp_path: Path,
) -> None:
    report = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    yaml_path, md_path = write_report(report, out_dir=tmp_path / "verdict")
    assert yaml_path.exists()
    assert md_path.exists()


def test_verdict_pipeline_never_deletes_audit_artifacts(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    """RULES: 'Verdict pipeline NEVER deletes audit artifacts; archive only.'

    The pipeline is read-only against the artifacts root. Run it
    on a populated tree and verify file count is unchanged.
    """
    _seed_provenance(fake_artifacts, "chemistry", n=4)
    before = sorted(p.name for p in (fake_artifacts / "chemistry").iterdir())
    run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    after = sorted(p.name for p in (fake_artifacts / "chemistry").iterdir())
    assert before == after


def _old_log(repo: Path, text: str) -> None:
    log = repo / "acceptance" / "sprint1-baseline.log"
    log.write_text(text)
    old = (datetime.now(UTC) - timedelta(days=45)).timestamp()
    os.utime(log, (old, old))


@pytest.mark.parametrize("plugin", ["cosmology.ucglef1", "hep"])
def test_every_plugin_can_be_delivered(fake_repo: Path, fake_artifacts: Path, plugin: str) -> None:
    """g1pass-verdict-cosmology: the plugin ``cosmology.ucglef1`` files its
    evidence under ``cosmology``, where the verdict never looked."""
    short = plugin.split(".")[0]
    _seed_provenance(fake_artifacts, short, n=3)
    _old_log(fake_repo, f"{plugin} green\n")
    (fake_repo / "docs" / "qcompass" / "references.bib").write_text(
        f"@article{{qcompass-{short}-somebody-2019,\n  title = {{A paper}}\n}}\n",
    )
    for advantage in ({plugin: True}, {short: True}):
        (verdict,) = run_verdict(
            domains=[plugin], artifacts_root=fake_artifacts, repo_root=fake_repo,
            quantum_advantage_overrides=advantage,
        ).verdicts
        assert verdict.domain == plugin, "the report keeps the plugin's name"
        assert verdict.status == "DELIVERED", verdict.criteria


@pytest.mark.parametrize("bib", [
    "% @article{qcompass-hep-x-2024 would count\n", "@article{other-2024, note={see qcompass-hep-x-2024}}\n",
    "@article{qcompass-hepatology-2024, title={x}}\n",
])
def test_only_an_entry_of_the_domain_is_its_citation(fake_repo: Path, fake_artifacts: Path, bib: str) -> None:
    (fake_repo / "docs" / "qcompass" / "references.bib").write_text(bib)
    (verdict,) = run_verdict(domains=["hep"], artifacts_root=fake_artifacts, repo_root=fake_repo).verdicts
    assert not next(c for c in verdict.criteria if "citation" in c.name).met


def test_this_repository_s_bibliography_has_cosmology() -> None:
    repo = Path(__file__).resolve().parents[3]
    (verdict,) = run_verdict(domains=["cosmology.ucglef1"], repo_root=repo).verdicts
    assert next(c for c in verdict.criteria if "citation" in c.name).met


def test_the_written_report_is_sealed_and_an_edit_breaks_the_seal(
    fake_repo: Path, fake_artifacts: Path, tmp_path: Path,
) -> None:
    report = run_verdict(domains=["hep", "amo"], artifacts_root=fake_artifacts, repo_root=fake_repo)
    path, _ = write_report(report, out_dir=tmp_path / "verdict")
    text = path.read_text(encoding="utf-8")
    assert seal_state(text) == "sealed"
    assert yaml.safe_load(text)["verdicts"], "still the same YAML"
    assert seal_state(text.replace("PENDING", "DELIVERED", 1)) == "broken"
    assert seal_state(text + "extra: 1\n") == "broken"
    assert seal_state(text.rsplit("pipeline_seal", 1)[0]) == "none"


def test_quantum_advantage_override_flips_criterion(
    fake_repo: Path, fake_artifacts: Path,
) -> None:
    _seed_provenance(fake_artifacts, "chemistry", n=4)
    report_no_override = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
    )
    report_with_override = run_verdict(
        cutoff_days=90,
        domains=["chemistry"],
        artifacts_root=fake_artifacts,
        repo_root=fake_repo,
        quantum_advantage_overrides={"chemistry": True},
    )
    qa_no = next(
        c for c in report_no_override.verdicts[0].criteria
        if "quantum" in c.name
    )
    qa_yes = next(
        c for c in report_with_override.verdicts[0].criteria
        if "quantum" in c.name
    )
    assert qa_no.met is False
    assert qa_yes.met is True
