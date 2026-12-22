"""The adapters' own translation and reading, on the simulators the providers ship.

No network and no replica: IBM's fake device behind its SamplerV2, Amazon's
local gate and Rydberg simulators, IQM's fake Garnet and Pulser's emulator.
IonQ and Azure Quantum ship no simulator that takes their formats.
"""

from __future__ import annotations

from typing import Any

import pytest

from qcompass_router.providers import (
    BraketAdapter,
    IBMAdapter,
    JobHandle,
    LocalAerAdapter,
    LocalLightningAdapter,
    QueraAdapter,
    circuits,
)
from qcompass_router.providers.analog import as_analog, to_pulser
from qcompass_router.providers.circuits import Expectation

from .jobs import ASYMMETRIC, BELL, JOBS, assert_entangled, distribution, finish


class _FakeIBM:
    """What the adapter needs of a service: IBM's fake Manila, and the jobs it ran."""

    def __init__(self) -> None:
        from qiskit_ibm_runtime.fake_provider import FakeManilaV2

        self._device = FakeManilaV2()
        self._jobs: dict[str, Any] = {}

    def backend(self, name: str) -> Any:
        assert name == "ibm_manila"
        return self._device

    def keep(self, job: Any) -> None:
        self._jobs[job.job_id()] = job

    def job(self, job_id: str) -> Any:
        return self._jobs[job_id]


@pytest.fixture
def ibm(monkeypatch: pytest.MonkeyPatch) -> IBMAdapter:
    for name in ("IBM_QUANTUM_TOKEN", "IBM_QUANTUM_INSTANCE"):
        monkeypatch.setenv(name, "not-an-account")
    return IBMAdapter(service=_FakeIBM())


def test_ibms_sampler_on_its_fake_device(ibm: IBMAdapter) -> None:
    handle = ibm.submit(BELL, 4000, "ibm_manila")
    ibm._job(handle).result()  # the simulator runs in a thread; wait for it
    finish(ibm, handle)
    result = ibm.result(handle)
    assert result.shots == 4000
    assert_entangled(JOBS["ibm"], result, noise=0.12)


def test_ibms_estimator_on_its_fake_device(ibm: IBMAdapter) -> None:
    """<ZZ> and <XX> are 1 and <ZI> is 0 in a Bell state; Manila's noise costs a few per cent."""
    wanted = Expectation(BELL, ((("ZZ", 1.0),), (("XX", 0.5), ("II", 1.0)), (("ZI", 1.0),)))
    handle = ibm.submit(wanted, 4000, "ibm_manila")
    ibm._job(handle).result()
    finish(ibm, handle)
    result = ibm.result(handle)
    assert result.counts is None and result.expectation_values is not None and result.standard_errors
    zz, xx, zi = result.expectation_values
    assert 0.85 < zz <= 1.02 and 1.42 < xx <= 1.52 and abs(zi) < 0.12


def _braket(name: str, simulator: str, program: Any, **options: Any) -> Any:
    from braket.devices import LocalSimulator

    adapter = {"braket": BraketAdapter, "quera": QueraAdapter}[name]()
    translated = adapter._translate(program, "")
    answer = LocalSimulator(simulator).run(adapter._specification(translated), **options).result()
    handle = JobHandle(name, "local", "local", metadata=adapter._describe(translated))
    return adapter._read(handle, answer, None)


def test_amazons_local_gate_simulator() -> None:
    assert_entangled(JOBS["braket"], _braket("braket", "default", BELL, shots=200), noise=1e-9)
    counts = _braket("braket", "default", ASYMMETRIC, shots=400).counts
    assert set(counts) == {"010", "110"} and 10 < counts["110"] < 90


def test_amazons_local_rydberg_simulator() -> None:
    result = _braket("quera", "braket_ahs", JOBS["quera"].program, shots=200, steps=100)
    assert result.key_order == "site"
    assert_entangled(JOBS["quera"], result, noise=0.02)


def test_atoms_are_read_site_by_site() -> None:
    """Three atoms, the third too far away to be blockaded: it is flipped on its own."""
    program = {**JOBS["quera"].program.model_dump(), "sites_um": [[0, 0], [0, 5.5], [60, 0]]}
    counts = _braket("quera", "braket_ahs", program, shots=300, steps=100).counts
    assert sum(n for k, n in counts.items() if k[:2] in ("01", "10")) >= 294
    # A pulse of area pi/sqrt(2) flips a lone atom with probability sin^2(pi/(2 sqrt 2)) = 0.80.
    assert 0.68 < sum(n for k, n in counts.items() if k[2] == "1") / 300 < 0.90


def test_iqms_fake_garnet() -> None:
    """The native circuit the adapter sends, run by IQM's own noise model of Garnet."""
    from iqm.qiskit_iqm.fake_backends.fake_garnet import IQMFakeGarnet
    from qiskit import QuantumCircuit

    from qcompass_router.providers.iqm import to_iqm

    garnet = IQMFakeGarnet()
    program = circuits.gate_program(BELL)
    native, _ = to_iqm(program, garnet.architecture)
    rebuilt = QuantumCircuit(garnet.num_qubits, 2)
    for op in native.instructions:
        where = [garnet.qubit_name_to_index(q) for q in op.locus]
        if op.name == "prx":
            rebuilt.r(op.args["angle"], op.args["phase"], *where)
        elif op.name == "cz":
            rebuilt.cz(*where)
        else:
            rebuilt.measure(where, [0, 1])
    counts = garnet.run(rebuilt, shots=2000).result().get_counts()
    assert counts.get("00", 0) + counts.get("11", 0) > 0.85 * 2000
    assert min(counts.get("00", 0), counts.get("11", 0)) > 0.35 * 2000


def test_pulsers_emulator() -> None:
    import numpy as np
    from pulser.backend import BitStrings
    from pulser.devices import AnalogDevice
    from pulser_simulation import QutipBackendV2, QutipConfig

    np.random.seed(20261222)
    sequence = to_pulser(as_analog(JOBS["pasqal"].program), AnalogDevice)
    shots = BitStrings(evaluation_times=[1.0], num_shots=500)
    run = QutipBackendV2(sequence, config=QutipConfig(observables=[shots])).run()
    p = {k: n / 500 for k, n in run.final_bitstrings.items()}
    assert p.get("01", 0) + p.get("10", 0) > 0.9 and abs(p["01"] - 0.5) < 0.12


@pytest.mark.parametrize("adapter", [LocalAerAdapter, LocalLightningAdapter])
def test_the_local_simulators_return_what_they_counted(adapter: Any) -> None:
    """Aer's counts used to be thrown away, and Lightning ran nothing at all."""
    simulator = adapter()
    (backend,) = simulator.list_backends()
    for program, keys in ((BELL, {"00", "11"}), (ASYMMETRIC, {"010", "110"})):
        handle = simulator.submit(program, 400, backend)
        result = simulator.result(handle)
        finish(simulator, handle)
        assert result.origin == handle.origin == "local"
        assert set(result.counts) == keys and result.shots == sum(result.counts.values()) == 400
    assert 0.05 < distribution(result)["110"] < 0.22
