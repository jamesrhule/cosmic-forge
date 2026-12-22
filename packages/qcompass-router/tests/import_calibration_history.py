"""Make the recorded calibration history of four IBM devices from its published source.

``uv run --with duckdb python packages/qcompass-router/tests/import_calibration_history.py
--parquet FILE [--ibm-snapshot props_kingston.json]``

The source is a public dataset (CC-BY-4.0): somebody reads IBM's ``backend.properties()``
every half hour and publishes each value with the time IBM gives for it. FILE is
``data/train-00000-of-00001.parquet`` of :data:`REVISION`; its hash is checked.

For every day this puts together what IBM's API reported at 05:11 UTC, the time our own
job reads it, and passes it through the parser our job uses
(``calibration_sources.from_ibm``). Written into ``cassettes/upstream``:

- ``ibm-heron-daily-2026.csv``: the medians of every device and day;
- ``ibm-kingston-2026-08.csv``: every value behind them for nine days of one device.

**One unit is corrected.** Until 2026-05-07 the dataset has T1 and T2 in seconds and
calls them microseconds: such values are below 0.001, all others above 0.5. With
``--ibm-snapshot`` the correction is checked against a snapshot of ibm_kingston that IBM
itself published (qiskit-ibm-runtime, Apache-2.0): every value has to be the same.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from qcompass_router.calibration_sources import from_ibm

HERE = Path(__file__).resolve().parent / "cassettes" / "upstream"
DATASET = "https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift"
REVISION = "91e201f4fa4f80a7e15ac0aef693b23ab0d73343"
FILE = "data/train-00000-of-00001.parquet"
SHA256 = "9fe5a9fbdcce691f22e3317a8dfaa67c5dbc7360d5b90b5e9288149053e30597"
READ_AT = timedelta(hours=5, minutes=11)
WINDOW = ("ibm_kingston", date(2026, 8, 10), date(2026, 8, 18))
FIGURES = ("T1", "T2", "readout_error", "cz_gate_error")
DAILY = ("device", "read_at", "two_q_error", "two_q_gates", "two_q_failed", "readout_error", "t1_us", "t2_us")

# (IBM's time for the value, when it was noticed, figure, qubit, other qubit or -1, value)
Event = tuple[datetime, datetime, str, int, int, float]
Values = dict[tuple[str, int, int], tuple[float, datetime]]


def events(parquet: Path) -> dict[str, list[Event]]:
    """Per device, in the order of IBM's own time for them, whenever they were noticed."""
    import duckdb

    db = duckdb.connect()
    db.execute("set timezone = 'UTC'")
    rows = db.execute(
        "select backend, calibrated_time, observed_time, property, qubit_a, coalesce(qubit_b, -1)::int, "
        "case when property in ('T1', 'T2') and value < 0.01 then value * 1e6 else value end "
        "from read_parquet(?) where property in ('T1', 'T2', 'readout_error', 'cz_gate_error') "
        "order by backend, calibrated_time, observed_time", [str(parquet)]).fetchall()
    found: dict[str, list[Event]] = {}
    for device, *event in rows:
        found.setdefault(device, []).append((*event,))
    return found


def states(history: list[Event], times: Iterator[datetime]) -> Iterator[tuple[datetime, Values]]:
    """What the device's properties were at each of ``times``."""
    now: Values = {}
    i = 0
    for at in times:
        while i < len(history) and history[i][0] <= at:
            calibrated, _, figure, a, b, value = history[i]
            now[(figure, a, b)] = (value, calibrated)
            i += 1
        yield at, dict(now)


def properties(values: Values) -> dict[str, Any]:
    """``values`` as IBM's BackendProperties."""
    qubits: dict[int, list[dict[str, Any]]] = {}
    gates = []
    for (figure, a, b), (value, when) in sorted(values.items()):
        item = {"date": when, "name": figure, "unit": "us" if figure in ("T1", "T2") else "", "value": value}
        if figure == "cz_gate_error":
            gates.append({"gate": "cz", "qubits": [a, b], "name": f"cz{a}_{b}",
                          "parameters": [{**item, "name": "gate_error"}]})
        else:
            qubits.setdefault(a, []).append(item)
    return {"backend_name": "", "last_update_date": max(w for _, w in values.values()),
            "qubits": [qubits[q] for q in sorted(qubits)], "gates": gates, "general": []}


