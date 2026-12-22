"""Record the replica cassettes again: ``python tests/providers/record_replicas.py [NAME …]``.

Run it from the providers' environment after an SDK upgrade or a change to an
adapter's requests. It starts ``replica.py`` on fixed ports, sends each job of
``jobs.py`` (or the named ones) through its adapter, and writes the cassettes with their
sidecars.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any

if __package__ in (None, ""):  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.providers import tapes
from tests.providers.jobs import (
    BILLS,
    JOBS,
    SERVICE,
    Job,
    ask,
    finish,
    follow_to_the_bill,
    token,
)
from tests.providers.test_bills import Priced


def _about(job: Job) -> dict[str, Any]:
    return {
        "provider": job.adapter.name, "target": job.backend, "shots": job.shots,
        "packages": tapes.versions(*job.packages), "recorded_on": tapes.today(),
        "note": "SYNTHETIC. Our adapter and the provider's SDK against replica.py, a "
                "loopback stand-in with a seeded simulator. Not a provider's answer.",
    }


def main(wanted: list[str]) -> None:
    warnings.simplefilter("ignore")
    os.environ |= {"QCOMPASS_FREE_PLAN_PROVIDERS": "iqm", "QCOMPASS_MAX_LIVE_SPEND_USD": "1000"}
    server = Path(__file__).with_name("replica.py")
    ports = ["--port", str(tapes.REPLICA_PORT), "--s3-port", str(tapes.REPLICA_S3_PORT)]
    process = subprocess.Popen(
        [sys.executable, "-W", "ignore", str(server), *ports], stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True,
    )
    try:
        assert process.stdout is not None
        os.environ |= json.loads(process.stdout.readline())
        for name, job in JOBS.items():
            if wanted and name not in wanted:
                continue
            with tapes.record("replica", name, secrets={}, about=_about(job)) as found:
                handle = job.adapter().submit(
                    job.program, job.shots, job.backend, client_token=token(name),
                )
                reader = job.adapter()  # as another process would read it back
                states = finish(reader, handle)
                result = reader.result(handle)
                found["job_id"] = handle.job_id
            print(name, states, result.counts or result.probabilities)
        base = os.environ["QCOMPASS_PROVIDER_REPLICA_URL"]
        for name, billed in BILLS.items():
            if wanted and name not in wanted:
                continue
            service = SERVICE.get(billed.job.adapter.name, billed.job.adapter.name)
            ask(base, "/_replica/next", {"provider": service, "bill": billed.bill})
            about = _about(billed.job)
            about["note"] += " The amounts in it are invented: no job was ever billed."
            with tapes.record("replica", name, secrets={}, about=about) as found:
                handle, bills = follow_to_the_bill(name, guard=Priced())
                found["job_id"] = handle.job_id
            print(name, *bills, sep="\n   ")
    finally:
        process.terminate()
        process.wait(timeout=30)


if __name__ == "__main__":
    main(sys.argv[1:])
