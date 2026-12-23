#!/usr/bin/env python3
"""Real domain-run responses for the frontend's result components (Gate 1).

For each of the seven non-cosmology domains this submits real jobs through
the compute API, lets the worker run them (each in its own child process, on
a throwaway Postgres), and writes the JSON that
``GET /api/qcompass/domains/{domain}/runs/{id}`` returns to
``src/components/results/__tests__/fixtures/api-runs.json``.

The vitest ``src/components/results/__tests__/apiRuns.test.tsx`` renders that
exact JSON with ``DomainResult``; ``backend/tests/test_domain_results.py``
re-runs every case and fails when the committed file no longer matches. The
two sides are therefore tested against each other on real worker output, not
on fixtures written by hand (docs/build/LESSONS.md).

Only what differs between two runs of the same job is normalised: run ids and
timestamps. Numbers are stored as computed and compared to a relative
tolerance, because the last digits depend on the BLAS build.

Usage: ``uv run python scripts/gen_domain_results.py [--check]``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "components" / "results" / "__tests__" / "fixtures" / "api-runs.json"

REL_TOL = 1e-7
ABS_TOL = 1e-9

LEARNED_WARNING = (
    "Hamiltonian fitted to measured correlators; the energies are not a first-principles prediction."
)

# name -> (domain, problem). Small sizes: every case runs in seconds.
CASES: dict[str, tuple[str, dict[str, Any]]] = {
    "chemistry-h2": ("chemistry.molecular", {"molecule": "H2", "backend_preference": "classical"}),
    # DMRG in quimb: block2's runner is in no image, and the run says what computed it.
    "chemistry-h2-dmrg": (
        "chemistry.molecular", {"molecule": "H2", "reference": "DMRG", "backend_preference": "classical"},
    ),
    # The engine itself says it has no classical reference.
    "chemistry-femoco": ("chemistry.molecular", {"molecule": "FeMoco_toy", "backend_preference": "classical"}),
    "condmat-heisenberg": (
        "condmat.lattice", {"kind": "heisenberg", "backend_preference": "classical", "heisenberg": {"L": 6}},
    ),
    # Kernels that leave part of the problem out: the number carries a note.
    "condmat-hubbard": (
        "condmat.lattice", {"kind": "hubbard", "backend_preference": "classical", "hubbard": {"L": [2, 1]}},
    ),
    "condmat-frustrated": (
        "condmat.lattice", {"kind": "frustrated", "backend_preference": "classical", "frustrated": {"L": 6}},
    ),
    "condmat-otoc": (
        "condmat.lattice", {"kind": "otoc", "backend_preference": "classical", "otoc": {"L": 4, "n_steps": 5}},
    ),
    "hep-schwinger": (
        "hep.lattice",
        {"kind": "schwinger", "backend_preference": "classical", "schwinger": {"L": 4, "m": 0.1, "theta": 0.5}},
    ),
    # A structural kind with no kernel: every observable is "unavailable".
    "hep-zn": (
        "hep.lattice", {"kind": "zN", "backend_preference": "classical", "zN": {"N": 3, "Lx": 2, "Ly": 2}},
    ),
    "nuclear-0nubb": (
        "nuclear.structure",
        {"kind": "zero_nu_bb_toy", "backend_preference": "classical", "zero_nu_bb_toy": {"L": 4}},
    ),
    "nuclear-mixing": (
        "nuclear.structure",
        {"kind": "effective_hamiltonian", "backend_preference": "classical",
         "effective_hamiltonian": {"search": "heavy_neutrino_mixing", "mixing_angle": 0.05}},
    ),
    # A seeded random matrix, not a shell-model calculation (R7).
    "nuclear-ncsm": (
        "nuclear.structure",
        {"kind": "ncsm_matrix_element", "backend_preference": "classical", "ncsm_matrix_element": {"N_max": 4}},
    ),
    "amo-rydberg": (
        "amo.rydberg",
        {"kind": "rydberg_ground_state", "backend_preference": "classical", "rydberg_ground_state": {"L": 4}},
    ),
    "amo-mis": (
        "amo.rydberg",
        {"kind": "mis_toy", "backend_preference": "classical",
         "mis_toy": {"n_nodes": 5, "edges": [[0, 1], [1, 2], [2, 3], [3, 4]]}},
    ),
    "gravity-sparse": (
        "gravity.syk", {"kind": "syk_sparse", "syk_sparse": {"N": 8, "sparsity": 0.5}},
    ),
    # The kernel has no GSE and draws another ensemble.
    "gravity-jt-gse": (
        "gravity.syk", {"kind": "jt_matrix", "jt_matrix": {"matrix_size": 16, "ensemble": "GSE"}},
    ),
    "gravity-learned": (
        "gravity.syk",
        {"kind": "syk_dense", "syk_dense": {"N": 8}, "is_learned_hamiltonian": True,
         "provenance_warning": LEARNED_WARNING},
    ),
    "statmech-ising": (
        "statmech.sampling", {"kind": "metropolis_ising", "metropolis_ising": {"L": 4}},
    ),
    "statmech-tfd": ("statmech.sampling", {"kind": "tfd", "tfd": {"L": 4}}),
    "statmech-qae": ("statmech.sampling", {"kind": "qae", "qae": {"n_samples": 4096}}),
    # Accepted by the problem model, refused by the kernel: a failed run.
    "hep-too-large": (
        "hep.lattice", {"kind": "schwinger", "backend_preference": "classical", "schwinger": {"L": 12}},
    ),
}
FAILING = {"hep-too-large"}

DOMAINS = (
    "chemistry.molecular", "condmat.lattice", "hep.lattice", "nuclear.structure",
    "amo.rydberg", "gravity.syk", "statmech.sampling",
)
assert {d for d, _ in CASES.values()} == set(DOMAINS)

_RUN_ID = re.compile(r"\b(qc_?[a-z]+)_[0-9a-f]{12}\b")
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:00)")
_FIXED_TIME = "2026-01-01T00:00:00Z"


def _normalise(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return {k: _normalise(v, name) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalise(v, name) for v in obj]
    if isinstance(obj, str):
        return _TIME.sub(_FIXED_TIME, _RUN_ID.sub(rf"\1_{name}", obj))
    return obj


def run_case(client: Any, headers: dict[str, str], worker: Any, name: str) -> dict[str, Any]:
    """Submit one case, run it with the worker, and return the API's stored response."""
    domain, problem = CASES[name]
    base = f"/api/qcompass/domains/{domain}/runs"
    resp = client.post(base, json=problem, headers=headers)
    if resp.status_code != 202:
        raise RuntimeError(f"{name}: submit answered {resp.status_code}: {resp.text}")
    run_id = resp.json()["runId"]
    if not worker.run_once():
        raise RuntimeError(f"{name}: the worker claimed nothing")
    got = client.get(f"{base}/{run_id}", headers=headers)
    if got.status_code != 200:
        raise RuntimeError(f"{name}: GET answered {got.status_code}: {got.text}")
    body: dict[str, Any] = got.json()
    want = "failed" if name in FAILING else "completed"
    if body["status"] != want:
        raise RuntimeError(f"{name}: the run ended {body['status']}, expected {want}: {body}")
    return _normalise(body, name)  # type: ignore[no-any-return]


