"""The platform's daily read of the quantum devices' calibration (P2-03).

pg_cron queues ``calibration.pull`` once a day through
``public.qcompass_enqueue_platform_job``. It runs on the class ``qpu``: only that image
has the providers' SDKs and only that worker their keys. It uses no quantum time and
costs nothing. What it reads, and what it does without a key, is
:mod:`qcompass_router.calibration_pull`; what the figures are for,
:mod:`qcompass_router.calibration`.

The job's result names what each provider gave and every key that is missing
(``BLOCKED-ON-JAMES:<NAME>``). A missing key is not a failure. A provider that should
have answered and did not is one: the job fails, so that it is seen, and what the others
gave stays. The next day's job fills the gap where the provider has a history, and a job
sent to a device without today's calibration reads it then (``qpu_jobs``).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from .db import get_engine
from .domain import ServiceError

if TYPE_CHECKING:
    from .worker import JobContext

log = logging.getLogger(__name__)


def handle_calibration_pull(ctx: JobContext) -> dict[str, Any]:
    """Read every provider's calibration into ``public.router_calibration_devices``."""
    try:
        from qcompass_router.calibration import CalibrationCache
        from qcompass_router.calibration_pull import pull
    except ImportError:
        raise ServiceError("NOT_IMPLEMENTED", "This worker cannot reach quantum providers.") from None

    said = pull(CalibrationCache(get_engine()))
    for name, read in said.items():
        log.info("calibration of %s: %s", name, read.to_dict())
    if silent := [name for name, read in said.items() if read.failed]:
        raise ServiceError(
            "UPSTREAM_FAILURE",
            f"No calibration from: {', '.join(silent)}. The router keeps the last one it has, with its age.",
        )
    return {name: read.to_dict() for name, read in said.items()}


__all__ = ["handle_calibration_pull"]
