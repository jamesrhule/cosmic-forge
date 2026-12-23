"""Pydantic mirror of ``src/types/domain.ts``.

Field names, casing, enum values, and nesting match the TypeScript
contract byte-for-byte. The frontend is the source of truth; if the
shapes drift, the integration test
``tests/integration/test_domain_parity.py`` fails.
"""

from __future__ import annotations

import keyword
import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, field_validator, model_validator

# ──────────────────────────────────────────────────────────────────────
# Common primitives
# ──────────────────────────────────────────────────────────────────────


class _Frozen(BaseModel):
    """Base: deep equality + camelCase tolerance from frontend JSON."""

    model_config = ConfigDict(
        populate_by_name=True,
        frozen=False,
        extra="forbid",
    )


# ──────────────────────────────────────────────────────────────────────
# Run configuration
# ──────────────────────────────────────────────────────────────────────

PotentialKind = Literal["starobinsky", "natural", "hilltop", "custom"]
Precision = Literal["fast", "standard", "high"]


# ── Potential parameters at the API boundary (W1-PARAMS) ─────────────
#
# JAMES DECISION 11: the engine works in reduced-Planck units
# (M_Pl = M_PL_GEV GeV = 1, m1_background/background.py); GeV appears only
# at the API/UI boundary. A RunConfig carries the potential's parameters as
# the client sent them, in the units below, and ``Potential.engine()`` makes
# the one conversion to M2's form, with M_PL_GEV, at the pipeline's entry
# (beside Γ_φ, m7_infer/pipeline.py). Every parameter name has one unit.


@dataclass(frozen=True)
class PotentialParam:
    unit: str
    description: str
    integer: bool = False
    optional: bool = False


@dataclass(frozen=True)
class PotentialParamForm:
    """One accepted set of parameter names for a built-in potential kind."""

    name: str
    params: dict[str, PotentialParam]

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(k for k, p in self.params.items() if not p.optional)


HILLTOP_P_DEFAULT = 4
HILLTOP_P_MAX = 64

POTENTIAL_PARAM_FORMS: dict[str, tuple[PotentialParamForm, ...]] = {
    "starobinsky": (
        PotentialParamForm("starobinsky", {
            "M": PotentialParam("M_Pl", "mass scale M: V = (3/4) M² (1 − e^(−√(2/3) φ))²"),
        }),
    ),
    "natural": (
        # What the configurator sends (src/lib/configDefaults.json).
        PotentialParamForm("configurator", {
            "f": PotentialParam("GeV", "axion decay constant; M2 gets f_a = f / M_Pl"),
            "Lambda4": PotentialParam("M_Pl^4", "Λ⁴; M2 gets Λ = (Λ⁴)^(1/4)"),
        }),
        # M2's own names, already in M_Pl (Decision 11's fixture, the audits).
        PotentialParamForm("M2", {
            "f_a": PotentialParam("M_Pl", "axion decay constant f_a: V = Λ⁴ (1 − cos φ/f_a)"),
            "Lambda": PotentialParam("M_Pl", "Λ"),
        }),
    ),
    "hilltop": (
        PotentialParamForm("configurator", {
            "V0": PotentialParam("M_Pl^4", "height V₀: V = V₀ (1 − (φ/μ)^p)"),
            "mu": PotentialParam("GeV", "width μ; M2 gets μ / M_Pl"),
            "p": PotentialParam(
                "1", f"integer power, 2 to {HILLTOP_P_MAX}; default {HILLTOP_P_DEFAULT}",
                integer=True, optional=True,
            ),
        }),
    ),
}
# Any kind may carry the initial inflaton value (m7_infer.couplings.initial_field).
PHI0 = PotentialParam("M_Pl", "initial inflaton value (optional; default per kind)", optional=True)
# A custom potential's parameter names are its expression's symbols: Python
# identifiers as the expression's parser reads them (NFKC-normal), never
# 'phi' (the field) or a keyword, checked before sympy sees them (W1 R4-API:
# sympy.symbols reads 'a:9999999' as a range of ten million Symbols).
# Decision-by-build: at most 64 of them, 64 characters each; a realistic
# potential has fewer than ten.
MAX_CUSTOM_PARAMS = 64
MAX_CUSTOM_PARAM_NAME_CHARS = 64


def custom_param_name_ok(name: str) -> bool:
    """A custom potential's parameter name: an identifier its expression can use."""
    return (
        len(name) <= MAX_CUSTOM_PARAM_NAME_CHARS and name.isidentifier()
        and not keyword.iskeyword(name) and unicodedata.normalize("NFKC", name) == name
    )


