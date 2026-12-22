"""A price is called live only if it was read from what the provider published (P2-02, R7).

The document is real: an excerpt of AWS's price list for Amazon Braket, version
20260911124410 (``cassettes/published``).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from qcompass_router import pricing_stub
from qcompass_router.price_lists import SOURCES, NotAPriceList, parse_aws
from qcompass_router.pricing import PricingEngine

if TYPE_CHECKING:
    from sqlalchemy import Engine

LIST = Path(__file__).resolve().parent / "cassettes" / "published" / "aws-braket-20260911124410.json"


@pytest.fixture
def offer() -> dict[str, Any]:
    return dict(json.loads(LIST.read_text(encoding="utf-8")))


class _Client:
    """Answers every address with one document."""

    def __init__(self, document: Any, status: int = 200) -> None:
        self.asked: list[str] = []
        self._document, self.status_code = document, status

    def get(self, url: str) -> _Client:
        self.asked.append(url)
        return self

    @property
    def content(self) -> bytes:
        return json.dumps(self._document).encode()

    def json(self) -> Any:
        return self._document


def _engine(document: Any, tmp_path: Path, **options: Any) -> PricingEngine:
    return PricingEngine(cache_dir=tmp_path / "cache", client_factory=lambda: _Client(document), **options)


# ── what the real document says ────────────────────────────────────────────

# As printed in the file.
AWS = {
    ("braket", "sv1"): 0.075, ("braket", "dm1"): 0.075,  # one minute
    ("braket", "ionq_aria_1"): 0.30 + 100 * 0.03, ("braket", "ionq_forte_1"): 0.30 + 100 * 0.08,
    ("braket", "ionq_forte_enterprise_1"): 0.30 + 100 * 0.08,
    ("braket", "iqm_garnet"): 0.30 + 100 * 0.00145, ("braket", "iqm_emerald"): 0.30 + 100 * 0.0016,
    ("braket", "rigetti_ankaa_3"): 0.30 + 100 * 0.0009,
    ("braket", "rigetti_cepheus_1_108q"): 0.30 + 100 * 0.000425,
    ("braket", "aqt_ibex_q1"): 0.30 + 100 * 0.0235, ("quera", "aquila"): 0.30 + 100 * 0.01,
}


def test_the_real_price_list_gives_amazons_prices(offer: dict[str, Any], tmp_path: Path) -> None:
    engine = _engine(offer, tmp_path)
    engine.refresh_live(["braket", "quera"])
    for (provider, backend), usd in AWS.items():
        cost = engine.estimate(provider, backend, shots=100)
        assert (cost.source, cost.live) == ("live", True), backend
        assert cost.usd == pytest.approx(usd, abs=1e-12), backend
    assert {(e.provider, e.backend) for e in pricing_stub.list_entries()
            if e.provider in SOURCES} == set(AWS), "every backend of the seed is checked"


def test_the_free_hour_is_not_the_price_of_a_simulator(offer: dict[str, Any]) -> None:
    """The file lists 'minutes 0 to 60 at $0' in the family 'Simulator Task' too."""
    free = [p for p in offer["products"].values() if p["attributes"]["usagetype"] == "Global-Simulators-Task"]
    assert free and free[0]["productFamily"] == "Simulator Task"
    rates = parse_aws(offer).rates
    assert {k: dict(v) for k, v in rates.items() if " " not in k} == {
        "SV1": {"per_minute_usd": 0.075}, "DM1": {"per_minute_usd": 0.075}, "TN1": {"per_minute_usd": 0.275}}


def test_every_price_names_its_document(offer: dict[str, Any], tmp_path: Path) -> None:
    prices = parse_aws(offer)
    assert prices.source == "AWS Price List API, AmazonBraket, published 2026-09-11 (version 20260911124410)"
    _engine(offer, tmp_path).refresh_live(["braket"])
    stored = json.loads((tmp_path / "cache" / "braket.json").read_text(encoding="utf-8"))
    assert stored["origin"] == "live"
    for entry in stored["entries"].values():
        assert entry["price_source"] == prices.source
        assert entry["published"] == {"url": SOURCES["braket"].url, "version": "20260911124410"}


# ── nothing else is ever called live ───────────────────────────────────────


@pytest.mark.parametrize("document", [
    {}, [], None, "x", {"per_minute_usd": 0.01, "offerCode": "AmazonBraket"},
    {"formatVersion": "v1.0", "offerCode": "AmazonEC2", "version": "1", "products": {}, "terms": {"OnDemand": {}}},
    {"offerCode": "AmazonBraket", "version": "1", "products": {}, "terms": {"OnDemand": {}}},
    {"offerCode": "AmazonBraket", "version": "1"},
])
def test_a_document_that_is_not_the_price_list_changes_nothing(document: Any, tmp_path: Path) -> None:
    with pytest.raises(NotAPriceList):
        parse_aws(document)
    engine = _engine(document, tmp_path)
    engine.refresh_live(["braket"])
    assert not (tmp_path / "cache" / "braket.json").exists()
    assert engine.estimate("braket", "sv1", shots=1).source == "seed"


def _forte(offer: dict[str, Any], family: str) -> dict[str, Any]:
    (sku,) = (s for s, p in offer["products"].items()
              if p["productFamily"] == family and p["attributes"].get("devicename") == "Forte-1")
    ((dimension,),) = ([*t["priceDimensions"].values()] for t in offer["terms"]["OnDemand"][sku].values())
    return {"sku": sku, "dimension": dimension}


def _edit(**changes: Any) -> Callable[[dict[str, Any]], None]:
    return lambda offer: _forte(offer, "Quantum Task-Shot")["dimension"].update(changes)


def _second_price(offer: dict[str, Any]) -> None:
    sku = _forte(offer, "Quantum Task-Shot")["sku"]
    (term,) = offer["terms"]["OnDemand"][sku].values()
    term["priceDimensions"]["other"] = copy.deepcopy(next(iter(term["priceDimensions"].values())))


def _no_task_fee(offer: dict[str, Any]) -> None:
    del offer["terms"]["OnDemand"][_forte(offer, "Quantum Task")["sku"]]


@pytest.mark.parametrize("change", [
    _edit(pricePerUnit={"USD": "0.0000000000"}), _edit(pricePerUnit={"CNY": "0.5"}),
    _edit(pricePerUnit={"USD": "nan"}), _edit(pricePerUnit={"USD": "-1"}), _edit(pricePerUnit={"USD": "free"}),
    _edit(unit="hours"), _edit(endRange="1000"), _second_price, _no_task_fee,
], ids=["zero", "currency", "nan", "negative", "words", "unit", "tiered", "two prices", "no task fee"])
def test_a_price_that_is_not_understood_stays_the_seeds(
    offer: dict[str, Any], tmp_path: Path, change: Callable[[dict[str, Any]], None],
) -> None:
    """Forte's entry is changed: Forte falls back to the seed and Garnet stays live."""
    change(offer)
    engine = _engine(offer, tmp_path)
    engine.refresh_live(["braket"])
    forte, garnet = (engine.estimate("braket", b, shots=100) for b in ("ionq_forte_1", "iqm_garnet"))
    assert (forte.source, forte.live) == ("seed", False) and forte.usd == pytest.approx(8.3)
    assert garnet.live is True


