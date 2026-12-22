#!/usr/bin/env python3
"""The offline assistant's scripted answers, written from the files they talk about.

A build without the compute API answers from ``public/fixtures/chat/transcripts/``. The
answers name bundled runs, and those are engine output (P4-04), so every number and
verdict in an answer is read here from the committed run, artefact or benchmark file:
nothing is typed in. ``scripts/gen_cosmology_fixtures.py`` runs this after it has written
the runs, and ``src/lib/__tests__/chatTranscripts.test.ts`` compares each answer with the
run it names.

The files keep ``synthetic: true``: the answers are scripted, no model wrote them.

Usage: ``python3 scripts/gen_chat_transcripts.py [--check]``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "public" / "fixtures"
OUT = FIXTURES / "chat" / "transcripts"
RUN, CONTROL, OTHER = "kawai-kim-natural", "gb-off-control", "starobinsky-standard"
AT = "2025-04-22T10:00:00Z"
MODEL = "llama-3.1-8b-instruct-q4"
SCRIPTED = "This answer is scripted; its numbers are those of the bundled files."


def _run(run_id: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "runs" / f"{run_id}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def sci(x: float, digits: int = 2) -> str:
    """2.04×10⁻¹⁶"""
    mantissa, exponent = f"{x:.{digits}e}".split("e")
    return f"{mantissa}×10{str(int(exponent)).translate(str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹'))}"


def _reason(run: dict[str, Any]) -> str:
    """Why the engine gives no η_B: the first sentence of its own words."""
    return re.split(r"(?<=[a-zA-Z0-9_])\. (?=[A-Z])", run["eta_B"]["refusal"])[0]


def _eta(run: dict[str, Any]) -> str:
    value = run["eta_B"]["value"]
    return f"η_B = {sci(value)}." if value is not None else f"The engine publishes no η_B for it: {_reason(run)}."


def _failed(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in run["audit"]["checks"] if c["verdict"] == "FAIL"]


def load_run() -> tuple[dict[str, Any], dict[str, Any], str]:
    run = _run(RUN)
    return {"runId": RUN}, {
        "runId": RUN, "status": "completed", "F_GB": run["F_GB"], "eta_B": run["eta_B"]["value"],
    }, f"Loaded run {RUN}. F_GB = {sci(run['F_GB'])}. {_eta(run)}"


def compare_runs() -> tuple[dict[str, Any], dict[str, Any], str]:
    a, b = _run(RUN), _run(CONTROL)
    fa, fb = a["F_GB"], b["F_GB"]
    etas = [a["eta_B"]["value"], b["eta_B"]["value"]]
    passed = [r["audit"]["summary"]["passed"] for r in (a, b)]
    total = a["audit"]["summary"]["total"]
    percent = f"{abs(fa - fb) / abs(fb) * 100:.1g}"
    text = (f"F_GB is {sci(fa, 4)} with ξ = {a['config']['couplings']['xi']:g} and {sci(fb, 4)} with "
            f"ξ = {b['config']['couplings']['xi']:g}, {percent} % apart. ")
    if etas == [None, None]:
        text += "The engine publishes η_B for neither run, so there is none to compare. "
    else:
        text += f"{RUN}: {_eta(a)} {CONTROL}: {_eta(b)} "
    text += (f"Each passes {passed[0]} of {total} audit checks." if passed[0] == passed[1]
             else f"They pass {passed[0]} and {passed[1]} of {total} audit checks.")
    return {"runIds": [RUN, CONTROL]}, {
        "runIds": [RUN, CONTROL], "F_GB": [fa, fb], "eta_B": etas, "audit_passed": passed,
    }, text


def summarize_audit() -> tuple[dict[str, Any], dict[str, Any], str]:
    run = _run(RUN)
    summary, failed = run["audit"]["summary"], _failed(run)
    text = f"{summary['passed']} of {summary['total']} audit checks pass"
    text += ", and the audit has a blocking failure." if summary["blocking"] else "."
    if failed:
        text += " Not passed: " + "; ".join(f"{c['id']} ({c['name']})" for c in failed) + "."
    return {"runId": RUN}, {**summary, "failed": [c["id"] for c in failed]}, text


def suggest_parameters() -> tuple[dict[str, Any], dict[str, Any], str]:
    """The scan ``suggest_next_parameter_scan`` proposes: around the run's own couplings."""
    c = _run(RUN)["config"]["couplings"]
    axes = [{"field": f, "min": 0.3 * c[f], "max": 3.0 * c[f]} for f in ("xi", "theta_grav")]
    names = {"xi": "ξ", "theta_grav": "θ_grav"}
    spans = " and ".join(f"{names[a['field']]} from {a['min']:.3g} to {a['max']:.3g}" for a in axes)
    return {"runId": RUN}, {"scan": axes}, (
        f"A scan around the run's own couplings: {spans}. It would show how F_GB depends on them; it is not aimed at "
        "a value of η_B."
    )