def potential_forms_text(kind: str) -> str:
    forms = " or ".join(
        f"{', '.join(f'{k} [{p.unit}]' for k, p in f.params.items())} ({f.name} form)"
        for f in POTENTIAL_PARAM_FORMS[kind]
    )
    return f"{kind} takes {forms}, plus optional phi0 [M_Pl]"


def _chosen_form(kind: str, names: set[str]) -> PotentialParamForm | None:
    forms = POTENTIAL_PARAM_FORMS.get(kind)
    if not forms:
        return None
    return next((f for f in forms if names & f.params.keys()), forms[0])


def potential_param_errors(kind: str, params: dict[str, float]) -> list[str]:
    """Why ``params`` is not a valid parameter set for ``kind`` (empty if it is).

    Completeness is checked separately (:meth:`Potential.missing_params`):
    the agent's config tools accept partial dicts; the run route does not.
    """
    errors = [f"{kind} potential: {k} must be finite, got {v!r}" for k, v in params.items()
              if not math.isfinite(v)]
    forms = POTENTIAL_PARAM_FORMS.get(kind)
    if not forms:  # custom: the snippet's own symbols, in M_Pl units
        if len(params) > MAX_CUSTOM_PARAMS:
            errors.append(f"{kind} potential: at most {MAX_CUSTOM_PARAMS} parameters, got {len(params)}")
            return errors
        bad = sorted(k for k in params if not custom_param_name_ok(k))
        if bad:
            shown = ", ".join(repr(k[:80]) for k in bad[:5])
            errors.append(
                f"{kind} potential: parameter names must be identifiers (a letter or '_', then "
                f"letters, digits or '_'; at most {MAX_CUSTOM_PARAM_NAME_CHARS} characters; not a "
                f"Python keyword): {shown}",
            )
        if "phi" in params:
            errors.append(f"{kind} potential: 'phi' is the field, not a parameter; remove it from params")
        return errors
    names = set(params) - {"phi0"}
    known = {k: p for f in forms for k, p in f.params.items()}
    unknown = sorted(names - set(known))
    if unknown:
        errors.append(
            f"{kind} potential: unknown parameter(s) {unknown}; {potential_forms_text(kind)}",
        )
    used = [f for f in forms if names & f.params.keys()]
    if len(used) > 1:
        mixed = " with ".join(f"the {f.name} form ({', '.join(f.params)})" for f in used)
        errors.append(
            f"{kind} potential: ambiguous parameters {sorted(names)} mix {mixed}; send one form",
        )
    for k, v in params.items():
        p = known.get(k)
        if p is None or not math.isfinite(v):
            continue
        if p.integer:
            if not (float(v).is_integer() and 2 <= v <= HILLTOP_P_MAX):
                errors.append(f"{kind} potential: {k} must be an integer from 2 to "
                              f"{HILLTOP_P_MAX}, got {v!r}")
        elif v <= 0:
            errors.append(f"{kind} potential: {k} [{p.unit}] must be positive, got {v!r}")
    return errors


def potential_params_json_schema(*, required: bool) -> dict[str, Any]:
    """``Potential.params`` per kind and form, with units (the SDK's types)."""

    def prop(p: PotentialParam) -> dict[str, Any]:
        if p.integer:
            return {"type": "integer", "minimum": 2, "maximum": HILLTOP_P_MAX,
                    "default": HILLTOP_P_DEFAULT, "description": p.description}
        return {"type": "number", "exclusiveMinimum": 0,
                "description": f"[{p.unit}] {p.description}"}

    variants: list[dict[str, Any]] = []
    for kind, forms in POTENTIAL_PARAM_FORMS.items():
        for f in forms:
            props = {k: prop(p) for k, p in f.params.items()}
            props["phi0"] = {"type": "number",
                             "description": f"[{PHI0.unit}] {PHI0.description}"}
            form = "" if f.name == kind else f.name[0].upper() + f.name[1:]
            title = f"{kind.title()}{form}Params"
            v: dict[str, Any] = {
                "title": title, "type": "object", "properties": props,
                "additionalProperties": False, "description": f"kind={kind!r}, {f.name} form",
            }
            if required:
                v["required"] = list(f.required)
            variants.append(v)
    variants.append({
        "title": "CustomParams", "type": "object", "additionalProperties": {"type": "number"},
        "description": (
            "kind='custom': values of the symbols customPython uses besides phi [M_Pl units]"
        ),
    })
    return {
        "title": "Params",
        "description": (
            "Potential parameters in API units (JAMES DECISION 11: GeV only at the API; the "
            "backend converts them to reduced-Planck units with its M_Pl, M_PL_GEV). One form "
            "per dict: mixing forms, unknown names and non-positive values are rejected (422)."
            + (" Every parameter of the form is required." if required else
               " The run route requires every parameter of the form; the agent's config tools "
               "accept a partial dict.")
        ),
        "anyOf": variants,
    }


