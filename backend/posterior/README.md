# The posterior over V2's three numbers (P1-09)

`summary.json` is the result and is in git. The samples behind it (`samples/bilby.csv` and
`samples/cobaya.csv`, one row per sample) are DVC's. What the numbers mean is in
`docs/book/posterior.md`; the settings, the data and their sources are in
`../configs/posterior_v2.yaml`.

η_B is not in the likelihood. The engine refuses it on this configuration, and `summary.json`
records the reason it gave when the posterior was sampled (`eta_B_term`).

## Run it

Cobaya and DVC need GPL packages, so each has an environment of its own (`gpl-runners/README.md`).
From the repository's root:

```sh
uv sync --frozen --all-packages --group dev --extra qcompass --extra infer
uv sync --frozen --project gpl-runners/cobaya
uv sync --frozen --project gpl-runners/dvc
export QCOMPASS_GPL_RUNNERS_DIR="$PWD/gpl-runners"
dvc() { uv run --frozen --no-sync gpl-runners/dvc/.venv/bin/python gpl-runners/dvc/run.py "$@"; }

dvc repro backend/posterior/dvc.yaml          # samples again if a dependency changed
dvc repro --force backend/posterior/dvc.yaml  # samples again
```

It takes about a minute and a half of processor time. Equal seeds give equal files on one machine
and one lock. Another processor may round differently, and then the chains differ as those of two
seeds do. Without DVC: `ucgle-f1 posterior configs/posterior_v2.yaml --out <directory>`, with
`--only bilby` where Cobaya's runner is not installed and `--seed` for another seed.

## Where the samples are stored

| Remote  | Where                                                        | Used by                                                                                       |
| ------- | ------------------------------------------------------------ | --------------------------------------------------------------------------------------------- |
| `local` | `.dvc-local/` in the checkout; the default                   | CI (job `gpl runners`) and one machine                                                        |
| `store` | the private bucket `dvc-store` of the environment's Supabase | `dvc push -r store`, `dvc pull -r store`, with `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` |

A lost remote is made again: `dvc repro --force`, then `dvc push`. Where another processor gives
other files, commit the new `dvc.lock` and `summary.json` with them.

Without the two variables, `store` ends with `BLOCKED-ON-JAMES:<name>` and exit code 3, and
everything else works. The images hold no DVC and no Cobaya (PLAN R11), so this is a step for a
checkout, not for a service.

`dvc.lock` records which files the committed `summary.json` came from. When a later change to one
of them does not move the numbers, the lock is behind and nothing is wrong. The test
`gpl-runners/dvc/test_dvc_runner.py` samples again in every CI run and compares.
