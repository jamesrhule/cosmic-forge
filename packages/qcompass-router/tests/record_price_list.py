"""Record an excerpt of AWS's public price list for Amazon Braket.

``python packages/qcompass-router/tests/record_price_list.py [--from FILE]``

The file is public and needs no account. Only what a price depends on is kept: the
quantum tasks, the shots and the simulators, plus one product of every other family,
so that the parser is tested on what it must ignore. Products, terms and header are
as AWS wrote them; the sidecar names the whole file by version and SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qcompass_router import ssl_pin
from qcompass_router.price_lists import AWS_PRICE_LIST_URL

HERE = Path(__file__).resolve().parent / "cassettes" / "published"
PRICED = ("Quantum Task", "Quantum Task-Shot", "Simulator Task")


def excerpt(offer: dict[str, Any]) -> dict[str, Any]:
    kept: dict[str, Any] = {}
    others: set[str] = set()
    for sku, product in sorted(offer["products"].items()):
        family = product["productFamily"]
        if family in PRICED or family not in others:
            kept[sku] = product
            others |= {family} - set(PRICED)
    terms = {sku: term for sku, term in sorted(offer["terms"]["OnDemand"].items()) if sku in kept}
    return {**{k: v for k, v in offer.items() if k not in ("products", "terms", "attributesList")},
            "products": kept, "terms": {"OnDemand": terms}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="file", type=Path, help="a copy of the file, fetched already")
    given = parser.parse_args().file
    if given is not None:
        whole = given.read_bytes()
    else:
        with ssl_pin.client(timeout=60.0) as client:
            whole = client.get(AWS_PRICE_LIST_URL).raise_for_status().content
    offer = json.loads(whole)
    text = json.dumps(excerpt(offer), indent=1, sort_keys=True) + "\n"
    path = HERE / f"aws-braket-{offer['version']}.json"
    path.write_text(text, encoding="utf-8")
    sidecar = {
        "kind": "published", "synthetic": False, "provider": "braket", "target": "price list",
        "source": AWS_PRICE_LIST_URL, "version": offer["version"], "published": offer["publicationDate"],
        "recorded_on": datetime.now(UTC).date().isoformat(),
        "whole_file_sha256": hashlib.sha256(whole).hexdigest(), "whole_file_bytes": len(whole),
        "products_kept": len(json.loads(text)["products"]), "products_in_the_file": len(offer["products"]),
        "note": "An excerpt of the public AWS Price List file for Amazon Braket, read without an account. "
                "Entries are unchanged; the other products were left out (tests/record_price_list.py).",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    path.with_name(path.name + ".meta.json").write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
