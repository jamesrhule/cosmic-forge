"""Pinned test vectors of the fault-tolerant templates (PROMPT 9 v2 §C §DoD).

Every number here is one of two kinds, and says which:

- ``published`` — as a paper prints it, with the place. The papers were read
  for this (``backend/tests/data/citations.json``).
- everything else — computed. ``computed_by`` names the program. These pin what
  our code and the estimators give today, so a change shows; they are not a
  measurement and no paper prints them.

``packages/qcompass-router/tests/test_ft.py`` checks both: the templates compute
the logical counts and those round to the published ones, and each engine gives
its physical numbers. The vectors of before 2026-12-22 (6.3e6 Toffoli gates for
FeMoco, 4.4e6 for a "3+1D n = 128" Schwinger model) had no source and are gone;
docs/build/evidence/P2-05.md has old, new and proof.
"""

from __future__ import annotations

import copy
import math
from typing import Any

_ASSUMED = {"physical_error_rate": 1e-3, "error_budget": 0.01}
_QDK = "qdk 1.35.0 (qdk.qre): 50 ns gates, 100 ns measurements, one gate after the other"
_CLOSED_FORM = "qcompass_core.closed_form: arXiv:2311.17388, 1 µs code cycles, one T state per d cycles"

PINNED_TEST_VECTORS: dict[str, dict[str, Any]] = {
    # FeMoco, active space of Li et al.: 152 spin orbitals, rank 450, lambda = 1201.5 Ha.
    "femoco_thc_active_152": {
        "logical_qubits": 2196,
        "toffoli_count": 31_938_980_976,
        "t_count": 0,
        "physical_qubits": 10_283_249,
        "wallclock_s": 1_039_613.8307688,  # 12.0 days
        "magic_state_factory": "17 round-based 15-to-1 T factories (1,588,803 qubits)",
        "code_distance": 31,
        "provider": "microsoft",
        **_ASSUMED,
        "closed_form_litinski": {
            "physical_qubits": 13_773_312,
            "wallclock_s": 3_577_165.869312,
            "magic_state_factory": "(15-to-1)^6_13,5,5 x (15-to-1)_29,11,13",
            "code_distance": 28,
        },
        "published": {
            "source": "arXiv:2011.03494",
            "where": 'Table III (row "this work") and Table V (row M = 450)',
            "logical_qubits": "2196",
            "toffoli_count": "3.2e10",
        },
        "computed_by": {
            "logical": "openfermion 1.8.1, resource_estimates.thc.compute_cost",
            "microsoft": _QDK,
            "closed_form_litinski": _CLOSED_FORM,
        },
    },
    # FeMoco, active space of Reiher et al.: 108 spin orbitals, rank 350, lambda = 306.3 Ha.
    "femoco_thc_active_108": {
        "logical_qubits": 2142,
        "toffoli_count": 5_250_145_120,
        "t_count": 0,
        "physical_qubits": 8_582_496,
        "wallclock_s": 159_866.918904,  # 1.9 days
        "magic_state_factory": "20 round-based 15-to-1 T factories (1,159,200 qubits)",
        "code_distance": 29,
        "provider": "microsoft",
        **_ASSUMED,
        "closed_form_litinski": {
            "physical_qubits": 11_583_936,
            "wallclock_s": 546_015.09248,
            "magic_state_factory": "(15-to-1)^6_13,5,5 x (15-to-1)_29,11,13",
            "code_distance": 26,
        },
        "published": {
            "source": "arXiv:2011.03494",
            "where": 'Table III (row "this work") and Table IV (row M = 350); the abstract for the physical numbers',
            "logical_qubits": "2142",
            "toffoli_count": "5.3e9",
            # The paper's own layout, drawn for this case: a floorplan of 1908
            # tiles that keeps under 700 data qubits. Neither engine here lays
            # out an algorithm, so neither gives these.
            "physical_qubits": "4e6",
            "wallclock": "under four days",
        },
        "computed_by": {
            "logical": "openfermion 1.8.1, resource_estimates.thc.compute_cost",
            "microsoft": _QDK,
            "closed_form_litinski": _CLOSED_FORM,
        },
    },
    # The 1+1D Schwinger model: 128 sites, w t = 10, amplitude within 0.01.
    "schwinger_1plus1d_n128": {
        "logical_qubits": 294,
        "toffoli_count": 0,
        "t_count": 17_243_266_481_225,
        "physical_qubits": 2_879_486,
        "wallclock_s": 199_159_727.85814872,  # 6.3 years
        "magic_state_factory": "16 round-based 15-to-1 T factories (1,490,560 qubits)",
        "code_distance": 33,
        "provider": "microsoft",
        **_ASSUMED,
        "closed_form_litinski": {
            "physical_qubits": 2_408_448,
            "wallclock_s": 551_784_527.3992,
            "magic_state_factory": "(15-to-1)^6_17,7,7 x (15-to-1)_41,17,17",
            "code_distance": 32,
        },
        "published": {
            "source": "arXiv:2311.17388",
            "where": "Table 2 (N = 128, wt = 10) and Fig. 5, read from its drawing commands",
            "t_count": "1.72e13",
            "runtime_days_at_1_mhz": "200",
            # With an error budget of one, the paper's rule. The logical qubits
            # follow from these two and 4 x 2 d^2 qubits each: 294.
            "physical_qubits_at_1e-3": "1.844e6",
            "physical_qubits_at_1e-4": "4.61e5",
        },
        "computed_by": {
            "logical": "qfull_hep.ft.Schwinger1DFTTemplate, Results 1 to 3 of the paper",
            "microsoft": _QDK,
            "closed_form_litinski": _CLOSED_FORM,
        },
    },
    # Lattice QED in 3+1 dimensions: 10 x 10 x 10 sites for a time of 1.
    "schwinger_3plus1d_l10": {
        "logical_qubits": 72_993,
        "toffoli_count": 0,
        "t_count": 748_278_180_330_138_086,
        # Too long for the Microsoft estimator, which counts nanoseconds in 64 bits.
        "physical_qubits": 981_609_864,
        "wallclock_s": 30_679_405_393_535.66,  # 970,000 years
        "magic_state_factory": "none tabulated",
        "code_distance": 41,
        "provider": "closed_form_litinski",
        **_ASSUMED,
        "closed_form_litinski": {
            "physical_qubits": 981_609_864,
            "wallclock_s": 30_679_405_393_535.66,
            "magic_state_factory": "none tabulated",
            "code_distance": 41,
        },
        "published": {
            "source": "arXiv:2107.12769",
            "where": "p. 7, section Examples: transport coefficients in U(1)",
            "logical_qubits": "7.3e4",
            # Our evaluation of the formula the paper prints is 1.8 % above this.
            "t_count": "7.35e17",
        },
        "computed_by": {
            "logical": "qfull_hep.ft.SchwingerFTTemplate, the U(1) formulas of the paper's supplement",
            "closed_form_litinski": _CLOSED_FORM,
        },
    },
}


def azure_re_pin_for(n_qubits: int, t_count: int) -> dict[str, Any] | None:
    """The pinned vector closest to these counts, by ratio.

    ``t_count`` counts T states, four for each Toffoli gate. The name is from
    when the pins were called outputs of the Azure Resource Estimator.
    """
    def distance(vector: dict[str, Any]) -> float:
        t_states = vector["t_count"] + 4 * vector["toffoli_count"]
        return abs(math.log(vector["logical_qubits"] / max(n_qubits, 1))) + abs(math.log(t_states / max(t_count, 1)))

    closest = min(PINNED_TEST_VECTORS.values(), key=distance, default=None)
    return copy.deepcopy(closest)


__all__ = ["PINNED_TEST_VECTORS", "azure_re_pin_for"]
