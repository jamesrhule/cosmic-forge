"""FeMoco QPE template — dormant (PROMPT 9 v2 §D).

Computes what qubitised phase estimation of the FeMo cofactor needs, and
returns it as a :class:`FaultTolerantPlan` with a record of the inputs. No
circuit is made and none can run: :meth:`FemocoQPETemplate.execute` raises
``NotImplementedError``.

The algorithm is the tensor-hypercontraction (THC) block encoding of Lee et
al., arXiv:2011.03494. Its Toffoli and qubit counts are computed by the cost
function its authors published in OpenFermion, from the one-norm and the rank
the paper fitted to the published active-space Hamiltonians. The
physical numbers come from :func:`qcompass_router.ft.surface_code_compile`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from importlib import metadata
from pathlib import Path
from typing import Any

from qcompass_core import LogicalCounts
from qcompass_router.ft import FaultTolerantPlan, surface_code_compile
from qcompass_router.ft.surface_code import Engine

# A first guess for the number of steps, which only sets how finely one rotation
# is made; the count that comes out of it is used for the second pass, as in
# OpenFermion's own compute_cost_thc_test.py.
_FIRST_STEPS = 20_000


@dataclass(frozen=True)
class FemocoQPETemplate:
    """Inputs for the FeMoco QPE FT estimate.

    The defaults are the active space of Li et al. with the THC factorisation
    that arXiv:2011.03494 recommends for it; :meth:`reiher` has the smaller one
    of Reiher et al. Change ``lambda_ha`` and ``thc_rank`` to scan other
    factorisations, or set ``logical_qubits`` and ``toffoli_count`` to have the
    physical numbers of a count that you bring; the plan says which it was.
    """

    active_orbitals: int = 152  # spin orbitals
    lambda_ha: float = 1201.5
    thc_rank: int = 450
    energy_error_ha: float = 0.001
    coefficient_bits: int = 10
    rotation_bits: int = 20
    logical_qubits: int | None = None
    toffoli_count: int | None = None
    code_distance: int | None = None
    physical_error_rate: float = 1e-3
    error_budget: float = 0.01
    qir_path: str | None = None
    notes: str = (
        "Dormant template per PROMPT 9 v2 §D: resource numbers only, no circuit. "
        "FeMoco by qubitised phase estimation with tensor hypercontraction (arXiv:2011.03494)."
    )

    @classmethod
    def reiher(cls, **changes: Any) -> FemocoQPETemplate:
        """The active space of Reiher et al., with the paper's recommended rank."""
        return cls(**{"active_orbitals": 108, "lambda_ha": 306.3, "thc_rank": 350, "rotation_bits": 16, **changes})

    @property
    def qpe_steps(self) -> int:
        """Walk steps of the phase estimation, ``ceil(pi lambda / (2 dE))``."""
        return math.ceil(math.pi * self.lambda_ha / (2 * self.energy_error_ha))

    @property
    def qpe_bits(self) -> int:
        """Qubits of the phase estimation's control register."""
        return math.ceil(math.log2(self.qpe_steps + 1))

    def counts(self) -> LogicalCounts:
        """Logical qubits and Toffoli gates, computed unless both were given."""
        given = (self.logical_qubits, self.toffoli_count)
        if None not in given:
            return LogicalCounts(
                self.logical_qubits or 0, toffoli_count=self.toffoli_count or 0,
                source="given by the caller, not computed",
            )
        qubits, toffolis = self._thc_cost()
        source = (
            f"openfermion {metadata.version('openfermion')}, resource_estimates.thc.compute_cost, for "
            f"{self.active_orbitals} spin orbitals, lambda = {self.lambda_ha:g} Ha, rank {self.thc_rank} and "
            f"{1000 * self.energy_error_ha:g} mHa"
        )
        if given != (None, None):
            which = "logical_qubits" if self.toffoli_count is None else "toffoli_count"
            source += f"; {which} given by the caller"
        return LogicalCounts(
            self.logical_qubits or qubits,
            toffoli_count=toffolis if self.toffoli_count is None else self.toffoli_count,
            source=source,
        )

    def _thc_cost(self) -> tuple[int, int]:
        from openfermion.resource_estimates.thc import compute_cost

        if min(self.active_orbitals, self.thc_rank, self.coefficient_bits, self.rotation_bits) < 2 or not (
            self.lambda_ha > 0 and self.energy_error_ha > 0
        ):
            msg = "The FeMoco template needs positive inputs and at least two orbitals, two THC factors and two bits."
            raise ValueError(msg)
        steps = _FIRST_STEPS
        try:
            for _ in range(2):
                steps, toffolis, qubits = compute_cost(
                    self.active_orbitals, self.lambda_ha, self.energy_error_ha,
                    self.coefficient_bits, self.rotation_bits, self.thc_rank, steps,
                )
        except SystemExit as exc:  # OpenFermion ends the process when the rank is too small for its QROM
            msg = f"The THC cost formula does not hold for these inputs: {exc}"
            raise ValueError(msg) from exc
        return int(qubits), int(toffolis)

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        msg = (
            "FemocoQPETemplate is dormant per PROMPT 9 v2 §D — "
            "the FT plan is the only deliverable on 2026 hardware. "
            "There is no circuit behind it to run."
        )
        raise NotImplementedError(msg)


