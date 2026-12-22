"""r2-capabilities-9: the CLI needs a database to record, not to compute.

At 9f0c97e ``qcompass-bench run`` built the leaderboard store before the first
fixture, so without DATABASE_URL it ended in a DatabaseNotConfigured traceback
and computed nothing; ``report`` and ``leaderboard`` ended the same way. On
main ``run --domain chemistry --instance h2`` printed the H2 row.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import Engine
from typer.testing import CliRunner

from qcompass_bench import LeaderboardStore, run_bench
from qcompass_bench.cli import app

MARKER = "BLOCKED-ON-JAMES:DATABASE_URL"
# Nothing listens on port 9; the password must never be printed (R9).
UNREACHABLE = "postgresql://bench:s3cret-pw@127.0.0.1:9/none?connect_timeout=2"
# A password whose `@` and `:` were not escaped: SQLAlchemy takes what follows
# the last `:` for the port, and quotes it in a ValueError.
UNREADABLE = "postgresql://bench:s3cret@or:s3cret-pw@db.example.invalid:5432/none"
# ops1-foreign-driver: SQLAlchemy looks for a driver nobody installs, which was
# a ModuleNotFoundError traceback; the last two make an engine that is no Postgres.
FOREIGN = [
    "mysql://bench:s3cret-pw@db.example.invalid/none",
    "postgresql+asyncpg://bench:s3cret-pw@db.example.invalid/none",
    "postgresql+psycopg2://bench:s3cret-pw@db.example.invalid/none",
    "sqlite:///s3cret-pw.db",
    "sqlite://",
]


@pytest.fixture(autouse=True)
def _own_artifacts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.delenv("DATABASE_URL", raising=False)


def _h2_row(table: str) -> str:
    (row,) = [ln for ln in table.splitlines() if ln.startswith("| chemistry | h2 |")]
    return row


def test_run_prints_its_rows_without_a_database() -> None:
    # The command as a user runs it, in its own process.
    proc = subprocess.run(
        [sys.executable, "-m", "qcompass_bench.cli", "run", "--domain", "chemistry", "--instance", "h2"],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "-1.13" in _h2_row(proc.stdout) and "✓" in _h2_row(proc.stdout)
    assert f"{MARKER}: 1 of 1 results not recorded" in proc.stderr
    assert "Traceback" not in proc.stdout + proc.stderr


@pytest.mark.parametrize("command", [["report"], ["report", "--since", "24h"], ["leaderboard"]])
def test_reading_the_leaderboard_without_a_database_says_so(command: list[str]) -> None:
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 0 and result.exception is None, result.exception
    assert MARKER in result.output
    assert "|---|" not in result.output and "No bench runs recorded" not in result.output


def test_run_bench_returns_every_row_and_logs_what_it_could_not_record(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    with caplog.at_level(logging.WARNING, logger="qcompass_bench"):
        rows = run_bench(domains=["chemistry"], instance="h2", artifacts_root=tmp_path)
    assert [(r.fixture, r.ok) for r in rows] == [("h2", True)]
    assert f"{MARKER}: 1 of 1 results not recorded" in caplog.text


@pytest.mark.parametrize(
    ("url", "error"),
    [(UNREACHABLE, "OperationalError"), (UNREADABLE, "ArgumentError"), *((url, "ArgumentError") for url in FOREIGN)],
)
def test_a_database_that_refuses_the_rows_still_leaves_the_table(
    monkeypatch: pytest.MonkeyPatch, url: str, error: str
) -> None:
    """DATABASE_URL is set but the server is down (or not migrated), or it is
    not a URL: the rows are printed, the failure is one line, and the exit code
    says it failed."""
    monkeypatch.setenv("DATABASE_URL", url)
    result = CliRunner().invoke(app, ["run", "--domain", "chemistry", "--instance", "h2"])
    assert result.exit_code == 1 and isinstance(result.exception, SystemExit)
    assert "✓" in _h2_row(result.output)
    assert f"1 of 1 results not recorded: {error}" in result.output
    assert MARKER not in result.output, "the URL is there; it is the server that is not"
    for command in ("report", "leaderboard"):
        read = CliRunner().invoke(app, [command])
        assert read.exit_code == 1 and isinstance(read.exception, SystemExit), read.exception
        assert f"leaderboard not read: {error}" in read.output
        assert "s3cret" not in read.output
    assert "s3cret" not in result.output


def test_with_a_database_run_records_and_leaderboard_reads_it_back(
    pg_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_engine.url.render_as_string(hide_password=False))
    result = CliRunner().invoke(app, ["run", "--domain", "chemistry", "--instance", "h2"])
    assert result.exit_code == 0, result.output
    assert "not recorded" not in result.output
    (stored,) = LeaderboardStore(pg_engine).all()
    assert (stored.domain, stored.fixture, stored.ok) == ("chemistry", "h2", True)
    board = CliRunner().invoke(app, ["leaderboard"])
    assert board.exit_code == 0 and _h2_row(board.output) == _h2_row(result.output)
