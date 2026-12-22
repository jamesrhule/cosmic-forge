"""g1-geometry-eval: a tenant's geometry and basis, from the submit route to the worker.

The unit tests are in ``packages/qcompass-core/tests/test_molecule.py`` and
``packages/qfull-chemistry/tests/test_geometry_text.py``; this one takes the
way a request takes, through the API, the queue, the job's own process and
back.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_domain_results import api, gen  # noqa: F401  (api is a fixture)

from ucgle_f1.jobs import JobQueue
from ucgle_f1.worker import Worker


@pytest.mark.parametrize("field", ["geometry", "basis"])
def test_code_in_a_chemistry_run_is_refused_and_never_runs(
    api: Any, field: str, tmp_path: Path,  # noqa: F811
) -> None:
    client, headers = api
    marker = tmp_path / "executed"
    code = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    problem = {
        "molecule": "H2", "geometry": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g", "reference": "FCI",
        field: {"geometry": f"H 0 0 0; H 0 0 {code}", "basis": f"H S\n1.0 {code}\n"}[field],
    }
    base = "/api/qcompass/domains/chemistry/runs"
    submitted = client.post(base, json=problem, headers=headers)
    if submitted.status_code == 202:
        assert Worker(JobQueue(), ("cpu",)).run_once()
        assert not marker.exists(), "the worker ran the tenant's text"
        run = client.get(f"{base}/{submitted.json()['runId']}", headers=headers).json()
        assert run["status"] == "failed"
        assert run.get("energies") is None
        said = json.dumps(run["failure"])
    else:  # the submit check may refuse it already
        assert submitted.status_code == 422
        said = submitted.text
    assert not marker.exists(), "the worker ran the tenant's text"
    assert field in said
    assert "__import__" not in said, "the refusal repeats nothing of the text"
