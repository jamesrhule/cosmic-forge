"""What the seven cloud adapters share: keys, the spend cap, and one submit path.

``submit`` is written once, here. In order: the program is translated and
checked, its price is found and reserved (:mod:`qcompass_router.spend`), and only then
the provider is called, once. With a calibration history (``calibration``) a device
that drifts is refused before any of that. An error is then sorted into "the provider
refused it" (the reservation is released) and "nobody knows" (it is kept, and
nothing is sent again).

**Replica.** With ``replica_url`` (or ``QCOMPASS_PROVIDER_REPLICA_URL``) an
adapter's real SDK talks to our loopback stand-in for the provider instead.
Its handles and results say ``origin="replica"`` and are synthetic (R7). Only a
loopback address is accepted, and never where ``QCOMPASS_ENV=production``.
"""

from __future__ import annotations

import os
import uuid
from abc import abstractmethod
from datetime import UTC, datetime
from typing import Any, ClassVar
from urllib.parse import urlsplit

from qcompass_core.errors import BackendUnavailableError

from .. import pricing_stub, spend
from ..calibration import CalibrationCache, DeviceCalibration, assert_no_drift
from ..job_protocol import (
    Bill,
    JobFailed,
    JobNotFinished,
    JobResult,
    JobState,
    JobStatus,
    Origin,
    SubmitRejected,
    SubmitUnknown,
    UnsupportedProgram,
)
from . import credentials
from .base import AdapterBackend, BackendInfo, JobHandle, ProviderAdapter, ProviderKind

REPLICA_ENV = "QCOMPASS_PROVIDER_REPLICA_URL"
MAX_SHOTS = 1_000_000


