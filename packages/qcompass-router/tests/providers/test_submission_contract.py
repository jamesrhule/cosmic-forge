"""What holds for every cloud adapter without its SDK, its keys or a network."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from qcompass_core.errors import BackendUnavailableError
from qcompass_core.protocols import QBackend

from qcompass_router import ALL_ADAPTERS, Router, RoutingDecision, providers
from qcompass_router.job_protocol import (
    JobState,
    MissingCredentials,
    OperationNotSupported,
    SpendRefused,
    SubmitRejected,
    SubmitUnknown,
    UnsupportedProgram,
)
from qcompass_router.providers import credentials
from qcompass_router.providers._cloud import CloudAdapter
from qcompass_router.providers.base import JobHandle
from qcompass_router.spend import SpendGuard
from tests.conftest import FakeAdapter

CLOUD = [a for a in ALL_ADAPTERS if issubclass(a, CloudAdapter)]
PACKAGE = Path(providers.__file__).parent
PLAN = Path(__file__).resolve().parents[4] / "docs/build/PLAN.md"


def test_nothing_in_the_providers_is_left_unwritten() -> None:
    """P2-01: no NotImplementedError in ``providers/``, and every cloud adapter has every step."""
    assert len(CLOUD) == 7
    for path in PACKAGE.glob("*.py"):
        assert "NotImplementedError" not in path.read_text(encoding="utf-8"), path.name
    for adapter in CLOUD:
        for step in ("_translate", "_send", "status", "cancel", "result", "_describe"):
            owner = next(c for c in adapter.__mro__ if step in vars(c))
            assert owner.__module__ not in ("qcompass_router.providers._cloud",
                                            "qcompass_router.providers.base"), (adapter, step)


def test_only_one_module_hands_text_to_a_circuit_parser() -> None:
    """Text a user sent may only reach Qiskit through ``circuits.parse_qasm`` (LESSONS)."""
    parsers = re.compile(r"\b(?:loads|load|from_qasm_str|from_qasm_file|from_abstract_repr|parse_raw|"
                         r"from_ir|eval|exec|compile)\(")
    found = {}
    for path in PACKAGE.glob("*.py"):
        text = re.sub(r"\bre\.compile\(|\bjson\.loads\(", "", path.read_text(encoding="utf-8"))
        if parsers.search(text):
            found[path.name] = parsers.findall(text)
    assert set(found) == {"circuits.py", "credentials.py"} | {
        # ``credentials.load``: reads the environment.
        n for n in found if n == "_cloud.py"}, found
    tree = ast.parse((PACKAGE / "circuits.py").read_text(encoding="utf-8"))
    callers = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
               for c in ast.walk(f) if isinstance(c, ast.Attribute) and c.attr == "loads"}
    assert callers == {"parse_qasm"}


def test_the_key_names_are_the_plans() -> None:
    part_6 = PLAN.read_text(encoding="utf-8").split("## PART 6")[1].split("## PART 7")[0]
    names = {n for needed in credentials.REQUIRED.values() for n in needed}
    assert names and all(f"`{n}`" in part_6 for n in names)
    assert set(credentials.REQUIRED) == {a.name for a in CLOUD}


@pytest.mark.parametrize("adapter", CLOUD)
def test_a_missing_key_is_named_and_nothing_is_sent(
    adapter: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adapter, "is_available", lambda self: True)
    cloud = adapter()
    assert cloud.missing_credentials() == credentials.REQUIRED[adapter.name]
    assert not cloud.can_submit()
    with pytest.raises(MissingCredentials) as missing:
        cloud.submit("OPENQASM 2.0;", 10, "anything")
    assert str(missing.value).split(", ") == [
        f"BLOCKED-ON-JAMES:{n}" for n in credentials.REQUIRED[adapter.name]]


@pytest.mark.parametrize("adapter", CLOUD)
def test_without_its_sdk_an_adapter_says_which_extra(
    adapter: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adapter, "is_available", lambda self: False)
    with pytest.raises(ImportError, match=rf"qcompass-router\[{adapter.name}\]"):
        adapter().submit("OPENQASM 2.0;", 10, "anything")


def test_no_free_hardware_without_an_account(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the SDKs installed and no keys, the router used to promise IBM's free tier."""
    from qcompass_router import BudgetExceeded, RouterRequest

    for adapter in CLOUD:
        monkeypatch.setattr(adapter, "is_available", lambda self: True)
    with pytest.raises(BudgetExceeded):
        Router().decide(RouterRequest(budget_usd=0.0, require_real_hardware=True))
    for name in credentials.REQUIRED["ibm"]:
        monkeypatch.setenv(name, "set")
    decision = Router().decide(RouterRequest(budget_usd=0.0, require_real_hardware=True))
    assert decision.provider == "ibm"