class Potential(_Frozen):
    """The potential as the API receives it (units: ``POTENTIAL_PARAM_FORMS``)."""

    kind: PotentialKind
    params: Annotated[
        dict[str, float], WithJsonSchema(potential_params_json_schema(required=False)),
    ] = Field(default_factory=dict)
    customPython: str | None = None

    @model_validator(mode="after")
    def _check_params(self) -> Potential:
        errors = potential_param_errors(self.kind, self.params)
        if errors:
            raise ValueError("; ".join(errors))
        return self

    def missing_params(self) -> list[str]:
        """The chosen form's required parameters that ``params`` lacks, with units."""
        form = _chosen_form(self.kind, set(self.params))
        if form is None:
            return []
        return [f"{k} [{form.params[k].unit}]" for k in form.required if k not in self.params]

    def engine(self) -> EnginePotential:
        """M2's reduced-Planck form: the one GeV → M_Pl conversion (Decision 11).

        natural (configurator form): f_a = f / M_Pl, Λ = (Λ⁴)^(1/4); hilltop:
        μ / M_Pl. Every other parameter (M, V0, p, phi0, M2's natural names,
        custom symbols) is already in M_Pl units and passes through unchanged.
        Idempotent: an :class:`EnginePotential` is returned as is.
        """
        from .m1_background.background import M_PL_GEV  # the one M_Pl

        p = dict(self.params)
        if self.kind == "natural":
            if "f" in p:
                p["f_a"] = p.pop("f") / M_PL_GEV
            if "Lambda4" in p:
                p["Lambda"] = p.pop("Lambda4") ** 0.25
        elif self.kind == "hilltop" and "mu" in p:
            p["mu"] = p["mu"] / M_PL_GEV
        return EnginePotential.model_construct(
            kind=self.kind, params=p, customPython=self.customPython,
        )


class EnginePotential(Potential):
    """A potential in M2's units (from :meth:`Potential.engine`); never converted twice."""

    def engine(self) -> EnginePotential:
        return self


class Couplings(_Frozen):
    xi: float
    theta_grav: float
    f_a: float
    M_star: float
    M1: float
    S_E2: float


class Reheating(_Frozen):
    Gamma_phi: float
    T_reh_GeV: float


class AgentTrace(_Frozen):
    """Attached when a run is started by the agent (A6)."""

    conversationId: str
    hypothesisId: str
    approvalTokenId: str | None = None


# The inputs η_B is computed from, besides the potential's own parameters. The others
# (M_star, S_E2, Gamma_phi) do not enter it.
ETA_B_INPUTS = (
    "couplings.xi", "couplings.theta_grav", "couplings.f_a", "couplings.M1", "reheating.T_reh_GeV",
)


def input_uncertainty_errors(potential: Potential, stated: dict[str, float] | None) -> list[str]:
    """Why ``stated`` does not state uncertainties of this configuration's inputs."""
    form = _chosen_form(potential.kind, set(potential.params))
    integers = {k for k, p in form.params.items() if p.integer} if form is not None else set()
    known = {*ETA_B_INPUTS, *(f"potential.params.{k}" for k in potential.params if k not in integers)}
    errors = [f"inputUncertainties: {path} must be a positive number, got {sigma!r}"
              for path, sigma in sorted((stated or {}).items())
              if path in known and not (math.isfinite(sigma) and sigma > 0.0)]
    unknown = sorted(set(stated or {}) - known)
    if unknown:  # one message, however many there are: the answer must not outgrow the request
        named = ", ".join(repr(path[:80]) for path in unknown[:5])
        more = f" and {len(unknown) - 5} more" if len(unknown) > 5 else ""
        errors.append(f"inputUncertainties: {named}{more}: not an input η_B depends on; known: {', '.join(sorted(known))}")
    return errors


INPUT_UNCERTAINTIES_DOC = (
    "One standard deviation of an input, by its dotted path and in the input's own unit, e.g. "
    '{"reheating.T_reh_GeV": 1e7}. The inputs given here are sampled and their spread enters '
    "eta_B.budget; an input not given is taken as exact, and the budget says so."
)


