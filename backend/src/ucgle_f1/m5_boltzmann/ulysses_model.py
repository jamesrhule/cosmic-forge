"""The ULYSSES models that start from the anomaly's lepton number (P1-05).

ULYSSES's own models start with no asymmetry and make one in the decays of the
right-handed neutrinos. Here the asymmetry is already there at reheating. The
subclasses keep ULYSSES's equations, rates and neutrino sector (their inherited
``RHS``) and change two things: B − L starts at −n_L, shared equally by the three
flavours because gravity does not tell them apart, and the CP asymmetries of the
decays are zero. The number is therefore the gravitational part alone. The
equations are linear in B − L, so an asymmetry from the decays would add to it;
the run configuration has neither the CP phases nor the mass splittings it needs.

No ULYSSES model has the flavour density matrix and the spectator processes
together, so there are two: :class:`UCGLE_F1` with the density matrix, which gives
η_B, and :class:`UCGLE_F1Spectators` with the spectator factors, which shows how
much the choice matters. Both stop at the sphalerons' freeze-out.

What the washout is computed from: three right-handed neutrinos with one common
mass (arXiv:2007.08029, after Eq. 2.24), a real orthogonal matrix R (the washout
does not depend on it), and ULYSSES's oscillation parameters. The configuration
does not say what the lightest neutrino mass, the ordering and the Dirac phase
are; the defaults are 0, normal and 0.
"""

from __future__ import annotations

import importlib.util
import math
import warnings
from typing import Any

import numpy as np

if importlib.util.find_spec("ulysses") is None:
    # Said before matplotlib is looked for, which comes with ULYSSES: M5 falls back
    # only where ULYSSES itself is what is missing (``ulysses_bridge.transport``).
    raise ModuleNotFoundError("ulysses is not installed", name="ulysses")
from matplotlib import rc_context
from numpy.typing import NDArray
from scipy.integrate import ODEintWarning

from .ulysses_bridge import NORMFACT, T_SPH_GEV, b_minus_l_per_photon

# Two of ULYSSES's modules switch every plot of the process to LaTeX, which is not on our
# images, and change how numpy reports floating-point errors. Neither may outlast the import.
with rc_context(), np.errstate(), warnings.catch_warnings():
    # ULYSSES 3.0.2 has invalid escape sequences. Where warnings are errors, the
    # first import (the one that compiles) would be a SyntaxError.
    warnings.simplefilter("ignore")
    import ulysses
    from ulysses.etab3DME import odeintw

VERSION = str(ulysses.__version__)
# From here on ULYSSES replaces the Bessel functions in its rates by 1e-100
# (``ulsbase.my_kn1``): nothing is left to integrate.
Z_FROZEN = 600.0
_CONVERGED = "Integration successful."
_NO_DECAY_ASYMMETRY = [0.0] * 3 + [0.0j] * 3  # per right-handed neutrino: ττ, μμ, ee, τμ, τe, μe


class NotConverged(RuntimeError):
    """ULYSSES's equations have no solution to show: the solver said so, or gave nonsense."""


