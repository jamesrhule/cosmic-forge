"""How each provider's document is read (P2-03). No SDK: the documents are written here.

Synthetic figures in the formats the SDKs document. The same parsers on answers that
came through the SDKs: ``providers/test_calibration.py``; on recorded live figures:
``test_calibration_recorded.py``.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import pytest

from qcompass_router.calibration_sources import (
    document,
    from_braket,
    from_ibm,
    from_ionq,
    from_iqm,
    from_qdmi,
)

AT = datetime(2026, 12, 22, 5, 11, tzinfo=UTC)


def _figures(c: Any) -> tuple[Any, ...]:
    return c.two_q_error, c.readout_error, c.t1_us, c.t2_us


def _ibm_gate(name: str, qubits: list[int], error: float) -> dict[str, Any]:
    return {"gate": name, "qubits": qubits, "parameters": [
        {"name": "gate_error", "unit": "", "value": error}, {"name": "gate_length", "unit": "ns", "value": 68}]}


def test_ibm_units_directions_failed_and_other_gates() -> None:
    qubits = [[{"name": "T1", "unit": unit, "value": t1}, {"name": "T2", "unit": unit, "value": t1 / 2},
               {"name": "readout_error", "unit": "", "value": r}]
              for unit, t1, r in (("us", 100.0, 0.01), ("s", 300e-6, 0.03), ("ms", 0.2, 0.02), ("GHz", 5.0, 0.9))]
    c = from_ibm({"last_update_date": "2026-12-22T01:00:00-05:00", "qubits": qubits, "gates": [
        _ibm_gate("cz", [0, 1], 0.002), _ibm_gate("cz", [1, 0], 0.002), _ibm_gate("cz", [1, 2], 0.004),
        _ibm_gate("cz", [2, 3], 1.0), _ibm_gate("rzz", [0, 1], 0.5), _ibm_gate("sx", [0], 0.9)]},
        backend="ibm_x", at=AT)
    assert _figures(c) == (pytest.approx(0.003), pytest.approx(0.025), pytest.approx(200.0), pytest.approx(100.0))
    assert (c.two_q_gates, c.two_q_failed) == (3, 1), "a coupler is one gate in two directions"
    assert c.calibrated_at == datetime(2026, 12, 22, 6, tzinfo=UTC) and c.recorded_at == AT


def test_the_document_is_kept_under_its_hash() -> None:
    given = {"qubits": [], "gates": [], "last_update_date": datetime(2026, 12, 22, 7, tzinfo=UTC)}
    c = from_ibm(given, backend="ibm_x", at=AT)
    assert c.raw == '{"gates":[],"last_update_date":"2026-12-22T07:00:00+00:00","qubits":[]}'
    assert c.raw_sha256 == hashlib.sha256(c.raw.encode()).hexdigest()
    assert document({"b": 1, "a": 2}) == document({"a": 2, "b": 1})
    assert _figures(c) == (None, None, None, None), "what is not there is not made up"
    assert (c.two_q_gates, c.two_q_failed) == (None, None)


def _pair(*fidelities: float) -> dict[str, Any]:
    kind = {"name": "RANDOMIZED_BENCHMARKING", "description": None}
    return {"twoQubitGateFidelity": [{"gateName": f"G{i}", "fidelity": f, "fidelityType": kind}
                                     for i, f in enumerate(fidelities)]}


def test_braket_per_qubit() -> None:
    def qubit(t1: float, readout: float) -> dict[str, Any]:
        return {"T1": {"value": t1, "standardError": None, "unit": "us"},
                "T2": {"value": t1 / 2, "standardError": None, "unit": "us"},
                "oneQubitFidelity": [{"fidelityType": {"name": "RANDOMIZED_BENCHMARKING"}, "fidelity": 0.5},
                                     {"fidelityType": {"name": "READOUT"}, "fidelity": readout}]}

    c = from_braket({"service": {"updatedAt": "2026-12-21T10:00:00+00:00"}, "standardized": {
        "oneQubitProperties": {"0": qubit(20.0, 0.97), "1": qubit(40.0, 0.95)},
        "twoQubitProperties": {"0-1": _pair(0.90, 0.99), "1-2": _pair(0.97), "2-3": _pair(0.0), "3-4": _pair()}}},
        provider="braket", backend="iqm_garnet", at=AT)
    assert _figures(c) == (pytest.approx(0.02), pytest.approx(0.04), 30.0, 15.0)
    assert (c.two_q_gates, c.two_q_failed) == (3, 1), "a pair without a figure is not counted"
    assert c.calibrated_at == datetime(2026, 12, 21, 10, tzinfo=UTC)


def test_braket_ions_have_one_figure_per_device() -> None:
    ionq = {"service": {}, "provider": {"fidelity": {"1Q": {"mean": 0.99717}, "2Q": {"mean": 0.9696},
                                                     "spam": {"mean": 0.9961}},
                                        "timing": {"T1": 10000000000, "T2": 500000}}}
    c = from_braket(ionq, provider="braket", backend="ionq_forte_1", at=AT)
    assert _figures(c) == (pytest.approx(0.0304), pytest.approx(0.0039), None, None), "its times have no unit"
    assert (c.two_q_gates, c.two_q_failed, c.calibrated_at) == (None, None, None)
    newer = {**ionq, "standardized": {
        "oneQubitProperties": {}, "T1": {"value": 50.0, "unit": "s"}, "T2": {"value": 1.0, "unit": "s"},
        "readoutFidelity": [{"fidelity": 0.995}], "twoQubitGateFidelity": [{"fidelity": 0.99}],
        "updatedAt": "2026-12-20T00:00:00Z"}}
    assert _figures(from_braket(newer, provider="braket", backend="aqt_ibex_q1", at=AT)) == (
        pytest.approx(0.01), pytest.approx(0.005), 5e7, 1e6)


def _seen(name: str, value: float, unit: str = "", *, invalid: bool = False) -> dict[str, Any]:
    return {"dut_field": name, "value": value, "unit": unit, "invalid": invalid}


def test_iqm_names_ways_and_invalid_figures() -> None:
    metrics = {"describes_id": "c0de", "end_timestamp": None, "created_timestamp": "2026-12-22T04:00:00Z",
               "observations": [
                   _seen("metrics.irb.cz.tgss.QB1__QB2.fidelity:par=d2", 0.990),
                   _seen("metrics.irb.cz.crf.QB1__QB2.fidelity", 0.994),
                   _seen("metrics.irb.cz.tgss.QB2__QB3.fidelity", 0.980),
                   _seen("metrics.irb.cz.tgss.QB3__QB4.fidelity", 0.1, invalid=True),
                   _seen("metrics.rb.prx.drag.QB1.fidelity", 0.5),
                   _seen("metrics.irb.circuit.random_circuit.QB1.fidelity", 0.5),
                   _seen("metrics.ssro.measure.constant.QB1.fidelity", 0.98),
                   _seen("metrics.ssro.measure.constant.QB1.error_0_to_1", 0.3),
                   _seen("metrics.ghz_state.QB1__QB2.coherence_lower_bound", 0.9)]}
    calibration = {"observations": [
        _seen("characterization.model.QB1.t1_time", 4e-5, "s"),
        _seen("characterization.model.QB2.t1_time", 9.0, "s", invalid=True),
        _seen("characterization.model.QB1.t2_time", 1e-5, "s"),
        _seen("characterization.model.QB1.t2_echo_time", 9.0, "s"),
        _seen("gates.cz.tgss.QB1__QB2.duration", 4e-8, "s")]}
    c = from_iqm(metrics, calibration, backend="iqm_garnet", at=AT)
    assert _figures(c) == (pytest.approx(0.013), pytest.approx(0.02), pytest.approx(40.0), pytest.approx(10.0))
    assert (c.two_q_gates, c.two_q_failed) == (3, 1) and "c0de" in c.source
    assert "gates.cz" not in str(c.raw), "of the calibration set only the coherence times are kept"


def test_ionq_medians_and_seconds() -> None:
    c = from_ionq({"date": "2026-12-20T00:00:00Z", "fidelity": {
        "spam": {"median": 0.9962}, "1q": {"median": 0.9998}, "2q": {"median": 0.995}},
        "timing": {"t1": 100, "t2": 1, "readout": 0, "reset": 0}}, backend="qpu.forte-1", at=AT)
    assert _figures(c) == (pytest.approx(0.005), pytest.approx(0.0038), 1e8, 1e6)
    less = from_ionq({"date": "2026-12-20T00:00:00Z", "fidelity": {"spam": {"median": 0.9962}}},
                     backend="qpu.forte-1", at=AT)
    assert _figures(less) == (None, pytest.approx(0.0038), None, None)


# ── QDMI: the interface of mqt-core 4.2.1's mqt.core.qdmi ──────────────────


class _Site:
    def __init__(self, index: int, t1: int | None, t2: int | None) -> None:
        self._index, self._t1, self._t2 = index, t1, t2

    def index(self) -> int:
        return self._index

    def t1(self) -> int | None:
        return self._t1

    def t2(self) -> int | None:
        return self._t2


class _Operation:
    def __init__(self, name: str, qubits: int, fidelity: dict[tuple[int, ...], float]) -> None:
        self._name, self._qubits, self._fidelity = name, qubits, fidelity

    def name(self) -> str:
        return self._name

    def qubits_num(self) -> int:
        return self._qubits

    def parameters_num(self) -> int:
        return 0

    def site_pairs(self) -> list[tuple[_Site, _Site]]:
        return [(_Site(a, 0, 0), _Site(b, 0, 0)) for a, b in self._fidelity]

    def fidelity(self, sites: list[_Site]) -> float | None:
        return self._fidelity.get(tuple(s.index() for s in sites))


class QdmiDevice:
    id = "vendor.device"

    def name(self) -> str:
        return "A device"

    def version(self) -> str:
        return "1"

    def duration_unit(self) -> str:
        return "us"

    def duration_scale_factor(self) -> float:
        return 0.001

    def regular_sites(self) -> list[_Site]:
        return [_Site(0, 26626, 8376), _Site(1, 31464, 7486), _Site(2, None, None)]

    def operations(self) -> list[_Operation]:
        return [_Operation("r", 1, {(0,): 0.9}), _Operation("cz", 2, {(0, 1): 0.994, (1, 2): 0.992, (2, 1): 0.990}),
                _Operation("measure", 1, {(0,): 0.98, (1,): 0.96})]


def test_qdmi_times_have_a_scale() -> None:
    c = from_qdmi(QdmiDevice(), provider="iqm", backend="iqm_garnet", at=AT)
    assert _figures(c) == (pytest.approx(0.007), pytest.approx(0.03), pytest.approx(29.045), pytest.approx(7.931))
    assert (c.two_q_gates, c.origin, c.source) == (2, "live", "QDMI device vendor.device")
