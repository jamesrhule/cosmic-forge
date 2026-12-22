"""The line that tells a report a pipeline wrote from one a person wrote.

``qcompass-bench verdict run`` ends its YAML with the SHA-256 of everything
above it, and the compute API serves only such a file as the verdict (R7,
R18). The seal is a checksum, not a signature: it shows that nobody typed or
edited the file, not who ran the pipeline. Whoever can write to the report
directory can also run the pipeline there.
"""

from __future__ import annotations

import hashlib
import re
from typing import Literal

_SEAL = re.compile(r"^pipeline_seal: sha256:([0-9a-f]{64})\n\Z", re.MULTILINE)


def seal(body: str) -> str:
    """``body`` (ending in a line break) with its seal as the last line."""
    return f"{body}pipeline_seal: sha256:{hashlib.sha256(body.encode('utf-8')).hexdigest()}\n"


def seal_state(text: str) -> Literal["sealed", "broken", "none"]:
    """``broken``: there is a seal, but the text above it is not what was sealed."""
    found = _SEAL.search(text)
    if found is None:
        return "broken" if re.search(r"^pipeline_seal:", text, re.MULTILINE) else "none"
    return "sealed" if seal(text[: found.start()]) == text else "broken"


__all__ = ["seal", "seal_state"]