def test_a_changed_price_is_the_one_quoted(offer: dict[str, Any], tmp_path: Path) -> None:
    _edit(pricePerUnit={"USD": "0.1000000000"})(offer)
    engine = _engine(offer, tmp_path)
    engine.refresh_live(["braket"])
    assert engine.estimate("braket", "ionq_forte_1", shots=100).usd == pytest.approx(0.30 + 100 * 0.10)


@pytest.mark.parametrize("provider", ["ibm", "iqm", "azure", "ionq", "pasqal"])
def test_a_provider_without_a_price_list_is_not_asked(offer: dict[str, Any], tmp_path: Path, provider: str) -> None:
    client = _Client({"per_second_usd": 0.01, "per_shot_usd": 0.01})
    engine = PricingEngine(cache_dir=tmp_path / "cache", client_factory=lambda: client)
    engine.refresh_live([provider])
    assert client.asked == [] and not (tmp_path / "cache" / f"{provider}.json").exists()
    for entry in pricing_stub.list_entries():
        if entry.provider == provider:
            assert engine.estimate(provider, entry.backend, shots=100).source == "seed"


def test_one_document_is_fetched_once(offer: dict[str, Any], tmp_path: Path) -> None:
    client = _Client(offer)
    PricingEngine(cache_dir=tmp_path / "cache", client_factory=lambda: client).refresh_live(["braket", "quera"])
    assert client.asked == [SOURCES["braket"].url]


