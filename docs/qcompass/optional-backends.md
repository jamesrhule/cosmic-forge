# Optional backends that are not installed by an extra

The code imports every optional backend lazily and runs without it. Some backends are not extras of
the workspace packages, for one of the reasons below.

## GPL code: no extra installs it (PLAN R11)

QCompass packages, the SDK, the images and the web bundle contain only permissive or weak-copyleft code.
GPL/AGPL tools may run only as separate processes. The backends below are GPL themselves or hard-require a
GPL package, so no QCompass extra installs them and no QCompass image ships them. Each gets a
separate-process runner; where the table names a ticket, that ticket delivers it. They all work the same
way: `qcompass_core.gpl_runner` starts a tool from its own locked environment under `gpl-runners/` in
the repository, whose README explains how to install and add one.

The gravitational-wave tools, PyTransport, Cobaya and DVC have their runners (`gpl-runners/gw`,
`gpl-runners/pytransport`, `gpl-runners/cobaya`, `gpl-runners/dvc`), and the engine imports none of them.
Until the other runners land, their adapters keep their soft imports (PLAN R2). If you install one of those
packages into your own environment yourself, the adapter imports it into your own Python process. QCompass
does not distribute that combination.

| Backend                                                                      | GPL code (licence, checked on its repository and PyPI page)                                                                                                                     | Soft import today                                                                                                                                                                                                                                      | Separate-process runner                                                          | Fallback today                                                                                    |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| block2 / pyblock2 (DMRG)                                                     | block2 (GPL-3.0-only)                                                                                                                                                           | `import pyblock2` in `qcompass_core.Block2Adapter`, the `qfull_chem.classical` DMRG path and `qfull_nuc.classical`                                                                                                                                     | P2-06 (M13 runner; P2-10 uses it for nuclear)                                    | `ClassicalReferenceError` naming P2-06; FCI and CCSD(T) via PySCF, nuclear ED up to 8 sites       |
| netket (NQS)                                                                 | igraph (GPL-2.0, python-igraph), a hard requirement of netket (netket itself is Apache-2.0)                                                                                     | none: no adapter imports netket (the S-amo-4 audit test `importorskip`s it, so a copy you install yourself is imported there); `qfull_amo.classical` and `qfull_cm.classical` raise `ClassicalReferenceError` above their exact-diagonalisation limits | P2-11 (AMO; the same runner serves condmat)                                      | exact diagonalisation up to 14 sites (AMO) and 12 sites (OTOC)                                    |
| Cobaya (inference)                                                           | py-bobyqa (GPL-3.0-or-later), a hard requirement of Cobaya (Cobaya itself is LGPL-3.0-or-later, and asks that results published with it go to arXiv no later than to a journal) | none                                                                                                                                                                                                                                                   | `gpl-runners/cobaya`, used by `ucgle_f1.m7_infer.inference` (`backend="cobaya"`) | `GplToolMissing`; `backend="bilby"` (bilby + dynesty, `ucgle_f1[infer]`) answers the same request |
| DVC (large outputs of the posterior)                                         | pygit2 (GPL-2.0-only with a linking exception) and grandalf (GPL-2.0-only or EPL-1.0), hard requirements of DVC (DVC itself is Apache-2.0)                                      | none                                                                                                                                                                                                                                                   | `gpl-runners/dvc`; the command is in `backend/posterior/README.md`               | `ucgle-f1 posterior` writes the same files without DVC                                            |
| CosmoGW (LISA and Taiji sensitivity, redshift reference)                     | CosmoGW itself (GPL: its licence file is version 2, its README and PyPI classifier say version 3)                                                                               | none                                                                                                                                                                                                                                                   | `gpl-runners/gw`                                                                 | the committed table `m6_gw/data/detectors.json`, computed by the runner                           |
| GWBird (ground networks, pulsar positions; git only, pinned by commit)       | healpy (GPL-2.0-only), imported by GWBird's `skymap`; GWBird itself is MIT                                                                                                      | none                                                                                                                                                                                                                                                   | `gpl-runners/gw`                                                                 | the same table                                                                                    |
| PTAfast (pulsar-timing overlap)                                              | healpy (GPL-2.0-only), imported by PTAfast's `correlated_noises`; PTAfast itself is MIT                                                                                         | none                                                                                                                                                                                                                                                   | `gpl-runners/gw`                                                                 | the same table                                                                                    |
| PyTransport 3.0 (one- and two-field backgrounds; git only, pinned by commit) | 12 of its own source files carry GPL-3.0-or-later notices; its metadata says MIT and its licence file is empty                                                                  | none                                                                                                                                                                                                                                                   | `gpl-runners/pytransport`                                                        | `solve_trajectory` (one field)                                                                    |

