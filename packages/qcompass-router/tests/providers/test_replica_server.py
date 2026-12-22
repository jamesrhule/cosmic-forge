"""What must hold when a submission does not go as planned (SYNTHETIC: ``replica.py``)."""

from __future__ import annotations

import os

import pytest
from qcompass_core.errors import BackendUnavailableError

from qcompass_router.job_protocol import (
    JobNotFinished,
    JobState,
    OperationNotSupported,
    SpendRefused,
    SubmitRejected,
    SubmitUnknown,
)
from qcompass_router.providers import IBMAdapter, IonQAdapter, IQMAdapter
from qcompass_router.spend import SpendGuard

from .jobs import ASYMMETRIC, BELL, JOBS, SERVICE, ask, distribution, finish, tell, token

# One per service: what goes wrong is the service's, not the program's.
SERVICES = ("ibm", "braket", "azure-ionq", "ionq", "iqm", "pasqal")


def _created(base: str, name: str) -> int:
    return int(ask(base, f"/_replica/created?provider={SERVICE.get(name, name)}")["created"])


@pytest.fixture(autouse=True)
def _at_its_own_pace(replica: str) -> None:
    for name in SERVICES:
        tell(replica, name, quick=False, hold=False)


@pytest.mark.parametrize("name", [n for n in JOBS if n not in ("quera", "pasqal")])
def test_qubits_and_bits_keep_their_places(name: str, replica: str) -> None:
    """A Bell pair cannot show a reversed key; this circuit can: 010 (0.88) and 110 (0.12)."""
    job = JOBS[name]
    adapter = job.adapter()
    handle = adapter.submit(ASYMMETRIC, 1000, job.backend)
    finish(adapter, handle)
    p = distribution(adapter.result(handle))
    assert p.get("010", 0.0) == pytest.approx(0.882, abs=0.08)
    assert p.get("110", 0.0) == pytest.approx(0.118, abs=0.05)


@pytest.mark.parametrize("name", SERVICES)
def test_a_queued_job_is_cancelled_and_has_no_result(name: str, replica: str) -> None:
    job = JOBS[name]
    adapter = job.adapter()
    tell(replica, name, hold=True)
    try:
        handle = adapter.submit(job.program, 50, job.backend)
        assert adapter.status(handle).state is JobState.QUEUED
        with pytest.raises(JobNotFinished):
            adapter.result(handle)
        assert adapter.cancel(handle).state is JobState.CANCELLED
        assert adapter.cancel(handle).state is JobState.CANCELLED, "asking twice is harmless"
    finally:
        tell(replica, name, hold=False)


@pytest.mark.parametrize("name", SERVICES)
def test_a_refused_job_costs_nothing_and_leaves_nothing(name: str, replica: str) -> None:
    job, guard = JOBS[name], SpendGuard()
    before = _created(replica, name)
    tell(replica, name, answer="refuse")
    with pytest.raises(SubmitRejected, match="HTTP 400"):
        job.adapter(guard=guard).submit(job.program, 50, job.backend)
    assert _created(replica, name) == before and guard.spent("replica") == 0


@pytest.mark.parametrize("name", SERVICES)
def test_a_lost_answer_never_makes_a_second_job(name: str, replica: str) -> None:
    """The provider creates the job and the connection breaks. One job exists, and it is found."""
    job, guard = JOBS[name], SpendGuard()
    adapter, sent = job.adapter(guard=guard), token(f"lost-{name}")
    before = _created(replica, name)
    tell(replica, name, answer="lost")
    if name in ("azure-ionq", "braket"):
        # The SDKs repeat the request themselves, with the same token. How boto3
        # notices the loss depends on when the connection closed: it either
        # repeats at once, or gives up, and then the adapter's caller repeats.
        assert adapter.idempotent
        try:
            handle = adapter.submit(job.program, 50, job.backend, client_token=sent)
        except SubmitUnknown:
            handle = adapter.submit(job.program, 50, job.backend, client_token=sent)
    else:
        assert not adapter.idempotent
        with pytest.raises(SubmitUnknown, match="may exist"):
            adapter.submit(job.program, 50, job.backend, client_token=sent)
        if name == "iqm":  # it takes no token, so the job is lost, and not repeated
            with pytest.raises(OperationNotSupported):
                adapter.find(job.program, 50, job.backend, sent)
            assert _created(replica, name) == before + 1
            return
        handle = adapter.find(job.program, 50, job.backend, sent)
    assert _created(replica, name) == before + 1
    assert handle is not None and handle.client_token == sent
    finish(adapter, handle)
    assert sum(distribution(adapter.result(handle)).values()) == pytest.approx(1.0)