def test_an_old_live_price_is_the_seeds_again(
    offer: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _engine(offer, tmp_path, ttl_s={"braket": 60})
    engine.refresh_live(["braket"])
    import time

    later = time.time() + 61
    monkeypatch.setattr(time, "time", lambda: later)
    assert engine.estimate("braket", "sv1", shots=1).source == "seed"


# ── what an earlier version may have left in a cache ───────────────────────


@pytest.mark.parametrize("origin", ["live", "seed"])
def test_a_cache_the_old_merge_wrote_is_not_live(tmp_path: Path, origin: str) -> None:
    """It copied ``formatVersion`` and ``offerCode`` into the seed's entries, and called that live."""
    import time

    (tmp_path / "cache").mkdir()
    old = {"provider": "braket", "backend": "sv1", "per_shot_usd": 0.0, "price_source": "AWS",
           "formatVersion": "v1.0", "offerCode": "AmazonBraket"}
    (tmp_path / "cache" / "braket.json").write_text(json.dumps(
        {"recorded_at_epoch": time.time(), "origin": origin, "entries": {"sv1": old}}), encoding="utf-8")
    cost = PricingEngine(cache_dir=tmp_path / "cache").estimate("braket", "sv1", shots=100)
    assert cost.live is False and cost.usd == pytest.approx(0.075)


def test_live_prices_reach_every_worker_through_postgres(offer: dict[str, Any], pg_engine: Engine) -> None:
    PricingEngine(engine=pg_engine, client_factory=lambda: _Client(offer)).refresh_live(["braket"])
    other = PricingEngine(engine=pg_engine)
    other.refresh_live(["braket"])  # without QCOMPASS_PRICING_LIVE it marks the seed, and must not do so here
    cost = other.estimate("braket", "iqm_emerald", shots=1000)
    assert cost.live and cost.usd == pytest.approx(0.30 + 1.6)


# ── what an estimate says about itself ─────────────────────────────────────


@pytest.mark.parametrize(("provider", "backend", "says"), [
    ("ibm", "ibm_kingston", "1 s of processor time per 1024 shots is assumed"),
    ("iqm", "iqm_garnet", "1 credit per 1024 shots is assumed"),
    ("azure", "quantinuum_h2", "5 HQC a circuit is assumed"),
    ("azure", "ionq_aria", "one gate a shot is assumed"),
    ("braket", "sv1", "one minute is assumed, before which the worker stops the job; billed by duration"),
])
def test_an_assumption_is_named(tmp_path: Path, provider: str, backend: str, says: str) -> None:
    cost = PricingEngine(cache_dir=tmp_path).estimate(provider, backend, shots=100)
    assert says in cost.notes
    assert ("no published source" in cost.notes) == (provider != "braket")


def test_a_price_that_was_read_and_computed_needs_no_note(offer: dict[str, Any], tmp_path: Path) -> None:
    engine = _engine(offer, tmp_path)
    engine.refresh_live(["braket"])
    assert engine.estimate("braket", "iqm_garnet", shots=100).notes == ""
