"""Backend-wide pytest configuration: a real Postgres for every session (P3-01), figures compared (P4-05)."""

import pytest

pytest_plugins = ["ucgle_f1.db.pytest_plugin"]


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """pytest-mpl compares figures only when told to; without its flag the image tests pass unread.

    Not in ``addopts``: the drift alarm runs ``audit/`` in an environment without the plugin, and
    pytest refuses an option that nobody defines. Before the plugin's own hook, which reads it.
    """
    if hasattr(config.option, "mpl"):
        config.option.mpl = True
