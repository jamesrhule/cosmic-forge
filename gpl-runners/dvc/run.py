"""DVC's command line in its own process (it requires pygit2 and grandalf, both GPL).

    uv run --frozen gpl-runners/dvc/.venv/bin/python gpl-runners/dvc/run.py repro

The arguments are DVC's own. What this adds:

* no telemetry, no update check, and no configuration but the repository's, so that the machine's
  other DVC settings do not decide where data goes;
* the remote ``store``, the private bucket ``dvc-store`` of the Supabase project in
  ``SUPABASE_URL``, with ``SUPABASE_SERVICE_ROLE_KEY``. Supabase takes an ``sb_secret_`` key on
  ``apikey`` and a legacy one, which is a JWT, on ``Authorization``; DVC sends one header. The key
  is in a file only this user can read, for as long as the command runs, and out of the
  environment of the stages DVC starts.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

STORE = """\
['remote "store"']
    url = {url}/storage/v1/object/dvc-store
    auth = custom
    custom_auth_header = {header}
    password = {value}
    verify = true
"""


def main(arguments: list[str]) -> int:
    url = os.environ.pop("SUPABASE_URL", "").rstrip("/")
    key = os.environ.pop("SUPABASE_SERVICE_ROLE_KEY", "")
    if {"store", "-rstore", "--remote=store"} & set(arguments) and not (url and key):
        missing = "SUPABASE_SERVICE_ROLE_KEY" if url else "SUPABASE_URL"
        print(f"BLOCKED-ON-JAMES:{missing} (the DVC remote 'store')", file=sys.stderr)
        return 3
    with tempfile.TemporaryDirectory(prefix="qcompass-dvc-") as home:
        if url and key:
            config = Path(home) / "config"
            config.touch(mode=0o600)
            header, value = ("Authorization", f"Bearer {key}") if key.startswith("eyJ") else ("apikey", key)
            config.write_text(STORE.format(url=url, header=header, value=value), encoding="utf-8")
        os.environ |= {
            "DVC_NO_ANALYTICS": "1",
            "DVC_GLOBAL_CONFIG_DIR": home,
            "DVC_SYSTEM_CONFIG_DIR": str(Path(home) / "system"),
            "DVC_SITE_CACHE_DIR": str(Path(home) / "cache"),
        }
        import sqltrie.serialized
        from dvc.cli import main as dvc

        # Without orjson (pyproject.toml says why) sqltrie 0.12.0 calls json.load on a string.
        sqltrie.serialized.json_loads = json.loads
        return dvc(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