class CloudAdapter(ProviderAdapter):
    """Base of the adapters whose jobs run at a provider."""

    # Modules whose import makes the adapter quotable; any one is enough.
    sdk: ClassVar[tuple[str, ...]]
    # Targets a job can be sent to besides the priced backends of the seed.
    simulators: ClassVar[tuple[str, ...]] = ()
    # Hardware the seed has no price for. The spend cap refuses it (no published
    # price) until the seed names one or the account is free.
    devices: ClassVar[tuple[str, ...]] = ()
    # Sending the same client token again cannot create a second job.
    idempotent: ClassVar[bool] = False
    # The provider can say what the calibration was at an earlier time.
    calibration_history: ClassVar[bool] = False

    def __init__(
        self, *, replica_url: str | None = None, guard: spend.SpendGuard | None = None,
        calibration: CalibrationCache | None = None,
    ) -> None:
        self._replica_url = _loopback(replica_url or os.environ.get(REPLICA_ENV, "").strip() or None)
        self._guard = guard if guard is not None else spend.SpendGuard()
        self._calibration = calibration

    # ── quoting ──────────────────────────────────────────────────

    def is_available(self) -> bool:
        for module in self.sdk:
            try:
                __import__(module)
            except ImportError:
                continue
            return True
        return False

    def _info(self, entry: pricing_stub.PricingEntry) -> BackendInfo:
        return BackendInfo(
            name=entry.backend, provider=self.name, kind=self._kind_of(entry.backend),
            fidelity_estimate=entry.fidelity_estimate,
            queue_time_s_estimate=entry.queue_time_s_estimate,
            free_tier=entry.is_free_tier, simulator=entry.backend in self.simulators,
            notes=self._note(entry.backend),
        )

    def _kind_of(self, backend: str) -> ProviderKind:
        return self.kind

    @abstractmethod
    def _note(self, backend: str) -> str:
        """One line about ``backend`` for :class:`BackendInfo`."""

    def list_backend_infos(self) -> list[BackendInfo]:
        return [self._info(e) for e in pricing_stub.list_entries() if e.provider == self.name]

    def get_backend(self, name: str) -> Any:
        if name in (*self.simulators, *self.devices):
            return AdapterBackend(self, name)
        return super().get_backend(name)

    # ── keys and endpoint ────────────────────────────────────────

    @property
    def origin(self) -> Origin:
        return "replica" if self._replica_url else "live"

    def missing_credentials(self) -> tuple[str, ...]:
        return () if self._replica_url else credentials.missing(self.name)

    def _keys(self) -> dict[str, str]:
        """The account's keys. A replica gets placeholders, never the real ones."""
        if self._replica_url:
            return {name: f"replica-{name.lower().replace('_', '-')}"
                    for name in credentials.REQUIRED[self.name]}
        return credentials.load(self.name)

    # ── submit ───────────────────────────────────────────────────

    def submit(
        self, circuit: object, shots: int, backend: str, *, client_token: str | None = None,
    ) -> JobHandle:
        """Send ``circuit`` once, within the live-spend cap; return its handle.

        ``client_token`` names the job for :meth:`find`; one is made if absent. With the
        token of a submission nobody confirmed this is a repetition (only where
        :attr:`idempotent` holds): it reserves nothing twice, and if it is refused that says
        nothing about the first, so it is a :class:`SubmitUnknown` too. Elsewhere a token
        whose price is held already is never sent again.

        Raises ``ImportError`` (no SDK), :class:`MissingCredentials`,
        :class:`CalibrationDrift`, :class:`UnsupportedProgram`,
        ``BackendUnavailableError``, :class:`SpendRefused`, :class:`SubmitRejected`
        or :class:`SubmitUnknown`. Only the last may have created a job.
        """
        if isinstance(shots, bool) or not isinstance(shots, int) or not 1 <= shots <= MAX_SHOTS:
            msg = f"shots must be a whole number from 1 to {MAX_SHOTS}."
            raise UnsupportedProgram(msg)
        if not self.is_available():
            msg = f"{self.name} needs its SDK: install qcompass-router[{self.name}]."
            raise ImportError(msg)
        self._keys()  # MissingCredentials before anything else happens
        token = client_token or str(uuid.uuid4())
        target, program = self._prepare(circuit, backend, avoid=self._drifting(backend))
        connection = self._connect(target)
        price = (
            spend.free_quote(self.name, target, account_is_free=self._account_is_free())
            or self._own_quote(program, shots, target)
            or spend.quote(self.name, target, backend, shots,
                           published=self._guard.published(self.name, backend))
        )
        repeated = self.idempotent and self._guard.held(token) is not None
        held = self._guard.reserve(
            token, price, provider=self.name, backend=backend, origin=self.origin, repeat=repeated,
        )
        sent_at = self._now().isoformat()  # the job cannot have started before
        try:
            job_id, extra = self._send(connection, program, shots, target, token)
        except SubmitRejected as exc:
            self._created_nothing(token, repeated, exc)
            raise
        except SubmitUnknown:
            raise
        except Exception as exc:
            status = self._http_status(exc)
            if status is not None and _REFUSED_FROM <= status < _REFUSED_TO and status not in _AMBIGUOUS:
                self._created_nothing(token, repeated, exc)
                msg = f"{self.name} refused the job (HTTP {status})."
                raise SubmitRejected(msg) from exc
            msg = f"{self.name} did not confirm the job ({type(exc).__name__}); it may exist."
            raise SubmitUnknown(msg) from exc
        described = {"sent_at": sent_at, "estimate_usd": str(held), "estimate_basis": price.basis,
                     "rates": dict(price.rates), **extra}
        return self._handle(program, shots, backend, target, token, job_id, described)

    def _created_nothing(self, token: str, repeated: bool, exc: Exception) -> None:
        """The provider refused this submission: give its money back, if no other was sent before."""
        if repeated:
            msg = f"{self.name} refused to repeat a submission; the job of an earlier one with this token may exist."
            raise SubmitUnknown(msg) from exc
        self._guard.release(token)

    def _drifting(self, backend: str) -> frozenset[str]:
        """The devices of ``backend``'s family not to use; an error if that is all of them."""
        if self._calibration is None or backend in (*self.simulators, *self.retired):
            return frozenset()
        about = assert_no_drift(self._calibration, self.name, backend)
        return frozenset(name for name, a in about.get("devices", {}).items() if a["state"] == "drift")

    def _prepare(
        self, circuit: object, backend: str, *, avoid: frozenset[str] = frozenset(),
    ) -> tuple[str, Any]:
        if backend in self.retired:
            msg = f"{self.name}/{backend} takes no jobs: {self.retired[backend]}."
            raise BackendUnavailableError(msg)
        target = self._target(backend, avoid)
        return target, self._translate(circuit, target)

    def _handle(
        self, program: Any, shots: int, backend: str, target: str, token: str, job_id: str,
        extra: dict[str, Any],
    ) -> JobHandle:
        return JobHandle(
            provider=self.name, backend=backend, job_id=job_id, client_token=token,
            origin=self.origin,
            metadata={"shots": shots, "target": target, "device": self._device_name(backend, target),
                      **self._describe(program), **extra},
        )

    def find(self, circuit: object, shots: int, backend: str, client_token: str) -> JobHandle | None:
        """The job an earlier ``submit`` with these arguments created, if there is one.

        For a submission whose answer was lost. None means that the provider
        has no job with that token now. Only where :attr:`idempotent` holds is
        it then safe to submit again.
        """
        self._keys()
        target, program = self._prepare(circuit, backend)
        found = self._find(client_token, target)
        if found is None:
            return None
        return self._handle(program, shots, backend, target, client_token, *found)

    def _http_status(self, exc: Exception) -> int | None:
        """The status the provider answered a failed submission with, if it did."""
        return http_status(exc)

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        """The provider's own name for ``backend``. Of a processor family, a device not in ``avoid``."""
        if backend not in (*self.simulators, *self.devices, *self.list_backends()):
            msg = f"{self.name} has no backend {backend!r}."
            raise BackendUnavailableError(msg)
        return backend

    def _device_name(self, backend: str, target: str) -> str:
        """The name under which the calibration of the device that runs the job is kept."""
        return backend

    def _account_is_free(self) -> str | None:
        """What the provider says if the account cannot be billed, else None."""
        return None

    def _own_quote(self, program: Any, shots: int, target: str) -> spend.SpendQuote | None:
        """The provider's own price for this very job, where its API gives one."""
        return None

    @abstractmethod
    def _translate(self, circuit: object, target: str) -> Any:
        """``circuit`` in the provider's language, or :class:`UnsupportedProgram`."""

    def _connect(self, target: str) -> Any:
        """Whatever ``_send`` needs from the provider beforehand; creates no job.

        It runs before the price is reserved, so that a wrong key or an
        unreachable provider is a plain error and not a :class:`SubmitUnknown`.
        """
        return None

    @abstractmethod
    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        """Create the job; its id and what reading it back needs. One request that creates."""

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        """(job id, what ``_send`` would have returned) of the job sent with ``token``."""
        raise self._unsupported("find")

    @abstractmethod
    def _describe(self, program: Any) -> dict[str, Any]:
        """What reading the counts of ``program`` needs, as JSON values."""

    # ── reading a job back ───────────────────────────────────────

    def bill(self, handle: JobHandle) -> Bill:
        """What the provider says a job that ended has cost. Reads; never spends."""
        return Bill("unpublished", f"{self.name}'s API states neither the cost nor the usage of a job")

    def free_tier(self, handle: JobHandle) -> str | None:
        """The free tier of the pricing seed that the job used, if any."""
        return None

    def allowance(self) -> tuple[str, float] | None:
        """(free tier, units left) as the provider's API reports it, or None."""
        return None

    # ── calibration ──────────────────────────────────────────────

    def calibrated_devices(self) -> tuple[str, ...]:
        """The devices whose calibration the provider publishes, by the router's names."""
        return ()

    def missing_for_calibration(self) -> tuple[str, ...]:
        """Names of the environment variables that reading a calibration still needs."""
        return self.missing_credentials()

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        """``device``'s calibration now, or as it was at ``when``. Reads; never spends.

        None if the provider has none for that time.
        """
        raise self._unsupported("read_calibration")

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    def _finished(self, handle: JobHandle, status: JobStatus) -> None:
        if status.state is JobState.COMPLETED:
            return
        if status.state.terminal:
            msg = f"{self.name} job {handle.job_id} {status.state}: {status.detail or status.provider_status}"
            raise JobFailed(msg)
        msg = f"{self.name} job {handle.job_id} is {status.state}."
        raise JobNotFinished(msg)

    def _result(self, handle: JobHandle, **values: Any) -> JobResult:
        return JobResult(
            provider=self.name, backend=handle.backend, job_id=handle.job_id,
            origin="replica" if self._replica_url else handle.origin,
            **values,
        )


