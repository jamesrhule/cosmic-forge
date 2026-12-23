# `qcompass-bench`

Leaderboard harness for the QCompass workspace. Iterates every
plugin registered under the `qcompass.domains` entry-point group,
runs each plugin's bundled YAML fixtures through
`prepare → run → validate`, and persists timing + accuracy +
provenance hashes for trend analysis.

## Boundary

This package depends only on `qcompass-core`. It MUST NOT import
from `ucgle_f1` or any `qfull_*` directly — domain discovery flows
through `qcompass_core.registry.list_domains` + `get_simulation`.
Per-domain fixtures are loaded with `importlib.resources` from the
plugin's installed location.

## CLI

```bash
qcompass-bench run                            # all domains
qcompass-bench run --domain chemistry         # one domain
qcompass-bench run --domain chemistry --instance h2
qcompass-bench report --since 7d              # markdown report
qcompass-bench leaderboard                    # every recorded run
```

`run` needs no database. It computes and prints its rows; without
`DATABASE_URL` it then says
`BLOCKED-ON-JAMES:DATABASE_URL: <n> of <n> results not recorded` and exits 0.
`report` and `leaderboard` read recorded runs, so without `DATABASE_URL` they
print the same marker and exit 0. When `DATABASE_URL` is set but cannot be read
as a URL, or the database does not answer or is not migrated, `run` still
prints its rows and all three exit 1 with one line that names the error, never
the URL.

## Leaderboard schema

Supabase Postgres table `public.bench_runs` (P3-01; migration
`supabase/migrations/20261031170000_qcompass_package_stores.sql`). The CLI
and `LeaderboardStore()` connect with `DATABASE_URL`; without it
`LeaderboardStore()` raises `BLOCKED-ON-JAMES:DATABASE_URL`. Workers inject their engine with
`LeaderboardStore(engine)`. Anyone may read the table (RLS); only the
service role writes.

```
bench_runs(
    id                 bigserial PRIMARY KEY,
    domain             text NOT NULL,
    fixture            text NOT NULL,
    package_version    text NOT NULL,
    started_at         timestamptz NOT NULL,
    wall_seconds       double precision NOT NULL,
    classical_energy   double precision,
    quantum_energy     double precision,
    provenance_hash    text NOT NULL,
    ok                 boolean NOT NULL,
    notes              text NOT NULL DEFAULT ''
)
```

## Bench circuits

`qcompass_bench.circuits.bench_circuits()` gives the real-time evolution of three
manifests as Qiskit circuits: `heisenberg-1d`, `otoc-loschmidt` and
`schwinger-1plus1d`, each with observables and their values without Trotter error.
Circuit transforms are measured on them (`scripts/transform_depths.py`). Qiskit comes
with `qcompass-router[transforms]`.

## Audit (`S-bench-1..3`)

| Check | Description |
|---|---|
| S-bench-1 | Catalogue iterates exactly the domains listed by `qcompass_core.registry.list_domains()`. |
| S-bench-2 | Every successful run records a non-empty `classical_reference_hash` (or the documented `"unavailable"` sentinel). |
| S-bench-3 | `qcompass-bench report` renders without exposing secrets (env vars, file paths under `~/`, API tokens). |

## Tests

```bash
uv run --package qcompass-bench pytest -q
```