def emit_femoco_qpe_template(
    template: FemocoQPETemplate | None = None,
    *,
    qir_dir: Path | None = None,
    engine: Engine = "auto",
) -> tuple[Path, FaultTolerantPlan]:
    """Write the record of the template and return ``(path, plan)``.

    The file has the shape of a QIR module and holds the inputs and the counts.
    It is a placeholder without gates and says so in its first line.
    """
    template = template or FemocoQPETemplate()
    counts = template.counts()
    plan = surface_code_compile(
        counts,
        template.code_distance,
        target_logical_error_rate=template.error_budget,
        physical_error_rate=template.physical_error_rate,
        engine=engine,
    )
    qir_dir = qir_dir or (Path.home() / ".qcompass" / "ft" / "femoco")
    qir_dir.mkdir(parents=True, exist_ok=True)
    qir_path = qir_dir / f"femoco_qpe_n{template.active_orbitals}.qir.txt"
    qir_path.write_text(_qir_placeholder(template, counts), encoding="utf-8")
    return qir_path, replace(
        plan,
        qir_path=str(qir_path),
        notes=f"{template.notes} {plan.notes}",
        breakdown={
            **plan.breakdown,
            "template": "femoco_qpe",
            "active_orbitals": template.active_orbitals,
            "thc_rank": template.thc_rank,
            "lambda_ha": template.lambda_ha,
            "qpe_steps": template.qpe_steps,
            "qpe_bits": template.qpe_bits,
        },
    )


def _qir_placeholder(template: FemocoQPETemplate, counts: LogicalCounts) -> str:
    """The inputs and counts as comments in an empty QIR-shaped module."""
    return (
        "; PLACEHOLDER, not a circuit: the inputs and counts of an estimate. The function below is empty.\n"
        "; QCompass FeMoco QPE template — PROMPT 9 v2 §D (dormant)\n"
        f"; active_orbitals = {template.active_orbitals}\n"
        f"; lambda_ha       = {template.lambda_ha}\n"
        f"; thc_rank        = {template.thc_rank}\n"
        f"; qpe_bits        = {template.qpe_bits}\n"
        f"; logical_qubits  = {counts.logical_qubits}\n"
        f"; toffoli_count   = {counts.toffoli_count}\n"
        f"; counts from     = {counts.source}\n"
        "; reference       = arXiv:2011.03494 (THC)\n"
        "define void @femoco_qpe() {\n"
        "  ret void\n"
        "}\n"
    )


__all__ = ["FemocoQPETemplate", "emit_femoco_qpe_template"]
