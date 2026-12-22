"""A-router-6: TransformRecord propagates into RoutingDecision and
ProvenanceRecord.error_mitigation_config.

The qcompass-core integration is guarded by `pytest.importorskip` —
when qcompass-core is not present in the environment (e.g. CI before
PROMPT 0 lands), the test cleanly SKIPS. The local-only assertions on
RoutingDecision still run.
"""

from __future__ import annotations

import pytest

from qcompass_router.decision import RoutingDecision
from qcompass_router.transforms import apply_transforms
from qcompass_router.transforms.record import TransformRecord


def _build_decision_with_transforms() -> RoutingDecision:
    _, records = apply_transforms("OPENQASM 2.0;", ["cutting", "obp"])
    return RoutingDecision(
        provider="ibm",
        backend="ibm_heron",
        cost_estimate_usd=5.0,
        queue_time_s_estimate=600.0,
        fidelity_estimate=0.97,
        transforms_applied=records,
        calibration={"drift_score": 0.0, "stale": False, "threshold": 3.0},
        reason="test",
    )


# test_transform_records_carry_into_decision was removed by P0-02: covered
# by qcompass_router/audit/test_a_router_6.py::test_transforms_propagate_to_decision
# (router-produced records, order, TransformRecord type) and
# tests/test_p002_unification.py::test_transform_records_measure_depth_and_runtime.


def test_round_trip_into_provenance_record() -> None:
    manifest = pytest.importorskip("qcompass_core.manifest")
    ProvenanceRecord = getattr(manifest, "ProvenanceRecord", None)
    if ProvenanceRecord is None:
        pytest.skip("qcompass_core.manifest.ProvenanceRecord not available")

    # qcompass_core.ProvenanceRecord has no provider/backend fields and
    # requires classical_reference_hash (P0-02 corrected test): the
    # routing target travels inside error_mitigation_config.
    decision = _build_decision_with_transforms()
    record = ProvenanceRecord(
        classical_reference_hash="sha256:a-router-6",
        error_mitigation_config={
            "provider": decision.provider,
            "backend": decision.backend,
            "transforms": [r.model_dump() for r in decision.transforms_applied],
            "calibration": decision.calibration,
        },
    )
    assert record.error_mitigation_config["transforms"][0]["name"] == "cutting"
    restored = ProvenanceRecord.model_validate(record.model_dump())
    assert restored.error_mitigation_config == record.error_mitigation_config
    assert [
        TransformRecord.model_validate(t).name
        for t in restored.error_mitigation_config["transforms"]
    ] == ["cutting", "obp"]
    assert restored.error_mitigation_config["provider"] == "ibm"
    assert restored.error_mitigation_config["backend"] == "ibm_heron"


def test_what_ran_on_aer_is_what_the_provenance_says() -> None:
    """The whole way with the real add-ons: plan, run every circuit, read the values, record."""
    import numpy as np
    from qcompass_core import ProvenanceRecord
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import SparsePauliOp, Statevector

    from qcompass_router import (
        Expectation,
        LocalAerAdapter,
        Router,
        RouterRequest,
        error_mitigation_config,
    )

    def evolution(steps: int) -> QuantumCircuit:
        circuit = QuantumCircuit(4)
        circuit.x([1, 3])
        for _ in range(steps):
            circuit.rx(0.5 / steps, range(4))
            for q in (0, 1, 2):
                circuit.rzz(1.2 / steps, q, q + 1)
            circuit.rx(0.5 / steps, range(4))
        return circuit

    asked = ((("IIZI", 1.0),), (("IZZI", 1.0), ("IIII", 0.5)))
    router, shots = Router(providers=[LocalAerAdapter()]), 100_000
    decision, program = router.plan(
        RouterRequest(budget_usd=0.0, shots=shots), circuit=Expectation(evolution(10), asked),
        transforms=["mpf", "obp", "pytket"],
        transform_parameters={
            "mpf": {"family": evolution, "steps": 10, "trotter_steps": (2, 3)}, "obp": {"threshold": 0.01},
        },
    )
    mpf, obp, _ = decision.transforms_applied
    assert mpf.applied and obp.applied and obp.compiled_depth_after < mpf.compiled_depth_before / 2
    assert obp.circuits == len(program.circuits()) > 1

    handles = [router.submit(decision, circuit, shots) for circuit in program.circuits()]
    aer = router.providers[0]
    values = np.array(program.expectation_values([aer.result(h).counts for h in handles]))
    state = Statevector(evolution(400))
    truth = np.array([state.expectation_value(SparsePauliOp.from_list(list(o))).real for o in asked])
    overhead = mpf.sampling_overhead * obp.sampling_overhead
    # Five standard deviations: every circuit had all the shots, and the weights add up to √overhead.
    noise = 5 * np.sqrt(overhead / shots)
    assert np.abs(values - truth).max() < noise + obp.error_bound + 0.001 < 0.2
    assert abs(truth[0] - truth[1]) > 0.2 and abs(truth[0]) < 0.95, "values a wrong reading would miss"

    record = ProvenanceRecord(
        classical_reference_hash="sha256:a-router-6", error_mitigation_config=error_mitigation_config(decision),
    )
    stored = ProvenanceRecord.model_validate_json(record.model_dump_json()).error_mitigation_config
    assert stored is not None
    assert [TransformRecord.model_validate(t) for t in stored["transforms"]] == decision.transforms_applied
    assert {k: stored[k] for k in ("provider", "backend")} == {"provider": "local_aer", "backend": "aer_simulator"}
