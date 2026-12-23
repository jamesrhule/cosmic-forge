"""Schwinger FT templates — dormant (PROMPT 9 v2 §E).

What a fault-tolerant quantum computer needs to simulate quantum
electrodynamics on a lattice, in one and in three space dimensions. The plan is
the deliverable: no circuit is made, and ``execute`` raises
``NotImplementedError``.

- :class:`SchwingerFTTemplate` — 3+1D: the U(1) lattice gauge theory with
  staggered fermions of Kan and Nam, arXiv:2107.12769, evolved with a
  second-order product formula.
- :class:`Schwinger1DFTTemplate` — 1+1D: the Schwinger model of Sakamoto et
  al., arXiv:2311.17388, whose vacuum persistence amplitude is estimated with
  quantum signal processing.

Both counts are computed from the formulas the papers print. Neither algorithm
is a phase estimation; the module kept its name.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from qcompass_core import LogicalCounts
from qcompass_router.ft import FaultTolerantPlan, surface_code_compile
from qcompass_router.ft.surface_code import Engine

_DORMANT = "is dormant per PROMPT 9 v2 §E — the FT plan is the only deliverable on 2026 hardware."


def _floor_log2(number: int) -> int:
    return number.bit_length() - 1


def _ceil_log2(number: int) -> int:
    return (number - 1).bit_length()


# ── 3+1D: lattice QED ───────────────────────────────────────────────


@dataclass(frozen=True)
class SchwingerFTTemplate:
    """Time evolution of U(1) lattice gauge theory on ``sites_per_side ** dimensions`` sites.

    The defaults are the first example of arXiv:2107.12769, section
    "Examples" (the setting for transport coefficients), at the mass and
    coupling that need the most gates of the nine the paper scans.
    """

    dimensions: int = 3
    sites_per_side: int = 10
    evolution_time: float = 1.0
    lattice_spacing: float = 0.1
    mass: float = 10.0
    coupling: float = 0.1
    truncation: int = 10
    simulation_error: float = 1e-8
    code_distance: int | None = None
    physical_error_rate: float = 1e-3
    error_budget: float = 0.01
    notes: str = (
        "Dormant template per PROMPT 9 v2 §E: resource numbers only, no circuit. Time evolution of "
        "U(1) lattice gauge theory with staggered fermions by a second-order product formula (arXiv:2107.12769)."
    )

    @property
    def slug(self) -> str:
        return f"{self.dimensions}plus1d_l{self.sites_per_side}"

    @property
    def references(self) -> str:
        return "arXiv:2107.12769"

    def inputs(self) -> dict[str, Any]:
        return {
            "scaling_dim": f"{self.dimensions}+1D",
            "sites": self.sites_per_side**self.dimensions,
            "evolution_time": self.evolution_time,
            "lattice_spacing": self.lattice_spacing,
            "mass": self.mass,
            "coupling": self.coupling,
            "truncation": self.truncation,
            "simulation_error": self.simulation_error,
            "trotter_steps": self.trotter_steps(),
        }

    def _trotter_error_constant(self) -> float:
        """``rho``: the error of ``r`` steps is at most ``rho T^3 / r^2`` (supplement, "Trotter errors")."""
        d, a, m = self.dimensions, self.lattice_spacing, self.mass
        g2, cut = self.coupling**2, self.truncation
        volume = float(self.sites_per_side) ** d
        face, edge, corner = (volume / self.sites_per_side**k for k in (1, 2, 3))
        first = (
            4 * d * volume * m**2 / a
            + d * volume * g2**2 / (4 * a ** (2 * d - 3)) * (4 * cut**2 - 1)
            + 2 * volume * d * (d - 1) * g2 * (2 * cut - 1) ** 2 / a**d
            + 4 * d * (d - 1) * volume / (a ** (6 - d) * g2)
            + ((8 * d**2 - 3 * d) * volume + (16 * d**2 - 8 * d) * face) / (2 * a**3)
        )
        magnetic = volume / (g2 * a ** (6 - d))
        magnetic_face = face / (g2 * a ** (6 - d))
        second = (
            m * g2 / (2 * a ** (d - 1)) * (2 * cut - 1) * d * volume
            + m * volume * (16 * d**2 - 8 * d) / a**2
            + (4 * d**2 - 2 * d) * volume * g2 * (2 * cut + 1) / a**d
            + m * volume * 8 * d * (d - 1) / (g2 * a ** (5 - d))
            + 2 * d * (d - 1) * volume / a**3 * (2 * cut + 1)
            + volume * d * (d - 1) * (16 * cut - 8) / a**3
            + magnetic * d * (d - 1) * (8 * d - 11) * (4 * cut - 2)
            + volume / a**3 * (32 / 3 * d**3 - 4 * d**2 + 11 / 6 * d)
            + face / a**3 * (160 / 3 * d**3 - 20 * d**2 - 16 / 3 * d)
            + edge / a**3 * (2 * d**2 - 2 * d)
            + 2 * corner / (3 * a**3) * (d**3 - 3 * d**2 + 2 * d)
            + magnetic * (48 * d**3 - 102 * d**2 + 54 * d)
            + magnetic_face * (96 * d**3 - 232 * d**2 + 136 * d)
            + magnetic * (16 * d**3 - 10 * d**2 - 6 * d)
            + magnetic_face * (32 * d**3 - 56 * d**2 + 24 * d)
            + volume * (224 * d**3 - 544 * d**2 + 320 * d) / (a ** (9 - 2 * d) * g2**2)
        )
        return first / 12 + second / 24 + volume * d * (d - 1) / 2 * 8 / (a ** (12 - 3 * d) * g2**3)

    def trotter_steps(self) -> int:
        """Steps that keep the product formula within half of ``simulation_error``."""
        rho = self._trotter_error_constant()
        return math.ceil(self.evolution_time**1.5 * math.sqrt(2 * rho / self.simulation_error))

    def counts(self) -> LogicalCounts:
        """Qubits and T gates (supplement, "Complexity analysis" of the U(1) theory)."""
        positive = (self.evolution_time, self.lattice_spacing, self.coupling, self.simulation_error)
        if self.dimensions < 1 or self.sites_per_side < 2 or self.truncation < 2 or min(positive) <= 0 or self.mass < 0:
            msg = "The lattice needs positive parameters, two sites a side and a truncation of two or more."
            raise ValueError(msg)
        d, side = self.dimensions, self.sites_per_side
        sites, links, face = side**d, d * side**d, side ** (d - 1)
        # A link holds 2 * truncation field values; the paper takes a power of two.
        eta = _ceil_log2(2 * self.truncation)
        steps = self.trotter_steps()
        diagonal = _floor_log2(sites) + 1 + 2 * (eta + 1) * (_floor_log2(links) + 1)
        kinetic = 4 * d * (_floor_log2(sites - face) + 1 + _floor_log2(face) + 1)
        magnetic = 16 * d * (d - 1) * (_floor_log2(sites) + 1)
        rotations = (steps + 1) * diagonal + 2 * steps * (kinetic + magnetic)
        t_per_rotation = 1.15 * math.log2(2 * rotations / self.simulation_error)
        arithmetic = (
            4 * (sites - sites.bit_count())
            + 8 * links * (eta - 2)
            + 8 * links * eta * (12 * eta - 3 * _floor_log2(eta + 1) - 2)
            + 8 * (eta + 1) * (links - links.bit_count())
        )
        off_diagonal = (
            16 * d * (2 * sites - (sites - face).bit_count() - face.bit_count() + sites * (eta - 2))
            + 16 * d * (d - 1) * (sites * (8 + 2 * eta) - 4 * sites.bit_count())
        )
        return LogicalCounts(
            (4 * d * (eta + 1) + 1) * sites - links.bit_count(),
            t_count=math.ceil(rotations * t_per_rotation) + (steps + 1) * arithmetic + 2 * steps * off_diagonal,
            source=(
                f"the formulas of arXiv:2107.12769 for {sites} sites in {d}+1 dimensions, time "
                f"{self.evolution_time:g}, spacing {self.lattice_spacing:g}, m = {self.mass:g}, g = {self.coupling:g}, "
                f"truncation {self.truncation} and an error of {self.simulation_error:g}"
            ),
        )

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        msg = f"SchwingerFTTemplate {_DORMANT}"
        raise NotImplementedError(msg)


# ── 1+1D: the Schwinger model ───────────────────────────────────────


def _odd_part(number: int) -> tuple[int, int]:
    """``(z, r)`` with ``number = 2^z r`` and ``r`` odd."""
    z = (number & -number).bit_length() - 1
    return z, number >> z


@dataclass(frozen=True)
class Schwinger1DFTTemplate:
    """The vacuum persistence amplitude ``|<vac| exp(-iHt) |vac>|`` of the Schwinger model.

    The defaults are the parameters of arXiv:2311.17388, section "End-to-end T
    counts with realistic parameters", at 128 sites and ``w t = 10``. The amplitude is
    estimated within 0.01 with probability 0.95.
    """

    sites: int = 128
    hopping_time: float = 10.0  # w t
    lattice_spacing: float = 0.2
    mass: float = 0.1
    theta: float = math.pi
    coupling: float = 1.0
    code_distance: int | None = None
    physical_error_rate: float = 1e-3
    error_budget: float = 0.01
    t_rate_hz: float | None = None
    notes: str = (
        "Dormant template per PROMPT 9 v2 §E: resource numbers only, no circuit. Vacuum persistence amplitude of "
        "the 1+1D Schwinger model by quantum signal processing and amplitude estimation (arXiv:2311.17388)."
    )

    # The paper's Result 3: 0.005 for the evolution and as much for the
    # estimate, which takes 2000 evolutions on average.
    _SIMULATION_ERROR = 0.005
    _EVOLUTIONS = 2000
    _C = 5 + 4 * math.log2(1 + math.sqrt(2))

    @property
    def slug(self) -> str:
        return f"1plus1d_n{self.sites}"

    @property
    def references(self) -> str:
        return "arXiv:2311.17388"

    def inputs(self) -> dict[str, Any]:
        return {
            "scaling_dim": "1+1D",
            "sites": self.sites,
            "hopping_time": self.hopping_time,
            "lattice_spacing": self.lattice_spacing,
            "mass": self.mass,
            "theta": self.theta,
            "coupling": self.coupling,
            "one_norm": self.one_norm(),
        }

    def one_norm(self) -> float:
        """``alpha_S``, the normalisation of the block encoding (Result 1)."""
        n = self.sites
        w, j = 1 / (2 * self.lattice_spacing), self.coupling**2 * self.lattice_spacing / 2
        angle = j * self.theta / (2 * math.pi)
        even, odd = sum(range(2, n, 2)), sum(range(1, n, 2))
        squares = (n - 1) * n * (2 * n - 1) // 6
        return w * (n - 1) + self.mass / 2 * n + angle * even + (angle + j / 2) * odd + j / 8 * squares

    def _block_encoding(self, error: float) -> float:
        """T gates of one block encoding of the Hamiltonian (Result 1 and its table)."""
        n, alpha, b, c = self.sites, self.one_norm(), _ceil_log2(self.sites), self._C
        upper, lower = (n + 1) // 2, n // 2
        degree = math.ceil(math.sqrt(2) * math.log(2 * math.sqrt(14 * alpha / error)))
        degree += 1 - degree % 2
        (eta, big), (eta_u, big_u), (eta_l, big_l) = _odd_part(n), _odd_part(upper), _odd_part(lower)
        (mu, k), (mu_u, k_u) = _odd_part(n - 1), _odd_part(upper - 1)
        uniform = (
            16 * eta + 8 * mu + 8 * eta_u + 8 * mu_u + 16 * eta_l + 256 * _ceil_log2(big) + 32 * _ceil_log2(k)
            + 32 * _ceil_log2(big_u) + 32 * _ceil_log2(k_u) + 64 * _ceil_log2(big_l)
        )
        return (
            20 * n
            + 4 * degree * (8 * math.ceil(math.log2(28 * degree * alpha / error)) + 8 * b + 2 * c - 2)
            + 312 * math.ceil(math.log2(546 * alpha / error))
            + 124 * b + 38 * _ceil_log2(upper) + 38 * _ceil_log2(lower) + uniform + 78 * c + 216
        )

    def counts(self) -> LogicalCounts:
        """T gates of Result 3 and the qubits the paper's figure of physical qubits is drawn with."""
        n, b, c, eps = self.sites, _ceil_log2(self.sites), self._C, self._SIMULATION_ERROR
        if n < 8 or min(self.hopping_time, self.lattice_spacing, self.coupling) <= 0:
            msg = "The formulas hold for 8 sites or more and a positive time, spacing and coupling."
            raise ValueError(msg)
        time = self.hopping_time * 2 * self.lattice_spacing
        r = math.ceil(2 * self.one_norm() * time + 3 * math.log(9 / eps))
        r += r % 2
        encoding = self._block_encoding(eps / (3 * time))
        rotation = math.ceil(math.log2(18 * (2 * r + 1) / eps))
        evolution = (
            r * (3 * encoding + 48 * rotation + 24 * b + 12 * c + 24)
            + 3 * encoding + 24 * rotation + 40 * b + 6 * c + 120
        )
        upper, lower = (n + 1) // 2, n // 2
        work = 6 * b + max(2 * _ceil_log2(upper) + _ceil_log2(upper - 1), 3 * _ceil_log2(lower)) + 6
        return LogicalCounts(
            # The fermions, the block encoding's register, and the larger of the
            # ancillas of the evolution and of the reflection about the vacuum. The
            # paper gives the ancillas of each part; this total is the one with which
            # its figure of physical qubits comes out exactly, at every point.
            n + 2 * b + 4 + max(n + 2 * b + 6, work),
            t_count=math.ceil(self._EVOLUTIONS * (evolution + 4 * n + 8 * b + 12)),
            source=(
                f"the formulas of arXiv:2311.17388, Results 1 to 3, for {n} sites, w t = {self.hopping_time:g}, "
                f"a = {self.lattice_spacing:g}, m = {self.mass:g}, g = {self.coupling:g} and theta = {self.theta:.4g}"
            ),
        )

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        msg = f"Schwinger1DFTTemplate {_DORMANT}"
        raise NotImplementedError(msg)


