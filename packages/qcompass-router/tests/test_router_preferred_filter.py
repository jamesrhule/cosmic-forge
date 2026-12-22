"""preferred_providers excludes adapters not on the list.

When the user specifies preferred_providers=["braket"], the router
MUST exclude IBM, IonQ, etc., even if one of them would
otherwise be cheaper. This is the user's escape hatch when they
want hardware diversity over raw cost.
"""

from __future__ import annotations

import pytest

from qcompass_router import (
    BraketAdapter,
    BudgetExceeded,
    IBMAdapter,
    IonQAdapter,
    Router,
    RouterRequest,
)


class _IBMAvailable(IBMAdapter):
    def is_available(self) -> bool:  # type: ignore[override]
        return True


class _BraketAvailable(BraketAdapter):
    def is_available(self) -> bool:  # type: ignore[override]
        return True


class _IonQAvailable(IonQAdapter):
    def is_available(self) -> bool:  # type: ignore[override]
        return True


def test_preferred_filter_excludes_ibm_even_when_cheaper() -> None:
    router = Router(
        providers=[_IBMAvailable(), _BraketAvailable(), _IonQAvailable()],
    )
    req = RouterRequest(
        shots=512,
        budget_usd=200.0,
        min_fidelity=0.99,
        preferred_providers=["braket"],
        require_real_hardware=True,
    )
    assert router.decide(req).provider == "braket"
    assert router.decide(req.model_copy(update={"preferred_providers": []})).provider == "ibm"


def test_a_retired_device_is_not_offered() -> None:
    """IonQ's only priced device in the seed is Aria, which its API no longer lists; every job
    for it is refused at submission. An offer to use it is no offer."""
    router = Router(providers=[_IBMAvailable(), _BraketAvailable(), _IonQAvailable()])
    req = RouterRequest(shots=512, budget_usd=200.0, min_fidelity=0.99, preferred_providers=["ionq"],
                        require_real_hardware=True)
    with pytest.raises(BudgetExceeded, match="Retired by their providers: ionq/aria") as refused:
        router.decide(req)
    assert refused.value.code == "NO_CANDIDATE_BACKEND"
    assert "aria" in _IonQAvailable().list_backends(), "its seed price stays (R2)"
    everything = RouterRequest(shots=10, budget_usd=1e6, min_fidelity=0.0, max_wallclock_s=10**6,
                               require_real_hardware=True)
    offered = {(c.adapter.name, c.info.name) for c in router._enumerate_candidates(everything)}
    assert offered and not {(a.name, n) for a in router.providers for n in a.retired} & offered


def test_preferred_filter_with_no_match_raises() -> None:
    router = Router(providers=[_IBMAvailable()])
    req = RouterRequest(
        shots=512,
        budget_usd=200.0,
        preferred_providers=["pasqal"],
        require_real_hardware=True,
    )
    try:
        router.decide(req)
    except BudgetExceeded as exc:
        assert exc.code == "NO_CANDIDATE_BACKEND"
        return
    raise AssertionError("expected BudgetExceeded(NO_CANDIDATE_BACKEND)")
