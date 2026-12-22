"""Each provider's calibration read through its real SDK (P2-03).

What answers is ``replica.py``: invented figures, stored as ``origin='replica'``, which
the drift gate of a live router never counts. One test reads a snapshot of a processor
that IBM published inside its SDK. The gate itself, on recorded live data, is in
``../test_calibration_recorded.py``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from importlib import resources
from typing import Any

import pytest
from sqlalchemy import Engine, text
from ucgle_f1.jobs import JobQueue, reset_queue
from ucgle_f1.m8_agent.auth import get_auth_store, reset_auth_store
from ucgle_f1.qpu_jobs import enqueue_qpu_job
from ucgle_f1.worker import Worker

from qcompass_router import calibration_pull
from qcompass_router.calibration import CalibrationCache, CalibrationDrift, DeviceCalibration
from qcompass_router.calibration_sources import from_ibm
from qcompass_router.job_protocol import OperationNotSupported
from qcompass_router.providers import (
    BraketAdapter,
    IBMAdapter,
    IonQAdapter,
    IQMAdapter,
    QueraAdapter,
)
from qcompass_router.router import Router, RouterRequest

from .jobs import BELL, ask, tell


@pytest.fixture
def quiet(replica: str) -> Iterator[str]:
    yield replica
    for name in ("ibm", "ionq", "iqm", "braket"):
        tell(replica, name, worse=1)


def _read(adapter: Any, device: str, when: datetime | None = None) -> DeviceCalibration:
    found = adapter.read_calibration(device, when)
    assert found is not None and (found.provider, found.backend) == (adapter.name, device)
    assert found.origin == "replica" and found.raw is not None and len(found.raw_sha256) == 64
    assert found.calibrated_at is not None and found.calibrated_at <= found.recorded_at
    return found


def test_ibms_own_snapshot_of_a_processor() -> None:
    """Against figures worked out from the same file without our parser."""
    folder = resources.files("qiskit_ibm_runtime.fake_provider.backends")
    made = {}
    for name in ("kingston", "kyoto"):
        properties = json.loads(folder.joinpath(name, f"props_{name}.json").read_text(encoding="utf-8"))
        made[name] = from_ibm(properties, backend=f"ibm_{name}", at=datetime(2026, 4, 15, tzinfo=UTC))
    kingston = made["kingston"]
    # 0.0018035 over the couplers in service; with the 7 failed ones it would be 0.0018277.
    assert kingston.two_q_error == pytest.approx(0.0018035033702715197, rel=1e-12)
    assert kingston.readout_error == pytest.approx(0.00952, abs=5e-6)
    assert (round(kingston.t1_us or 0, 1), round(kingston.t2_us or 0, 1)) == (282.8, 144.2)
    assert (kingston.two_q_gates, kingston.two_q_failed) == (176, 7)
    assert kingston.calibrated_at == datetime(2026, 4, 15, 7, 15, 15, tzinfo=UTC)
    # IBM marks every gate of Kyoto as failed in its snapshot.
    kyoto = made["kyoto"]
    assert (kyoto.two_q_error, kyoto.two_q_gates, kyoto.two_q_failed) == (None, 144, 144)


def test_ibm_now_and_earlier(quiet: str) -> None:
    adapter = IBMAdapter()
    assert adapter.calibrated_devices() == ("ibm_fez", "ibm_manila")
    now = _read(adapter, "ibm_fez")
    assert now.family == "ibm_heron" and now.two_q_gates == 176 and now.t1_us and now.t1_us > 50
    # The replica dates a snapshot twenty minutes before the time asked for.
    when = datetime.now(UTC) - timedelta(days=2)
    earlier = _read(adapter, "ibm_fez", when)
    assert earlier.recorded_at == when and earlier.calibrated_at is not None
    assert abs((when - earlier.calibrated_at) - timedelta(minutes=20)) < timedelta(seconds=1)
    assert earlier.raw_sha256 != now.raw_sha256
    assert earlier.t1_us == now.t1_us and earlier.two_q_error != now.two_q_error


def test_braket_and_quera(quiet: str) -> None:
    adapter = BraketAdapter()
    assert {"sv1", "dm1"}.isdisjoint(adapter.calibrated_devices())
    garnet = _read(adapter, "iqm_garnet")
    assert garnet.two_q_error == pytest.approx(0.006, rel=0.031)
    assert garnet.readout_error == pytest.approx(0.02)
    assert (garnet.t1_us, garnet.t2_us) == (pytest.approx(40.0), pytest.approx(10.0)), "seconds in the document"
    with pytest.raises(OperationNotSupported):
        adapter.read_calibration("iqm_garnet", datetime.now(UTC))
    aquila = _read(QueraAdapter(), "aquila")
    assert (aquila.two_q_error, aquila.readout_error, aquila.t1_us, aquila.t2_us) == (None,) * 4
    assert "rabiFrequencyErrorRel" in str(aquila.raw), "what it does publish is kept"


def test_iqm(quiet: str) -> None:
    garnet = _read(IQMAdapter(), "iqm_garnet")
    assert garnet.two_q_error == pytest.approx(0.006, rel=0.031)
    assert garnet.readout_error == pytest.approx(0.02)
    assert (garnet.t1_us, garnet.t2_us) == (pytest.approx(40.0), pytest.approx(10.0))
    assert (garnet.two_q_gates, garnet.two_q_failed) == (4, 0)


def test_ionq_without_a_key(quiet: str, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = IonQAdapter()
    monkeypatch.setattr(IonQAdapter, "_keys", lambda self: pytest.fail("no key is needed to read"))
    now = _read(adapter, "qpu.forte-1")
    assert now.two_q_error == pytest.approx(0.005, rel=0.031), "the generated model leaves 2q out of its fields"
    assert (now.t1_us, now.t2_us) == (1e8, 1e6)
    when = datetime.now(UTC) - timedelta(days=9)
    earlier = _read(adapter, "qpu.forte-1", when)
    assert earlier.calibrated_at is not None and when - timedelta(days=3) < earlier.calibrated_at <= when


def test_the_daily_read_fills_a_week_and_the_gate_uses_it(quiet: str, pg_engine: Engine) -> None:
    cache = CalibrationCache(pg_engine, replica=True)
    adapters = [IBMAdapter(), IQMAdapter(), IonQAdapter()]
    said = calibration_pull.pull(cache, adapters)
    assert said["ibm"].to_dict() == {"devices": 2, "earlier_days": 14}
    assert said["ionq"].to_dict() == {"devices": 2, "earlier_days": 14}
    assert said["iqm"].to_dict() == {"devices": 1, "not_offered": ["iqm_emerald"]}
    # Running it again the same day reads nothing twice.
    again = calibration_pull.pull(cache, adapters)
    assert again["ibm"].to_dict() == {"unchanged": 2}
    with pg_engine.connect() as conn:
        kept, documents, orphans = conn.execute(text(
            "select (select count(*) from public.router_calibration_devices), "
            "(select count(*) from public.router_calibration_raw), "
            "(select count(*) from public.router_calibration_devices d where not exists "
            " (select 1 from public.router_calibration_raw r where r.sha256 = d.raw_sha256))")).one()
    assert (kept, orphans) == (33, 0) and documents <= kept

    states = {(p, b): cache.assess(p, b).state for p, b in (
        ("ibm", "ibm_fez"), ("ibm", "ibm_manila"), ("ionq", "qpu.forte-1"), ("iqm", "iqm_garnet"))}
    assert states == {("ibm", "ibm_fez"): "no drift", ("ibm", "ibm_manila"): "no drift",
                      ("ionq", "qpu.forte-1"): "no drift", ("iqm", "iqm_garnet"): "no history"}
    # A live router does not see a replica's figures at all (R7).
    assert CalibrationCache(pg_engine).assess("ibm", "ibm_fez").state == "no calibration"


def test_a_device_that_got_worse_is_refused_before_anything_is_sent(quiet: str, pg_engine: Engine) -> None:
    cache = CalibrationCache(pg_engine, replica=True)
    tell(quiet, "ibm", worse=5)
    calibration_pull.pull(cache, [IBMAdapter()])
    created = ask(quiet, "/_replica/created?provider=ibm")["created"]
    adapter = IBMAdapter(calibration=cache)
    for backend in ("ibm_heron", "ibm_fez", "ibm_manila"):  # the family has one device, fez
        with pytest.raises(CalibrationDrift) as refused:
            adapter.submit(BELL, 10, backend)
        assert refused.value.metric == "two_q_error"
    assert ask(quiet, "/_replica/created?provider=ibm")["created"] == created
    decision = Router(providers=[adapter], calibration=cache).decide(
        RouterRequest(shots=10, budget_usd=0.0, require_real_hardware=True))
    assert decision.calibration is not None and decision.backend != "ibm_heron"
    assert [e["backend"] for e in decision.calibration["excluded_for_drift"]] == ["ibm_heron"]
    assert "There is no calibration for it." in decision.reason, "the seed names devices this account lacks"


def test_a_family_leaves_out_the_device_that_drifts(quiet: str, pg_engine: Engine) -> None:
    """Of the account's Herons only fez has a calibration; a second one is written down by hand."""
    from qcompass_core.errors import BackendUnavailableError

    cache = CalibrationCache(pg_engine, replica=True)
    tell(quiet, "ibm", worse=5)
    calibration_pull.pull(cache, [IBMAdapter()])
    now = datetime.now(UTC)
    for n in range(8):
        cache.record_device(DeviceCalibration("ibm", "ibm_elsewhere", now - timedelta(days=n), 0.002, 0.01,
                                              200.0, 100.0, family="ibm_heron"))
    adapter = IBMAdapter(calibration=cache)
    assert adapter._drifting("ibm_heron") == {"ibm_fez"}
    # The other one is not on this account, so the family has nothing left.
    with pytest.raises(BackendUnavailableError, match="besides ibm_fez, whose calibration drifts"):
        adapter.submit(BELL, 10, "ibm_heron")
    assert IBMAdapter()._target("ibm_heron") == "ibm_fez", "without a history nothing is left out"