def check(history: list[Event], snapshot: Path) -> str:
    """Compare with IBM's own snapshot, value by value."""
    ibm = json.loads(snapshot.read_text(encoding="utf-8"))
    at = datetime.fromisoformat(ibm["last_update_date"]).astimezone(UTC)
    ((_, ours),) = states(history, iter([at]))
    theirs = {(i["name"], q, -1): i["value"] for q, items in enumerate(ibm["qubits"])
              for i in items if i["name"] in FIGURES}
    theirs |= {("cz_gate_error", *g["qubits"]): g["parameters"][0]["value"]
               for g in ibm["gates"] if g["gate"] == "cz"}
    wrong = [k for k, v in theirs.items() if k not in ours or abs(ours[k][0] - v) > 1e-9 * abs(v)]
    assert not wrong, f"{len(wrong)} of {len(theirs)} values differ from IBM's: {wrong[:5]}"
    return (f"all {len(theirs)} values of {ibm['backend_name']} at {at.isoformat()} equal IBM's own "
            f"{snapshot.name} (qiskit-ibm-runtime 0.53.0)")


def _write(path: Path, header: tuple[str, ...], rows: list[list[Any]], about: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerows([header, *rows])
    label = {
        "kind": "upstream", "synthetic": False, "provider": "ibm", "recorded_on": "2026-12-22",
        "recorded_by": "phanerozoic (Hugging Face)", "source": DATASET, "commit": REVISION, "path": FILE,
        "whole_file_sha256": SHA256, "licence": "CC-BY-4.0",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **about,
    }
    path.with_name(path.name + ".meta.json").write_text(
        json.dumps(label, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(path.name, len(rows), "rows,", path.stat().st_size, "bytes")


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.10g}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, required=True)
    parser.add_argument("--ibm-snapshot", type=Path)
    given = parser.parse_args()
    digest = hashlib.sha256(given.parquet.read_bytes()).hexdigest()
    assert digest == SHA256, f"not the pinned file: {digest}"
    history = events(given.parquet)
    checked = check(history["ibm_kingston"], given.ibm_snapshot) if given.ibm_snapshot else "not checked"
    print(checked)

    daily: list[list[Any]] = []
    window: dict[tuple[str, int, int], dict[date, float]] = {}
    days: list[datetime] = []
    for device, of_device in history.items():
        first, last = min(e[1] for e in of_device), max(e[1] for e in of_device)
        morning = datetime(first.year, first.month, first.day, tzinfo=UTC) + timedelta(days=1) + READ_AT
        times = (morning + timedelta(days=n) for n in range((last - morning).days + 1))
        for at, values in states(of_device, times):
            c = from_ibm(properties(values), backend=device, at=at)
            daily.append([device, at.isoformat(), _number(c.two_q_error), c.two_q_gates, c.two_q_failed,
                          _number(c.readout_error), _number(c.t1_us), _number(c.t2_us)])
            if device == WINDOW[0] and WINDOW[1] <= at.date() <= WINDOW[2]:
                days.append(at)
                for key, (value, _) in values.items():
                    window.setdefault(key, {})[at.date()] = value
    made = ("Put together by tests/import_calibration_history.py: what IBM's API reported at 05:11 UTC on "
            "each day. T1 and T2 of before 2026-05-08 were in seconds under the unit us and are converted. ")
    _write(HERE / "ibm-heron-daily-2026.csv", DAILY, daily, {
        "target": ", ".join(history), "checked": checked, "changed": "yes, see note",
        "note": made + "Medians over the device's qubits and couplers, by our own parser."})
    _write(HERE / "ibm-kingston-2026-08.csv", ("figure", "qubit_a", "qubit_b", *(d.isoformat() for d in days)),
           [[f, a, "" if b < 0 else b, *(repr(row[d.date()]) if d.date() in row else "" for d in days)]
            for (f, a, b), row in sorted(window.items())],
           {"target": WINDOW[0], "checked": checked, "changed": "yes, see note",
            "note": made + "Every value of nine days."})


if __name__ == "__main__":
    main()