# ── one adapter with no provider behind it ─────────────────────────────────


class Scripted(CloudAdapter):
    """IonQ's name and prices, and a ``_send`` that does what the test says."""

    name = "ionq"
    kind = "cloud-ion"
    sdk = ("json",)
    simulators = ("simulator",)
    retired = {"aria": "gone"}  # noqa: RUF012
    raises: BaseException | None = None

    def _note(self, backend: str) -> str:
        return ""

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return 0.0

    def _translate(self, circuit: object, target: str) -> object:
        return circuit

    def _describe(self, program: object) -> dict[str, Any]:
        return {}

    def _send(self, connection: Any, program: Any, shots: int, target: str, token: str) -> Any:
        if self.raises is not None:
            raise self.raises
        return "job-1", {}


@pytest.fixture
def scripted(monkeypatch: pytest.MonkeyPatch) -> Scripted:
    monkeypatch.setenv("IONQ_API_KEY", "set")
    return Scripted()


def _http(status: int, *, wrapped: bool = False) -> BaseException:
    error: BaseException = RuntimeError("the provider's own words")
    error.response = SimpleNamespace(status_code=status)  # type: ignore[attr-defined]
    if wrapped:
        outer = RuntimeError("the SDK's words")
        outer.__cause__ = error
        return outer
    return error


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 429])
@pytest.mark.parametrize("wrapped", [False, True])
def test_a_4xx_means_no_job(scripted: Scripted, status: int, wrapped: bool) -> None:
    scripted.raises = _http(status, wrapped=wrapped)
    with pytest.raises(SubmitRejected, match=f"HTTP {status}") as refused:
        scripted.submit("x", 1, "simulator")
    assert "own words" not in str(refused.value), "a provider's text can name the account"


@pytest.mark.parametrize("error", [
    _http(408), _http(409), _http(500), _http(503), TimeoutError("t"), ConnectionError("c"), ValueError("v"),
])
def test_anything_else_may_have_made_one(scripted: Scripted, error: BaseException) -> None:
    scripted.raises = error
    with pytest.raises(SubmitUnknown, match="may exist"):
        scripted.submit("x", 1, "simulator")


@pytest.mark.parametrize("refusal", [_http(400), _http(429), SubmitRejected("no")])
def test_a_refused_repetition_says_nothing_about_the_first(scripted: Scripted, refusal: BaseException) -> None:
    """The answer of the first was lost, so its job may exist and what was reserved for it stays."""
    scripted.idempotent = True  # type: ignore[misc]  # elsewhere nothing is repeated, see the next test
    guard = scripted._guard = SpendGuard()
    scripted.raises = TimeoutError("t")
    with pytest.raises(SubmitUnknown):
        scripted.submit("x", 1, "simulator", client_token="t-1")
    scripted.raises = refusal
    with pytest.raises(SubmitUnknown, match="an earlier one with this token may exist"):
        scripted.submit("x", 1, "simulator", client_token="t-1")
    assert guard.held("t-1") is not None
    # One that was never sent before is refused, and its money is free, as ever.
    with pytest.raises(SubmitRejected):
        scripted.submit("x", 1, "simulator", client_token="t-2")
    assert guard.held("t-2") is None
    with pytest.raises(SubmitRejected):  # and a refused one leaves nothing in doubt
        scripted.submit("x", 1, "simulator", client_token="t-2")


