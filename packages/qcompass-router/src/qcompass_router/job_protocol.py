"""What a submitted job looks like, whichever provider runs it (P2-01).

One vocabulary for the seven cloud adapters: a job's state, its result, and the
errors a caller must tell apart. The important distinction is between
:class:`SubmitRejected` (the provider created nothing: the money reserved for
the job is free again) and :class:`SubmitUnknown` (it may have: nothing may be
sent again without asking the provider first).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from qcompass_core.errors import BackendUnavailableError as BackendUnavailable

from .budget import BudgetExceeded

# "live": the provider's own service. "replica": our loopback stand-in for it
# (tests, local development); every result of it is synthetic (R7).
# "local": a simulator in this process.
Origin = Literal["live", "replica", "local"]


class JobState(StrEnum):
    SUBMITTED = "submitted"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED)


@dataclass(frozen=True)
class JobStatus:
    state: JobState
    # The provider's own word for it, kept because the mapping loses detail.
    provider_status: str
    detail: str = ""
    queue_position: int | None = None


@dataclass
class JobResult:
    """What came back. ``counts`` are what the provider counted, never derived.

    A provider that returns probabilities only (IonQ's ideal simulator) leaves
    ``counts`` empty: sampling them here would invent shots (R7).

    ``key_order`` says how to read a key of ``counts`` and ``probabilities``:

    - ``"clbit"``: as Qiskit prints it, the last classical bit first;
    - ``"site"``: atom by atom in the program's order, ``0`` ground state,
      ``1`` Rydberg state, ``e`` no atom.
    """

    provider: str
    backend: str
    job_id: str
    origin: Origin
    shots: int
    key_order: Literal["clbit", "site"]
    counts: dict[str, int] | None = None
    probabilities: dict[str, float] | None = None
    expectation_values: list[float] | None = None
    standard_errors: list[float] | None = None
    # The provider's payload as JSON values, stored beside the numbers (R7).
    raw: Any = None
    # What the provider says it charged; None when it does not say.
    billed_usd: float | None = None
    billed_source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def synthetic(self) -> bool:
        """True for everything our replica answered."""
        return self.origin == "replica"

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "synthetic": self.synthetic}


@dataclass(frozen=True)
class Bill:
    """What a provider says about the cost of one job that ended (P2-02).

    - ``"billed"``: the provider's own amount for this job, in its ``currency``.
    - ``"metered"``: the provider reported the usage, and ``amount`` is that usage at
      the published rate (None without one). It is not a bill.
    - ``"pending"``: the provider has not said yet; ask again.
    - ``"unpublished"``: its API states neither an amount nor a usage.
    """

    kind: Literal["billed", "metered", "pending", "unpublished"]
    source: str
    amount: Decimal | None = None
    currency: str | None = None
    # What was used, by unit: processor seconds, shots, HQC.
    usage: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (self.amount is None) != (self.currency is None):
            msg = "an amount has a currency, and a currency an amount"
            raise ValueError(msg)
        if self.amount is not None and not (self.amount.is_finite() and self.amount >= 0):
            msg = f"not an amount of money: {self.amount}"
            raise ValueError(msg)
        if self.kind == "billed" and self.amount is None:
            msg = "a bill has an amount"
            raise ValueError(msg)

    @property
    def usd(self) -> Decimal | None:
        """The amount if it is in USD. No other currency is ever converted."""
        return self.amount if self.currency == "USD" else None


class MissingCredentials(RuntimeError):
    """The account's keys are not in the environment (R9, R14)."""

    def __init__(self, provider: str, names: tuple[str, ...]) -> None:
        self.provider = provider
        self.names = names
        super().__init__(", ".join(f"BLOCKED-ON-JAMES:{name}" for name in names))


class UnsupportedProgram(ValueError):
    """The provider, or this adapter, cannot run the program as written."""


class SubmitRejected(RuntimeError):
    """The provider refused the job and created nothing."""


class SubmitUnknown(RuntimeError):
    """The provider may or may not have created the job. Never submit again blindly."""


class JobNotFinished(RuntimeError):
    """A result was asked for before the job ended."""


class JobFailed(RuntimeError):
    """The job ended without a result; the message is the provider's reason."""


class OperationNotSupported(RuntimeError):
    """This adapter has no such operation (a test double, or a synchronous simulator)."""


class SpendRefused(BudgetExceeded):
    """The job was not sent: its price would cross the live-spend cap, or is unknown (R8)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="LIVE_SPEND_CAP")


__all__ = [
    "BackendUnavailable",
    "Bill",
    "JobFailed",
    "JobNotFinished",
    "JobResult",
    "JobState",
    "JobStatus",
    "MissingCredentials",
    "OperationNotSupported",
    "Origin",
    "SpendRefused",
    "SubmitRejected",
    "SubmitUnknown",
    "UnsupportedProgram",
]
