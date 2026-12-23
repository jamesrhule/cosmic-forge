"""Approximate quantum compiling with qiskit-addon-aqc-tensor (lazy import).

The angles of a shallow circuit are optimised until the state it prepares is the
one the deep circuit prepares. Both are simulated as matrix-product states, so
this is for circuits whose state a classical computer can still hold.
"""

from __future__ import annotations

import math
import time
from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import NotApplicable, Part, Program, as_program, one_norm


def apply_aqc_tensor(
    circuit: Any,
    *,
    bond_dim: int = 64,
    target_fidelity: float = 0.99,
    ansatz: Any = None,
    max_seconds: float = 120.0,
    observables: Any = None,
    **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """Compile ``circuit`` into ``ansatz``'s pattern of two-qubit gates.

    ``ansatz`` is a shallower circuit on the same qubits: its gates give the pattern
    and the angles to start from, such as the same evolution with fewer steps. Without one
    the circuit's own pattern is used, in which neighbouring gates on a pair become
    one block. The optimiser stops at ``target_fidelity``, or gives up after
    ``max_seconds``. Other keywords are options of SciPy's L-BFGS-B (``maxiter``, ``ftol``).

    ``fidelity_loss`` is what was reached. The state is compiled, not the unitary: the
    result is right for a circuit that starts from all qubits in 0.
    """
    options = {"bond_dim": bond_dim, "target_fidelity": target_fidelity, "max_seconds": max_seconds}

    def _call(program: Program) -> Outcome:
        import numpy as np
        from qiskit_addon_aqc_tensor import generate_ansatz_from_circuit
        from qiskit_addon_aqc_tensor.objective import MaximizeStateFidelity
        from qiskit_addon_aqc_tensor.simulation import tensornetwork_from_circuit
        from qiskit_aer import AerSimulator
        from scipy.optimize import minimize

        parts = program.each()
        if len(parts) != 1:
            msg = "approximate compiling takes one circuit, not a sum of several"
            raise NotApplicable(msg)
        (part,) = parts
        n = part.circuit.num_qubits
        pattern = part.circuit if ansatz is None else as_program(ansatz).each()[0].circuit
        if pattern.num_qubits != n:
            msg = f"the ansatz has {pattern.num_qubits} qubits, the circuit {n}"
            raise NotApplicable(msg)
        simulator = AerSimulator(
            method="matrix_product_state", matrix_product_state_max_bond_dimension=bond_dim,
        )
        shallow, start = generate_ansatz_from_circuit(pattern, qubits_initially_zero=True)
        objective = MaximizeStateFidelity(
            tensornetwork_from_circuit(part.circuit, simulator), shallow, simulator,
        )
        allowed, stop_at = 1.0 - target_fidelity, time.monotonic() + max_seconds
        angles = np.asarray(start)
        loss, _ = objective.loss_function(angles)
        if loss > allowed:

            def _enough(intermediate_result: Any) -> None:
                if intermediate_result.fun <= allowed or time.monotonic() > stop_at:
                    raise StopIteration

            found = minimize(
                objective.loss_function, angles, jac=True, method="L-BFGS-B", options=addon_kwargs,
                callback=_enough,
            )
            loss, angles = found.fun, found.x
        loss = min(1.0, max(0.0, float(loss)))
        if loss > allowed:
            msg = f"the fidelity reached is {1.0 - loss:.6f}, below the {target_fidelity:g} asked for"
            raise NotApplicable(msg)
        whole = bond_dim >= 2 ** (n // 2)
        return Outcome(
            program.with_parts([replace(part, circuit=shallow.assign_parameters(angles))]),
            fidelity_loss=loss,
            error_bound=_bound(part, loss) if whole else None,
            notes="" if whole else f"The fidelity is that of states cut to bond dimension {bond_dim}.",
            approximate=True,
        )

    return run_addon_transform(
        "aqc_tensor", circuit, {**options, **addon_kwargs},
        needs=("qiskit_addon_aqc_tensor", "qiskit_aer"), call=_call, observables=observables,
    )


def _bound(part: Part, loss: float) -> float:
    """|<O>| moves by at most the trace distance of the two pure states times O's size.

    The 1-norm of the coefficients bounds O's largest eigenvalue. Without observables:
    for one of size 1, such as any probability's or parity's.
    """
    size = max((one_norm(o) for o in part.observables), default=1.0)
    return 2.0 * size * math.sqrt(loss)


apply = apply_aqc_tensor