def export_report() -> tuple[dict[str, Any], dict[str, Any], str]:
    path = "artifacts/kawai-kim/audit_report.json"
    size = (FIXTURES / path).stat().st_size
    return {"runId": RUN, "format": "json"}, {"url": f"/fixtures/{path}", "sizeBytes": size}, (
        f"The audit report of {RUN} is a JSON file of {size:,} bytes: /fixtures/{path}."
    )


def plot_overlay() -> tuple[dict[str, Any], dict[str, Any], str]:
    spectra = [_run(r)["spectra"]["sgwb"] for r in (RUN, OTHER)]
    points = [len(s["f_Hz"]) for s in spectra]
    peaks = [max(s["Omega_gw"]) for s in spectra]
    return {"runIds": [RUN, OTHER], "quantity": "Omega_gw"}, {"points": points, "largest": peaks}, (
        f"The largest h²Ω_GW of {RUN} is {sci(peaks[0])}, at {points[0]} frequencies; that of {OTHER} is "
        f"{sci(peaks[1])}, at {points[1]}. The visualizer draws the two over one another when both "
        "runs are picked."
    )


def start_run() -> tuple[dict[str, Any], dict[str, Any], str]:
    precision = _run(RUN)["config"]["precision"]
    return {"config_summary": f"Kawai-Kim natural, precision={precision}"}, {"runId": RUN}, (
        f"Nothing new is computed in a build without the compute API: it replays the bundled run `{RUN}`, computed at "
        f"{precision} precision."
    )


def open_benchmark() -> tuple[dict[str, Any], dict[str, Any], str]:
    bench = next(b for b in json.loads((FIXTURES / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]
                 if b["id"] == "bench-kawai-kim")
    return {"benchmarkId": bench["id"]}, {"benchmarkId": bench["id"], "arxivId": bench["arxivId"]}, (
        f"Opened the benchmark “{bench['label']}”, arXiv:{bench['arxivId']}. {bench['description']}"
    )


def cite_paper() -> tuple[dict[str, Any], dict[str, Any], str]:
    """The entry of docs/qcompass/references.bib, whose fields were checked (Decision 23)."""
    bib = (ROOT / "docs" / "qcompass" / "references.bib").read_text(encoding="utf-8")
    entry = next(e for e in re.split(r"\n(?=@)", bib) if "1702.07689" in e and e.startswith("@article"))
    fields = {k: " ".join(v.split()) for k, v in re.findall(r"(\w+)\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}", entry)}
    kept = ("title", "author", "journal", "volume", "pages", "year", "doi", "eprint", "archivePrefix")
    bibtex = "@article{KawaiKim2019,\n" + ",\n".join(f"  {k}={{{fields[k]}}}" for k in kept) + "\n}"
    return {"arxivId": fields["eprint"]}, {"bibtex": bibtex}, f"Here's the BibTeX entry for arXiv:{fields['eprint']}."


TOOLS = (load_run, compare_runs, summarize_audit, suggest_parameters, export_report, plot_overlay, start_run,
         open_benchmark, cite_paper)


def transcript(tool: Any) -> str:
    """One answer as the API would stream it: words, the tool's call and result, words, the whole message."""
    name = tool.__name__
    arguments, output, text = tool()
    before = f"I'll use the **{name}** tool to do that.\n\n"
    after = f"\n\n**Done.** {text} {SCRIPTED}\n"
    call = {"id": f"call_{name}_1", "name": name, "arguments": arguments}
    result = {"id": call["id"], "ok": True, "output": output}

    def words(part: str) -> list[dict[str, Any]]:
        return [{"type": "token", "delta": w} for w in re.findall(r"\s*\S+|\s+$", part)]

    events = [
        *words(before), {"type": "tool_call", "call": call},
        {"type": "tool_result", "result": {"synthetic": True, **result}}, *words(after),
        {"type": "message_complete", "message": {
            "synthetic": True, "id": f"msg_{name}", "role": "assistant", "content": before + after,
            "toolCalls": [call], "toolResults": [result], "createdAt": AT, "modelId": MODEL,
        }},
    ]
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


def write() -> None:
    for tool in TOOLS:
        (OUT / f"{tool.__name__}.jsonl").write_text(transcript(tool), encoding="utf-8")


def stale() -> list[str]:
    """The answers that don't say what the files say now."""
    want = {f"{tool.__name__}.jsonl": transcript(tool) for tool in TOOLS}
    have = {p.name: p.read_text(encoding="utf-8") for p in OUT.iterdir()}
    return sorted(n for n in want.keys() | have.keys() if want.get(n) != have.get(n))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    if parser.parse_args(argv).check:
        names = stale()
        print(f"not what the files say: {', '.join(names)}; run python3 scripts/gen_chat_transcripts.py" if names
              else "every scripted answer says what the bundled files say")
        return 1 if names else 0
    write()
    return 0


if __name__ == "__main__":
    sys.exit(main())