class RunConfig(_Frozen):
    potential: Potential
    couplings: Couplings
    reheating: Reheating
    precision: Precision
    agent: AgentTrace | None = None
    inputUncertainties: dict[str, float] | None = Field(default=None, description=INPUT_UNCERTAINTIES_DOC)

    @model_validator(mode="after")
    def _known_inputs(self) -> RunConfig:
        if errors := input_uncertainty_errors(self.potential, self.inputUncertainties):
            raise ValueError("; ".join(errors))
        return self


# ──────────────────────────────────────────────────────────────────────
# Run lifecycle
# ──────────────────────────────────────────────────────────────────────

RunStatus = Literal["queued", "running", "completed", "failed", "canceled"]
ModuleId = Literal["M1", "M2", "M3", "M4", "M5", "M6", "M7"]
LogLevel = Literal["info", "warn", "error"]


class StatusEvent(_Frozen):
    type: Literal["status"] = "status"
    status: RunStatus
    at: datetime


class LogEvent(_Frozen):
    type: Literal["log"] = "log"
    module: ModuleId
    level: LogLevel
    text: str
    at: datetime


class ProgressEvent(_Frozen):
    type: Literal["progress"] = "progress"
    module: ModuleId
    fraction: float
    detail: str | None = None


class MetricEvent(_Frozen):
    type: Literal["metric"] = "metric"
    name: str
    value: float
    unit: str | None = None


class ResultEvent(_Frozen):
    type: Literal["result"] = "result"
    payload: RunResult  # forward ref, resolved at the bottom


RunEvent = Annotated[
    StatusEvent | LogEvent | ProgressEvent | MetricEvent | ResultEvent,
    Field(discriminator="type"),
]


# ──────────────────────────────────────────────────────────────────────
# Uncertainty / audit / validation
# ──────────────────────────────────────────────────────────────────────


# Wave 2's optional fields: EtaB.path to z_i (P1-05), EtaB.budget_components (P1-07), and
# SgwbSpectrum.P_T to f_end_Hz with RunSpectra.detectors, pta and cmb (P1-06). Each
# is null until its ticket computes it, and in results stored before it existed.
# Nothing fills one with a stand-in (R7): tests/unit/test_run_result_optional_fields.py.


BudgetTerm = Literal["statistical", "gridSystematic", "schemeSystematic", "inputPropagation"]


class BudgetComponent(_Frozen):
    """One computed term of the uncertainty budget."""

    id: str = Field(description="What was varied, e.g. the k grid, a solver tolerance or one input.")
    term: BudgetTerm = Field(description="The budget term this component enters.")
    value: float | None = Field(description=(
        "Relative change of the lepton number, or null when it could not be computed (η_B is then refused)."
    ))
    note: str | None = Field(default=None, description=(
        "How the value was obtained; for an input without a stated uncertainty, that it is taken as exact."
    ))

    @field_validator("value")
    @classmethod
    def _computed(cls, value: float | None) -> float | None:
        # NaN and inf are not results.
        return value if value is not None and math.isfinite(value) else None


class UncertaintyBudget(_Frozen):
    """The components' quadrature sums, relative to η_B. NaN (null in JSON) where one of
    the components could not be computed; η_B is then refused."""

    statistical: float | None
    gridSystematic: float | None
    schemeSystematic: float | None
    inputPropagation: float | None
    total: float | None


AuditVerdict = Literal["PASS_R", "PASS_P", "PASS_S", "FAIL", "INAPPLICABLE"]
AuditCheckId = Literal[
    "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8",
    "S9", "S10", "S11", "S12", "S13", "S14", "S15",
]
AgentAuditId = Literal["A1", "A2", "A3", "A4", "A5", "A6"]


class AuditCheck(_Frozen):
    id: AuditCheckId
    name: str
    verdict: AuditVerdict
    value: float | None = None
    tolerance: float | None = None
    references: list[str] = Field(default_factory=list)
    notes: str = ""


class AuditSummary(_Frozen):
    passed: int
    total: int
    blocking: bool


class AuditReport(_Frozen):
    checks: list[AuditCheck]
    summary: AuditSummary


ValidationStatus = Literal["match", "degraded", "miss"]
# V1–V8 are the benchmark papers; OBS is the observed η_B (Planck 2018), which
# no benchmark paper predicts (LEDGER, JAMES DECISION 23).
ValidationBenchmarkId = Literal[
    "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "OBS"
]


