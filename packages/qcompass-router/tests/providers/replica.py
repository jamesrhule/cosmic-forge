"""A loopback stand-in for the seven provider services (P2-01). SYNTHETIC.

The adapters run their real SDKs against this server, so what is tested is our
code and the SDK's requests and parsing, not a provider. Every count it returns
comes from a simulator here with a fixed seed, and everything recorded from it
is labelled a replica (``synthetic: true``). It is never evidence of how a
provider behaves.

It simulates on its own: gate lists are evaluated with the matrices below, and
OpenQASM, Braket IR and Pulser sequences by the simulators those projects ship.
It shares no translation code with ``qcompass_router``, so a wrong gate, angle
or bit order in an adapter gives a wrong answer here.

Run: ``python replica.py --port 5601 [--s3-port 5602] [--ibm-jobs DIR]``. It prints one JSON
line with the environment an adapter needs, then serves until it is stopped.

``GET /_replica/created?provider=ionq`` says how many jobs exist, and
``POST /_replica/next`` ``{"provider": "ionq", "answer": "lost"}`` makes the
next submission go wrong: ``lost`` creates the job and drops the connection,
``error`` answers 500 after creating it, ``refuse`` answers 400 and creates
nothing. ``{"provider": …, "hold": true}`` keeps jobs queued until released, ``"quick":
true`` finishes them before they are first looked at, and with ``"endless": true`` they run
until they are cancelled (Braket only). ``"bill"`` says what the provider will answer about
the cost of its next jobs (see :func:`_bill`), and ``"worse"`` by what factor its two-qubit
errors of today are larger than all week (see :func:`_wobble`).
"""

from __future__ import annotations

import argparse
import base64
import cmath
import gzip
import json
import math
import os
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import numpy as np
from flask import Flask, Response, jsonify, request

SEED = 20261222
SYNTHETIC = "synthetic: a QCompass replica, not a provider"
app = Flask(__name__)

_jobs: dict[str, dict[str, dict[str, Any]]] = {}
_next: dict[str, str] = {}
_held: set[str] = set()
_quick: set[str] = set()
_endless: set[str] = set()
_blobs: dict[str, bytes] = {}
_bills: dict[str, dict[str, Any]] = {}
_worse: dict[str, float] = {}
_base = ""
_ibm_recorded: Path | None = None


# ── jobs ────────────────────────────────────────────────────────────────────


def _provider(name: str) -> dict[str, dict[str, Any]]:
    return _jobs.setdefault(name, {})


def _id(provider: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"replica:{provider}:{len(_provider(provider))}"))


def _create(provider: str, job_id: str, job: dict[str, Any]) -> Response | None:
    """Register a job; the answer to give instead of the normal one, if any."""
    wanted = _next.pop(provider, "")
    if wanted == "refuse":
        return _json({"message": "refused by the replica", "error": "refused"}, 400)
    _provider(provider)[job_id] = {
        "id": job_id, "polls": 2 if provider in _quick else 0, "cancelled": False,
        "bill": _bills.get(provider, {}), **job}
    if wanted == "error":
        return _json({"message": "the replica failed after creating the job"}, 500)
    if wanted == "lost":
        raise ConnectionDropped
    return None


class ConnectionDropped(Exception):
    """The job exists; its creator never hears of it."""


@app.errorhandler(ConnectionDropped)
def _drop(_: ConnectionDropped) -> Response:
    # A body shorter than Content-Length: the client sees a broken response.
    response = Response(b"{", status=200, content_type="application/json")
    response.headers["Content-Length"] = "1000"
    response.headers["Connection"] = "close"
    return response


def _phase(provider: str, job: dict[str, Any], *, poll: bool = True) -> str:
    """queued → running → done, one step per time the job is looked at."""
    if job["cancelled"]:
        return "cancelled"
    if provider in _held:
        return "queued"
    phase = ("queued", "running", "done")[min(job["polls"], 1 if provider in _endless else 2)]
    if poll:
        job["polls"] += 1
    return phase


@app.get("/_replica/created")
def _created() -> Response:
    return _json({"created": len(_provider(request.args["provider"]))})


@app.post("/_replica/next")
def _set_next() -> Response:
    body = request.get_json()
    if "answer" in body:
        _next[body["provider"]] = body["answer"]
    if "bill" in body:
        _bills[body["provider"]] = body["bill"]
    if "worse" in body:
        _worse[body["provider"]] = float(body["worse"])
    for word, chosen in (("hold", _held), ("quick", _quick), ("endless", _endless)):
        if word in body:
            (chosen.add if body[word] else chosen.discard)(body["provider"])
    return _json({})


def _bill(provider: str, job: dict[str, Any], default: dict[str, Any]) -> dict[str, Any] | None:
    """What the job cost, from the third time it is asked: ``{"amount", "unit", …}``.

    None before that: the provider has not worked it out yet. Invented numbers, set by a
    test through ``/_replica/next`` when the job is created.
    """
    job["asked"] = job.get("asked", 0) + 1
    chosen = {**default, **job.get("bill", {})}
    return chosen if job["asked"] > chosen.get("after", 0) else None


def _wobble(provider: str, when: datetime) -> float:
    """What the invented errors of a day are multiplied with: 0.97 to 1.03 by weekday, and
    today by the factor a test asked for."""
    today = when.date() >= datetime.now(UTC).date()
    return (1.0 + 0.01 * (when.weekday() - 3)) * (_worse.get(provider, 1.0) if today else 1.0)


def _json(value: Any, status: int = 200) -> Response:
    response = jsonify(value)
    response.status_code = status
    return response


def _now() -> str:
    return datetime(2026, 12, 22, tzinfo=UTC).isoformat().replace("+00:00", "Z")


