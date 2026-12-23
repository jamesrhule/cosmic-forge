"""A quantum provider made of files, and the worker's QPU handlers in front of it.

For ``test_qpu_jobs.py``. The handlers run in the job's child process, so the
provider's state is the directory ``QPU_TEST_PROVIDER``: one JSON file per job it
created, ``answer`` (what the next submission does, or the next ones with a comma between
them), ``idempotent`` (it knows a token again), ``connect`` (what reaching it does: "wait" until "go"), ``word``
(the state it reports), ``bill`` (what it says a job cost, as JSON; it has not said without one) and
``calibration`` (the two-qubit error of its one device now, or a word for an error).
Everything between the two, ``CloudAdapter.submit`` with the spend cap
included, is the real code.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from ucgle_f1 import calibration_job, qpu_billing, qpu_jobs


def provider() -> Path:
    return Path(os.environ["QPU_TEST_PROVIDER"])


def created() -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted(provider().glob("job-*.json"))]


def say(name: str, text: str) -> None:
    (provider() / name).write_text(text)


def _heard(name: str, default: str) -> str:
    path = provider() / name
    return path.read_text() if path.exists() else default


def _adapter_class() -> Any:
    from decimal import Decimal

    from qcompass_router.job_protocol import Bill, JobState, JobStatus
    from qcompass_router.providers._cloud import CloudAdapter
    from qcompass_router.spend import DURATION_LIMIT_S

    states = {"queued": JobState.QUEUED, "running": JobState.RUNNING, "done": JobState.COMPLETED,
              "error": JobState.FAILED, "stopped": JobState.CANCELLED}

    class Files(CloudAdapter):
        """Priced as Braket's Garnet ($0.30 a task and $0.00145 a shot)."""

        name = "braket"
        kind = "cloud-sc"
        sdk = ("json",)
        simulators = ("sv1",)

        def _note(self, backend: str) -> str:
            return ""

        def estimate_cost_stub(self, circuit: object, shots: int) -> float:
            return 0.0

        def _translate(self, circuit: object, target: str) -> object:
            return circuit

        def _describe(self, program: object) -> dict[str, Any]:
            return {}

        def _connect(self, target: str) -> None:
            if _heard("connect", "ok") == "wait":
                say("connect", "waiting")
                while _heard("connect", "ok") != "go":
                    time.sleep(0.05)
                say("connect", "ok")
            if _heard("connect", "ok") == "die":
                say("connect", "ok")
                os._exit(9)  # nothing is reserved yet, and nothing sent

        def _send(self, connection: Any, program: Any, shots: int, target: str, token: str) -> Any:
            answer, _, later = _heard("answer", "ok").partition(",")
            say("answer", later or "ok")
            if answer == "refuse":
                error = RuntimeError("account 123456789012 says no")
                error.status_code = 400  # type: ignore[attr-defined]
                raise error
            known = [j["id"] for j in created() if self.idempotent and j["token"] == token]
            number = len(created()) + 1
            arn = known[0] if known else f"arn:aws:braket:us-east-1:123456789012:quantum-task/{number}"
            if not known:
                say(f"job-{number}.json", json.dumps({"token": token, "id": arn, "shots": shots, "stopped": False}))
            if answer == "die":
                os._exit(9)  # the worker's child is gone; the job is not
            if answer == "hang":
                time.sleep(60)
            if answer == "lose":
                raise TimeoutError("no answer")
            return arn, {"max_runtime_s": DURATION_LIMIT_S} if target == "sv1" else {}

        def _find(self, token: str, target: str) -> Any:
            if _heard("find", "yes") == "cannot":
                raise self._unsupported("find")
            return next(((j["id"], {}) for j in created() if j["token"] == token), None)

        def _word(self, handle: Any) -> str:
            job = next(j for j in created() if j["id"] == handle.job_id)
            return "stopped" if job["stopped"] else _heard("word", "queued")

        def status(self, handle: Any) -> Any:
            if _heard("word", "") == "silent":
                raise ConnectionError("no route")
            word = self._word(handle)
            return JobStatus(states[word], word, "reason with account 123456789012" if word == "error" else "")

        def cancel(self, handle: Any) -> Any:
            for path in provider().glob("job-*.json"):
                job = json.loads(path.read_text())
                if job["id"] == handle.job_id:
                    path.write_text(json.dumps({**job, "stopped": True}))
            return self.status(handle)

        def result(self, handle: Any) -> Any:
            shots = int(handle.metadata["shots"])
            return self._result(handle, shots=shots, key_order="clbit", counts={"00": shots},
                                raw={"id": handle.job_id, "measurements": [[0, 0]]})

        def bill(self, handle: Any) -> Any:
            told = json.loads(_heard("bill", "{}"))
            if told.get("kind") == "silent":
                raise ConnectionError("no route to account 123456789012")
            if not told:
                return Bill("pending", "not yet")
            return Bill(told["kind"], "the files", None if told.get("amount") is None else Decimal(told["amount"]),
                        told.get("currency"), told.get("usage", {}))

        def free_tier(self, handle: Any) -> Any:
            from qcompass_router.providers._cloud import was_free

            free = was_free(handle) if _heard("tier", "") == "if free" else handle.backend == "sv1"
            return "ibm_open" if free else None

        def calibrated_devices(self) -> tuple[str, ...]:
            return ("iqm_garnet",)

        def read_calibration(self, device: str, when: Any = None) -> Any:
            from qcompass_router.calibration import DeviceCalibration

            error = _heard("calibration", "none")
            if error == "none":
                return None
            if error == "silent":
                raise ConnectionError("no route to account 123456789012")
            return DeviceCalibration("braket", device, self._now(), float(error), 0.02, 40.0, 10.0,
                                     origin=self.origin, source="the files", raw=error, raw_sha256="f" * 64)

        def allowance(self) -> Any:
            left = _heard("left", "")
            return ("ibm_open", float(left)) if left else None

    return Files


def _with_files(name: str, engine: Any, tenant_id: str) -> Any:
    from qcompass_router.calibration import CalibrationCache

    assert name == "braket"
    adapter = _adapter_class()(guard=qpu_jobs._guard(engine, tenant_id), calibration=CalibrationCache(engine))
    adapter.idempotent = _heard("idempotent", "no") == "yes"
    return adapter


def submit(ctx: Any) -> dict[str, Any]:
    qpu_jobs._adapter = _with_files  # this process runs one job and ends
    return qpu_jobs.handle_qpu_submit(ctx)


def poll(ctx: Any) -> dict[str, Any]:
    qpu_jobs._adapter = _with_files
    return qpu_jobs.handle_qpu_poll(ctx)


def reconcile(ctx: Any) -> dict[str, Any]:
    qpu_billing._adapter = _with_files
    return qpu_billing.handle_qpu_reconcile(ctx)


def pull(ctx: Any) -> dict[str, Any]:
    from qcompass_router import providers

    providers.ALL_ADAPTERS = (_adapter_class(),)  # type: ignore[assignment]
    return calibration_job.handle_calibration_pull(ctx)


HANDLERS = {"qpu.submit": submit, "qpu.poll": poll, "qpu.reconcile": reconcile, "calibration.pull": pull,
            "pricing.refresh": qpu_billing.handle_pricing_refresh}