class ValidationBenchmark(_Frozen):
    id: ValidationBenchmarkId
    label: str
    arxivId: str
    target: float
    observed: float
    relativeError: float
    status: ValidationStatus


class ValidationReport(_Frozen):
    benchmarks: list[ValidationBenchmark]


class DetectorSensitivity(_Frozen):
    """A detector's published sensitivity next to the run's spectrum."""

    detector: str
    kind: Literal["sensitivity", "power-law-integrated"]
    f_Hz: list[float]
    Omega_gw: list[float] = Field(description="The curve in h²Ω_gw, as the run's spectrum is.")
    source: str = Field(description="Where the curve comes from: tool and version, or citation.")
    observation_years: float | None = None
    snr_threshold: float | None = Field(
        default=None, description="The signal-to-noise ratio a power-law-integrated curve is drawn for."
    )
    snr: float | None = Field(
        default=None, description="Signal-to-noise ratio of this run's spectrum in this detector; "
        "null when the spectrum does not cover the part of the band that carries it."
    )


class PtaOverlap(_Frozen):
    """Pulsar-timing overlap reduction function, for the intensity only."""

    angle_deg: list[float]
    overlap: list[float]
    cosmic_variance: list[float] | None = None
    source: str


class CmbSpectra(_Frozen):
    """Tensor contribution to the CMB spectra. A spectrum is null when not computed."""

    ell: list[int]
    TT: list[float] | None = None
    EE: list[float] | None = None
    BB: list[float] | None = None
    TE: list[float] | None = None
    TB: list[float] | None = None
    EB: list[float] | None = None
    unit: str
    source: str


class SgwbSpectrum(_Frozen):
    f_Hz: list[float]
    Omega_gw: list[float] = Field(description="h²Ω_gw today at each f_Hz.")
    chirality: list[float] = Field(description="(P_R − P_L)/(P_R + P_L) of the primordial power at each f_Hz.")
    # M6's ``SGWBResult.f_Hz_is_placeholder`` and ``note``, carried to the API. True for
    # the diagnostic schematic model and for runs stored before P1-06, whose f_Hz is
    # ``1e-19 * k`` and no physical frequency (R6). Absent (None) for results stored
    # before the flag existed.
    f_Hz_is_placeholder: bool | None = None
    note: str | None = None
    P_T: list[float] | None = Field(default=None, description=(
        "Primordial tensor power at each f_Hz, both helicities; null when f_Hz is the placeholder."
    ))
    f_reh_Hz: float | None = Field(default=None, description=(
        "Today's frequency of the mode that enters the horizon at reheating, or null when not computed."
    ))
    f_end_Hz: float | None = Field(default=None, description=(
        "Today's frequency of the horizon at the end of inflation, or null when not computed."
    ))


class ModeSpectrum(_Frozen):
    k: list[float]
    h_plus: list[float]
    h_minus: list[float]


class RunSpectra(_Frozen):
    sgwb: SgwbSpectrum
    modes: ModeSpectrum
    detectors: list[DetectorSensitivity] | None = None
    pta: PtaOverlap | None = None
    cmb: CmbSpectra | None = None


class EtaB(_Frozen):
    """η_B of a run, with its budget and, when it is not published, the reason.

    What it assumes: (1) n_L a³ is conserved from the end of
    inflation to T_reh (arXiv:2007.08029 Eq. 4.8 at w = 0). For modes that re-enter
    the horizon in between it is not: by the same anomaly formula about 4e-7 of
    the default configuration's charge is left at T_reh
    (tests/unit/test_reheating_assumptions.py). The budget's "reheating" component is
    that loss. (2) The anomaly coefficient is
    −3/(384π²), arXiv:2007.08029 Eq. 2.24. arXiv:1702.07689 Eq. 1 uses 3/(16π²), −24
    times that: a difference in normalisation between the papers, so the two n_L
    are compared only after conversion (tests/unit/test_kk_mapping.py). (3) The
    washout is that of three right-handed neutrinos of one mass M1, a massless
    lightest neutrino, normal ordering and no Dirac phase, none of which the
    configuration says. In the default configuration it leaves 0.39 of the lepton
    number; inverted ordering leaves 0.13, and a lightest neutrino of 0.05 eV 0.02
    (tests/unit/test_m5_ulysses.py). The budget's "neutrino masses" component goes up to the
    masses Planck allows. (4) The asymmetry that the decays of those
    neutrinos make themselves is left out.
    """

    # NaN when the precision policy refuses η_B (``refusal`` says why); a
    # JSON dump carries NaN as null, so the wire type is nullable.
    value: float | None
    uncertainty: float | None
    budget: UncertaintyBudget
    # Why η_B is not published (``m7_infer.pipeline.eta_B_refusal``), or None
    # when it is. Absent for results stored before the field existed.
    refusal: str | None = None
    budget_components: list[BudgetComponent] | None = Field(default=None, description=(
        "The computed components behind the four budget terms (m7_infer/budget.py), each term being their "
        "quadrature sum. Null in results stored before P1-07, whose terms were nominal constants."
    ))
    path: Literal["ulysses", "analytic-fallback"] | None = Field(default=None, description=(
        "What turned the lepton number into η_B; null when the run did not record it."
    ))
    path_version: str | None = Field(default=None, description="Version of the package on that path.")
    washout_factor: float | None = Field(default=None, description=(
        "η_B on this path over the analytic conversion without washout; null when not computed."
    ))
    z_i: float | None = Field(default=None, description=(
        "M1/T_reh, where the Boltzmann equations start; null when they were not solved."
    ))