_REFUSED_FROM, _REFUSED_TO = 400, 500
# 408: the request may have been read. 409: a job with this token exists.
_AMBIGUOUS = frozenset({408, 409})


def http_status(exc: BaseException) -> int | None:
    """The HTTP status an SDK's exception carries, itself or as its cause."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        response = getattr(current, "response", None)
        candidates: list[Any] = [getattr(current, "status_code", None), getattr(response, "status_code", None)]
        if isinstance(response, dict):  # botocore
            candidates.append((response.get("ResponseMetadata") or {}).get("HTTPStatusCode"))
        for value in candidates:
            if isinstance(value, int) and not isinstance(value, bool):
                return int(value)
        current = current.__cause__ or current.__context__
    return None


def was_free(handle: JobHandle) -> bool:
    """Whether the job was sent on evidence that it cannot be billed (:mod:`qcompass_router.spend`)."""
    return str(handle.metadata.get("estimate_basis", "")).startswith("free:")


def _loopback(url: str | None) -> str | None:
    if url is None:
        return None
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        msg = f"{REPLICA_ENV} must be a loopback address."
        raise ValueError(msg)
    if os.environ.get("QCOMPASS_ENV", "").strip().lower() == "production":
        msg = f"{REPLICA_ENV} is refused in production: a replica's results are synthetic."
        raise ValueError(msg)
    return url.rstrip("/")


__all__ = ["REPLICA_ENV", "CloudAdapter", "http_status", "was_free"]