def _body() -> bytes:
    raw = request.get_data()
    return gzip.decompress(raw) if request.headers.get("Content-Encoding") == "gzip" else raw


# ── a statevector simulator for gate lists ──────────────────────────────────

_S = 1 / math.sqrt(2)
_ONE = {
    "h": [[_S, _S], [_S, -_S]], "x": [[0, 1], [1, 0]], "y": [[0, -1j], [1j, 0]],
    "z": [[1, 0], [0, -1]], "s": [[1, 0], [0, 1j]], "si": [[1, 0], [0, -1j]],
    "t": [[1, 0], [0, cmath.exp(0.25j * math.pi)]], "ti": [[1, 0], [0, cmath.exp(-0.25j * math.pi)]],
}
_CNOT = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]]
_CZ = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, -1]]


def _rotation(axis: str, theta: float) -> Any:
    c, s = math.cos(theta / 2), math.sin(theta / 2)
    return {"rx": [[c, -1j * s], [-1j * s, c]], "ry": [[c, -s], [s, c]],
            "rz": [[cmath.exp(-0.5j * theta), 0], [0, cmath.exp(0.5j * theta)]]}[axis]


def _run(num_qubits: int, steps: list[tuple[Any, list[int]]]) -> np.ndarray:
    """Probabilities, axis i for qubit i."""
    state = np.zeros([2] * num_qubits, dtype=complex)
    state[(0,) * num_qubits] = 1
    for matrix, qubits in steps:
        k = len(qubits)
        gate = np.asarray(matrix, dtype=complex).reshape([2] * (2 * k))
        state = np.tensordot(gate, state, axes=(range(k, 2 * k), qubits))
        state = np.moveaxis(state, range(k), qubits)
    return np.abs(state) ** 2


def _draw(probabilities: np.ndarray, shots: int) -> Counter[tuple[int, ...]]:
    flat = probabilities.reshape(-1)
    drawn = np.random.default_rng(SEED).multinomial(shots, flat / flat.sum())
    return Counter({tuple(int(b) for b in np.unravel_index(i, probabilities.shape)): int(n)
                    for i, n in enumerate(drawn) if n})


# ── IonQ (REST v0.4) ────────────────────────────────────────────────────────


def _ionq_probabilities(program: dict[str, Any]) -> np.ndarray:
    n = program.get("qubits") or 1 + max(
        q for g in program["circuit"] for q in (g.get("target", 0), g.get("control", 0)))
    steps: list[tuple[Any, list[int]]] = []
    for gate in program["circuit"]:
        name = gate["gate"]
        if name == "cnot":
            steps.append((_CNOT, [gate["control"], gate["target"]]))
        elif name in ("rx", "ry", "rz"):
            steps.append((_rotation(name, gate["rotation"]), [gate["target"]]))
        else:
            steps.append((_ONE[name], [gate["target"]]))
    return _run(n, steps)


def _by_integer(probabilities: np.ndarray) -> dict[str, float]:
    """States as decimal integers, qubit 0 the lowest bit: IonQ's own keys."""
    out = {}
    for bits in np.ndindex(probabilities.shape):
        p = float(probabilities[bits])
        if p > 1e-12:
            out[str(sum(b << i for i, b in enumerate(bits)))] = round(p, 12)
    return dict(sorted(out.items(), key=lambda kv: int(kv[0])))


@app.post("/ionq/v0.4/jobs")
def _ionq_create() -> Response:
    body, job_id = request.get_json(), _id("ionq")
    wrong = _create("ionq", job_id, {"body": body})
    return wrong or _json({"id": job_id, "status": "submitted", "session_id": None}, 201)


def _ionq_job(job: dict[str, Any]) -> dict[str, Any]:
    body = job["body"]
    phase = _phase("ionq", job)
    status = {"queued": "ready", "running": "started", "done": "completed", "cancelled": "canceled"}[phase]
    kinds = ["ionq.result.probabilities.json.v1"]
    if body["backend"] != "simulator":
        kinds.append("ionq.result.histogram.json.v1")
    return {
        "id": job["id"], "status": status, "type": body["type"], "backend": body["backend"],
        "dry_run": False, "submitter_id": "replica", "project_id": None, "parent_job_id": None,
        "session_id": None, "metadata": body.get("metadata"), "name": body.get("name"),
        "submitted_at": _now(), "started_at": None, "completed_at": None,
        "predicted_wait_time_ms": None, "predicted_execution_duration_ms": None,
        "execution_duration_ms": None, "child_job_ids": None, "shots": body["shots"], "failure": None, "output": {},
        "settings": {}, "stats": {"qubits": body["input"]["qubits"], "circuits": 1},
        "results": {k: {"id": k.split(".")[2], "format": k, "media_type": "application/json"}
                    for k in kinds} if phase == "done" else None,
    }


@app.get("/ionq/v0.4/jobs")
def _ionq_list() -> Response:
    jobs = [_ionq_job({**j}) for j in reversed(_provider("ionq").values())]
    return _json({"jobs": jobs[: int(request.args.get("limit", 25))], "next": None})


@app.get("/ionq/v0.4/jobs/<job_id>")
def _ionq_get(job_id: str) -> Response:
    return _json(_ionq_job(_provider("ionq")[job_id]))


@app.put("/ionq/v0.4/jobs/<job_id>/status/cancel")
def _ionq_cancel(job_id: str) -> Response:
    _provider("ionq")[job_id]["cancelled"] = True
    return _json({"id": job_id, "status": "canceled"})


@app.get("/ionq/v0.4/jobs/<job_id>/results/probabilities")
def _ionq_result(job_id: str) -> Response:
    return _json(_by_integer(_ionq_probabilities(_provider("ionq")[job_id]["body"]["input"])))


