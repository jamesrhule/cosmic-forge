"""What a run's provenance says about its transforms.

The canonical TransformRecord lives in :mod:`qcompass_router.decision`;
PROMPT 7 v2 §PART A names this file as the import path. Both work.

:func:`error_mitigation_config` is the one place that turns a
:class:`~qcompass_router.decision.RoutingDecision` into
``ProvenanceRecord.error_mitigation_config``, so audit ``A-router-6``
can verify propagation end-to-end.
"""

from __future__ import annotations

from typing import Any

from ..decision import RoutingDecision, TransformRecord


def error_mitigation_config(decision: RoutingDecision) -> dict[str, Any]:
    """``decision`` as ``ProvenanceRecord.error_mitigation_config``: JSON values only.

    Every transform that was asked for is in it, those that did nothing included
    (``applied`` is false and ``notes`` says why).
    """
    return {
        "provider": decision.provider,
        "backend": decision.backend,
        "transforms": [record.model_dump(mode="json") for record in decision.transforms_applied],
        "calibration": decision.calibration,
    }


__all__ = ["TransformRecord", "error_mitigation_config"]
