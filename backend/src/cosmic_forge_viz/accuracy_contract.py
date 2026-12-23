"""The visualizer's accuracy contract (P4-04, PLAN R6).

Every number a visualizer shows as physical is computed by the Python engine
and served; the browser applies a monotone display transform to it and nothing
else. ``ACCURACY_CONTRACT`` names each such quantity: its unit, the function
that computes it and the transforms its panel may apply. The frontend reads the
same table (``src/lib/visualizer/accuracy-contract.json``, written by
``cosmic-forge-viz contract`` and held equal by
``backend/tests/viz/test_accuracy_contract.py``) and formats a number only for a
quantity that is in it.

What happened to a run's numbers between the engine and the browser is in its
manifest: ``transform_provenance``, a list of :class:`TransformStep`. A real
timeline's steps only evaluate the engine's own functions, select points, or
form the sums and ratios named here, all in Python.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, Literal

CONTRACT_VERSION = 1

DisplayTransform = Literal[
    "identity",       # printed or drawn as served (rounded for display)
    "log10",          # on a logarithmic axis
    "signed-log10",   # sign(x)·log on an axis with a stated linear threshold
    "linear-scale",   # value to pixels, sizes or opacity, by one factor per panel
    "colour",         # looked up on a colour scale whose ends are stated
    "select",         # chosen by index: a frame, a mode, a pair
]
DISPLAY_TRANSFORMS: tuple[str, ...] = (
    "identity", "log10", "signed-log10", "linear-scale", "colour", "select",
)


@dataclass(frozen=True)
class Quantity:
    """One displayed quantity. ``source`` is an importable Python name."""

    path: str
    unit: str
    source: str
    display: tuple[str, ...]
    note: str = ""


@dataclass(frozen=True)
class TransformStep:
    """One step between the engine's output and what is served."""

    quantity: str                 # a contract path, or a prefix of some
    op: Literal["evaluate", "select", "integrate", "ratio", "generate"]
    by: str                       # the Python function that did it
    detail: str = ""
    params: dict[str, Any] | None = None

    def as_json(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None and v != ""}


_EXPORT = "ucgle_f1.viz_export"
_PLUGIN = "qfull_{}.viz_arrays"


def _q(path: str, unit: str, source: str, *display: str, note: str = "") -> Quantity:
    return Quantity(path=path, unit=unit, source=source, display=("identity", "select", *display), note=note)


