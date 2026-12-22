"""P4-05: the visualizer's four documents say what the code does.

Two are written from the code (``scripts/gen_viz_docs.py``). ``protocol.md`` is written by
hand, so its routes, message types and numbers are compared with the code here.
``novelty_note.md`` may claim only what a test holds.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from typing import get_args

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute

from cosmic_forge_viz import live, protocol, stream
from cosmic_forge_viz.baker import MAX_STORE_BYTES
from qfull_cm.viz_arrays import MAX_STEPS
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent import principal, viz_routes
from ucgle_f1.m8_agent.observability import MetricsRegistry
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.worker import TIMELINE_SECONDS

REPO = Path(__file__).resolve().parents[3]
DOCS = REPO / "docs"
PROTOCOL = (DOCS / "protocol.md").read_text(encoding="utf-8")
NAMES = ("accuracy_contract.md", "schema_reference.md", "protocol.md", "novelty_note.md")


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_viz_docs", REPO / "scripts" / "gen_viz_docs.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", NAMES[:2])
def test_the_generated_documents_are_up_to_date(generator: ModuleType, name: str) -> None:
    written = (DOCS / name).read_text(encoding="utf-8")
    assert written == generator.DOCS[name](), "stale: uv run python scripts/gen_viz_docs.py"
    assert "do not edit" in written


def test_the_protocol_names_every_route_and_no_other() -> None:
    documented = set(re.findall(r"`((?:GET|WS) /[^`?]+)`", PROTOCOL.split("## Signing in")[0]))
    app = build_app()
    http = {f"GET {r.path}" for r in app.routes if isinstance(r, APIRoute)}
    sockets = {f"WS {r.path}" for r in app.routes if isinstance(r, APIWebSocketRoute)}
    ours = {r for r in http if "visualization" in r or "detector" in r or r.endswith("/compare")}
    ours |= {r for r in sockets if "visualization" in r}
    assert documented == ours and len(ours) == 6


def test_the_protocol_names_every_message_type_and_the_numbers_of_the_code() -> None:
    table = PROTOCOL.split("## Messages")[1].split("## A run that")[0]
    assert set(re.findall(r"^\| `(\w+)`\s*\|", table, re.M)) - {"type"} == set(get_args(protocol.MessageType))
    for said in (
        f"every {viz_routes.LIVE_POLL_SECONDS:g} s", f"at most {stream.CAPACITY} messages",
        f"at most {viz_routes.WINDOW_FRAMES} frames", f"for {viz_routes.CLOSE_GRACE_SECONDS:g} seconds",
        f"after {viz_routes.SEND_SECONDS:g} seconds in which",
        f"A job has {TIMELINE_SECONDS:g} seconds for the export", f"at most {MAX_STORE_BYTES >> 20} MiB unpacked",
        f"drawn at {MAX_STEPS} times",
        principal.WS_PROTOCOL, "qcompass.bearer.", "qcompass.tenant.",
    ):
        assert said in PROTOCOL, said
    assert viz_routes.STATS_SECONDS == 1.0 and "At most once a second" in PROTOCOL
    assert JobQueue.LIVE_KEPT == "1 hour" and "an hour" in PROTOCOL
    assert (live.HEADER, live.END) == (-1, -2) and "plus two" in PROTOCOL
    metrics = MetricsRegistry().render_prometheus()
    for name in re.findall(r"`(qcompass_viz_\w+)`", PROTOCOL):
        assert name in metrics
    browser = (REPO / "src/services/visualizerStream.ts").read_text(encoding="utf-8")
    assert "MAX_WAITING = 512" in browser and "(512 frames)" in PROTOCOL


def test_every_document_links_to_files_that_exist() -> None:
    for name in NAMES:
        text = (DOCS / name).read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([\w./-]+\.md)\)", text):
            assert (DOCS / target).is_file(), f"{name} → {target}"
        for path in re.findall(r"`((?:backend|src|e2e|scripts|packages)/[\w./-]+\.\w+)`", text):
            assert (REPO / path).is_file(), f"{name} names {path}"


def test_the_novelty_note_claims_no_priority() -> None:
    """Nobody has searched for prior work, so nobody may say that there is none."""
    text = (DOCS / "novelty_note.md").read_text(encoding="utf-8")
    claims = text.split("## What has not been checked")[0]
    assert not re.search(r"\b(novel|unique|unprecedented|only (?:tool|software|visuali[sz]er)|for the first time)\b", claims, re.I)
    assert "None is a claim to have been first" in claims and "We made no search" in text