class RunTiming(_Frozen):
    wall_seconds: float
    module_seconds: dict[str, float]  # keyed by ModuleId
    m3_solver: str | None = Field(default=None, description=(
        "What integrated the tensor modes: diffrax Kvaerno5 (JAX) or scipy DOP853."
    ))
    m3_device: str | None = Field(default=None, description=(
        "The device it ran on: cpu, or gpu and its name."
    ))


class ClassicalReference(_Frozen):
    method: str
    summary: str
    artifactPath: str | None = None


class ResourceEstimate(_Frozen):
    kind: Literal["classical", "qpu-digital", "qpu-analog"]
    note: str
    logicalQubits: int | None = None
    physicalQubits: int | None = None
    toffoliCount: int | None = None
    tCount: int | None = None
    wallSecondsEstimate: float | None = None


class ErrorMitigation(_Frozen):
    method: str
    config: dict[str, Any] = Field(default_factory=dict)


class RunProvenance(_Frozen):
    """Mirror of ``RunProvenance`` in ``src/types/domain.ts``.

    QCompass Phase 2+; ``None`` for cosmology runs.
    """

    classicalReference: ClassicalReference | None = None
    resourceEstimate: ResourceEstimate | None = None
    deviceCalibrationHash: str | None = None
    errorMitigation: ErrorMitigation | None = None


class RunResult(_Frozen):
    id: str
    config: RunConfig
    status: RunStatus
    eta_B: EtaB
    # NaN when refused (``F_GB_refusal`` says why): null in a JSON dump.
    F_GB: float | None = Field(description=(
        "Mean over the run's k band of the helicity-averaged |β_k|² at the end of M3's conformal-time "
        "window. It measures the mixing the couplings induce in M3's plane-wave basis of frequency k; "
        "it depends on that basis and is not Kawai & Kim's amplification (arXiv:1702.07689), which "
        "happens after the end of inflation. A sound-speed shift C alone gives a sub-horizon mode "
        "|β|² ≈ (C/4)²: at xi = 1e7 and k = 10, 9.1e-7 here against 9.3e-15 in the basis of the mode's "
        "own frequency. With the default couplings the value is Chern–Simons mixing only (2.80588e-17 "
        "with xi = 0.0085 and with xi = 0). Measured by tests/unit/test_m3_basis.py. Null when it is "
        "not published; F_GB_refusal says why."
    ))
    # ``m7_infer.pipeline.F_GB_refusal``: a ghost, an invalid expansion or a
    # diverging mode. None when published, and for results stored before it existed.
    F_GB_refusal: str | None = Field(default=None, description=(
        "Why F_GB is not published, or null when it is. spectra.sgwb and spectra.modes come from the "
        "same tensor sector and are empty when this is set; spectra.sgwb.note then says so."
    ))
    audit: AuditReport
    spectra: RunSpectra
    timing: RunTiming
    validation: ValidationReport
    createdAt: datetime
    provenance: RunProvenance | None = None


# Resolve the forward ref now that RunResult is defined.
ResultEvent.model_rebuild()


# ──────────────────────────────────────────────────────────────────────
# Benchmarks & artifacts
# ──────────────────────────────────────────────────────────────────────


class BenchmarkEntry(_Frozen):
    id: str
    label: str
    arxivId: str
    description: str
    config: RunConfig
    # The η_B to compare with, never a prediction of the cited paper (Decision 23).
    # The API's catalogue leaves it out: no source gives a value for its configurations.
    # The offline fixture holds the observed value or a synthetic number, as its description says.
    expectedEta_B: float | None = None


