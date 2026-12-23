"""M12 — Resource estimators.

Adapter classes that return unified :class:`ResourceEstimate` records:

- :class:`AzureMicrosoftEstimatorAdapter` — Microsoft's estimator, run locally
  (``qcompass-core[ft]``), for any :class:`LogicalCounts`;
- :class:`QREChemAdapter`, :class:`TFermionAdapter` — adapted formulas for the
  integrals of a molecule, always available;
- :class:`StubEstimator` — a labelled placeholder for tests.

:func:`closed_form` is the estimate that needs no SDK. An absent dependency or
a payload an estimator cannot use is a :class:`ResourceEstimationError`, so
callers can fall back.
"""

from __future__ import annotations

from .azure_qre import AzureMicrosoftEstimatorAdapter, MicrosoftRun
from .counts import LogicalCounts
from .qrechem import QREChemAdapter
from .stub_estimator import StubEstimator
from .surface_code import ClosedFormEstimate, closed_form
from .tfermion import TFermionAdapter

__all__ = [
    "AzureMicrosoftEstimatorAdapter",
    "ClosedFormEstimate",
    "LogicalCounts",
    "MicrosoftRun",
    "QREChemAdapter",
    "StubEstimator",
    "TFermionAdapter",
    "closed_form",
]
