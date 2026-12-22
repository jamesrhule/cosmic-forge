"""The derivations behind the engine, in the order they build on each other."""

from __future__ import annotations

from ..core import Derivation
from . import anomaly, background, inflation, tensor_action, tensor_modes, thermal

REGISTRY: list[Derivation] = [
    *background.REGISTRY,
    *inflation.REGISTRY,
    *tensor_action.REGISTRY,
    *tensor_modes.REGISTRY,
    *anomaly.REGISTRY,
    *thermal.REGISTRY,
]