class BenchmarkIndex(_Frozen):
    benchmarks: list[BenchmarkEntry]


class ArtifactRef(_Frozen):
    runId: str
    name: str
    path: str
    mimeType: str
    sizeBytes: int
    description: str


# ──────────────────────────────────────────────────────────────────────
# Chat / agent surface
# ──────────────────────────────────────────────────────────────────────

ChatRole = Literal["user", "assistant", "system", "tool"]
ToolName = Literal[
    # original frontend tool names — retained for transcript compatibility
    "load_run", "compare_runs", "start_run", "open_benchmark",
    "summarize_audit", "suggest_parameters", "export_report",
    "cite_paper", "plot_overlay",
    # M8 additions
    "list_benchmarks", "get_run", "get_audit", "get_validation",
    "scan_parameters", "validate_config", "cancel_run", "stream_run",
    "download_artifact",
    "propose_experiments", "record_hypothesis", "save_plan",
    "explain_audit", "summarize_literature", "suggest_next_parameter_scan",
    "propose_patch", "dry_run_patch", "request_human_review",
    "list_tools", "describe_tool", "get_capabilities",
]


class ToolCall(_Frozen):
    id: str
    name: ToolName
    arguments: dict[str, Any]


class ToolResult(_Frozen):
    id: str
    ok: bool
    output: Any


class ChatMessage(_Frozen):
    id: str
    role: ChatRole
    content: str
    toolCalls: list[ToolCall] | None = None
    toolResults: list[ToolResult] | None = None
    createdAt: datetime
    modelId: str | None = None


class TokenEvent(_Frozen):
    type: Literal["token"] = "token"
    delta: str


class ToolCallEvent(_Frozen):
    type: Literal["tool_call"] = "tool_call"
    call: ToolCall


class ToolResultEvent(_Frozen):
    type: Literal["tool_result"] = "tool_result"
    result: ToolResult


class MessageCompleteEvent(_Frozen):
    type: Literal["message_complete"] = "message_complete"
    message: ChatMessage


class ErrorEvent(_Frozen):
    type: Literal["error"] = "error"
    message: str


AssistantEvent = Annotated[
    TokenEvent | ToolCallEvent | ToolResultEvent
    | MessageCompleteEvent | ErrorEvent,
    Field(discriminator="type"),
]


# ──────────────────────────────────────────────────────────────────────
# Model descriptors (local + remote)
# ──────────────────────────────────────────────────────────────────────

ModelProvider = Literal["local", "remote"]
ModelFormat = Literal["gguf", "safetensors", "api"]


class ModelDescriptor(_Frozen):
    id: str
    displayName: str
    provider: ModelProvider
    format: ModelFormat
    sizeBytes: int | None = None
    contextWindow: int
    license: str
    source: str
    recommended: bool
    tags: list[str] = Field(default_factory=list)


class ModelStatusNotInstalled(_Frozen):
    state: Literal["not_installed"] = "not_installed"


class ModelStatusInstalling(_Frozen):
    state: Literal["installing"] = "installing"
    progressFraction: float
    etaSeconds: float | None = None


class ModelStatusReady(_Frozen):
    state: Literal["ready"] = "ready"
    installedAt: datetime
    diskBytes: int


class ModelStatusError(_Frozen):
    state: Literal["error"] = "error"
    message: str


ModelStatus = Annotated[
    ModelStatusNotInstalled | ModelStatusInstalling
    | ModelStatusReady | ModelStatusError,
    Field(discriminator="state"),
]


class InstallProgress(_Frozen):
    type: Literal["progress"] = "progress"
    fraction: float
    downloadedBytes: int
    totalBytes: int


class InstallVerifying(_Frozen):
    type: Literal["verifying"] = "verifying"


class InstallReady(_Frozen):
    type: Literal["ready"] = "ready"


class InstallError(_Frozen):
    type: Literal["error"] = "error"
    message: str


InstallEvent = Annotated[
    InstallProgress | InstallVerifying | InstallReady | InstallError,
    Field(discriminator="type"),
]


# ──────────────────────────────────────────────────────────────────────
# Service errors
# ──────────────────────────────────────────────────────────────────────