_COSMOLOGY = (
    _q("cosmology.tau", "e-folds from the end of inflation", f"{_EXPORT}.cosmology_source", "linear-scale",
       note="The timeline's axis. Synthetic timelines state their own in the manifest."),
    _q("cosmology.tau_conformal", "1/M_Pl, a_end H_end = 1000", "ucgle_f1.m7_infer.couplings.coupling_profile"),
    _q("cosmology.modes.k", "M_Pl, comoving, a_end H_end = 1000", "ucgle_f1.m7_infer.pipeline.RunPipeline",
       "log10"),
    _q("cosmology.modes.h_plus_re", "1", f"{_EXPORT}.mode_histories", "linear-scale",
       note="Real part of √(2k) h₊, M3's mode function without its vacuum size."),
    _q("cosmology.modes.h_plus_im", "1", f"{_EXPORT}.mode_histories", "linear-scale"),
    _q("cosmology.modes.h_minus_re", "1", f"{_EXPORT}.mode_histories", "linear-scale"),
    _q("cosmology.modes.h_minus_im", "1", f"{_EXPORT}.mode_histories", "linear-scale"),
    _q("cosmology.modes.chirality", "1", f"{_EXPORT}.mode_histories", "colour",
       note="(|h₊|² − |h₋|²)/(|h₊|² + |h₋|²)."),
    _q("cosmology.modes.alpha_sq_minus_beta_sq", "1", f"{_EXPORT}.mode_histories", "colour",
       note="|α|² − |β|², the helicities' mean: 1 when the solver keeps the norm."),
    _q("cosmology.B_plus", "M_Pl², comoving", "ucgle_f1.m7_infer.couplings.coupling_profile", "signed-log10",
       "linear-scale", note="The Gauss–Bonnet term of ω². The engine has one B for both helicities."),
    _q("cosmology.B_minus", "M_Pl², comoving", "ucgle_f1.m7_infer.couplings.coupling_profile", "signed-log10",
       "linear-scale"),
    _q("cosmology.A_plus", "M_Pl, comoving", "ucgle_f1.m7_infer.couplings.coupling_profile", "signed-log10",
       "linear-scale", note="The Chern–Simons term of ω² per k; the other helicity has the opposite sign."),
    _q("cosmology.A_minus", "M_Pl, comoving", "ucgle_f1.m7_infer.couplings.coupling_profile", "signed-log10",
       "linear-scale"),
    _q("cosmology.xi_dot_H", "M_Pl²", "ucgle_f1.m7_infer.couplings.coupling_profile", "signed-log10",
       "linear-scale", note="ξ̇H = −(G_T − 1)/4."),
    _q("cosmology.sgwb.f_Hz", "Hz", "ucgle_f1.m6_gw.compute_sgwb", "log10",
       note="Not a physical frequency while f_Hz_is_placeholder is true."),
    _q("cosmology.sgwb.Omega_gw", "1 (h²Ω)", "ucgle_f1.m6_gw.compute_sgwb", "log10",
       note="Today's. Not normalised while f_Hz_is_placeholder is true."),
    _q("cosmology.sgwb.chirality", "1", "ucgle_f1.m6_gw.compute_sgwb"),
    _q("cosmology.sgwb.mean_chirality", "1", f"{_EXPORT}.cosmology_source",
       note="Mean of the spectrum's chirality over its frequencies; its sign picks the line's dash."),
    _q("cosmology.anomaly.k", "M_Pl, comoving, a_end H_end = 1000", "ucgle_f1.m7_infer.pipeline.RunPipeline",
       "log10"),
    _q("cosmology.anomaly.integrand", "M_Pl³, comoving", "ucgle_f1.m4_anomaly.anomaly.delta_N_L", "linear-scale",
       note="k³ Σ_λ [B − B^ad]/(2π²) at the end of inflation, per ln k."),
    _q("cosmology.anomaly.running_integral", "share of the band's total", f"{_EXPORT}.running_share",
       "linear-scale", note="Trapezoid over ln k up to k, over the same integral of the whole band."),
    _q("cosmology.lepton_flow.chiral_gw", "1", f"{_EXPORT}.mode_histories",
       note="The chirality of M3's modes, as cosmology.modes.chirality, averaged over the run's k grid. The primordial "
            "one is cosmology.sgwb.chirality."),
    _q("cosmology.lepton_flow.anomaly", "M_Pl³", "ucgle_f1.m4_anomaly.anomaly.delta_N_L",
       note="n_L at the end of inflation. Withheld with η_B."),
    _q("cosmology.lepton_flow.delta_N_L", "1", "ucgle_f1.m4_anomaly.anomaly.delta_N_L",
       note="n_L/s at reheating. Withheld with η_B, which is proportional to it."),
    _q("cosmology.lepton_flow.eta_B_running", "1", "ucgle_f1.m7_infer.pipeline.eta_B_refusal",
       note="Null with the engine's reason when η_B is refused."),
    _q("cosmology.join.H_end_M2", "M_Pl", f"{_EXPORT}.cosmology_source", note="At ε_H = 1 on M2's trajectory."),
    _q("cosmology.join.H_start_M1", "M_Pl", f"{_EXPORT}.cosmology_source", note="Where M1's expansion starts."),
    _q("cosmology.join.T_at_equality_GeV", "GeV", f"{_EXPORT}.cosmology_source", note="At ρ_r = ρ_φ in M1."),
    _q("cosmology.join.Gamma_phi_GeV", "GeV", f"{_EXPORT}.cosmology_source",
       note="In M1: the rate with which it reheats at the configured T_reh."),
    _q("cosmology.join.Gamma_phi_input_GeV", "GeV", f"{_EXPORT}.cosmology_source", note="The run's configuration. M1 takes it only if T_reh cannot be reached."),
    _q("cosmology.join.T_reh_input_GeV", "GeV", f"{_EXPORT}.cosmology_source", note="The run's configuration."),
)