@pytest.mark.parametrize("name", [n for n in SERVICES if n not in ("iqm", "braket")])
def test_a_job_that_was_never_sent_is_not_found(name: str, replica: str) -> None:
    job = JOBS[name]
    assert job.adapter().find(job.program, 50, job.backend, token(f"never-{name}")) is None


@pytest.mark.parametrize("name", ["braket", "azure-ionq"])
def test_the_same_token_is_the_same_job_where_the_adapter_says_so(name: str, replica: str) -> None:
    job = JOBS[name]
    adapter = job.adapter()
    assert adapter.idempotent
    before = _created(replica, name)
    first = adapter.submit(job.program, 50, job.backend, client_token=token(f"twice-{name}"))
    again = adapter.submit(job.program, 50, job.backend, client_token=token(f"twice-{name}"))
    assert first.job_id == again.job_id and _created(replica, name) == before + 1


@pytest.mark.parametrize("name", ["ionq", "ibm", "pasqal"])
def test_a_server_error_after_the_job_was_created_is_not_a_refusal(name: str, replica: str) -> None:
    job, guard = JOBS[name], SpendGuard()
    adapter, sent = job.adapter(guard=guard), token(f"error-{name}")
    before = _created(replica, name)
    tell(replica, name, answer="error")
    if name == "ibm":
        # IBM's SDK repeats a POST after a 5xx: "the IBM Quantum API guarantees
        # that retrying on specific 5xx errors is safe" (api/session.py). The
        # replica gives no such guarantee, so it counts two.
        adapter.submit(job.program, 50, job.backend, client_token=sent)
        return
    with pytest.raises(SubmitUnknown):
        adapter.submit(job.program, 50, job.backend, client_token=sent)
    assert _created(replica, name) == before + 1, "the SDK repeated a request that creates a job"


def test_the_cap_refuses_before_the_provider_is_asked(
    replica: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "0")
    job = JOBS["braket"]
    before = _created(replica, "braket")
    with pytest.raises(SpendRefused, match="allows \\$0.00 in total") as refusal:
        job.adapter().submit(job.program, 100, job.backend)
    assert refusal.value.code == "LIVE_SPEND_CAP" and _created(replica, "braket") == before


def test_an_ibm_instance_that_is_not_free_has_no_price(
    replica: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """IBM is free only because IBM says so of this instance; the seed's rate names no source."""
    adapter = IBMAdapter()
    instances = [{**i, "pricing_type": "paygo"} for i in adapter._service().instances()]
    monkeypatch.setattr(adapter._service(), "instances", lambda: instances)
    with pytest.raises(SpendRefused, match="no published price"):
        adapter.submit(BELL, 10, "ibm_manila")


def test_iqm_is_free_only_if_the_operator_says_so(replica: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QCOMPASS_FREE_PLAN_PROVIDERS")
    with pytest.raises(SpendRefused, match="no published price"):
        IQMAdapter().submit(BELL, 10, "iqm_garnet")


def test_a_family_name_goes_to_a_device_of_that_family(replica: str) -> None:
    assert IBMAdapter()._target("ibm_heron") == "ibm_fez"
    with pytest.raises(BackendUnavailableError, match="Eagle"):
        IBMAdapter()._target("ibm_eagle")


def test_hardware_counts_come_from_the_provider(replica: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """IonQ hardware returns a histogram of shots and a price; both are kept as given."""
    monkeypatch.setattr("qcompass_router.spend.FREE_TARGETS", {("ionq", "qpu.forte-1"): "test"})
    adapter = IonQAdapter()
    tell(replica, "ionq", bill={"amount": 0.5, "unit": "usd"})
    handle = adapter.submit(ASYMMETRIC, 500, "qpu.forte-1")
    tell(replica, "ionq", bill={})
    finish(adapter, handle)
    result = adapter.result(handle)
    assert result.counts is not None and sum(result.counts.values()) == result.shots == 500
    assert set(result.counts) == {"010", "110"}
    assert (result.billed_usd, result.billed_source) == (0.5, "IonQ GET /jobs/{id}/cost")


def test_a_replica_never_gets_a_real_key(replica: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONQ_API_KEY", "a-real-key")
    assert IonQAdapter()._keys() == {"IONQ_API_KEY": "replica-ionq-api-key"}
    monkeypatch.setenv("IQM_TOKEN", "a-real-token")
    with pytest.raises(ValueError, match="never sent a real token"):
        IQMAdapter().submit(BELL, 10, "iqm_garnet")
    assert "a-real-key" not in os.environ["QCOMPASS_PROVIDER_REPLICA_URL"]
