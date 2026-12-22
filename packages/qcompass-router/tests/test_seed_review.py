"""The quarterly review finds what changed, and says what it did not look at (P2-02)."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yaml

from qcompass_router import pricing_stub
from qcompass_router.price_lists import PriceList, parse_aws
from qcompass_router.providers import BraketAdapter, QueraAdapter
from qcompass_router.seed_review import differences, main, report, to_read

LIST = Path(__file__).resolve().parent / "cassettes" / "published" / "aws-braket-20260911124410.json"
WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "pricing-seed-review.yml"
TODAY = date(2026, 12, 22)


@pytest.fixture
def prices() -> PriceList:
    return parse_aws(json.loads(LIST.read_text(encoding="utf-8")))


def test_the_seed_is_amazons_price_list(prices: PriceList) -> None:
    assert differences(prices) == []


def test_every_difference_is_found(prices: PriceList) -> None:
    rates = {k: dict(v) for k, v in prices.rates.items()}
    rates["eu-north-1 IQM Garnet"]["per_shot_usd"] = 0.002
    del rates["SV1"]
    rates["us-east-1 IonQ Tempo-1"] = {"per_task_usd": 0.3, "per_shot_usd": 0.1}
    assert differences(replace(prices, rates=rates)) == [
        "braket/iqm_garnet: per_shot_usd is $0.00145 in the seed and $0.002 in the list",
        "braket/sv1: the list has no price for 'SV1' any more",
        "us-east-1 IonQ Tempo-1: priced in the list and unknown to the seed",
    ]


def test_a_fee_the_seed_lacks_is_a_difference(prices: PriceList, monkeypatch: pytest.MonkeyPatch) -> None:
    """The seed had Aquila without its $0.30 a task, and SV1 at $0, until 2026-12-22."""
    seed = copy.deepcopy(pricing_stub.seed_payload())
    del seed["providers"]["quera_aquila"]["per_task_usd"]
    seed["providers"]["braket_sv1"]["per_minute_usd"] = 0.0
    monkeypatch.setattr(pricing_stub, "_PAYLOAD", seed)
    monkeypatch.setattr(pricing_stub, "_PRICING", None)
    assert differences(prices) == [
        "braket/sv1: per_minute_usd is absent in the seed and $0.075 in the list",
        "quera/aquila: per_task_usd is absent in the seed and $0.3 in the list",
    ]


def test_an_item_is_the_device_its_adapter_sends_to() -> None:
    for adapter in (BraketAdapter, QueraAdapter):
        for backend, arn in adapter.arns.items():
            entry = pricing_stub.lookup(adapter.name, backend)
            assert entry is not None, f"{backend} can be sent to and has no price"
            region, device = arn.split(":")[3], arn.split("/")[1:]
            item = device[2].upper() if device[0] == "amazon" else " ".join([region, *device[1:]])
            if "quantum-simulator" in arn:
                item = arn.rsplit("/", 1)[1].upper()
            assert entry.raw["price_item"].lower() == item.lower()


def test_what_nobody_can_check_by_machine_is_given_to_a_person() -> None:
    listed = {i.backend: i for i in to_read(TODAY)}
    assert {"ibm/ibm_heron", "azure/quantinuum_h2", "iqm/iqm_garnet", "pasqal/fresnel"} <= set(listed)
    assert all(i.reviewed_at is None for i in listed.values())
    assert not any(b.startswith(("braket/", "quera/", "local_")) for b in listed), "read this quarter, or no price"
    assert "ionq/aria" not in listed, "a retired device needs no review"
    later = {i.backend for i in to_read(date(2027, 4, 2))}
    assert "braket/sv1" in later and "braket/rigetti_ankaa_3" not in later, "101 days after 2026-12-22"
    assert "braket/sv1" not in {i.backend for i in to_read(date(2027, 4, 1))}


def test_no_unsourced_price_claims_a_review() -> None:
    for entry in pricing_stub.list_entries():
        if entry.raw.get("price_source"):
            assert date.fromisoformat(entry.raw["reviewed_at"]) and entry.raw["price_item"], entry.key
        else:
            assert entry.raw.get("reviewed_at") is None, entry.key


def test_an_unread_list_is_never_an_agreement(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--check", "--list", str(LIST), "--today", "2027-01-04"]) == 0
    assert "2027 Q1" in (said := capsys.readouterr().out) and "the seed agrees." in said
    wrong = tmp_path / "list.json"
    wrong.write_text("{}", encoding="utf-8")
    for arguments in (["--check"], ["--check", "--list", str(wrong)], ["--check", "--list", str(tmp_path / "none")]):
        assert main(arguments) == 1
        said = capsys.readouterr().out
        assert "Nothing was compared" in said and "agrees" not in said
    assert main(["--list", str(wrong)]) == 0, "without --check it only reports"
    assert "- [ ]" in report(None, TODAY)


def test_the_review_is_a_task_every_quarter() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    ((cron,),) = ([*s.values()] for s in workflow[True]["schedule"])  # YAML reads `on` as true
    minute, hour, day, month, weekday = cron.split()
    assert (month, weekday) == ("1,4,7,10", "*") and minute.isdigit() and hour.isdigit() and day.isdigit()
    assert workflow["permissions"] == {"contents": "read"}
    (job,) = workflow["jobs"].values()
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "python -m qcompass_router.seed_review --fetch" in text and "gh issue create" in text
    assert "secrets." not in text.replace("secrets.GITHUB_TOKEN", ""), "it needs no account"
