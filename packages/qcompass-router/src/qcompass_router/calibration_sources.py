"""What each provider's own document says about a device's calibration (P2-03).

One function per format. Each reads the document as the provider's SDK returns it and
gives a :class:`~qcompass_router.calibration.DeviceCalibration`: medians over the
device's qubits, with times in microseconds. The document itself goes with it, under its
SHA-256, so that a figure can be traced (R7).

A figure is taken only where its meaning and unit are stated. What is not published, or
not stated clearly enough, is None: QuEra's Aquila has none of the four, and IonQ's T1
and T2 on Braket have no unit. A two-qubit gate a provider marks as failed (IBM's error
of 1) is counted as out of service and does not enter the median.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from statistics import median
from typing import Any

from .calibration import DeviceCalibration

_TO_US = {"s": 1e6, "ms": 1e3, "us": 1.0, "µs": 1.0, "ns": 1e-3}
# IBM's gates that take an angle: their error is not the entangling gate's.
_PARAMETRIC = frozenset({"rzz"})
_FAILED = 1.0


def document(value: Any) -> str:
    """``value`` as one JSON text: the same document always gives the same text."""
    def plain(item: Any) -> str:
        if isinstance(item, datetime):
            return item.astimezone(UTC).isoformat()
        return str(item)

    return json.dumps(value, default=plain, sort_keys=True, separators=(",", ":"))


def _snapshot(
    raw: Any, *, provider: str, backend: str, at: datetime, source: str, origin: str,
    errors: Mapping[Any, float] | None = None, readout: Iterable[float] = (),
    t1_us: Iterable[float] = (), t2_us: Iterable[float] = (), calibrated_at: Any = None,
    family: str | None = None, per_pair: bool = True,
) -> DeviceCalibration:
    kept = document(raw)
    errors = errors or {}
    working = [e for e in errors.values() if e < _FAILED]
    return DeviceCalibration(
        provider=provider, backend=backend, recorded_at=at,
        two_q_error=_median(working), readout_error=_median(readout),
        t1_us=_median(t1_us), t2_us=_median(t2_us), origin=origin, source=source, family=family,
        calibrated_at=_when(calibrated_at),
        two_q_gates=len(errors) if errors and per_pair else None,
        two_q_failed=len(errors) - len(working) if errors and per_pair else None,
        raw_sha256=hashlib.sha256(kept.encode()).hexdigest(), raw=kept,
    )


def _median(values: Iterable[float]) -> float | None:
    found = list(values)
    return float(median(found)) if found else None


def _when(value: Any) -> datetime | None:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _microseconds(value: Any, unit: Any) -> list[float]:
    factor = _TO_US.get(str(getattr(unit, "value", unit)))
    return [] if factor is None or value is None else [float(value) * factor]


# ── IBM: BackendProperties ─────────────────────────────────────────────────


def from_ibm(
    properties: Mapping[str, Any], *, backend: str, at: datetime, origin: str = "live",
    family: str | None = None, source: str = "IBM backend.properties()",
) -> DeviceCalibration:
    """``BackendProperties.to_dict()`` of qiskit-ibm-runtime, or the JSON it is made from."""
    figures: dict[str, list[float]] = {"T1": [], "T2": [], "readout_error": []}
    for qubit in properties["qubits"]:
        for item in qubit:
            if item["name"] in ("T1", "T2"):
                figures[item["name"]] += _microseconds(item["value"], item["unit"])
            elif item["name"] == "readout_error":
                figures["readout_error"].append(float(item["value"]))
    # One coupler has an entry for each direction, with the same error.
    errors: dict[frozenset[int], float] = {}
    for gate in properties["gates"]:
        if len(gate["qubits"]) != 2 or gate["gate"] in _PARAMETRIC:
            continue
        for item in gate["parameters"]:
            if item["name"] == "gate_error":
                pair = frozenset(gate["qubits"])
                errors[pair] = max(float(item["value"]), errors.get(pair, 0.0))
    return _snapshot(
        properties, provider="ibm", backend=backend, at=at, source=source, origin=origin, family=family,
        errors=errors, readout=figures["readout_error"], t1_us=figures["T1"], t2_us=figures["T2"],
        calibrated_at=properties.get("last_update_date"),
    )


# ── Amazon Braket: deviceCapabilities ──────────────────────────────────────


def from_braket(
    capabilities: Mapping[str, Any], *, provider: str, backend: str, at: datetime, origin: str = "live",
) -> DeviceCalibration:
    """The ``deviceCapabilities`` of ``GetDevice``, as JSON.

    Rigetti and IQM have "standardized" properties per qubit and pair (versions 1 and 2),
    AQT and newer IonQ devices one figure per device (version 3), and older IonQ devices
    the mean fidelities in ``provider``, without a unit for T1 and T2.
    """
    figures: dict[str, Any] = {"errors": {}, "readout": [], "t1_us": [], "t2_us": []}
    known = capabilities.get("standardized") or {}
    per_pair = "twoQubitProperties" in known
    if per_pair:
        for qubit in known["oneQubitProperties"].values():
            for name, key in (("T1", "t1_us"), ("T2", "t2_us")):
                time = qubit.get(name) or {}
                figures[key] += _microseconds(time.get("value"), time.get("unit"))
            figures["readout"] += [1.0 - f["fidelity"] for f in qubit["oneQubitFidelity"]
                                   if f["fidelityType"]["name"] == "READOUT"]
        for pair, about in known["twoQubitProperties"].items():
            if fidelities := [f["fidelity"] for f in about["twoQubitGateFidelity"]]:
                figures["errors"][pair] = 1.0 - max(fidelities)  # the pair's best gate
    elif known:
        for name, key in (("T1", "t1_us"), ("T2", "t2_us")):
            time = known.get(name) or {}
            figures[key] += _microseconds(time.get("value"), time.get("unit"))
        figures["readout"] = [1.0 - f["fidelity"] for f in known.get("readoutFidelity") or []]
        figures["errors"] = {i: 1.0 - f["fidelity"] for i, f in enumerate(known.get("twoQubitGateFidelity") or [])}
    fidelity = (capabilities.get("provider") or {}).get("fidelity") or {}
    if not figures["errors"] and "2Q" in fidelity:
        figures["errors"] = {"device": 1.0 - fidelity["2Q"]["mean"]}
    if not figures["readout"] and "spam" in fidelity:
        figures["readout"] = [1.0 - fidelity["spam"]["mean"]]
    return _snapshot(
        capabilities, provider=provider, backend=backend, at=at, origin=origin, per_pair=per_pair,
        source="Braket GetDevice, deviceCapabilities", **figures,
        calibrated_at=known.get("updatedAt") or (capabilities.get("service") or {}).get("updatedAt"),
    )


# ── IQM: quality metrics and calibration set ───────────────────────────────


def from_iqm(
    metrics: Mapping[str, Any], calibration: Mapping[str, Any], *, backend: str, at: datetime,
    origin: str = "live",
) -> DeviceCalibration:
    """A quality metric set and the calibration set it describes, as IQM's models dump them.

    Observation names are IQM's: ``metrics.irb.cz.<way>.QB1__QB2.fidelity``,
    ``metrics.ssro.measure.<way>.QB1.fidelity`` and
    ``characterization.model.QB1.t1_time``. An invalid observation is not used. Of two
    ways to do one gate, the better counts.
    """
    best: dict[str, float] = {}
    readout: dict[str, float] = {}
    seen: set[str] = set()
    for item in metrics["observations"]:
        domain, method, *rest = str(item["dut_field"]).partition(":")[0].split(".")
        if (domain, len(rest)) != ("metrics", 4) or rest[3] != "fidelity":
            continue
        gate, _way, locus, _ = rest
        if method == "irb" and gate == "cz":
            seen.add(locus)
            if not item["invalid"]:
                best[locus] = min(1.0 - float(item["value"]), best.get(locus, _FAILED))
        elif method == "ssro" and gate == "measure" and not item["invalid"]:
            readout[locus] = min(1.0 - float(item["value"]), readout.get(locus, 1.0))
    times: dict[str, list[float]] = {"t1_time": [], "t2_time": []}
    coherence = [o for o in calibration["observations"]
                 if str(o["dut_field"]).startswith("characterization.model.")
                 and str(o["dut_field"]).rsplit(".", 1)[-1] in times]
    for item in coherence:
        if not item["invalid"]:
            times[item["dut_field"].rsplit(".", 1)[-1]] += _microseconds(item["value"], item["unit"])
    return _snapshot(
        {"quality_metric_set": metrics, "coherence": coherence}, provider="iqm", backend=backend, at=at,
        origin=origin, source=f"IQM quality metrics of calibration set {metrics.get('describes_id')}",
        errors={locus: best.get(locus, _FAILED) for locus in sorted(seen)}, readout=readout.values(),
        t1_us=times["t1_time"], t2_us=times["t2_time"],
        calibrated_at=metrics.get("end_timestamp") or metrics.get("created_timestamp"),
    )


# ── IonQ: characterizations ────────────────────────────────────────────────


def from_ionq(
    characterization: Mapping[str, Any], *, backend: str, at: datetime, origin: str = "live",
) -> DeviceCalibration:
    """One entry of ``GET /backends/{backend}/characterizations`` (API v0.4).

    ``fidelity`` holds medians and ``timing`` seconds. IonQ measures state preparation
    and readout together (SPAM), and that is what ``readout_error`` is here.
    """
    fidelity, timing = characterization["fidelity"], characterization.get("timing") or {}
    pairs = fidelity.get("2q")
    return _snapshot(
        characterization, provider="ionq", backend=backend, at=at, origin=origin, per_pair=False,
        source="IonQ characterization; the readout error is SPAM",
        errors={} if pairs is None else {"device": 1.0 - float(pairs["median"])},
        readout=[1.0 - float(fidelity["spam"]["median"])],
        t1_us=_microseconds(timing.get("t1"), "s"), t2_us=_microseconds(timing.get("t2"), "s"),
        calibrated_at=characterization.get("date"),
    )


# ── QDMI: a device of mqt.core.qdmi ────────────────────────────────────────


def from_qdmi(device: Any, *, provider: str, backend: str, at: datetime) -> DeviceCalibration:
    """A ``mqt.core.qdmi.Device``: its sites' T1 and T2 and its operations' fidelities."""
    scale, unit = device.duration_scale_factor() or 1.0, device.duration_unit()
    sites = device.regular_sites()
    times = {name: [getattr(site, name)() for site in sites] for name in ("t1", "t2")}
    pairs: dict[str, float] = {}
    readout: list[float] = []
    for operation in device.operations():
        if operation.name() == "measure":
            readout = [f for site in sites if (f := operation.fidelity([site])) is not None]
        elif operation.qubits_num() == 2 and not operation.parameters_num():
            for pair in operation.site_pairs() or []:
                name = "-".join(str(i) for i in sorted(site.index() for site in pair))
                if (fidelity := operation.fidelity(list(pair))) is not None:
                    pairs[name] = max(fidelity, pairs.get(name, 0.0))
    said = {"id": device.id, "name": device.name(), "version": device.version(), "duration_unit": unit,
            "duration_scale_factor": scale, **times, "two_qubit_fidelity": pairs, "readout_fidelity": readout}
    return _snapshot(
        said, provider=provider, backend=backend, at=at, origin="live", source=f"QDMI device {device.id}",
        errors={name: 1.0 - f for name, f in pairs.items()}, readout=[1.0 - f for f in readout],
        t1_us=[u for t in times["t1"] if t is not None for u in _microseconds(t * scale, unit)],
        t2_us=[u for t in times["t2"] if t is not None for u in _microseconds(t * scale, unit)],
    )


__all__ = ["document", "from_braket", "from_ibm", "from_ionq", "from_iqm", "from_qdmi"]