@app.get("/ionq/v0.4/jobs/<job_id>/artifacts/<artifact>")
def _ionq_artifact(job_id: str, artifact: str) -> Response:
    body = _provider("ionq")[job_id]["body"]
    assert artifact == "histogram"
    drawn = _draw(_ionq_probabilities(body["input"]), body["shots"])
    return _json({str(sum(b << i for i, b in enumerate(k))): n for k, n in drawn.items()})


# Invented rates: a cent and a half per two-qubit gate, a tenth of that otherwise, per 100 shots.
_IONQ_RATES = {"sku": "replica", "unit": "gates", "cost_1q_gate": 0.0015, "cost_2q_gate": 0.015}


def _ionq_price(ones: int, twos: int, shots: int) -> float:
    return round((ones * _IONQ_RATES["cost_1q_gate"] + twos * _IONQ_RATES["cost_2q_gate"]) * shots / 100, 6)


@app.get("/ionq/v0.4/jobs/estimate")
def _ionq_estimate() -> Response:
    asked = request.args
    ones, twos, shots = (int(asked.get(k, 0)) for k in ("1q_gates", "2q_gates", "shots"))
    return _json({
        "estimate_context": {"backend": asked["backend"], "organization": None, "project": None,
                             "qubits": int(asked["qubits"]), "shots": shots, "1q_gates": ones, "2q_gates": twos},
        "estimated_at": _now(), "estimated_unit": _bills.get("ionq", {}).get("unit", "usd"),
        "rate_card": {"id": "replica-rates", "rates": [_IONQ_RATES]},
        "estimated_total_cost": _ionq_price(ones, twos, shots),
        "estimated_execution_time": 1000, "current_predicted_queue_time": 0,
    })


def _ionq_characterization(backend: str, day: date) -> dict[str, Any]:
    when = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{backend}:{day}")), "backend": backend,
        "date": when.isoformat().replace("+00:00", "Z"), "qubits": 36, "connectivity": [[0, 1]],
        "fidelity": {"spam": {"median": 0.995, "stderr": None}, "1q": {"median": 0.9998, "stderr": None},
                     "2q": {"median": 1.0 - 0.005 * _wobble("ionq", when), "stderr": None}},
        "timing": {"readout": 0.0002, "reset": 0.00002, "1q": 0.00013, "2q": 0.0009, "t1": 100, "t2": 1},
    }