def test_a_token_the_provider_does_not_know_again_is_sent_once(scripted: Scripted) -> None:
    """Whoever comes second with the same token may be an attempt that lost its lease."""
    guard = scripted._guard = SpendGuard()
    sent = []
    scripted._send = lambda *_a: sent.append(1) or ("job-1", {})  # type: ignore[method-assign]
    scripted.submit("x", 1, "simulator", client_token="t-1")
    with pytest.raises(SubmitUnknown, match="its job may exist"):
        scripted.submit("x", 1, "simulator", client_token="t-1")
    assert len(sent) == 1 and guard.held("t-1") is not None


@pytest.mark.parametrize("shots", [0, -1, 1.5, True, "10", 1_000_001])
def test_shots_are_a_sensible_whole_number(scripted: Scripted, shots: Any) -> None:
    with pytest.raises(UnsupportedProgram, match="shots"):
        scripted.submit("x", shots, "simulator")


def test_retired_and_unknown_backends_take_no_jobs(scripted: Scripted) -> None:
    with pytest.raises(BackendUnavailableError, match="takes no jobs: gone"):
        scripted.submit("x", 1, "aria")
    with pytest.raises(BackendUnavailableError, match="no backend 'nowhere'"):
        scripted.submit("x", 1, "nowhere")


def test_a_handle_survives_json(scripted: Scripted) -> None:
    handle = scripted.submit("x", 5, "simulator", client_token="t-1")
    assert (handle.client_token, handle.origin, handle.metadata["shots"]) == ("t-1", "live", 5)
    assert handle.metadata["estimate_usd"] == "0" and "IonQ API v0.4" in handle.metadata["estimate_basis"]
    assert JobHandle.from_dict({**handle.to_dict(), "added_later": 1}) == handle


def test_the_router_submits_through_the_adapter_it_chose(scripted: Scripted) -> None:
    router = Router([scripted])
    chosen = {"cost_estimate_usd": 0.0, "queue_time_s_estimate": 0.0, "fidelity_estimate": 1.0, "reason": ""}
    decision = RoutingDecision(provider="ionq", backend="simulator", **chosen)
    assert router.submit(decision, "x", 5, client_token="t-2").client_token == "t-2"
    scripted._guard = SpendGuard()
    with pytest.raises(SpendRefused):
        scripted.retired = {}
        router.submit(decision.model_copy(update={"backend": "aria"}), "x", 5)
    with pytest.raises(BackendUnavailableError, match="no provider"):
        router.submit(decision.model_copy(update={"provider": "ibm"}), "x", 5)


def test_a_backend_of_an_adapter_is_a_qbackend(scripted: Scripted) -> None:
    backend = scripted.get_backend("simulator")
    assert isinstance(backend, QBackend)
    assert (backend.provider, backend.name) == ("ionq", "simulator")
    assert backend.submit("x", shots=3).job_id == "job-1"
    with pytest.raises(OperationNotSupported, match="seed"):
        backend.submit("x", shots=3, seed=1)
    with pytest.raises(BackendUnavailableError):
        scripted.get_backend("nowhere")


def test_an_adapter_that_only_submits_says_what_it_cannot_do() -> None:
    """The 6A test doubles override ``submit`` alone."""
    fake = FakeAdapter("ionq", kind="cloud-ion", backends=["b"])
    handle = JobHandle("ionq", "b", "1")
    assert fake.can_submit() == fake.is_available()
    for step in (fake.status, fake.result, fake.cancel):
        with pytest.raises(OperationNotSupported):
            step(handle)


@pytest.mark.parametrize("url", ["https://api.ionq.co", "http://127.0.0.1.example.org", "http://10.0.0.1"])
def test_a_replica_is_on_this_machine(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        Scripted(replica_url=url)


def test_there_is_no_replica_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_PROVIDER_REPLICA_URL", "http://127.0.0.1:1")
    assert Scripted().submit("x", 1, "simulator").origin == "replica"
    monkeypatch.setenv("QCOMPASS_ENV", "production")
    with pytest.raises(ValueError, match="refused in production"):
        Scripted()


def test_a_state_is_final_or_not() -> None:
    assert {s for s in JobState if s.terminal} == {JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED}
