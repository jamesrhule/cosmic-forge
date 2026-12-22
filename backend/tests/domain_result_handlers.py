"""A failing job handler for ``test_domain_results.py``.

Module level, so the job's child process can import it. ``SECRET`` marks
text a client must never see.
"""

from __future__ import annotations

import os
import time
from typing import Any

SECRET = "internal-detail-8f3a"


def _internal() -> None:
    raise RuntimeError(f"could not open /srv/{SECRET}/table.h5")


def _reference() -> None:
    from qfull_hep import HEPProblem, compute_reference

    compute_reference(HEPProblem.model_validate({"kind": "schwinger", "schwinger": {"L": 12}}))


def _wrapped_reference() -> None:
    from qcompass_core.errors import ClassicalReferenceError

    try:
        raise OSError(SECRET)
    except OSError as exc:
        raise ClassicalReferenceError(f"pyblock2 DMRG failed: {exc}") from exc


def _engine_value_error() -> None:
    # The model refuses an odd N at submit; the kernel's own check stays behind it.
    from qfull_grav.classical import _majoranas

    _majoranas(5)


def _library_value_error() -> None:
    raise ValueError(f"operands could not be broadcast {SECRET}")


def _path_in_text() -> None:
    # As if one of our own packages raised it: its text is ours, but names a file.
    exec("raise ValueError(text)", {"__name__": "qfull_probe", "text": f"no table at /opt/{SECRET}/ref.json"})  # noqa: S102


def _missing_sdk() -> None:
    raise ImportError(f"No module named 'qiskit' ({SECRET})")


def _out_of_memory() -> None:
    raise MemoryError(SECRET)


def _crash() -> None:
    os._exit(9)


FAILURES = {
    "internal": _internal,
    "reference": _reference,
    "wrapped_reference": _wrapped_reference,
    "engine_value_error": _engine_value_error,
    "library_value_error": _library_value_error,
    "path_in_text": _path_in_text,
    "missing_sdk": _missing_sdk,
    "out_of_memory": _out_of_memory,
    "crash": _crash,
}


def fail(ctx: Any) -> dict[str, Any]:
    ctx.queue.set_run_status(ctx.run_id, "running")
    FAILURES[ctx.job.payload["fail"]]()
    return {}


def allocate(ctx: Any) -> dict[str, Any]:
    """Takes ``payload["mib"]`` MiB, touches every page of it and keeps it ``hold`` seconds."""
    import numpy as np

    ctx.queue.set_run_status(ctx.run_id, "running")
    block = np.ones(int(ctx.job.payload["mib"]) << 17)
    time.sleep(float(ctx.job.payload.get("hold", 0)))
    ctx.queue.set_run_status(ctx.run_id, "completed")
    return {"sum": float(block[0])}


def reserve(ctx: Any) -> dict[str, Any]:
    """Maps ``payload["gib"]`` GiB of address space without using it, and works a moment."""
    import mmap

    ctx.queue.set_run_status(ctx.run_id, "running")
    flags = mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS
    with mmap.mmap(-1, int(ctx.job.payload["gib"]) << 30, flags=flags, prot=0):  # PROT_NONE
        time.sleep(0.5)
    ctx.queue.set_run_status(ctx.run_id, "completed")
    return {}
