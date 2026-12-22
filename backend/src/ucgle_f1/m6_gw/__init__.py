"""M6 — Gravitational waves today, and what could see them (P1-06).

* ``primordial.py``: the chiral tensor modes on M2's trajectory: P_T(k) and χ(k) at the
  end of inflation. M4 also uses it, for its V4 cross-check.
* ``sgwb.py``: h²Ω_gw(f) and χ(f) today, with the expansion history of
  ``m1_background/reheating.py``.
* ``detectors.py``: signal-to-noise ratios for LISA, Taiji, ground networks and a
  pulsar timing array, and the pulsar-timing overlap.
* ``cmb.py``: the tensor CMB spectra, TB and EB included, with CAMB (``ucgle_f1[cosmo]``).

CosmoGW, GWBird and PTAfast are GPL or need a GPL package, so nothing here imports them.
``gpl-runners/gw`` runs them as a separate process; ``data/detectors.json`` is what it
computed (docs/qcompass/optional-backends.md).
"""

from __future__ import annotations

from .sgwb import SGWBResult, compute_sgwb

__all__ = ["SGWBResult", "compute_sgwb"]
