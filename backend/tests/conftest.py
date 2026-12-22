"""Global pytest fixtures.

We redirect ``UCGLE_F1_STATE_DIR`` and ``UCGLE_F1_ARTIFACTS`` into a
per-test tmpdir so tests never touch ``~/.ucgle_f1``.
"""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path_factory.mktemp("ucgle_state")
    monkeypatch.setenv("UCGLE_F1_STATE_DIR", str(root))
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(root / "artifacts"))
    # Force the memory module to refresh its singleton.
    import ucgle_f1.m8_agent.memory.store as store_mod

    store_mod._store_singleton = None
    _ = Path, os


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests of the JAX path (``needs_jax``) run where the extra ``jax`` is installed.

    Elsewhere they are reported as deselected. CI asks for them alone, in an environment that
    has it (job ``backend (slow audits)``): without JAX that step would run no test and fail.
    """
    if find_spec("jax") is not None:
        return
    left_out = [item for item in items if item.get_closest_marker("needs_jax")]
    if left_out:
        config.hook.pytest_deselected(items=left_out)
        items[:] = [item for item in items if item not in left_out]
