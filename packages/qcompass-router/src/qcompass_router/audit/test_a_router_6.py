"""A-router-6: transform stack records propagate to the decision.

The router accepts ``transforms=[...]`` and returns a decision
whose ``transforms_applied`` mirrors the requested order. Each
record carries the requested parameters; downstream callers
(qfull-* plugins) copy the records into
``ProvenanceRecord.error_mitigation_config`` so audits can trace
the mitigation policy back from the artifact.

The last tests run the real add-ons, which the worker image ships
(``qcompass-router[transforms]``).
"""

from __future__ import annotations

from typing import Any

from qcompass_core import ProvenanceRecord, emit_provenance

from qcompass_router import Router, RouterRequest, TransformRecord, error_mitigation_config


def test_transforms_propagate_to_decision(stub_router: Router) -> None:
    decision = stub_router.decide(
        RouterRequest(budget_usd=0.0),
        circuit=object(),
        transforms=["aqc_tensor", "obp"],
    )
    assert len(decision.transforms_applied) == 2
    names = [r.name for r in decision.transforms_applied]
    assert names == ["aqc_tensor", "obp"]
    for record in decision.transforms_applied:
        assert isinstance(record, TransformRecord)


def test_transform_parameters_recorded(stub_router: Router) -> None:
    params = {"aqc_tensor": {"bond_dim": 128, "target_fidelity": 0.995}}
    decision = stub_router.decide(
        RouterRequest(budget_usd=0.0),
        circuit=object(),
        transforms=["aqc_tensor"],
        transform_parameters=params,
    )
    rec = decision.transforms_applied[0]
    assert rec.parameters["bond_dim"] == 128
    assert rec.parameters["target_fidelity"] == 0.995


def test_no_transforms_yields_empty_list(stub_router: Router) -> None:
    decision = stub_router.decide(RouterRequest(budget_usd=0.0))
    assert decision.transforms_applied == []


def _deep_circuit() -> Any:
    """Twelve steps that a compiler can merge, then measurements."""
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(3, 3)
    circuit.h(range(3))
    for _ in range(12):
        for q in (0, 1):
            circuit.rxx(0.1, q, q + 1)
            circuit.rzz(0.1, q, q + 1)
    circuit.measure(range(3), range(3))
    return circuit


def test_a_transform_that_worked_reaches_the_provenance_record(stub_router: Router) -> None:
    decision, program = stub_router.plan(
        RouterRequest(budget_usd=0.0), circuit=_deep_circuit(), transforms=["pytket", "obp"],
    )
    pytket, obp = decision.transforms_applied
    assert pytket.applied and pytket.two_qubit_depth_after < pytket.two_qubit_depth_before
    assert pytket.versions["pytket"].startswith("2.")
    assert program.depth(lambda i: len(i.qubits) == 2) == pytket.two_qubit_depth_after, "what is submitted"
    assert not obp.applied and "needs the observables" in obp.notes

    record = emit_provenance(
        classical_reference_hash="sha256:a-router-6", error_mitigation=error_mitigation_config(decision),
    )
    stored = ProvenanceRecord.model_validate_json(record.model_dump_json()).error_mitigation_config
    assert stored is not None and stored["provider"] == "local_aer"
    assert [TransformRecord.model_validate(t) for t in stored["transforms"]] == [pytket, obp]


def test_a_transform_that_did_nothing_is_not_called_applied(stub_router: Router) -> None:
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(1, 1)
    circuit.h(0)
    circuit.measure(0, 0)
    decision, program = stub_router.plan(RouterRequest(budget_usd=0.0), circuit=circuit, transforms=["pytket"])
    assert program is circuit
    assert [(t.applied, t.depth_after - t.depth_before) for t in decision.transforms_applied] == [(False, 0)]
