"""The runs the book's numbers come from.

    uv run --frozen python docs/book/book_runs.py              every run, about 5 minutes of processor time
    uv run --frozen python docs/book/book_runs.py v2-fast      one of them

Each writes ``runs/<name>.json``: the command, the commit and versions it was made with, and the
result. The pages print from these files. While the book is built one page runs each of them again
(:func:`reproduced`), and the build stops when the engine no longer gives the committed result.
"""

from __future__ import annotations

import html
import importlib.util
import json
import math
import platform
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any

BOOK = Path(__file__).resolve().parent
ROOT = BOOK.parents[1]
RUNS = BOOK / "runs"
# The pages print three digits. A processor that rounds differently moves the tenth.
RELATIVE = 1e-3


def _p108() -> Any:
    """``backend/scripts/p108_measure.py``, which compares the mechanism with the paper."""
    spec = importlib.util.spec_from_file_location("p108_measure", ROOT / "backend/scripts/p108_measure.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def v2_mechanism() -> dict[str, Any]:
    """arXiv:1702.07689's mechanism from its own equations, beside the numbers it prints."""
    import yaml

    # P1-12 moves the file from the first place to the second.
    places = ("backend/tests/data", "backend/audit/physics/fixtures")
    (paper,) = [ROOT / p / "kawai_kim_v2.yaml" for p in places if (ROOT / p / "kawai_kim_v2.yaml").is_file()]
    published, p108 = yaml.safe_load(paper.read_text(encoding="utf-8")), _p108()
    return {"mechanism": p108.measure_mechanism(published), "lepton_number": p108.measure_lepton_number(published)}


def v2_run(precision: str) -> dict[str, Any]:
    """The default pipeline on V2's configuration, as the API returns it, without the spectra.

    The configuration is the workbench's benchmark, which the known-gap test runs too.
    """
    from ucgle_f1.domain import RunConfig
    from ucgle_f1.m7_infer.audit import OBSERVED_ETA_B, run_audit
    from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result

    shipped = json.loads((ROOT / "public/fixtures/runs/kawai-kim-natural.json").read_text(encoding="utf-8"))["config"]
    cfg = RunConfig.model_validate({**shipped, "precision": precision, "agent": None})
    pr = RunPipeline(seed=0).run(cfg)
    result = json.loads(build_run_result(f"book-v2-{precision}", cfg, pr, audit_runner=run_audit).model_dump_json())
    return {
        "config": result["config"],
        "band": {"k_from": float(pr.modes.k[0]), "k_to": float(pr.modes.k[-1]), "modes": len(pr.modes.k)},
        "eta_B": result["eta_B"],
        "observed_eta_B": OBSERVED_ETA_B,
        # The size of the gap. The number itself is refused, so it is not kept.
        "decades_under_the_observed": math.log10(OBSERVED_ETA_B / abs(pr.eta_B)),
        "F_GB": result["F_GB"],
        "F_GB_refusal": result["F_GB_refusal"],
        "audit": result["audit"],
        "m3_solver": result["timing"]["m3_solver"],
    }


NAMES: dict[str, Callable[[], dict[str, Any]]] = {
    "v2-mechanism": v2_mechanism,
    **{f"v2-{precision}": partial(v2_run, precision) for precision in ("fast", "standard", "high")},
}


def _plain(x: Any) -> Any:
    """``x`` as JSON has it, seven digits of each number."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if hasattr(x, "tolist"):
        return _plain(x.tolist())
    if isinstance(x, list | tuple):
        return [_plain(v) for v in x]
    return float(f"{x:.7g}") if isinstance(x, float) and math.isfinite(x) else x


_NUMBER = re.compile(r"[-−+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?")


def differences(committed: Any, computed: Any, at: str = "", floor: float = 0.0) -> list[str]:
    """Where two results differ by more than :data:`RELATIVE`.

    A check that passes a comparison states how far off the run is, which can be a solver's rounding
    and nothing else. It may move by a tenth of what the check allows, and by 1e-6 at most; its
    verdict may not move. A component of the budget may move by 1e-5 of η_B, and a curve by
    :data:`RELATIVE` of its largest value everywhere.
    """
    if isinstance(committed, dict) and isinstance(computed, dict):
        if committed.keys() != computed.keys():
            return [f"{at}: {sorted(committed)} are now {sorted(computed)}"]
        if committed.get("verdict") == "PASS_P":
            floor = min(0.1 * committed["tolerance"], 1e-6)
        elif "term" in committed:
            floor = 1e-5
        return [d for k in committed for d in differences(committed[k], computed[k], f"{at}/{k}", floor)]
    if isinstance(committed, list) and isinstance(computed, list):
        if len(committed) != len(computed):
            return [f"{at}: {len(committed)} entries are now {len(computed)}"]
        if committed and all(isinstance(x, float) for x in committed):
            floor = max(floor, RELATIVE * max(map(abs, committed)))
        return [d for i, (x, y) in enumerate(zip(committed, computed, strict=True))
                for d in differences(x, y, f"{at}/{i}", floor)]
    if isinstance(committed, str) and isinstance(computed, str):
        same = _NUMBER.sub("#", committed) == _NUMBER.sub("#", computed)
    elif isinstance(committed, float) and isinstance(computed, float | int):
        same = abs(committed - computed) <= RELATIVE * max(abs(committed), abs(computed)) + floor
    else:
        same = committed == computed
    return [] if same else [f"{at}: {committed!r} is now {computed!r}"]


def record(name: str) -> dict[str, Any]:
    return json.loads((RUNS / f"{name}.json").read_text(encoding="utf-8"))


def committed(name: str) -> dict[str, Any]:
    """The committed result of a run."""
    return record(name)["result"]


def reproduced(name: str) -> dict[str, Any]:
    """The committed result, after running it again. Raises when the engine gives another one."""
    result = committed(name)
    if found := differences(result, _plain(NAMES[name]())):
        raise AssertionError(
            f"runs/{name}.json is not what the engine gives now. Look at why; if the change is right, run\n"
            f"    uv run --frozen python docs/book/book_runs.py {name}\n" + "\n".join(found[:20]))
    return result


def write(name: str) -> Path:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    changed = git("status", "--porcelain", "--", "backend", "docs/book/book_runs.py", "uv.lock")
    made = {
        "command": f"uv run --frozen python docs/book/book_runs.py {name}",
        "commit": git("rev-parse", "HEAD") + (" with uncommitted changes" if changed else ""),
        "versions": {"python": platform.python_version(),
                     **{p: version(p) for p in ("numpy", "scipy", "mpmath", "ulysses")}},
        "result": _plain(NAMES[name]()),
    }
    text = json.dumps(made, indent=1, ensure_ascii=False)
    # A curve on one line, not one line per number.
    text = re.sub(r"\[[\d\s.,eE+-]+\]", lambda m: re.sub(r"\s+", " ", m[0]), text)
    path = RUNS / f"{name}.json"
    path.write_text(text + "\n", encoding="utf-8")
    return path


# ── What the pages print ──────────────────────────────────────────────


def show(x: Any, digits: int = 3) -> str:
    """A number as the pages print it."""
    if x is None:
        return "not computed"
    if not isinstance(x, float):
        return str(x)
    text = f"{x:.0f}" if 10**digits <= abs(x) < 1e4 else f"{x:.{digits}g}"
    mantissa, _, exponent = text.replace("-", "−", 1 if x < 0 else 0).partition("e")
    return f"{mantissa}×10{str(int(exponent)).translate(_SUPERSCRIPT)}" if exponent else mantissa


_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def greek(text: str) -> str:
    """The labels of ``p108_measure.py``, which prints to a terminal."""
    for word, letter in (("Lambda^2", "Λ²"), ("Lambda", "Λ"), ("delta", "δ"), ("Xi", "Ξ"), ("Gauss-Bonnet", "Gauss–Bonnet")):
        text = text.replace(word, letter)
    return text


def percent(ours: float, paper: float) -> str:
    return f"{round(ours / paper - 1.0, 4) + 0.0:+.2%}".replace("-", "−")


class Html(str):
    """Text that is HTML already."""


def say(*paragraphs: str) -> Any:
    """Sentences, as text and not as the output of a program."""
    from IPython.display import HTML

    return HTML("".join(f"<p>{x if isinstance(x, Html) else html.escape(x)}</p>" for x in paragraphs))


def table(header: Iterable[str], rows: Iterable[Iterable[Any]]) -> Any:
    from IPython.display import HTML

    def cells(tag: str, row: Iterable[Any]) -> str:
        return "".join(f"<{tag}>{x if isinstance(x, Html) else html.escape(show(x))}</{tag}>" for x in row)

    body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
    return HTML(f'<div class="pst-scrollable-table-container"><table class="table"><thead><tr>'
                f"{cells('th', header)}</tr></thead><tbody>{body}</tbody></table></div>")


# Three hues that stay apart for colour-blind readers, and the inks of text and grid.
COLOURS = ("#257de0", "#f47230", "#00b894")
INK, MUTED, GRID = "#191919", "#666666", "#e3e3e3"


def axes(title: str, x: str, y: str, *, height: float = 3.6) -> Any:
    """One plot in the book's style."""
    import matplotlib.pyplot as plt

    plt.rcdefaults()  # importing ULYSSES makes matplotlib ask LaTeX for every label
    _, ax = plt.subplots(figsize=(7.2, height), dpi=150, layout="constrained")
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel(x, color=MUTED)
    ax.set_ylabel(y, color=MUTED)
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[:].set_visible(False)
    return ax


def main() -> None:
    names = sys.argv[1:] or list(NAMES)
    if unknown := set(names) - set(NAMES):
        raise SystemExit(f"no run {sorted(unknown)}; there are {', '.join(NAMES)}")
    RUNS.mkdir(exist_ok=True)
    for name in names:
        print(write(name).relative_to(ROOT), flush=True)


if __name__ == "__main__":
    main()