@app.get("/ionq/v0.4/backends/<backend>/characterizations")
def _ionq_characterizations(backend: str) -> Response:
    assert "Authorization" not in request.headers, "IonQ's specification asks for no key here"
    first, end = (date.fromisoformat(request.args[k]) for k in ("start", "end"))
    # One every other day, oldest first, never from the future.
    days = [first + timedelta(days=n) for n in range((end - first).days)]
    days = [d for d in days if d.toordinal() % 2 == 0 and d <= datetime.now(UTC).date()]
    size, page = int(request.args["limit"]), int(request.args.get("page", 1))
    shown = days[(page - 1) * size:page * size]
    return _json({"characterizations": [_ionq_characterization(backend, d) for d in shown],
                  "pages": max(0, -(-len(days) // size) - page)})


@app.get("/ionq/v0.4/jobs/<job_id>/cost")
def _ionq_cost(job_id: str) -> Response:
    job = _provider("ionq")[job_id]
    if job["body"]["backend"] == "simulator":
        return _json({"dry_run": False})
    gates = job["body"]["input"]["circuit"]
    twos = sum("control" in g for g in gates)
    estimate = _ionq_price(len(gates) - twos, twos, job["body"]["shots"])
    bill = _bill("ionq", job, {"amount": estimate, "unit": "usd"})
    unit = job["bill"].get("unit", "usd")
    return _json({"dry_run": False, "estimated_cost": {"value": estimate, "unit": unit},
                  **({} if bill is None else {"cost": {"value": bill["amount"], "unit": unit}})})


# ── Azure Quantum (data plane, and the blob store its jobs use) ─────────────

_AZ = "/azure/subscriptions/<s>/resourceGroups/<g>/providers/Microsoft.Quantum/workspaces/<w>"
_SAS = "sv=replica&sig=replica"


@app.post(f"{_AZ}/storage/sasUri")
def _azure_sas(s: str, g: str, w: str) -> Response:
    body = request.get_json()
    path = "/".join(p for p in (body["containerName"], body.get("blobName")) if p)
    return _json({"sasUri": f"{_base}/azure-blob/{path}?{_SAS}"})


@app.route("/azure-blob/<container>", methods=["GET", "PUT", "HEAD"])
def _azure_container(container: str) -> Response:
    if request.method == "PUT":
        _blobs[container] = b""
        return Response(status=201)
    if container not in _blobs:
        missing = "<?xml version='1.0'?><Error><Code>ContainerNotFound</Code><Message>none</Message></Error>"
        return Response(missing, status=404, headers={"x-ms-error-code": "ContainerNotFound"})
    return Response(status=200, headers={"Last-Modified": "Tue, 22 Dec 2026 00:00:00 GMT", "ETag": '"0"'})


@app.route("/azure-blob/<container>/<blob>", methods=["GET", "PUT", "HEAD"])
def _azure_blob(container: str, blob: str) -> Response:
    key = f"{container}/{blob}"
    if request.method == "PUT":
        _blobs[key] = request.get_data()
        return Response(status=201, headers={"ETag": '"0"', "Last-Modified": "Tue, 22 Dec 2026 00:00:00 GMT"})
    data = _blobs[key]
    return Response(data, status=206 if request.headers.get("x-ms-range") else 200, headers={
        "Content-Range": f"bytes 0-{len(data) - 1}/{len(data)}", "ETag": '"0"',
        "Last-Modified": "Tue, 22 Dec 2026 00:00:00 GMT", "x-ms-blob-type": "BlockBlob",
    }, content_type="application/octet-stream")


def _azure_details(job: dict[str, Any], phase: str) -> dict[str, Any]:
    body, box = job["body"], f"{_base}/azure-blob/job-{job['id']}"
    status = {"queued": "Waiting", "running": "Executing", "done": "Succeeded", "cancelled": "Cancelled"}
    done = phase == "done"
    if done and f"job-{job['id']}/rawOutputData" not in _blobs:
        _blobs[f"job-{job['id']}/rawOutputData"] = json.dumps(_azure_output(job)).encode()
    return {
        **body, "id": job["id"], "status": status[phase], "jobType": "QuantumComputing",
        "containerUri": f"{box}?{_SAS}", "inputDataUri": f"{box}/inputData?{_SAS}",
        "outputDataUri": f"{box}/rawOutputData?{_SAS}", "creationTime": _now(), "errorData": None,
        "beginExecutionTime": None, "endExecutionTime": _now() if done else None,
        "cancellationTime": None, "isCancelling": False, "tags": [], "metadata": None,
        "costEstimate": _azure_cost(job) if done else None,
    }


def _azure_cost(job: dict[str, Any]) -> dict[str, Any] | None:
    bill = _bill("azure", job, {"amount": 0.0, "unit": "USD", "events": []})
    return bill and {"currencyCode": bill["unit"], "events": bill["events"], "estimatedTotal": bill["amount"]}


def _azure_output(job: dict[str, Any]) -> dict[str, Any]:
    data = _blobs[f"job-{job['id']}/inputData"]
    params = job["body"]["inputParams"]
    if job["body"]["target"].startswith("ionq."):
        return {"histogram": _by_integer(_ionq_probabilities(json.loads(data)))}
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator

    circuit = QuantumCircuit.from_qasm_str(data.decode())
    shots = int(params.get("count") or params.get("shots"))
    run = AerSimulator(seed_simulator=SEED).run(circuit, shots=shots, memory=True).result()
    register = circuit.cregs[0].name
    return {register: run.get_memory()}


@app.route(f"{_AZ}/jobs/<job_id>", methods=["PUT", "GET"])
def _azure_job(s: str, g: str, w: str, job_id: str) -> Response:
    jobs = _provider("azure")
    if request.method == "PUT":
        if job_id not in jobs:
            wrong = _create("azure", job_id, {"body": request.get_json()})
            if wrong:
                return wrong
        return _json(_azure_details(jobs[job_id], "queued"), 201)
    if job_id not in jobs:
        return _json({"error": {"code": "JobNotFound", "message": "none"}}, 404)
    return _json(_azure_details(jobs[job_id], _phase("azure", jobs[job_id])))


@app.route(f"{_AZ}/jobs/<job_id>:cancel", methods=["POST"])
@app.route(f"{_AZ}/jobs/<job_id>", methods=["DELETE"])
def _azure_cancel(s: str, g: str, w: str, job_id: str) -> Response:
    _provider("azure")[job_id]["cancelled"] = True
    return _json(_azure_details(_provider("azure")[job_id], "cancelled"))


# ── IQM Server ──────────────────────────────────────────────────────────────

_CALIBRATION = "00000000-0000-4000-8000-00000000c0de"
_IQM_QUBITS = [f"QB{i}" for i in range(1, 6)]
# A star, as on IQM's five-qubit chip, with one pair calibrated "backwards".
_IQM_CZ = [["QB1", "QB3"], ["QB2", "QB3"], ["QB4", "QB3"], ["QB3", "QB5"]]


@app.get("/api/v1/quantum-computers")
def _iqm_computers() -> Response:
    return _json({"quantum_computers": [
        {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, a)), "alias": a, "display_name": a}
        for a in ("garnet", "garnet:mock")
    ]})


@app.get("/api/v1/calibration-sets/<computer>/<which>/dynamic-quantum-architecture")
def _iqm_architecture(computer: str, which: str) -> Response:
    def gate(name: str, loci: list[list[str]]) -> dict[str, Any]:
        return {"implementations": {name: {"loci": loci}}, "default_implementation": name,
                "override_default_implementation": {}}

    singles = [[q] for q in _IQM_QUBITS]
    return _json({
        "calibration_set_id": _CALIBRATION, "qubits": _IQM_QUBITS, "computational_resonators": [],
        "gates": {"prx": gate("drag_crf", singles), "cz": gate("tgss", _IQM_CZ),
                  "measure": gate("constant", singles)},
    })


def _iqm_set(kind: str, values: list[tuple[str, float, str]]) -> Response:
    """A set of observations, as IQM's own model of it accepts it."""
    from iqm.station_control.interface.models.observation_set import ObservationSetWithObservations

    now = _now()
    return _json(ObservationSetWithObservations.model_validate({
        "observation_set_type": kind, "observation_set_id": _CALIBRATION if kind == "calibration-set"
        else str(uuid.uuid5(uuid.NAMESPACE_URL, now[:10])), "dut_label": "replica", "invalid": False,
        "describes_id": None if kind == "calibration-set" else _CALIBRATION,
        "created_timestamp": now, "end_timestamp": now, "observations": [
            {"dut_field": name, "value": value, "unit": unit, "observation_id": i, "invalid": False,
             "uncertainty": None, "created_timestamp": now, "modified_timestamp": now}
            for i, (name, value, unit) in enumerate(values)],
    }).model_dump(mode="json"))


@app.get("/api/v1/calibration-sets/<computer>/<which>")
def _iqm_calibration(computer: str, which: str) -> Response:
    return _iqm_set("calibration-set", [
        (f"characterization.model.{q}.{name}", value, "s")
        for q in _IQM_QUBITS for name, value in (("t1_time", 4.0e-5), ("t2_time", 1.0e-5))])


@app.get("/api/v1/calibration-sets/<computer>/<which>/metrics")
def _iqm_metrics(computer: str, which: str) -> Response:
    error = 0.006 * _wobble("iqm", datetime.now(UTC))
    return _iqm_set("quality-metric-set", [
        *((f"metrics.irb.cz.tgss.{a}__{b}.fidelity:par=d2", 1.0 - error, "") for a, b in _IQM_CZ),
        *((f"metrics.ssro.measure.constant.{q}.fidelity", 0.98, "") for q in _IQM_QUBITS),
        *((f"metrics.rb.prx.drag_crf.{q}.fidelity:par=d1", 0.999, "") for q in _IQM_QUBITS)])


@app.post("/api/v1/jobs/<computer>/circuit")
def _iqm_create(computer: str) -> Response:
    job_id = _id("iqm")
    wrong = _create("iqm", job_id, {"body": request.get_json(force=True)})
    return wrong or _json({"id": job_id, "status": "waiting", "queue_position": 0})


@app.get("/api/v1/jobs/<job_id>")
def _iqm_get(job_id: str) -> Response:
    phase = _phase("iqm", _provider("iqm")[job_id])
    status = {"queued": "waiting", "running": "processing", "done": "completed"}.get(phase, phase)
    return _json({"id": job_id, "status": status, "queue_position": 0 if phase == "queued" else None})


@app.post("/api/v1/jobs/<job_id>/cancel")
def _iqm_cancel(job_id: str) -> Response:
    _provider("iqm")[job_id]["cancelled"] = True
    return _json({})


@app.get("/api/v1/jobs/<job_id>/artifacts/measurement_counts")
def _iqm_counts(job_id: str) -> Response:
    body = _provider("iqm")[job_id]["body"]
    out = []
    for circuit in body["circuits"]:
        steps: list[tuple[Any, list[int]]] = []
        keys, read = [], []
        for op in circuit["instructions"]:
            where = [_IQM_QUBITS.index(q) for q in op.get("locus") or op["qubits"]]
            if op["name"] == "prx":
                theta, phi = op["args"]["angle"], op["args"]["phase"]
                c, s = math.cos(theta / 2), math.sin(theta / 2)
                steps.append(([[c, -1j * cmath.exp(-1j * phi) * s], [-1j * cmath.exp(1j * phi) * s, c]], where))
            elif op["name"] == "cz":
                assert [_IQM_QUBITS[q] for q in where] in _IQM_CZ, "not a calibrated pair"
                steps.append((_CZ, where))
            else:
                keys.append(op["args"]["key"])
                read += where
        drawn = _draw(_run(len(_IQM_QUBITS), steps), body["shots"])
        counts: Counter[str] = Counter()
        for bits, n in drawn.items():
            counts["".join(str(bits[q]) for q in read)] += n
        out.append({"measurement_keys": keys, "counts": dict(counts)})
    return _json(out)


# ── Pasqal Cloud ────────────────────────────────────────────────────────────


def _pasqal_batch(job: dict[str, Any], phase: str) -> dict[str, Any]:
    status = {"queued": "PENDING", "running": "RUNNING", "done": "DONE", "cancelled": "CANCELED"}[phase]
    body = job["body"]
    common = {"project_id": body["project_id"], "created_at": _now(), "updated_at": _now(), "status": status}
    return {
        **common, "id": job["id"], "open": False, "complete": True, "device_type": body["device_type"],
        "user_id": "replica", "tags": body.get("tags"), "jobs_count": 1,
        "jobs": [{**common, "id": job["id"], "batch_id": job["id"], "runs": body["jobs"][0]["runs"]}],
    }


def _jsend(data: Any, **more: Any) -> Response:
    return _json({"status": "success", "message": SYNTHETIC, "code": "200", "data": data, **more})


@app.post("/pasqal/api/v1/batches")
def _pasqal_create() -> Response:
    job_id = _id("pasqal")
    wrong = _create("pasqal", job_id, {"body": json.loads(_body())})
    return wrong or _jsend(_pasqal_batch(_provider("pasqal")[job_id], "queued"))


@app.get("/pasqal/api/<version>/batches")
def _pasqal_list(version: str) -> Response:
    tag = request.args.get("tag")
    found = [_pasqal_batch(j, "queued") for j in _provider("pasqal").values()
             if tag in (j["body"].get("tags") or [])]
    return _jsend(found, pagination={"total": len(found), "start": 0, "end": len(found)})


@app.get("/pasqal/api/<version>/batches/<job_id>")
def _pasqal_get(version: str, job_id: str) -> Response:
    job = _provider("pasqal")[job_id]
    return _jsend(_pasqal_batch(job, _phase("pasqal", job)))


@app.get("/pasqal/api/<version>/jobs")
def _pasqal_jobs(version: str) -> Response:
    job = _provider("pasqal")[request.args["batch_id"]]
    jobs = _pasqal_batch(job, _phase("pasqal", job, poll=False))["jobs"]
    return _jsend(jobs, pagination={"total": 1, "start": 0, "end": 1})


@app.patch("/pasqal/api/<version>/batches/<job_id>/cancel")
def _pasqal_cancel(version: str, job_id: str) -> Response:
    job = _provider("pasqal")[job_id]
    job["cancelled"] = True
    return _jsend(_pasqal_batch(job, "cancelled"))


@app.get("/pasqal/api/<version>/jobs/<job_id>/results_link")
def _pasqal_link(version: str, job_id: str) -> Response:
    return _jsend({"results_link": f"{_base}/pasqal-results/{job_id}"})


@app.get("/pasqal-results/<job_id>")
def _pasqal_results(job_id: str) -> Response:
    from pulser import Sequence
    from pulser.backend import BitStrings
    from pulser_simulation import QutipBackendV2, QutipConfig

    body = _provider("pasqal")[job_id]["body"]
    np.random.seed(SEED)
    sequence = Sequence.from_abstract_repr(body["sequence_builder"])
    shots = BitStrings(evaluation_times=[1.0], num_shots=body["jobs"][0]["runs"])
    result = QutipBackendV2(sequence, config=QutipConfig(observables=[shots])).run()
    counter = {k: int(n) for k, n in sorted(result.final_bitstrings.items())}
    return _json({"counter": counter, "raw": [k for k, n in counter.items() for _ in range(n)]})


# ── Amazon Braket (its S3 and STS are moto's) ───────────────────────────────


def _braket_answer(shape: str, value: dict[str, Any], status: int = 200) -> Response:
    """``value``, refused here if Amazon's own service model does not allow it."""
    from botocore.session import get_session
    from botocore.validate import ParamValidator

    model = get_session().get_service_model("braket").shape_for(shape)
    problems = ParamValidator().validate(value, model)
    assert not problems.has_errors(), problems.generate_report()
    assert set(value) <= set(model.members), set(value) - set(model.members)
    return _json(value, status)


@app.get("/braket/device/<path:arn>")
def _braket_device(arn: str) -> Response:
    """A device's capabilities, a gate machine's checked with Amazon's own schema. Invented figures."""
    arn = unquote(arn)
    return _braket_answer("GetDeviceResponse", {
        "deviceArn": arn, "deviceName": arn.rsplit("/", 1)[1], "providerName": arn.split("/")[-2],
        "deviceType": "QPU", "deviceStatus": "ONLINE", "deviceCapabilities": _braket_capabilities(arn)})


def _braket_capabilities(arn: str) -> str:
    from braket.device_schema.iqm import IqmDeviceCapabilities
    from braket.device_schema.standardized_gate_model_qpu_device_properties_v1 import (
        StandardizedGateModelQpuDeviceProperties,
    )

    service = {
        "executionWindows": [{"executionDay": "Everyday", "windowStartHour": "00:00", "windowEndHour": "23:59"}],
        "shotsRange": [1, 1000], "deviceLocation": "nowhere", "updatedAt": _now()}
    if "quera" in arn:  # an analog machine: no gates, and no readout error, T1 or T2 by those names
        return json.dumps({"service": service, "paradigm": {"qubitCount": 256, "performance": {
            "lattice": {"positionErrorAbs": 1e-7},
            "rydberg": {"rydbergGlobal": {"rabiFrequencyErrorRel": 0.02}}}}})
    error = 0.006 * _wobble("braket", datetime.now(UTC))
    qubit = {"T1": {"value": 4.0e-5, "standardError": None, "unit": "s"},
             "T2": {"value": 1.0e-5, "standardError": None, "unit": "s"}, "oneQubitFidelity": [
                 {"fidelityType": {"name": "RANDOMIZED_BENCHMARKING", "description": None}, "fidelity": 0.999},
                 {"fidelityType": {"name": "READOUT", "description": None}, "fidelity": 0.98}]}
    pair = {"twoQubitGateFidelity": [{"gateName": "CZ", "fidelity": 1.0 - error,
                                      "fidelityType": {"name": "RANDOMIZED_BENCHMARKING", "description": None}}]}
    return str(IqmDeviceCapabilities.parse_obj({
        "service": service, "deviceParameters": {}, "action": {"braket.ir.openqasm.program": {
            "actionType": "braket.ir.openqasm.program", "version": ["1"], "supportedOperations": ["cz"],
            "supportedResultTypes": []}},
        "paradigm": {"qubitCount": 3, "nativeGateSet": ["cz", "prx"], "connectivity": {
            "fullyConnected": False, "connectivityGraph": {"1": ["2"], "2": ["3"]}}},
        "standardized": StandardizedGateModelQpuDeviceProperties.parse_obj({
            "oneQubitProperties": {q: qubit for q in "123"},
            "twoQubitProperties": {"1-2": pair, "2-3": pair}}).dict(),
    }).json())


@app.post("/braket/quantum-task")
def _braket_create() -> Response:
    body = request.get_json(force=True)
    jobs = _provider("braket")
    for job in jobs.values():  # the same client token names the same task
        if job["body"]["clientToken"] == body["clientToken"]:
            return _braket_answer("CreateQuantumTaskResponse", {"quantumTaskArn": job["id"]}, 201)
    region = body["deviceArn"].split(":")[3] or "us-east-1"
    arn = f"arn:aws:braket:{region}:000000000000:quantum-task/{_id('braket')}"
    wrong = _create("braket", arn, {"body": body})
    return wrong or _braket_answer("CreateQuantumTaskResponse", {"quantumTaskArn": arn}, 201)


@app.get("/braket/quantum-task/<path:arn>")
def _braket_get(arn: str) -> Response:
    job = _provider("braket")[unquote(arn)]
    body, phase = job["body"], _phase("braket", job)
    where = f"{body['outputS3KeyPrefix']}/{job['id'].rsplit('/', 1)[1]}"
    if phase == "done" and not job.get("stored"):
        _braket_store(body, where)
        job["stored"] = True
    status = {"queued": "QUEUED", "running": "RUNNING", "done": "COMPLETED", "cancelled": "CANCELLED"}[phase]
    if phase in ("done", "cancelled"):
        job.setdefault("ended", datetime.now(UTC).isoformat())
    return _braket_answer("GetQuantumTaskResponse", {
        "quantumTaskArn": job["id"], "status": status, "deviceArn": body["deviceArn"],
        "deviceParameters": "{}", "shots": body["shots"], "outputS3Bucket": body["outputS3Bucket"],
        "outputS3Directory": where, "createdAt": _now(), "tags": body.get("tags") or {},
        "queueInfo": {"queue": "QUANTUM_TASKS_QUEUE", "position": "0" if phase == "queued" else "None"},
        **({"endedAt": job["ended"]} if "ended" in job else {}),
    })


@app.put("/braket/quantum-task/<path:arn>/cancel")
def _braket_cancel(arn: str) -> Response:
    _provider("braket")[unquote(arn)]["cancelled"] = True
    return _braket_answer("CancelQuantumTaskResponse", {
        "quantumTaskArn": unquote(arn), "cancellationStatus": "CANCELLING",
    })


def _braket_store(body: dict[str, Any], where: str) -> None:
    import boto3

    action = json.loads(body["action"])
    np.random.seed(SEED)
    if action["braketSchemaHeader"]["name"] == "braket.ir.ahs.program":
        from braket.analog_hamiltonian_simulator.rydberg.rydberg_simulator import (
            RydbergAtomSimulator,
        )
        from braket.ir.ahs import Program

        result = RydbergAtomSimulator().run(Program.parse_obj(action), shots=body["shots"], steps=100)
    else:
        from braket.default_simulator import StateVectorSimulator
        from braket.ir.openqasm import Program

        result = StateVectorSimulator().run(Program.parse_obj(action), shots=body["shots"])
    answer = json.loads(result.json())
    if "quantum-simulator" in body["deviceArn"]:  # Amazon's service adds how long it ran
        answer.setdefault("additionalMetadata", {})["simulatorMetadata"] = {
            "braketSchemaHeader": {"name": "braket.task_result.simulator_metadata", "version": "1"},
            "executionDuration": _bills.get("braket", {}).get("ran_ms", 1200)}
    s3 = boto3.client("s3", region_name="us-east-1", endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
                      aws_access_key_id="replica", aws_secret_access_key="replica")
    s3.put_object(Bucket=body["outputS3Bucket"], Key=f"{where}/results.json", Body=json.dumps(answer))


# ── IBM Quantum (IAM, Global Search, Global Catalog, and the compute API) ───

_CRN = "crn:v1:bluemix:public:quantum-computing:us-east:a/replica:replica-instance::"
_IBM = "/ibm/experimental"


@app.post("/ibm-iam/identity/token")
def _ibm_token() -> Response:
    # The SDK reads the expiry out of the token, so it has to be shaped as one.
    part = {"alg": "none"}, {"iat": 1, "exp": 4102444800}
    token = ".".join([*(base64.urlsafe_b64encode(json.dumps(p).encode()).decode().rstrip("=") for p in part), "AA"])
    return _json({"access_token": token, "refresh_token": "replica", "token_type": "Bearer",
                  "expires_in": 3600, "expiration": 4102444800, "scope": "ibm openid"})


@app.post("/ibm-search/v3/resources/search")
def _ibm_search() -> Response:
    return _json({"items": [{
        "crn": _CRN, "name": "replica", "doc": {"extensions": ["ibm_manila"]},
        "service_plan_unique_id": "replica-plan", "tags": [],
    }]})


@app.get("/ibm-catalog/<path:entry>")
def _ibm_catalog(entry: str) -> Response:
    plan = os.environ.get("REPLICA_IBM_PLAN", "free")
    return _json({"overview_ui": {"en": {"display_name": "Open" if plan == "free" else "Pay-as-you-go"}},
                  "metadata": {"pricing": {"type": plan}}})


def _ibm_device() -> Any:
    from qiskit_ibm_runtime.fake_provider import FakeManilaV2

    return FakeManilaV2()


@app.get(f"{_IBM}/backends")
def _ibm_backends() -> Response:
    return _json({"devices": [{"name": n, "status": {"name": "online"}, "queue_length": 3}
                              for n in ("ibm_manila", "ibm_fez")]})


@app.get(f"{_IBM}/backends/<name>/<what>")
def _ibm_backend(name: str, what: str) -> Response:
    if what == "status":
        return _json({"state": True, "status": "active", "length_queue": 3, "backend_version": "1.0.0"})
    from qiskit_ibm_runtime.fake_provider import FakeFez

    fake = FakeFez() if name == "ibm_fez" else _ibm_device()
    folder = Path(fake.dirname)
    file = fake.conf_filename if what == "configuration" else fake.props_filename
    value = json.loads((folder / file).read_text(encoding="utf-8"))
    value["backend_name"] = name
    if what == "properties":
        asked = request.args.get("updated_before")
        when = datetime.now(UTC) if asked is None else datetime.fromisoformat(asked)
        value["last_update_date"] = (when - timedelta(minutes=20)).isoformat()
        for gate in value["gates"]:
            for item in gate["parameters"]:
                if len(gate["qubits"]) == 2 and item["name"] == "gate_error" and item["value"] < 1:
                    item["value"] *= _wobble("ibm", when)
    return _json(value)


@app.get(f"{_IBM}/instances/usage")
def _ibm_usage() -> Response:
    return _json({"usage_limit_reached": False, "usage_consumed_seconds": 0, "usage_limit_seconds": 600})


@app.post(f"{_IBM}/jobs")
def _ibm_create() -> Response:
    body = json.loads(_body())
    job_id = "replica" + _id("ibm").replace("-", "")[:13]
    wrong = _create("ibm", job_id, {"body": body})
    return wrong or _json({"id": job_id, "backend": body["backend"]})


def _ibm_view(job: dict[str, Any], phase: str) -> dict[str, Any]:
    status = {"queued": "Queued", "running": "Running", "done": "Completed", "cancelled": "Cancelled"}[phase]
    body = job["body"]
    return {"id": job["id"], "backend": body["backend"], "status": status, "state": {"status": status},
            "program": {"id": body["program_id"]}, "created": _now(), "tags": body.get("tags") or [],
            "user_id": "replica", "cost": 600}


@app.get(f"{_IBM}/jobs")
def _ibm_list() -> Response:
    tags = set(request.args.getlist("tags"))
    found = [_ibm_view(j, "queued") for j in _provider("ibm").values()
             if tags <= set(j["body"].get("tags") or [])]
    return _json({"jobs": found, "count": len(found), "limit": 20, "offset": 0})


def _recorded(job_id: str, what: str) -> Response | None:
    """A job Qiskit recorded on hardware, served as it was recorded (``--ibm-jobs``)."""
    file = None if _ibm_recorded is None else _ibm_recorded / f"{job_id}_{what}.json"
    if file is None or not file.is_file():
        return None
    return Response(file.read_bytes(), content_type="application/json")


@app.get(f"{_IBM}/jobs/<job_id>")
def _ibm_get(job_id: str) -> Response:
    recorded = _recorded(job_id, "details")
    if recorded is not None:
        return recorded
    job = _provider("ibm")[job_id]
    return _json(_ibm_view(job, _phase("ibm", job)))


@app.post(f"{_IBM}/jobs/<job_id>/cancel")
def _ibm_cancel(job_id: str) -> Response:
    _provider("ibm")[job_id]["cancelled"] = True
    return Response(status=204)


@app.get(f"{_IBM}/jobs/<job_id>/metrics")
def _ibm_metrics(job_id: str) -> Response:
    bill = _bill("ibm", _provider("ibm")[job_id], {"seconds": 1}) if job_id in _provider("ibm") else {"seconds": 1}
    if bill is None:
        return _json({"usage": {"status": "pending", "quantum_seconds": 0, "qpu_charge_time_seconds": 0}})
    return _json({"usage": {"status": "completed", "quantum_seconds": bill["seconds"],
                            "qpu_charge_time_seconds": bill["seconds"]}})


@app.get(f"{_IBM}/jobs/<job_id>/results")
def _ibm_results(job_id: str) -> Response:
    recorded = _recorded(job_id, "results")
    if recorded is not None:
        return recorded
    return _json(_ibm_execute(_provider("ibm")[job_id]["body"]))


def _ibm_execute(body: dict[str, Any]) -> dict[str, Any]:
    """An ``executor`` program on IBM's noisy fake device, answered in IBM's schema v2.0."""
    from ibm_quantum_schemas.common import CompressedTensorModel
    from ibm_quantum_schemas.executor.version_2_0 import ParamsModel, QuantumProgramResultModel
    from qiskit_ibm_runtime.fake_provider.executor.run_quantum_program import run_quantum_program
    from qiskit_ibm_runtime.options_models.simulator import SimulatorOptions
    from qiskit_ibm_runtime.quantum_program.converters.converters_2_0 import (
        quantum_program_from_2_0,
    )

    assert body["program_id"] == "executor" and body["params"]["schema_version"] == "v2.0"
    params = ParamsModel.model_validate(body["params"])
    program, _ = quantum_program_from_2_0(params)
    for item in program.items:
        if getattr(item, "samplex", None) is not None:
            item.samplex.finalize()
    result = run_quantum_program(_ibm_device(), program, SimulatorOptions(seed_simulator=SEED))
    given = body["params"]["quantum_program"]
    return QuantumProgramResultModel.model_validate({
        "schema_version": "v2.0",
        "data": [{"results": {k: CompressedTensorModel.from_numpy(v) for k, v in item.items()},
                  "metadata": {"scheduler_timing": None, "stretch_values": None}} for item in result],
        "metadata": {"chunk_timing": []},
        "passthrough_data": given.get("passthrough_data"), "semantic_role": given.get("semantic_role"),
    }).model_dump(mode="json")


# ── serving ─────────────────────────────────────────────────────────────────


def environment(base: str, s3: str) -> dict[str, str]:
    """What an adapter needs to reach this server and nothing else."""
    return {
        "QCOMPASS_PROVIDER_REPLICA_URL": base,
        "AWS_ENDPOINT_URL_S3": s3, "AWS_ENDPOINT_URL_STS": s3,
        "IAM_URL": f"{base}/ibm-iam", "GLOBAL_SEARCH_URL": f"{base}/ibm-search",
        "GLOBAL_CATALOG_URL": f"{base}/ibm-catalog",
    }


def main() -> None:
    global _base, _ibm_recorded
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--s3-port", type=int, default=0)
    parser.add_argument("--ibm-jobs", type=Path)
    args = parser.parse_args()
    _ibm_recorded = args.ibm_jobs

    from moto.server import ThreadedMotoServer
    from werkzeug.serving import make_server

    storage = ThreadedMotoServer(port=args.s3_port, verbose=False)
    storage.start()
    _host, port = storage.get_host_and_port()
    s3 = f"http://127.0.0.1:{port}"
    os.environ["AWS_ENDPOINT_URL_S3"] = s3
    # One request at a time: the simulators' native libraries do not all
    # survive being imported by two threads at once.
    server = make_server("127.0.0.1", args.port, app, threaded=False)
    _base = f"http://127.0.0.1:{server.server_port}"
    print(json.dumps(environment(_base, s3)), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
