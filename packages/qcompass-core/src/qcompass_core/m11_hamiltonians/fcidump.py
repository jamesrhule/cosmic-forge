"""FCIDUMP reader and writer (Knowles-Handy 1989 format).

A header (NORB, NELEC, MS2, ORBSYM, ISYM), then one integral on each line as
``value  i  j  k  l``, with orbitals counted from 1. Every M13 adapter solves
an :class:`FCIDUMP`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict, Field

from ..errors import HamiltonianFormatError

Array = npt.NDArray[np.float64]


class FCIDUMP(BaseModel):
    """Parsed FCIDUMP one- and two-electron integrals."""

    model_config = ConfigDict(extra="forbid")

    norb: int = Field(ge=1)
    nelec: int = Field(ge=0)
    ms2: int  # 2*S_z (signed)
    orbsym: list[int] = Field(default_factory=list)
    isym: int = 1
    integrals: list[tuple[float, int, int, int, int]] = Field(default_factory=list)
    nuclear_repulsion: float = 0.0

    @classmethod
    def from_arrays(cls, one: Array, two: Array, constant: float, electrons: tuple[int, int]) -> FCIDUMP:
        """``h_pq``, ``(pq|rs)`` of real orbitals, the constant, and the electrons with spin up and down."""
        n = one.shape[0]
        pairs = [(p, q) for p in range(n) for q in range(p + 1)]
        integrals = [
            (float(two[p, q, r, s]), p + 1, q + 1, r + 1, s + 1)
            for i, (p, q) in enumerate(pairs) for r, s in pairs[: i + 1] if two[p, q, r, s]
        ]
        integrals += [(float(one[p, q]), p + 1, q + 1, 0, 0) for p, q in pairs if one[p, q]]
        up, down = electrons
        return cls(
            norb=n, nelec=up + down, ms2=up - down, integrals=integrals, nuclear_repulsion=float(constant),
        )

    def arrays(self) -> tuple[Array, Array]:
        """``h_pq`` and ``(pq|rs)`` in full, from the eight-fold unique integrals."""
        n = self.norb
        one: Array = np.zeros((n, n))
        two: Array = np.zeros((n, n, n, n))
        for value, *indices in self.integrals:
            i, j, k, l_ = (x - 1 for x in indices)
            if max(i, j, k, l_) >= n:
                msg = f"An integral refers to orbital {max(indices)}; the header says there are {n}."
                raise HamiltonianFormatError(msg)
            if k < 0 and l_ < 0:
                if j < 0:
                    continue  # an orbital energy, which some programs write
                one[i, j] = one[j, i] = value
            elif min(i, j, k, l_) < 0:
                raise HamiltonianFormatError(f"An integral has the indices {indices}; orbitals count from 1.")
            else:
                for p, q in ((i, j), (j, i)):
                    for r, s in ((k, l_), (l_, k)):
                        two[p, q, r, s] = two[r, s, p, q] = value
        return one, two


_HEADER_END = re.compile(r"&END|/", re.IGNORECASE)
# A value runs to the next "NAME=": ORBSYM is a list with commas in it.
_HEADER_KV = re.compile(r"(\w+)\s*=\s*([^=]*?)[\s,]*(?=\w+\s*=|$)")


def read_fcidump(path: str | Path) -> FCIDUMP:
    """Parse an FCIDUMP file from disk.

    Raises :class:`HamiltonianFormatError` if the header is malformed
    or required fields are missing.
    """
    text = Path(path).read_text()
    return _parse(text.splitlines())


def _parse(lines: Iterable[str]) -> FCIDUMP:
    iterator = iter(lines)
    header_chunks: list[str] = []
    for raw in iterator:
        # Some variants omit the &FCI marker; the header ends with &END or /.
        text, *end = _HEADER_END.split(raw, maxsplit=1)
        header_chunks.append(re.sub("&FCI", "", text, flags=re.IGNORECASE).strip())
        if end:
            break

    header_text = ",".join(header_chunks)
    fields = {m.group(1).upper(): m.group(2).strip() for m in _HEADER_KV.finditer(header_text)}
    try:
        norb = int(fields["NORB"])
        nelec = int(fields["NELEC"])
        ms2 = int(fields.get("MS2", "0"))
        orbsym = [int(x) for x in re.split(r"[\s,]+", fields.get("ORBSYM", "")) if x]
        isym = int(fields.get("ISYM", 1))
    except (KeyError, ValueError) as exc:
        msg = f"FCIDUMP header is missing required fields or has bad ones (got {fields!r})."
        raise HamiltonianFormatError(msg) from exc

    integrals: list[tuple[float, int, int, int, int]] = []
    nuclear = 0.0
    for raw in iterator:
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 5:
            msg = f"Expected 'value i j k l', got {line!r}."
            raise HamiltonianFormatError(msg)
        try:
            value = float(parts[0])
            i, j, k, l_idx = (int(parts[n]) for n in range(1, 5))
        except ValueError as exc:
            msg = f"Bad integral line: {line!r}"
            raise HamiltonianFormatError(msg) from exc
        if (i, j, k, l_idx) == (0, 0, 0, 0):
            nuclear = value
        else:
            integrals.append((value, i, j, k, l_idx))

    return FCIDUMP(
        norb=norb,
        nelec=nelec,
        ms2=ms2,
        orbsym=orbsym,
        isym=isym,
        integrals=integrals,
        nuclear_repulsion=nuclear,
    )


def write_fcidump(h: FCIDUMP, path: str | Path) -> None:
    """Write ``h`` so that :func:`read_fcidump` gives back the same numbers, bit for bit.

    Without symmetries every orbital gets 1, the label of none.
    """
    symmetries = ",".join(str(x) for x in h.orbsym or [1] * h.norb)
    lines = [
        f" &FCI NORB={h.norb},NELEC={h.nelec},MS2={h.ms2},",
        f"  ORBSYM={symmetries},",
        f"  ISYM={h.isym},",
        " &END",
        *(f"{value!r} {i} {j} {k} {l_}" for value, i, j, k, l_ in h.integrals),
        f"{h.nuclear_repulsion!r} 0 0 0 0",
    ]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# The name of the function that refused to write (PLAN P2-06); it stays for its callers.
write_fcidump_stub = write_fcidump
