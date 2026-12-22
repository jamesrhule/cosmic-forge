"""The form schemas the frontend tests render are the ones the API serves.

``src/components/configurator/__tests__/fixtures/manifest-schemas.json`` holds every
domain's ``GET /api/qcompass/domains/{domain}/schema``. After a manifest changed:
``uv run --frozen python backend/tests/test_manifest_schemas.py`` writes it again;
format it with prettier after that.
"""

from __future__ import annotations

import json
from importlib.metadata import entry_points
from pathlib import Path

FIXTURE = (Path(__file__).resolve().parents[2]
           / "src/components/configurator/__tests__/fixtures/manifest-schemas.json")
DOMAINS = ("amo", "chemistry", "condmat", "gravity", "hep", "nuclear", "statmech")


def served() -> dict[str, object]:
    plugins = {ep.name: ep for ep in entry_points(group="qcompass.domains")}
    return {name: plugins[name].load().manifest_schema() for name in DOMAINS}


def test_the_frontend_renders_the_schemas_the_api_serves() -> None:
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == json.loads(json.dumps(served()))


if __name__ == "__main__":
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps(served(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
