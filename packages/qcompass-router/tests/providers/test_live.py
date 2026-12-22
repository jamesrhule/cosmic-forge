"""One small job at each provider itself. Runs in ``live-providers.yml`` only (R8).

With ``QCOMPASS_LIVE_PROVIDER=NAME`` it sends one entangled pair through the
adapter to that provider, records the exchange without its secrets, and checks
the answer. Then it asks what the job cost and settles the reservation with it: the
live half of P2-02, whose comparison stands in the recording's label. It needs the provider's keys and a target that costs nothing, or
room under ``QCOMPASS_MAX_LIVE_SPEND_USD``: the adapter's own spend guard
decides. Without that variable nothing here is collected.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from qcompass_core.db import engine_from_env

from qcompass_router import reconcile
from qcompass_router.spend import SpendGuard

from . import tapes
from .jobs import JOBS, Job, assert_entangled, compared, distribution, finish

pytestmark = pytest.mark.live

# What each provider is asked for: its simulator where it has one in the cloud.
# IBM has none that this SDK offers, so its job goes to the least busy Heron
# device, on an instance IBM itself calls free.
TARGETS = {
    "ibm": "ibm_heron", "braket": "sv1", "azure-ionq": "ionq.simulator",
    "azure-quantinuum": "quantinuum.sim.h2-1sc", "ionq": "simulator", "iqm": "garnet:mock",
    "quera": "aquila", "pasqal": "EMU_FREE",
}
# Simulators that check a program and do not run it: IQM's mock returns counts
# that say nothing about the circuit, Quantinuum's syntax checker only zeros.
CHECKS_ONLY = frozenset({"iqm", "azure-quantinuum"})
SHOTS = 100


def test_an_entangled_pair_at_the_provider(provider: str) -> None:
    job, target = JOBS[provider], TARGETS[provider]
    keys, sent = tapes.secrets_of(job.adapter.name, os.environ), str(uuid.uuid4())
    about = {
        "provider": job.adapter.name, "target": target, "shots": SHOTS,
        "packages": tapes.versions(*job.packages), "recorded_on": tapes.today(),
        "commit": os.environ["GITHUB_SHA"],
        "run_url": f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
                   f"/actions/runs/{os.environ['GITHUB_RUN_ID']}",
        "note": "Our adapter at the provider itself.", "client_token": sent,
    }
    # A paid target is reserved in the deployment's ledger, so the cap holds over
    # every run of this workflow. Connected before anything is recorded.
    engine = engine_from_env() if os.environ.get("DATABASE_URL", "").strip() else None
    ledger = SpendGuard(engine) if engine is not None else None
    with tapes.record("live", provider, secrets=keys, about=about) as found:
        handle = job.adapter(guard=ledger).submit(job.program, SHOTS, target, client_token=sent)
        print(f"job {handle.job_id.rsplit('/', 1)[-1]} on {target}: {handle.metadata['estimate_basis']}")
        reader = job.adapter()
        finish(reader, handle, every_s=5.0, limit_s=float(os.environ.get("LIVE_LIMIT_S", "3000")))
        result = reader.result(handle)
        found["job_id"] = handle.job_id.rsplit("/", 1)[-1]
        bill, found["cost"] = compared(reader, handle, every_s=30.0, limit_s=600.0)
    print(f"cost: {found['cost']}")
    if engine is not None and bill.kind != "pending":
        with engine.begin() as conn:
            reconcile.record(conn, sent, bill, now=datetime.now(UTC))
    assert result.origin == "live" and not result.synthetic and result.raw
    assert sum(distribution(result).values()) == pytest.approx(1.0)
    if provider not in CHECKS_ONLY:
        assert_entangled(Job(job.adapter, target, job.program, SHOTS, job.packages), result, noise=0.25)