def emit_schwinger_ft_qpe_template(
    template: SchwingerFTTemplate | Schwinger1DFTTemplate | None = None,
    *,
    qir_dir: Path | None = None,
    engine: Engine = "auto",
) -> tuple[Path, FaultTolerantPlan]:
    """Write the record of the template and return ``(path, plan)``; 3+1D unless told otherwise.

    The file has the shape of a QIR module and holds the inputs and the counts.
    It is a placeholder without gates and says so in its first line.
    """
    template = template or SchwingerFTTemplate()
    counts = template.counts()
    plan = surface_code_compile(
        counts,
        template.code_distance,
        target_logical_error_rate=template.error_budget,
        physical_error_rate=template.physical_error_rate,
        engine=engine,
        t_rate_hz=getattr(template, "t_rate_hz", None),
    )
    qir_dir = qir_dir or (Path.home() / ".qcompass" / "ft" / "schwinger")
    qir_dir.mkdir(parents=True, exist_ok=True)
    qir_path = qir_dir / f"schwinger_ft_{template.slug}.qir.txt"
    qir_path.write_text(_qir_placeholder(template, counts), encoding="utf-8")
    return qir_path, replace(
        plan,
        qir_path=str(qir_path),
        notes=f"{template.notes} {plan.notes}",
        breakdown={**plan.breakdown, "template": f"schwinger_ft_{template.slug}", **template.inputs()},
    )


def _qir_placeholder(template: SchwingerFTTemplate | Schwinger1DFTTemplate, counts: LogicalCounts) -> str:
    """The inputs and counts as comments in an empty QIR-shaped module."""
    inputs = "".join(f"; {name} = {value}\n" for name, value in template.inputs().items())
    return (
        "; PLACEHOLDER, not a circuit: the inputs and counts of an estimate. The function below is empty.\n"
        f"; QCompass Schwinger {template.inputs()['scaling_dim']} template — PROMPT 9 v2 §E (dormant)\n"
        f"{inputs}"
        f"; logical_qubits = {counts.logical_qubits}\n"
        f"; t_count = {counts.t_count}\n"
        f"; counts from = {counts.source}\n"
        f"; reference = {template.references}\n"
        "define void @schwinger_ft() {\n"
        "  ret void\n"
        "}\n"
    )


__all__ = ["Schwinger1DFTTemplate", "SchwingerFTTemplate", "emit_schwinger_ft_qpe_template"]