# ── through the worker ─────────────────────────────────────────────────────


@pytest.fixture
def queue(pg_engine: Engine, quiet: str, monkeypatch: pytest.MonkeyPatch) -> JobQueue:
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "qpu")
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    reset_auth_store()
    reset_queue()
    with pg_engine.begin() as conn:
        conn.execute(text("delete from public.jobs"))
    return JobQueue(pg_engine)


def _turn(queue: JobQueue) -> bool:
    with queue.engine.begin() as conn:
        conn.execute(text("update public.jobs set scheduled_at = now() where status = 'queued'"))
    return Worker(queue, ("qpu",), memory_bytes=6 << 30).run_once()


def test_the_daily_job_and_the_calibration_a_job_ran_on(queue: JobQueue, quiet: str) -> None:
    """What pg_cron queues, done by a real worker; then a job that carries the snapshot (R7)."""
    with queue.engine.begin() as conn:
        command = conn.execute(text(
            "select command from cron.job where jobname = 'qcompass_calibration_pull_daily'")).scalar_one()
        conn.execute(text(command))
    assert _turn(queue)
    with queue.engine.connect() as conn:
        status, cls, result, error = conn.execute(text(
            "select status::text, compute_class::text, result, error from public.jobs "
            "where kind = 'calibration.pull'")).one()
    assert (status, cls, error) == ("succeeded", "qpu", None)
    assert result["ibm"] == {"devices": 2, "earlier_days": 14}
    assert result["azure"] == {"note": "its API gives no calibration"}
    assert result["quera"] == {"devices": 1}

    tenant = str(get_auth_store().ensure_tenant("acme"))
    with queue.engine.begin() as conn:
        conn.execute(text("update public.tenants set subscription_tier = 'enterprise'"))
        conn.execute(text("delete from public.router_calibration_devices where backend = 'ibm_manila'"))
    for backend, device in (("ibm_heron", "ibm_fez"), ("ibm_manila", "ibm_manila")):
        run_id = enqueue_qpu_job(queue, tenant_uuid=tenant, provider="ibm", backend=backend, shots=10,
                                 program={"kind": "openqasm", "source": BELL})
        assert _turn(queue)
        with queue.engine.connect() as conn:
            kept = conn.execute(text("select calibration from public.qpu_jobs where run_id = :r"),
                                {"r": run_id}).scalar_one()
        # For manila there was none: it was read when the job had been sent.
        assert (kept["backend"], kept["origin"]) == (device, "replica") and kept["raw_sha256"]
        with queue.engine.begin() as conn:
            conn.execute(text("delete from public.jobs where run_id = :r"), {"r": run_id})
