# GPL runners

QCompass distributes only permissive and weak-copyleft code (PLAN R11). A GPL tool we use anyway runs in
its own process, from its own environment, and exchanges JSON with QCompass. Nothing in this directory is in
a package, an extra, the root lock or an image. This is the only pattern for it (R20).

| Runner        | Strong-copyleft package                                                                                             | Used by                                                                                                 |
| ------------- | ------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `block2`      | block2 (GPL-3.0-only)                                                                                               | `qcompass_core.Block2Adapter`: DMRG for molecules. Its x86-64 wheel also needs Intel MKL (proprietary). |
| `gw`          | CosmoGW (GPL); healpy, which PTAfast and GWBird need                                                                | `tables.py` writes the detector table M6 computes with and CosmoGW's reference for P1-06's test         |
| `pytransport` | PyTransport 3.0 (GPL-3.0-or-later source files)                                                                     | `ucgle_f1.m2_scalar.trajectory.solve_trajectory_pytransport`. Needs `g++`                               |
| `healpy`      | healpy (GPL-2.0-only)                                                                                               | The example                                                                                             |
| `cobaya`      | Py-BOBYQA (GPL-3.0-or-later), required by Cobaya (LGPL-3.0-or-later)                                                | `ucgle_f1.m7_infer.inference`, the second sampler of P1-09's posterior                                  |
| `dvc`         | pygit2 (GPL-2.0-only with a linking exception) and grandalf (GPL-2.0-only or EPL-1.0), required by DVC (Apache-2.0) | `backend/posterior/README.md`. A command line, not a JSON tool: `run.py` takes DVC's own arguments      |

## Use one

```sh
uv sync --frozen --project gpl-runners/healpy
export QCOMPASS_GPL_RUNNERS_DIR="$PWD/gpl-runners"
```

```python
from qcompass_core.gpl_runner import Fallback, GplTool, run_gpl_tool

HEALPY = GplTool("healpy", {"healpy": "1.20.1"})
answer = run_gpl_tool(HEALPY, "pixel_centres", {"nside": 8}, timeout=60)
answer.output, answer.computed_by  # {...}, "healpy 1.20.1 (separate process)"
```

- **Versions.** The runner reports the installed versions before it computes anything. Another version than the
  caller names is an error.
- **Time.** After `timeout` seconds the tool and every process it started are killed, and the call is an error.
  When the process that called it dies, they are killed too.
- **Missing tool.** Without `QCOMPASS_GPL_RUNNERS_DIR`, or without the runner's environment, `fallback` answers. Its
  label is in `computed_by`, which goes wherever the output is shown (R7). Without a fallback the call raises
  `GplToolMissing`. A tool that is installed but fails is always an error, never a fallback.
- **Isolation.** The tool gets an empty temporary directory as its home and no secret from the environment.
- **Callbacks.** A tool that needs a value only QCompass can compute (a sampler and its likelihood) calls
  `runner_io.call("name", …)`; the client passes `callbacks={"name": function}`.

The hosted product never has a runner. A result it shows is computed from a table that a runner produced and that
is committed with the tool's version and the command, or by the fallback.

## Add one

1. Create `gpl-runners/<name>/` with a `pyproject.toml` like `healpy/pyproject.toml`: exact versions, `package = false`,
   and the strong-copyleft distributions under `[tool.qcompass-runner]`. Read the licence in the source headers, not
   only in the metadata.
2. Run `uv lock --project gpl-runners/<name>` and commit `uv.lock`.
3. Write `run.py` with plain functions and `serve({...}, packages=[...])`. It must not import QCompass.
4. Write `test_<name>_runner.py`, which compares an answer with something known independently. The CI job `gpl runners`
   runs it; nothing in it may skip.
5. Add each strong-copyleft package to `allow-dependencies-licenses` in `.github/workflows/ci.yml`, or the dependency
   review refuses the lock. `backend/tests/test_gpl_boundary.py` fails if such a package reaches anything we distribute.