## Other licences R11 does not allow

| Package        | Licence (checked on its PyPI release and repository)                                                                                                                                                                   | Was pulled by                                                                                         | What happens now                                                                                                                                                                                                                                                    |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| qbraid-core    | "qBraid Commercial Software License" (the wheel's `LICENSE`; PyPI says Proprietary): for authorised qBraid customers only, personal, academic and educational use, no commercial use, no distribution of modifications | `qfull-amo[bloqade_digital]` → bloqade-circuit's `qbraid` extra → `qbraid` (Apache-2.0) → qbraid-core | The `qbraid` extra is left out. Only the qBraid target in `bloqade.qbraid` needs it: the target takes a `QbraidProvider` from the `qbraid` package. QCompass never uses that target. If you hold a qBraid licence, install `qbraid` yourself and pass its provider. |
| classy (CLASS) | LGPL-3.0-or-later since 3.4.5.0 (`COPYING.LESSER` in the PyPI release of 2026-12-05); the releases checked before it had no licence                                                                                    | `ucgle_f1[cosmo]`                                                                                     | Not in `[cosmo]` and not imported. The licence now allows it; it has no Linux wheel, and CAMB gives the tensor spectra PLAN asks for.                                                                                                                               |

CAMB's code is LGPL-3.0-or-later (weak copyleft) and its documentation GFDL-1.3. Its `LICENCE.txt` adds three
conditions: publications using its results go to arXiv no later than to a journal, confirmed bugs are reported,
and the licence and notices appear on all copies. It also says portions are based on E. Bertschinger's COSMICS
package and points to "the LICENSE file of the COSMICS distribution for restrictions on the modification and
distribution of this software". The COSMICS LICENSE (1995, M.I.T.; read from a GitHub copy of the distribution,
because the original MIT site is offline or unreachable from the build sandbox) grants use, copying, modification
and distribution "for any purpose and without fee or royalty", on condition that its copyright notice and
disclaimer appear on all copies, including modifications for internal use, and that M.I.T.'s name is not used in
advertising. CAMB is in `ucgle_f1[cosmo]` and in the images, unmodified: `ucgle_f1.m6_gw.cmb` computes the
tensor CMB spectra with it. `NOTICE` at the repository root has the conditions and the notices and is copied
into the images. Whoever publishes results from the `cmb` spectra follows the arXiv condition.

`qfull-amo[bloqade_digital]` lists the `bloqade` meta-package's components without bloqade-circuit's `vis` and
`qbraid` extras:

- `vis` adds matplotlib and tqdm (the only libraries `bloqade.visual` imports, so they are listed directly),
  the `ffmpeg` PyPI package (never imported; animation export calls the ffmpeg binary through matplotlib) and
  PyQt5 (GPL-3.0, a Qt interactive backend for matplotlib).
- `qbraid` adds qbraid-core (see above).

`import bloqade` and every bloqade module, `bloqade.qbraid` included, import as before: `bloqade.qbraid`
imports `qbraid` only for type checking, and no other bloqade-circuit module imports `bloqade.qbraid` (wheel and
isolated environment checked). Only the Qt interactive window is not installed, and submitting through the qBraid
target needs a `qbraid` provider you install yourself.

## Servers reached over the network

The `vllm` agent provider (`ucgle_f1.m8_agent.models.local_vllm`) is an HTTP client of a vLLM
OpenAI-compatible server at `$VLLM_URL` (default `http://localhost:8000/v1`) and never imports `vllm`.
Run the server in its own environment or container, at vLLM 0.32.0 or later: every earlier release carries
high or critical advisories (for example GHSA-94f4-hr76-p5j6, GHSA-6757-hggm-hp2w). `ucgle_f1[vllm]` is
kept, empty, so existing install commands still work.
