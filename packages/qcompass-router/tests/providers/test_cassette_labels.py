"""Every recording says what it is, and a replica can never pass for a provider (R7).

These run in every environment: they read the files only.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import yaml

from .tapes import CASSETTES, NotClean, check_clean, scrub

REPO = Path(__file__).resolve().parents[4]
LOOPBACK = {"127.0.0.1", "localhost"}
RUN_URL = re.compile(r"https://github\.com/jamesrhule/cosmic-forge/actions/runs/\d+")


def _recordings() -> list[Path]:
    return sorted(p for p in CASSETTES.rglob("*")
                  if p.is_file() and not p.name.endswith(".meta.json")
                  and not p.name.startswith(("README", "LICENSE")))


def problems(path: Path) -> list[str]:
    """What is wrong with the label of one recording."""
    kind = path.parent.name
    sidecar = path.with_name(path.name + ".meta.json")
    if not sidecar.is_file():
        return ["no sidecar"]
    label: dict[str, Any] = json.loads(sidecar.read_text(encoding="utf-8"))
    found = []
    if label.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest():
        found.append("the sidecar is for another file")
    if label.get("kind") != kind or label.get("synthetic") is not (kind == "replica"):
        found.append(f"labelled {label.get('kind')}, synthetic={label.get('synthetic')}")
    if not all(label.get(k) for k in ("provider", "target", "note", "recorded_on")):
        found.append("provider, target, note or date missing")
    hosts = _hosts(path)
    if kind == "replica" and (not hosts or not hosts <= LOOPBACK):
        found.append(f"a replica that talks to {sorted(hosts - LOOPBACK) or 'nobody'}")
    if kind != "replica" and hosts & LOOPBACK:
        found.append("a loopback address in a provider's recording")
    if kind == "live" and not (RUN_URL.fullmatch(str(label.get("run_url")))
                               and re.fullmatch("[0-9a-f]{40}", str(label.get("commit")))
                               and label.get("job_id") and label.get("packages")):
        found.append("a live recording without its run, commit, job id or SDK versions")
    if kind == "upstream" and not all(
        label.get(k) for k in ("recorded_by", "source", "commit", "licence", "path")
    ):
        found.append("an upstream recording without its source")
    if kind == "published":
        if not (str(label.get("source")).startswith("https://") and label.get("published")
                and re.fullmatch("[0-9a-f]{64}", str(label.get("whole_file_sha256")))):
            found.append("a published document without its address, date or the hash of the whole file")
        if label.get("version") != json.loads(path.read_text(encoding="utf-8")).get("version"):
            found.append("a published document of another version than its label")
    return found


def _hosts(path: Path) -> set[str]:
    if path.suffix != ".yaml":
        return set()
    tape = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {str(urlsplit(i["request"]["uri"]).hostname) for i in tape["interactions"]}


@pytest.mark.parametrize("path", _recordings(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_recording_is_labelled_for_what_it_is(path: Path) -> None:
    assert problems(path) == []


def test_there_is_a_replica_for_every_provider_and_target() -> None:
    names = {p.stem for p in _recordings() if p.parent.name == "replica"}
    assert {n for n in names if not n.startswith("bill-")} == {
        "ibm", "braket", "azure-ionq", "azure-quantinuum", "ionq", "iqm", "quera", "pasqal"}
    assert {n for n in names if n.startswith("bill-")} == {
        "bill-ionq-more", "bill-ionq-less", "bill-azure-dollars", "bill-azure-euros", "bill-ibm",
        "bill-braket-simulator", "bill-quera-cancelled"}


def test_an_invented_bill_says_that_it_is() -> None:
    for path in (p for p in _recordings() if p.name.startswith("bill-")):
        label = json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))
        assert path.parent.name == "replica" and label["synthetic"] is True
        assert "The amounts in it are invented: no job was ever billed." in label["note"]


def test_a_price_list_of_another_version_is_noticed(tmp_path: Path) -> None:
    (source,) = (p for p in _recordings() if p.parent.name == "published")
    folder = tmp_path / "published"
    folder.mkdir()
    path = folder / source.name
    path.write_bytes(source.read_bytes())
    label = json.loads(source.with_name(source.name + ".meta.json").read_text(encoding="utf-8"))
    sidecar = path.with_name(path.name + ".meta.json")
    sidecar.write_text(json.dumps(label), encoding="utf-8")
    assert problems(path) == []
    sidecar.write_text(json.dumps({**label, "version": "1", "whole_file_sha256": None}), encoding="utf-8")
    assert len(problems(path)) == 2


def _copy(tmp_path: Path, folder_name: str, **changes: Any) -> Path:
    source = CASSETTES / "replica" / "ionq.yaml"
    folder = tmp_path / folder_name
    folder.mkdir()
    path = folder / "ionq.yaml"
    path.write_bytes(source.read_bytes())
    label = json.loads(source.with_name("ionq.yaml.meta.json").read_text(encoding="utf-8"))
    path.with_name("ionq.yaml.meta.json").write_text(json.dumps({**label, **changes}), encoding="utf-8")
    return path


def test_a_replica_cannot_be_relabelled(tmp_path: Path) -> None:
    """The check itself, on what it is for (LESSONS: a gate must be seen to fail)."""
    live = {"kind": "live", "synthetic": False, "commit": "a" * 40,
            "run_url": "https://github.com/jamesrhule/cosmic-forge/actions/runs/1"}
    assert problems(_copy(tmp_path, "live", **live)) == ["a loopback address in a provider's recording"]
    unlabelled = _copy(tmp_path, "replica", synthetic=False)
    assert problems(unlabelled) == ["labelled replica, synthetic=False"]
    unlabelled.write_text(unlabelled.read_text(encoding="utf-8").replace("127.0.0.1", "api.ionq.co"),
                          encoding="utf-8")
    assert "the sidecar is for another file" in problems(unlabelled)
    assert "a replica that talks to ['api.ionq.co']" in problems(unlabelled)


def test_notice_names_what_was_vendored() -> None:
    notice = (REPO / "NOTICE").read_text(encoding="utf-8")
    for path in (p for p in _recordings() if p.parent.name == "upstream"):
        label = json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))
        assert path.name in notice and label["commit"] in notice and label["licence"] in notice


# ── cleaning a live recording ──────────────────────────────────────────────


def test_scrubbing_removes_a_secret_in_every_form_it_is_sent_in() -> None:
    secret = "p@ss/word+" + "0123456789"
    text = f"{secret} p%40ss%2Fword%2B0123456789 cEBzcy93b3JkKzAxMjM0NTY3ODk="
    clean = scrub(text, {secret: "gone"})
    assert "0123456789" not in clean and "cEBz" not in clean
    with pytest.raises(NotClean):
        check_clean(text, (secret,))
    check_clean(clean, (secret,))


@pytest.mark.parametrize(("text", "gone"), [
    ('{"access_token": "abc.def.ghi", "expires_in": 1}', "abc.def.ghi"),
    ("https://s.blob.core.windows.net/job-1?sv=2024&sp=r&sig=a%2Bb%3D", "a%2Bb%3D"),
    ("https://b.s3.amazonaws.com/k?X-Amz-Credential=ID%2F20261222&X-Amz-Signature=beef", "beef"),
    ("arn:aws:braket:us-east-1:123456789012:quantum-task/1", "123456789012"),
    ("amazon-braket-us-east-1-123456789012", "123456789012"),
    ("<Account>123456789012</Account><Arn>arn:aws:iam::123456789012:user/x</Arn>", "123456789012"),
    ('{"submitter_id": "64b03577072d", "user_id": "u-1"}', "64b03577072d"),
    ("crn:v1:bluemix:public:quantum-computing:us-east:a/" + "0" * 32 + ":" + "1" * 8 + "-1111-1111-1111-"
     + "1" * 12 + "::", "a/0000"),
    ("name=Ada, ada@example.org", "ada@example.org"),
    ('{"clientToken": "' + "-".join(["0" * 8, "1111", "4111", "8111", "2" * 12]) + '"}', "1111-4111"),
])
def test_scrubbing_knows_the_ids_and_tokens_providers_answer_with(text: str, gone: str) -> None:
    assert gone not in scrub(text, {})
