"""Provider keys: PLAN Part 6's names, read from the environment only (R9).

One place maps those names to each SDK's own arguments. The SDKs' own
environment lookups are never relied on: Azure's reads other names than Part 6
(``AZURE_QUANTUM_WORKSPACE_RG`` for ``AZURE_QUANTUM_RESOURCE_GROUP``), and
boto3 reads ``AWS_DEFAULT_REGION``, not ``AWS_REGION``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from types import MappingProxyType

from ..job_protocol import MissingCredentials

_AWS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")

REQUIRED: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "ibm": ("IBM_QUANTUM_TOKEN", "IBM_QUANTUM_INSTANCE"),
    "braket": _AWS,
    "quera": _AWS,
    "azure": (
        "AZURE_QUANTUM_SUBSCRIPTION_ID", "AZURE_QUANTUM_RESOURCE_GROUP",
        "AZURE_QUANTUM_WORKSPACE", "AZURE_QUANTUM_LOCATION",
        "AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_CLIENT_SECRET",
    ),
    "ionq": ("IONQ_API_KEY",),
    "iqm": ("IQM_TOKEN", "IQM_SERVER_URL"),
    "pasqal": ("PASQAL_PROJECT_ID", "PASQAL_USERNAME", "PASQAL_PASSWORD"),
})


def missing(provider: str, env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """The names ``provider`` needs and the environment does not have."""
    env = os.environ if env is None else env
    return tuple(name for name in REQUIRED[provider] if not env.get(name, "").strip())


def load(provider: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The provider's keys, or :class:`MissingCredentials` naming what is missing."""
    env = os.environ if env is None else env
    absent = missing(provider, env)
    if absent:
        raise MissingCredentials(provider, absent)
    return {name: env[name].strip() for name in REQUIRED[provider]}


__all__ = ["REQUIRED", "load", "missing"]
