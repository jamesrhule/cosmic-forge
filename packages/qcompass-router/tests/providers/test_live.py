"""One small job at each provider itself. Runs in ``live-providers.yml`` only (R8).

With ``QCOMPASS_LIVE_PROVIDER=NAME`` it sends one entangled pair through the
adapter to that provider, records the exchange without its secrets, and checks
the answer. Then it asks what the job cost and settles the reservation with it: the
live half of P2-02, whose comparison stands in the recording's label. It needs the provider's keys and a target that costs nothing, or
room under ``QCOMPASS_MAX_LIVE_SPEND_USD``: the adapter's own spend guard
decides. Without that variable nothing here is collected.

A second test reads the calibration of one of the provider's devices (P2-03), which is
free, and keeps the document.
"""

from __future__ import annotations

import hashlib
import json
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


def _about(job: Job, target: str) -> dict[str, object]:
    return {
        "provider": job.adapter.name, "target": target,
        "packages": tapes.versions(*job.packages), "recorded_on": tapes.today(),
        "commit": os.environ["GITHUB_SHA"],
        "run_url": f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
                   f"/actions/runs/{os.environ['GITHUB_RUN_ID']}",
    }


def test_the_calibration_at_the_provider(provider: str) -> None:
    job = JOBS[provider]
    adapter = job.adapter()
    devices = adapter.calibrated_devices()
    if not devices:
        print(f"{provider}: its API gives no calibration")
        return
    found = adapter.read_calibration(devices[0])
    assert found is not None and found.raw is not None and found.origin == "live"
    figures = {f: getattr(found, f) for f in ("two_q_error", "readout_error", "t1_us", "t2_us")}
    print(f"{provider}: {len(devices)} devices; {devices[0]}: {figures}, "
          f"{found.two_q_failed} of {found.two_q_gates} gates out of service")
    text = tapes.scrub(found.raw, tapes.secrets_of(job.adapter.name, os.environ))
    tapes.check_clean(text, tapes.secrets_of(job.adapter.name, os.environ))
    path = tapes.CASSETTES / "live" / f"calibration-{provider}.json"
    path.write_text(text + "\n", encoding="utf-8")
    label = {**_about(job, devices[0]), "kind": "live", "synthetic": False, "figures": figures,
             "job_id": "none: a calibration was read", "note": f"{found.source}, read by our adapter.",
             "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    path.with_name(path.name + ".meta.json").write_text(json.dumps(label, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert all(v is None or v > 0 for v in figures.values())
    assert all(figures[f] is None or figures[f] < 0.5 for f in ("two_q_error", "readout_error"))
    if provider != "quera":  # Aquila publishes none of the four
        assert figures["two_q_error"] is not None and figures["readout_error"] is not None


def test_an_entangled_pair_at_the_provider(provider: str) -> None:
    job, target = JOBS[provider], TARGETS[provider]
    keys, sent = tapes.secrets_of(job.adapter.name, os.environ), str(uuid.uuid4())
    about = {**_about(job, target), "shots": SHOTS,
             "note": "Our adapter at the provider itself.", "client_token": sent}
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