def api_client(tenant: str = "acme") -> tuple[Any, dict[str, str]]:
    """The API in-process, with a token for ``tenant`` on the enterprise plan (no run caps)."""
    import psycopg
    from fastapi.testclient import TestClient
    from ucgle_f1.m8_agent.auth import get_auth_store
    from ucgle_f1.m8_agent.server import build_app

    token = get_auth_store().issue(tenant, scopes=["read", "run"])
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "update public.tenants set subscription_tier = 'enterprise' where slug = %s", (tenant,),
        )
    headers = {"Authorization": f"Bearer {token.token_id}", "X-QCompass-Tenant": tenant}
    return TestClient(build_app()), headers


def generate() -> dict[str, Any]:
    from ucgle_f1.jobs import JobQueue
    from ucgle_f1.worker import Worker

    # With the block2 runner the DMRG run would say that block2 computed it; no image has one.
    os.environ.pop("QCOMPASS_GPL_RUNNERS_DIR", None)
    client, headers = api_client()
    worker = Worker(JobQueue(), ("cpu",))
    return {
        "generatedBy": "scripts/gen_domain_results.py",
        "what": "GET /api/qcompass/domains/{domain}/runs/{id} after a real worker run; ids and times normalised",
        "runs": {name: run_case(client, headers, worker, name) for name in CASES},
    }


def differences(got: Any, want: Any, where: str = "$") -> list[str]:
    """Where ``got`` differs from ``want``; numbers within REL_TOL/ABS_TOL are equal."""
    if isinstance(want, dict) and isinstance(got, dict):
        out = [f"{where}.{k}: only in the {'new' if k in got else 'committed'} file" for k in sorted(set(got) ^ set(want))]
        for k in sorted(set(got) & set(want)):
            out += differences(got[k], want[k], f"{where}.{k}")
        return out
    if isinstance(want, list) and isinstance(got, list):
        if len(got) != len(want):
            return [f"{where}: {len(got)} items, committed {len(want)}"]
        return [d for i, (g, w) in enumerate(zip(got, want, strict=True)) for d in differences(g, w, f"{where}[{i}]")]
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in (got, want))
    if numbers and math.isclose(got, want, rel_tol=REL_TOL, abs_tol=ABS_TOL):
        return []
    return [] if got == want else [f"{where}: {got!r}, committed {want!r}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the file is stale")
    parser.add_argument("--out", type=Path, default=OUT, help="where to write (default: the committed file)")
    args = parser.parse_args()
    from ucgle_f1.db.pytest_plugin import scratch_database

    with tempfile.TemporaryDirectory(prefix="qcompass-gen-") as state, scratch_database() as url:
        if not url:
            print("BLOCKED-ON-JAMES:DATABASE_URL (no Postgres binaries and no TEST_DATABASE_URL)", file=sys.stderr)
            return 2
        os.environ.update(
            UCGLE_F1_STATE_DIR=f"{state}/state", UCGLE_F1_ARTIFACTS=f"{state}/artifacts",
            QCOMPASS_ARTIFACTS=f"{state}/qcompass",
        )
        # Provenance uploads report BLOCKED instead of calling out (R8).
        os.environ.pop("SUPABASE_SERVICE_ROLE_KEY", None)
        data = generate()
    if args.check:
        stale = differences(data, json.loads(OUT.read_text(encoding="utf-8"))) if OUT.exists() else ["missing"]
        for line in stale[:40]:
            print(line, file=sys.stderr)
        if stale:
            print(f"stale: {OUT.relative_to(ROOT)}; run scripts/gen_domain_results.py", file=sys.stderr)
        return 1 if stale else 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
