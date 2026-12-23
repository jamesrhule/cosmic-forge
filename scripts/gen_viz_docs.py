#!/usr/bin/env python3
"""Write docs/accuracy_contract.md and docs/schema_reference.md from the code (P4-05).

The first from ``cosmic_forge_viz.accuracy_contract``, the second from the pydantic models
of ``cosmic_forge_viz.schema`` and of the comparison and detector routes.
``backend/tests/viz/test_viz_docs.py`` fails when either is out of date.

Usage: ``uv run python scripts/gen_viz_docs.py [--check]``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
WRITTEN = (
    "<!-- Written by scripts/gen_viz_docs.py; do not edit. "
    "`uv run python scripts/gen_viz_docs.py` writes it again. -->\n"
)
TRANSFORMS = {
    "identity": "printed or drawn as served, rounded for display",
    "select": "chosen by index: a frame, a mode, a pair of runs",
    "log10": "placed on a logarithmic axis",
    "signed-log10": "placed on an axis of sign and logarithm, linear below a threshold the timeline states",
    "linear-scale": "value to pixels, size or opacity, by one factor per panel",
    "colour": "looked up on a colour scale whose ends are stated",
}


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|") or "—"


def _table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    return [
        "| " + " | ".join(head) + " |", "|" + "---|" * len(head),
        *("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows), "",
    ]


def accuracy_contract() -> str:
    from cosmic_forge_viz.accuracy_contract import ACCURACY_CONTRACT, CONTRACT_VERSION, DISPLAY_TRANSFORMS

    assert set(TRANSFORMS) == set(DISPLAY_TRANSFORMS), "describe every transform"
    out = [
        "# The visualizer's accuracy contract", "", WRITTEN,
        f"Version {CONTRACT_VERSION}. The table is `ACCURACY_CONTRACT` in "
        "`backend/src/cosmic_forge_viz/accuracy_contract.py`.", "",
        "**The rule.** Every number a visualizer shows as physical is computed by the Python engine and served. "
        "The browser may do to it what the last column says, and nothing else. It forms no sum, ratio, difference "
        "or mean of served numbers. What it needs of that kind is computed in Python and served as a quantity "
        "of its own.", "",
        "## What the browser may do", "",
        *_table(("Transform", "Meaning"), [(f"`{t}`", TRANSFORMS[t]) for t in DISPLAY_TRANSFORMS]),
        "Each is monotone or a lookup, so a reader can go back from the picture to the number.", "",
        "## The quantities", "",
    ]
    groups: dict[str, list[tuple[str, ...]]] = {}
    for path, q in ACCURACY_CONTRACT.items():
        groups.setdefault(path.split(".")[0], []).append((
            f"`{path}`", q.unit, f"`{q.source}`",
            ", ".join(f"`{d}`" for d in q.display if d not in ("identity", "select")) or "—", q.note,
        ))
    for group, rows in groups.items():
        out += [f"### {group}", "", *_table(
            ("Quantity", "Unit", "Computed by", "Transforms beyond `identity` and `select`", "Note"), rows)]
    out += [
        "## What was done before a number is served", "",
        "Every manifest has `transform_provenance`: a list of steps, each with the quantity (or a prefix of some), "
        "`op`, the Python function that did it (`by`), and where it helps a `detail` and `params`. The operations are "
        "`evaluate` (the engine's own function), `select` (points chosen by index; the indices are in `params`), "
        "`integrate` and `ratio` (named here, done in Python), and `generate` (made up: synthetic frames, which every "
        "view labels). A manifest without a step can't be written, and the browser refuses one.", "",
        "## What holds it", "",
        "- `backend/tests/viz/test_accuracy_contract.py`: every quantity's source can be imported, and the browser's "
        "copy (`src/lib/visualizer/accuracy-contract.json`) is this table.",
        "- `src/lib/__tests__/accuracyContract.test.ts`: nothing in the app does arithmetic on a served quantity, or puts a "
        "number of its own in its place, outside "
        "`displayTransforms.ts`.",
        "- `e2e/live/visualizer-accuracy.spec.ts`: on the page of a real run, every number that names a quantity is "
        "that number of the file the engine wrote, and no other number is shown.",
        "- `backend/tests/viz/test_live.py`: the frames of a run that is being computed are the baked timeline's.", "",
        "The detector curves (`detectors.*`) are the one published quantity: they are served as the author's record has "
        "them, with its licence (`NOTICE`), and CI derives them again from the pinned record.", "",
    ]
    return "\n".join(out)


def _type(schema: dict[str, Any]) -> str:
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1].lstrip("_")
        return f"[{name}](#{name.lower()})"
    if "anyOf" in schema:
        return " or ".join(_type(s) for s in schema["anyOf"])
    if "const" in schema:
        return f"`\"{schema['const']}\"`"
    if "enum" in schema:
        return " or ".join(f"`\"{v}\"`" for v in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        if "prefixItems" in schema:
            return "[" + ", ".join(_type(s) for s in schema["prefixItems"]) + "]"
        return f"list of {_type(schema['items'])}" if schema.get("items") else "list"
    if kind == "object":
        inner = schema.get("additionalProperties")
        return f"object of {_type(inner)}" if isinstance(inner, dict) and inner else "object"
    return {"number": "number", "integer": "integer", "string": "string", "boolean": "boolean", "null": "null",
            None: "any JSON value"}[kind]


def _model(name: str, schema: dict[str, Any], leave_out: frozenset[str] = frozenset()) -> list[str]:
    required = set(schema.get("required", ()))
    rows = []
    for field, spec in schema.get("properties", {}).items():
        if field in leave_out:
            continue
        default = "required" if field in required else (
            f"`{spec['default']!r}`".replace("None", "null") if "default" in spec else "empty")
        rows.append((f"`{field}`", _type(spec), default, spec.get("description", "")))
    said = schema.get("description", "")
    return [f"### {name}", "", *([" ".join(said.split()), ""] if said else []),
            *_table(("Field", "Type", "Default", "Meaning"), rows)]


def _models(roots: list[type[BaseModel]], leave_out: frozenset[str] = frozenset()) -> list[str]:
    from pydantic.json_schema import models_json_schema

    _, bundle = models_json_schema([(m, "serialization") for m in roots], ref_template="#/$defs/{model}")
    definitions = bundle["$defs"]
    first = [m.__name__ for m in roots]
    out: list[str] = []
    for name in [*first, *sorted(set(definitions) - set(first))]:
        out += _model(name.lstrip("_"), definitions[name], leave_out if name.endswith("Frame") else frozenset())
    return out


def schema_reference() -> str:
    from cosmic_forge_viz import schema
    from cosmic_forge_viz.phases import phases_for_domain
    from ucgle_f1.m8_agent.detector_sensitivity import DetectorSensitivityIndex
    from ucgle_f1.m8_agent.run_comparison import RunComparison

    frames = [schema.frame_for_domain(d) for d in schema._FRAME_CLASSES]
    text = "\n".join([
        "# Visualizer schema reference", "", WRITTEN,
        "The shapes on the wire. Frames and manifest are the pydantic models of "
        "`backend/src/cosmic_forge_viz/schema.py`; the whole HTTP interface is in the API's OpenAPI document "
        "(`packages/ts/qcompass-frontend-sdk/openapi.json`). How they are sent is in [protocol.md](protocol.md), "
        "what the numbers mean in [accuracy_contract.md](accuracy_contract.md).", "",
        "A number the engine did not compute, or refuses to publish, is null. It is never 0 and never left to a "
        "default that looks like a result.", "",
        "## Frames and manifest", "",
        "Every frame has:", "",
        *_table(("Field", "Type", "Default", "Meaning"), [
            ("`domain`", "one of the domains below", "the frame's own", "Which frame it is."),
            ("`tau`", "number", "required", "Its place on the timeline's axis, which the manifest names."),
            ("`phase`", "string", "required", "The phase it is in, one of its domain's."),
            ("`active_terms`", "list of string", "empty", "Terms of the domain's formula that act at this frame."),
            ("`provenance_ref`", "string or null", "`null`", "The run whose provenance record covers it."),
        ]),
        "The phases, in order:", "",
        *_table(("Domain", "Phases"), [
            (d, ", ".join(f"`{p}`" for p in phases_for_domain(d))) for d in schema._FRAME_CLASSES]),
        "Each domain's frame adds its own fields.", "",
        *_models([*frames, schema.VisualizationManifest, schema.VisualizationTimeline],
                 frozenset(schema.BaseFrame.model_fields) | {"domain"}),
        "## Two runs side by side", "", "`GET /api/runs/compare?ids=A,B`.", "",
        *_models([RunComparison]),
        "## Detector sensitivity curves", "",
        "`GET /api/detector_sensitivity`. A curve itself is a CSV, `GET /api/detector_sensitivity/{detector}.csv`: "
        "lines that start with `#` give its source, licence and what was changed, then come the columns `f_Hz` and "
        "`h2_Omega`.", "",
        *_models([DetectorSensitivityIndex]),
    ])
    return text.rstrip("\n") + "\n"


DOCS = {"accuracy_contract.md": accuracy_contract, "schema_reference.md": schema_reference}


def main(argv: list[str]) -> int:
    stale = []
    for name, make in DOCS.items():
        path, text = ROOT / "docs" / name, make()
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(name)
            if "--check" not in argv:
                path.write_text(text, encoding="utf-8")
    print(f"{'stale' if '--check' in argv else 'written'}: {', '.join(stale) or 'none'}")
    return 1 if stale and "--check" in argv else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