_DOMAINS = (
    _q("domain.tau", "stated by the manifest's axis", "cosmic_forge_viz.domain_frames.domain_frames", "linear-scale"),
    _q("chemistry.energy_convergence", "Ha", _PLUGIN.format("chem"), "linear-scale"),
    _q("chemistry.orbitals.occupation", "electrons", _PLUGIN.format("chem"), "linear-scale"),
    _q("chemistry.orbitals.energy_hartree", "Ha", _PLUGIN.format("chem"), "colour"),
    _q("chemistry.slater_determinants.weight", "1", _PLUGIN.format("chem"), "linear-scale"),
    _q("chemistry.slater", "1", _PLUGIN.format("chem"), "linear-scale"),
    _q("chemistry.hamiltonian_terms.coefficient", "Ha", _PLUGIN.format("chem")),
    _q("condmat.lattice_sites.spin", "ħ", _PLUGIN.format("cm"), "colour"),
    _q("condmat.bond_strengths.strength", "stated by the panel", _PLUGIN.format("cm"), "colour"),
    _q("condmat.otoc_butterfly.intensity", "1", _PLUGIN.format("cm"), "colour"),
    _q("condmat.spectral_function_Akw.Akw", "1", _PLUGIN.format("cm"), "colour"),
    _q("hep.plaquettes.flux", "1", _PLUGIN.format("hep"), "colour"),
    _q("hep.chiral_condensate", "lattice units", _PLUGIN.format("hep"), "linear-scale"),
    _q("hep.string_tension", "lattice units", _PLUGIN.format("hep"), "linear-scale"),
    _q("hep.particle_obs.value", "stated with it", _PLUGIN.format("hep")),
    _q("nuclear.shell_occupation.n", "1", _PLUGIN.format("nuc"), "linear-scale"),
    _q("nuclear.lnv_tracker.delta_L", "1", _PLUGIN.format("nuc"), "linear-scale"),
    _q("nuclear.lnv_tracker.rate", "1", _PLUGIN.format("nuc")),
    _q("amo.atom_positions.occupation", "1", _PLUGIN.format("amo"), "colour"),
    _q("amo.blockade_radii.r_blockade", "lattice spacings", _PLUGIN.format("amo"), "linear-scale"),
    _q("amo.correlations.g2", "1", _PLUGIN.format("amo"), "linear-scale"),
    _q("gravity.spectrum", "coupling units", _PLUGIN.format("grav"), "linear-scale"),
    _q("gravity.spectral_form_factor", "1", _PLUGIN.format("grav"), "linear-scale"),
    _q("statmech.estimate", "stated by the manifest", _PLUGIN.format("stat"), "linear-scale"),
    _q("statmech.sigma", "as the estimate", _PLUGIN.format("stat")),
    _q("statmech.truth", "as the estimate", _PLUGIN.format("stat"), "linear-scale"),
    _q("statmech.history", "as the estimate", _PLUGIN.format("stat"), "linear-scale"),
)

# Numbers next to a result that the browser used to work out itself.
_RESULTS = (
    _q("results.energy_difference", "as the energies", "ucgle_f1.m8_agent.comparisons"),
    _q("results.literature.delta", "as the observable", "ucgle_f1.m8_agent.comparisons"),
    _q("results.literature.sigma", "standard deviations", "ucgle_f1.m8_agent.comparisons"),
    _q("detectors.f_Hz", "Hz", "ucgle_f1.m8_agent.detector_sensitivity.curve_csv", "log10",
       note="Published, not computed here: arXiv:2002.04615."),
    _q("detectors.h2_Omega", "1 (h²Ω)", "ucgle_f1.m8_agent.detector_sensitivity.curve_csv", "log10",
       note="Published, not computed here: arXiv:2002.04615. Drawn only beside physical frequencies."),
    _q("configurator.potential", "M_Pl⁴", "ucgle_f1.m8_agent.potential_preview", "linear-scale"),
)

ACCURACY_CONTRACT: dict[str, Quantity] = {q.path: q for q in (*_COSMOLOGY, *_DOMAINS, *_RESULTS)}


def contract_json() -> dict[str, Any]:
    """The table the frontend imports."""
    return {
        "version": CONTRACT_VERSION,
        "transforms": list(DISPLAY_TRANSFORMS),
        "quantities": {
            path: {"unit": q.unit, "source": q.source, "display": list(q.display),
                   **({"note": q.note} if q.note else {})}
            for path, q in ACCURACY_CONTRACT.items()
        },
    }


def check_provenance(steps: Iterable[dict[str, Any]]) -> None:
    """Every step names quantities of the contract, and at least one step exists."""
    steps = list(steps)
    if not steps:
        raise ValueError("a manifest needs transform_provenance: nothing says where its numbers come from")
    for step in steps:
        name = str(step.get("quantity", ""))
        if not any(p == name or p.startswith(f"{name}.") for p in ACCURACY_CONTRACT):
            raise ValueError(f"transform_provenance names {name!r}, which is not in the accuracy contract")
        if not step.get("op") or not step.get("by"):
            raise ValueError(f"the step for {name!r} says neither what was done nor by what")


__all__ = [
    "ACCURACY_CONTRACT",
    "CONTRACT_VERSION",
    "DISPLAY_TRANSFORMS",
    "Quantity",
    "TransformStep",
    "check_provenance",
    "contract_json",
]