class _FromTheAnomaly:
    """What the two models share: the start, the range of z = M_R/T, and the solver's verdict."""

    # The components of B − L in the state vector, after the right-handed neutrinos.
    _asymmetries: tuple[str, ...]

    def __init__(
        self, Y_L: float, M_R_GeV: float, T_reh_GeV: float, *, T_sph_GeV: float = T_SPH_GEV,
        lightest_eV: float = 0.0, ordering: int = 0, delta_deg: float = 0.0,
        rtol: float = 1e-8, mxstep: int = 5000, zsteps: int = 200,
    ) -> None:
        z_i = M_R_GeV / T_reh_GeV
        super().__init__(  # type: ignore[call-arg]
            zmin=z_i, zmax=max(z_i, min(M_R_GeV / T_sph_GeV, Z_FROZEN)), zsteps=zsteps, ordering=ordering,
            normfact=NORMFACT,
        )
        self.N_BL_start = b_minus_l_per_photon(Y_L)
        self.washout_factor = float("nan")  # N_{B−L} at the end over N_{B−L} at the start
        self.rtol, self.mxstep = rtol, mxstep
        mass = math.log10(M_R_GeV)
        x1, x2, x3 = self._angles(ordering)
        self.setParams({  # type: ignore[attr-defined]
            "M1": mass, "M2": mass, "M3": mass,
            "m": math.log10(max(lightest_eV, 1e-20)),  # ULYSSES takes a logarithm: 1e-20 eV is its zero
            "delta": delta_deg, "a21": 0.0, "a31": 0.0,
            "x1": x1, "x2": x2, "x3": x3, "y1": 0.0, "y2": 0.0, "y3": 0.0,
        })

    def _angles(self, ordering: int) -> tuple[float, float, float]:
        return 0.0, 0.0, 0.0

    def _evolve(self, neutrinos: int, args: tuple[Any, ...]) -> float:
        """η_B, by ULYSSES's solver and equations from the start value.

        Solved for a start value of 1 and scaled, since the equations are linear
        and the solver's absolute tolerance (1.5e-8 by default) is larger than a
        realistic N_{B−L}. ULYSSES itself drops what the solver reports.
        """
        flavours = self.flavourindices()  # type: ignore[attr-defined]
        start = np.zeros(neutrinos + len(self._asymmetries), dtype=np.complex128)
        start[flavours] = 1.0 / len(flavours)
        zs: NDArray[np.float64] = self.zs  # type: ignore[attr-defined]
        states = np.tile(start, (len(zs), 1))
        if zs[-1] > zs[0]:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore", ODEintWarning)  # read from the report instead
                states, report = odeintw(
                    self.RHS, start, zs, args=args, full_output=1,  # type: ignore[attr-defined]
                    rtol=self.rtol, atol=1e-2 * self.rtol, mxstep=self.mxstep,
                )
            if report["message"] != _CONVERGED:
                raise NotConverged(report["message"])
        left = float(np.sum(states[-1, flavours].real))
        if not 0.0 <= left <= 1.0 + 1e-6:  # NaN too
            raise NotConverged(f"it returned a washout factor of {left:g}")
        self.washout_factor = min(left, 1.0)
        states[:, neutrinos:] *= self.N_BL_start
        self.setEvolData(states)  # type: ignore[attr-defined]
        return float(self.ys[-1, -1])  # type: ignore[attr-defined]


class UCGLE_F1(_FromTheAnomaly, ulysses.EtaB_3DME):  # type: ignore[misc]  # noqa: N801
    """Three right-handed neutrinos and the density matrix of the lepton flavours."""

    _asymmetries = ("tt", "mm", "ee", "tm", "te", "me")

    @property
    def EtaB(self) -> float:  # noqa: N802 — ULYSSES naming
        projections = [c(a) for c in (self.c1a, self.c2a, self.c3a) for a in (2, 1, 0)]
        decays = [float(np.real(k)) for k in (self.k1, self.k2, self.k3)]
        # The charged leptons' thermal widths Γ/(Hz), as in ``EtaB_3DME.EtaB``.
        widths = [485e-10 * self.MP / self.M1, 1.7e-10 * self.MP / self.M1]
        return self._evolve(3, (3 * _NO_DECAY_ASYMMETRY, projections, decays, widths))


class UCGLE_F1Spectators(_FromTheAnomaly, ulysses.EtaB_2RESsp):  # type: ignore[misc]  # noqa: N801
    """Two right-handed neutrinos, three separate flavours and the spectator processes.

    ULYSSES's factors hold for T ≪ 10⁸ GeV (2007.09150, after Eq. 22); above that this
    is a comparison, not a correction. Its model has two right-handed neutrinos,
    which is no loss when the lightest neutrino is massless: ``_angles`` gives the
    third one no coupling, and the other two carry the whole washout.
    """

    _asymmetries = ("tt", "mm", "ee")

    def _angles(self, ordering: int) -> tuple[float, float, float]:
        return (90.0, 0.0, 90.0) if ordering == 0 else (0.0, 0.0, 0.0)

    @property
    def EtaB(self) -> float:  # noqa: N802 — ULYSSES naming
        projections = [c(a) for c in (self.c1a, self.c2a) for a in (2, 1, 0)]
        decays = [float(np.real(k)) for k in (self.k1, self.k2)]
        return self._evolve(2, ([0.0] * 6, projections, decays))
