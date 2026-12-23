"""qcompass_router.ft — fault-tolerant resource estimation (PROMPT 9 v2 §C).

Public surface:

  - :class:`FaultTolerantPlan`   — vendor-neutral plan envelope.
  - :func:`surface_code_compile` — compile a logical circuit, or its counts, to
    a surface-code FT plan with Microsoft's Quantum Resource Estimator run on
    this machine, or with a closed form when that has no answer.
  - :data:`PINNED_TEST_VECTORS`  — published and computed numbers for the
    FeMoco + Schwinger templates the v2 §DoD pins, each labelled.

The estimators are the M12 adapters of :mod:`qcompass_core`; the Microsoft one
needs ``qcompass-router[ft]`` and is imported when it is asked for.
"""

from __future__ import annotations

from .plan import FaultTolerantPlan
from .surface_code import surface_code_compile
from .test_vectors import PINNED_TEST_VECTORS, azure_re_pin_for

__all__ = [
    "PINNED_TEST_VECTORS",
    "FaultTolerantPlan",
    "azure_re_pin_for",
    "surface_code_compile",
]
