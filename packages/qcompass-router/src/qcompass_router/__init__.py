"""qcompass-router — cost-aware backend router."""

from __future__ import annotations

from . import ft, pricing, pricing_stub, spend, ssl_pin, transforms
from .budget import (
    BudgetExceeded,
    ProjectBudget,
    UserBudget,
)
from .calibration import (
    CalibrationCache,
    CalibrationDrift,
    CalibrationSnapshot,
    DeviceCalibration,
    FoMaC,
    assert_no_drift,
    load_calibration_seed,
)
from .decision import (
    BackendRequest,
    RouterRequest,
    RoutingDecision,
    TransformRecord,
)
from .ft import FaultTolerantPlan, surface_code_compile
from .job_protocol import (
    JobFailed,
    JobNotFinished,
    JobResult,
    JobState,
    JobStatus,
    MissingCredentials,
    SpendRefused,
    SubmitRejected,
    SubmitUnknown,
    UnsupportedProgram,
)
from .pricing import (
    Cost,
    FreeTierLedger,
    LivePricing,
    PricingEngine,
    set_tenant_budget_hook,
)
from .providers import (
    ALL_ADAPTERS,
    AnalogProgram,
    AzureAdapter,
    BackendInfo,
    BraketAdapter,
    Expectation,
    GateProgram,
    IBMAdapter,
    IonQAdapter,
    IQMAdapter,
    JobHandle,
    LocalAerAdapter,
    LocalLightningAdapter,
    PasqalAdapter,
    ProviderAdapter,
    ProviderKind,
    QueraAdapter,
    list_providers,
)
from .router import Router
from .spend import SpendGuard
from .transforms import apply_transforms, error_mitigation_config

__version__ = "0.1.0"

__all__ = [
    "ALL_ADAPTERS",
    "AnalogProgram",
    "AzureAdapter",
    "BackendInfo",
    "BackendRequest",
    "BraketAdapter",
    "BudgetExceeded",
    "CalibrationCache",
    "CalibrationDrift",
    "CalibrationSnapshot",
    "Cost",
    "DeviceCalibration",
    "Expectation",
    "FaultTolerantPlan",
    "FoMaC",
    "FreeTierLedger",
    "GateProgram",
    "IBMAdapter",
    "IQMAdapter",
    "IonQAdapter",
    "JobFailed",
    "JobHandle",
    "JobNotFinished",
    "JobResult",
    "JobState",
    "JobStatus",
    "LivePricing",
    "LocalAerAdapter",
    "LocalLightningAdapter",
    "MissingCredentials",
    "PasqalAdapter",
    "PricingEngine",
    "ProjectBudget",
    "ProviderAdapter",
    "ProviderKind",
    "QueraAdapter",
    "Router",
    "RouterRequest",
    "RoutingDecision",
    "SpendGuard",
    "SpendRefused",
    "SubmitRejected",
    "SubmitUnknown",
    "TransformRecord",
    "UnsupportedProgram",
    "UserBudget",
    "apply_transforms",
    "assert_no_drift",
    "error_mitigation_config",
    "ft",
    "list_providers",
    "load_calibration_seed",
    "pricing",
    "pricing_stub",
    "set_tenant_budget_hook",
    "spend",
    "ssl_pin",
    "surface_code_compile",
    "transforms",
]