ServiceErrorCode = Literal[
    "NOT_FOUND",
    "INVALID_INPUT",
    "UPSTREAM_FAILURE",
    "STREAM_ABORTED",
    "NOT_IMPLEMENTED",
    "APPROVAL_REQUIRED",
    "AUDIT_VIOLATION",
    # Plan limits and budgets (P3-05, ucgle_f1.plans; mirrored in src/types/domain.ts)
    "PLAN_RUNS_PER_MONTH_EXCEEDED",
    "PLAN_CONCURRENT_JOBS_EXCEEDED",
    "PLAN_GPU_REQUIRED",
    "PLAN_TIMELINE_BYTES_EXCEEDED",
    "BUDGET_EXCEEDED",
]


class ServiceError(Exception):
    """Mirror of the frontend ``ServiceError``."""

    def __init__(self, code: ServiceErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


# ──────────────────────────────────────────────────────────────────────
# Scan / comparison / experiment plan (M8-side extensions)
# ──────────────────────────────────────────────────────────────────────


# Scan size caps (W1 R4-API, Decision-by-build): every cell is a full
# pipeline run, and the scan validates every distinct cell before it spends
# its approval. The agent's own suggestion (suggest_next_parameter_scan) is
# 2 axes x 9 points = 81 cells.
MAX_SCAN_AXES = 4
MAX_SCAN_POINTS = 64
MAX_SCAN_CELLS = 256


class ScanAxis(_Frozen):
    name: str
    path: str  # e.g. "couplings.xi"
    min: float
    max: float
    points: int = Field(ge=1, le=MAX_SCAN_POINTS)
    log: bool = False


class ScanSpec(_Frozen):
    base: RunConfig
    axes: list[ScanAxis] = Field(max_length=MAX_SCAN_AXES)

    @model_validator(mode="after")
    def _cap_cells(self) -> ScanSpec:
        cells = math.prod(a.points for a in self.axes)
        if cells > MAX_SCAN_CELLS:
            raise ValueError(f"a scan has at most {MAX_SCAN_CELLS} cells, this one {cells}")
        return self


class ScanCell(_Frozen):
    coords: dict[str, float]
    eta_B: float
    F_GB: float
    status: RunStatus


class ScanResult(_Frozen):
    id: str
    spec: ScanSpec
    cells: list[ScanCell]
    createdAt: datetime


class ComparisonReport(_Frozen):
    runIds: list[str]
    metrics: dict[str, list[float]]  # metric → value per run in runIds order
    notes: str


class ExperimentPlan(_Frozen):
    hypothesis: str
    steps: list[str]
    suggestedConfigs: list[RunConfig]
    citations: list[str]  # arXiv IDs


class HypothesisRef(_Frozen):
    conversationId: str
    hypothesisId: str
    text: str
    createdAt: datetime


class PlanRef(_Frozen):
    conversationId: str
    planId: str
    # Relative to the artifacts root:
    # agent-sandbox/{tenant id}/{conversationId}/plans/{planId}.json
    path: str


class CitationRecord(_Frozen):
    arxivId: str
    title: str
    authors: list[str]
    year: int
    # The bibliography's own id. "GHOST" is the paper of S10's ghost bound, not a V benchmark.
    references: list[AgentAuditId | AuditCheckId | ValidationBenchmarkId | Literal["GHOST"]]


class LiteratureSummary(_Frozen):
    topic: str
    entries: list[CitationRecord]
    summary: str


class AuditExplanation(_Frozen):
    runId: str
    checkId: AuditCheckId
    verdict: AuditVerdict
    reasoning: str
    references: list[str]


class PatchProposal(_Frozen):
    patchId: str
    targetPath: str
    rationale: str
    unifiedDiff: str
    createdAt: datetime


class PatchTestReport(_Frozen):
    patchId: str
    passed: bool
    testsRun: list[str]
    auditChecksPreserved: list[AuditCheckId]
    auditChecksBroken: list[AuditCheckId]
    sandboxLog: str


class ReviewTicket(_Frozen):
    patchId: str
    ticketId: str
    createdAt: datetime
    status: Literal["open", "approved", "rejected"]


class Capabilities(_Frozen):
    schemaVersion: str
    tools: list[str]
    models: list[ModelDescriptor]
    approvalScopesRequired: dict[str, list[str]]
    precisionPolicy: dict[str, float]


class ConfigDiagnostic(_Frozen):
    severity: Literal["error", "warning", "info"]
    path: str
    message: str


class ConfigDiagnostics(_Frozen):
    valid: bool
    diagnostics: list[ConfigDiagnostic]
    normalized: RunConfig | None = None


class ToolSpec(_Frozen):
    name: str
    family: Literal["simulator", "research", "patch", "introspection"]
    description: str
    approvalRequired: bool
    inputSchema: dict[str, Any]
    outputSchema: dict[str, Any]
