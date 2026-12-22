"""Runs inside the qpu worker image, without a network (ci.yml, job ``qpu-image``).

Every provider SDK imports beside the worker, hydra-core is absent and antlr4 is
the one Braket needs (plan-author correction 3), and one Bell circuit goes from
OpenQASM text through the Braket adapter to Amazon's local simulator.
"""

from __future__ import annotations

from importlib import metadata

from qcompass_router.providers import ALL_ADAPTERS, BraketAdapter, JobHandle
from ucgle_f1.worker import HANDLERS

BELL = 'OPENQASM 2.0; include "qelib1.inc"; qreg q[2]; creg c[2]; h q[0]; cx q[0],q[1]; measure q -> c;'

for adapter in ALL_ADAPTERS:
    if adapter.name != "local_lightning":  # not in the image: Lightning has no job there
        assert adapter().is_available(), f"{adapter.name}: its SDK does not import"
assert {"qpu.submit", "qpu.poll"} <= set(HANDLERS)
installed = {d.metadata["Name"].lower() for d in metadata.distributions()}
assert "hydra-core" not in installed
assert metadata.version("antlr4-python3-runtime") == "4.13.2"

from braket.devices import LocalSimulator  # noqa: E402

braket = BraketAdapter()
program = braket._translate(BELL, "")
answer = LocalSimulator().run(braket._specification(program), shots=200).result()
handle = JobHandle("braket", "local", "local", metadata=braket._describe(program))
counts = braket._read(handle, answer, None).counts
assert counts is not None and set(counts) == {"00", "11"} and sum(counts.values()) == 200, counts
print("qpu image smoke: OK", {a.name for a in ALL_ADAPTERS if a().is_available()}, counts)
