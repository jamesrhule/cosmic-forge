# UCGLE-F1 Workbench (`cosmic-forge`)

Typed, fixture-backed UI for a gravitational-leptogenesis simulator
together with its Python physics + agent backend. This repository is
also the home of the **QCompass** multi-package research workspace
(see §0 below); UCGLE-F1 is the reference implementation, semver-pinned
at `1.0.0` (tag `ucglef1-v1.0.0`).

- `src/` — the TanStack React frontend (fixture-backed until
  `FEATURES.liveBackend` is flipped).
- `backend/` — Python package `ucgle_f1` (M1–M8). See
  [`backend/README.md`](backend/README.md). The agent
  orchestrator is served by `ucgle-f1-agent` and exposes
  the `/mcp/tools/*`, `/v1/chat`, and `/api/*` surface
  that the frontend consumes.
- `packages/` — sibling QCompass packages (`qcompass-core`,
  `qfull-*`). Members are managed by uv workspace.
- `packages/ts/` — TypeScript SDKs, members of the root bun workspace.

## 0. QCompass workspace

This repo is a multi-package monorepo wrapping a stable UCGLE-F1
reference implementation. The workspace layout is:

```
/                         — uv workspace root + bun workspace root
├── pyproject.toml        — [tool.uv.workspace] members
├── package.json          — bun workspace (`workspaces`: packages/ts/*); one lockfile, bun.lock
├── Taskfile.yml          — install / test / serve / verify-freeze / ci
├── .pre-commit-config.yaml — git hooks; `uvx pre-commit@4.7.0 install` (pre-commit runs as a uv tool, pinned)
├── backend/              — UCGLE-F1 reference (FROZEN at v1.0.0)
├── packages/
│   ├── qcompass-core/    — protocols, registry, manifest envelope
│   ├── qcompass-router/  — algorithm router
│   ├── qcompass-bench/   — leaderboard harness
│   ├── qfull-chemistry/  — quantum chemistry
│   ├── qfull-condmat/    — condensed matter
│   ├── qfull-hep/        — high-energy phenomenology
│   ├── qfull-nuclear/    — ab-initio nuclear
│   ├── qfull-amo/        — atomic, molecular, optical
│   ├── qfull-gravity/    — gravitational waves + leptogenesis
│   ├── qfull-statmech/   — statistical mechanics
│   └── ts/qcompass-frontend-sdk/ — typed TS client
└── apps/                 — reserved for new UIs (bun workspace members)
```

### Freeze contract

`backend/src/ucgle_f1/`, `backend/audit/`, `src/`, `public/fixtures/`,
`supabase/`, `.lovable/`, and `wrangler.jsonc` are held byte-stable
under tag `ucglef1-v1.0.0`. Drift is detected by
`.github/workflows/ucglef1-drift-alarm.yml`, which compares
`dirhash backend/audit` against `backend/audit/golden.lock` on every
PR. Mutating `golden.lock` requires the **`physics-reviewed`** PR
label.

`task verify-freeze` prints `freeze intact` when the audit hash matches.

### Common workflows

```bash
task install          # uv sync --all-packages + bun install --frozen-lockfile
task verify-freeze    # check the UCGLE-F1 freeze contract
task test-ucglef1     # backend unit suite (no slow tests)
task audit-ucglef1    # S1–S15 + A1–A6 audit
task ci               # everything above + lint + test-frontend
```

### Where new code lives

New simulation domains land in `packages/qfull-*`. Cross-domain
plumbing (provenance envelopes, manifest schemas, backend routing,
classical reference adapters) lives in `packages/qcompass-core` and
must NOT import from `ucgle_f1` or any `qfull-*` sibling — coupling
flows through `qcompass-core` protocols only.

## 1. Running the shell

```bash
bun install --frozen-lockfile
bun run dev
```

No environment variables are required. `VITE_API_URL` is read in
`src/config/features.ts` but ignored while `FEATURES.liveBackend === false`.

## 2. Handoff to Claude Code

The frontend treats the service layer as the single integration point.
Each function below has a JSDoc comment in code that names the intended
backend endpoint. Below is a checklist mirror.

### 2.1 Service functions → backend endpoints

| Function                  | File                        | Intended backend                                              |
| ------------------------- | --------------------------- | ------------------------------------------------------------- |
| `getBenchmarks()`         | `src/services/simulator.ts` | `GET /api/benchmarks`                                         |
| `getRun(id)`              | `src/services/simulator.ts` | `GET /api/runs/{id}`                                          |
| `listRuns()`              | `src/services/simulator.ts` | `GET /api/runs`                                               |
| `startRun(config)`        | `src/services/simulator.ts` | `POST /api/runs` (body: `RunConfig` → `{ runId }`)            |
| `streamRun(runId)`        | `src/services/simulator.ts` | `SSE GET /api/runs/{runId}/stream` (or `WS /ws/runs/{runId}`) |
| `getAuditReport(runId)`   | `src/services/simulator.ts` | `GET /api/runs/{runId}/audit`                                 |
| `getScan(scanId)`         | `src/services/simulator.ts` | `GET /api/scans/{scanId}`                                     |
| `sendMessage(...)`        | `src/services/assistant.ts` | `WS /ws/assistant` (or SSE `POST /api/assistant/messages`)    |
| `listModels()`            | `src/services/assistant.ts` | `GET /api/models`                                             |
| `installModel(modelId)`   | `src/services/assistant.ts` | `SSE POST /api/models/{modelId}/install`                      |
| `uninstallModel(modelId)` | `src/services/assistant.ts` | `DELETE /api/models/{modelId}`                                |
| `getModelStatus(modelId)` | `src/services/assistant.ts` | `GET /api/models/{modelId}/status`                            |
| `listArtifacts(runId)`    | `src/services/artifacts.ts` | `GET /api/runs/{runId}/artifacts`                             |
| `downloadArtifact(ref)`   | `src/services/artifacts.ts` | `GET /api/runs/{runId}/artifacts/{name}`                      |

All functions throw `ServiceError` with a typed `.code`
(`NOT_FOUND` · `INVALID_INPUT` · `UPSTREAM_FAILURE` · `STREAM_ABORTED` ·
`NOT_IMPLEMENTED`).

### 2.2 Feature flags (`src/config/features.ts`)

| Flag                                 | Purpose                                                       |
| ------------------------------------ | ------------------------------------------------------------- |
| `FEATURES.liveBackend`               | Switch fetch from `/public/fixtures` to `API_BASE_URL`.       |
| `FEATURES.liveAssistantToolDispatch` | Wire assistant tool-call `Apply` buttons to real app actions. |
| `FEATURES.liveModelManagement`       | Enable real local-model install / uninstall.                  |

### 2.3 Assistant tool names (`ToolName`)

`load_run · compare_runs · start_run · open_benchmark · summarize_audit ·
suggest_parameters · export_report · cite_paper · plot_overlay`

Each has a fixture transcript at
`public/fixtures/chat/transcripts/<tool>.jsonl`. The UI renders
`<ToolCallCard>` with collapsible arguments, collapsible result, and an
`Apply` button — wire the button to dispatch the named tool.

### 2.4 Fixture files

```
public/fixtures/
├─ benchmarks.json                    BenchmarkIndex
├─ models.json                        ModelDescriptor[]
├─ runs/
│  ├─ kawai-kim-natural.json          RunResult computed by the engine (natural inflation)
│  ├─ starobinsky-standard.json       RunResult computed by the engine
│  ├─ gb-off-control.json             RunResult computed by the engine (decoupling check)
│  └─ failing-run.json                RunResult (status: failed; synthetic)
├─ scans/xi-theta-64x64.json          ScanResult
├─ formulas/F1-F7.json                Equation-gallery data
├─ events/
│  ├─ run-kawai-kim.jsonl             RunEvent stream
│  └─ install-llama-8b.jsonl          InstallEvent stream
├─ chat/transcripts/<tool>.jsonl      AssistantEvent streams (one per ToolName)
├─ visualizations/<run>.zarr.zip      Timeline of an engine run: the Zarr v3 store the worker bakes
├─ visualizations/<demo>.json         VisualizationTimeline (synthetic)
├─ visualizations/index.json          One line per timeline, for the /visualizer cards
└─ artifacts/                         Sample download blobs
```

The three F1 runs, their timelines, artifacts and event stream are engine output:
`scripts/gen_cosmology_fixtures.py` runs M1 to M6 and writes them, and
`backend/tests/viz/test_cosmology_fixtures.py` runs it again and compares. Their η_B
is the engine's refusal with its reason. Every other file that carries a result says
`"synthetic": true`, and the views label it (R7).
`src/lib/__tests__/syntheticFixtures.test.ts` reads all of them and fails on a number
or verdict that is neither.

To replace fixtures with real data: swap files in place — schemas in
`src/types/domain.ts` are the contract.

### 2.5 Stub validators to replace with physics

| File                            | Replace with                                                             |
| ------------------------------- | ------------------------------------------------------------------------ |
| `src/lib/validity.ts`           | Real CMB / reheating / unitarity checks for `RunConfig`.                 |
| `src/lib/potentialValidator.ts` | AST whitelist + differentiability check for the custom Python potential. |

## 3. Implementation status

This first pass delivers the foundation — types, services, fixtures,
design system, and shared display components. The full three-view layout
(Configurator, Control, Research) and chat drawer are scaffolded as the
homepage demo and remain to be split into dedicated routes in
`src/routes/`. All seams the backend needs are already in place.

## 4. QA

- Manual chart-resize checklist: [`docs/qa/chart-resizing.md`](docs/qa/chart-resizing.md).
- All-in-one harness: open [`/qa`](/qa) — three tabs reproduce the Configurator/Control/Research layouts with the dev overlay auto-enabled, plus a Checklist tab whose ticks persist to `localStorage`.
- Enable the per-chart size HUD manually with `localStorage.setItem("ucgle.devOverlay", "1")` (or append `?devOverlay=1` once); see `src/config/dev-overlay.ts`.

## 5. Stack

TanStack Start (Vite + React 18 + TS strict, file-based routes under
`src/routes/`) · Tailwind v4 + shadcn/ui · TanStack Query · Zustand ·
react-hook-form + zod · KaTeX · Recharts · CodeMirror 6
(`@uiw/react-codemirror` + `@codemirror/lang-python`) · lucide-react ·
react-markdown + remark-gfm + rehype-katex.

## Multi-domain handoff (QCompass)

Scaffolding for the QCompass multi-domain extension is in place. With all
new feature flags `false` (the default), the UI is byte-identical to the
UCGLE-F1-only build. Flip flags to enable.

### Feature flags (`src/config/features.ts`)

`qcompassMultiDomain`, `qcompassChemistry`, `qcompassCondmat`, `qcompassAmo`,
`qcompassHep`, `qcompassNuclear`, `qcompassGravity`, `qcompassStatmech`,
`qcompassAuth`, `qcompassObservability`. All default `false`; each maps to a
`VITE_QCOMPASS_*` env var (`true`/`1` enables).

### Service surface (`src/services/qcompass/`)

Every function carries a JSDoc `@endpoint` annotation — that line is the
backend contract.

| Module              | Endpoints                                                                                   |
| ------------------- | ------------------------------------------------------------------------------------------- |
| `manifestSchema.ts` | `GET /api/qcompass/domains/{domain}/schema`                                                 |
| `runs.ts`           | `GET/POST /api/qcompass/domains/{domain}/runs[/{id}]`, `SSE …/stream`                       |
| `visualizer.ts`     | `GET …/visualization`, `WS /ws/qcompass/domains/{domain}/runs/{id}/visualization` (msgpack) |
| `scans.ts`          | `GET/POST /api/qcompass/scans[/{id}]`                                                       |
| `literature.ts`     | `GET /api/qcompass/literature/{lattice-qcd,nuclear}` (fixture today)                        |
| `verdict.ts`        | `GET /api/qcompass/verdict` (fixture today)                                                 |
| `auth.ts`           | `GET /api/qcompass/tenants`                                                                 |
| `http.ts`           | `apiFetch` wrapper, injects `Authorization` + `X-QCompass-Tenant` when `qcompassAuth` is on |

### Fixtures (`public/fixtures/`)

Per-domain: `chemistry/`, `condmat/`, `amo/`, `hep/`, `nuclear/`, `gravity/`,
`statmech/` — each with `manifest-schema.json` + `runs/*.json`.
HEP runs carry `particle_obs` (chiral_condensate, string_tension,
anomaly_density). Nuclear runs carry `model_domain` + `particle_obs`.
`gravity/runs/learned-syk.json` carries `is_learned_hamiltonian: true` and a
non-empty `provenance_warning` (the gravity guard refuses to render
otherwise — see `src/lib/results/gravityGuard.ts`). Each run has the numbers and
the problem in the API's shape (`energies`, `quantities`,
`payload.result.instance.problem`) and a synthetic timeline in
`visualizations/<run>.json`; `cosmic-forge-viz run-fixtures public/fixtures`
writes those.

Cross-cutting: `literature/{lattice-qcd,nuclear}-references.json`,
`benchmarks/particle-suite.json`, `verdict/sample-verdict.{yaml,md,yaml.json}`,
`auth/tenants.json`.

### Components the backend will wire

- `src/components/ProvenancePanel.tsx`, `ProvenanceWarningBanner.tsx`,
  `ModelDomainBadge.tsx`
- `src/components/results/DomainResult.tsx` (dispatcher) and one Result per
  domain in `results/<domain>/`, on the shared `ValuesCard`, `ProblemCard` and
  `schematics`; the molecule (`results/chemistry/Molecule3D.tsx`) is drawn by
  3Dmol, loaded in the browser only
- `src/components/research/domain-runs-table.tsx`
- `src/components/research/particle-suite.tsx`
- `src/components/LiteratureCompareSheet.tsx`
- `src/components/configurator/QcompassManifestForm.tsx` (rjsf)
- `src/components/domain-shell.tsx`
- `src/components/auth/{qcompass-auth-strip,TokenInput,TenantPicker}.tsx`,
  `src/store/auth.ts`

### Routes added

`src/routes/domains/$domain/{configurator,runs,runs.$id,research,visualizer,visualizer.$id}.tsx`,
`src/routes/admin.verdict.tsx`. All gated via `resolveDomain()` which 404s
when the domain is missing or its flag is off. Cosmology routes
(`/`, `/visualizer*`) are untouched.

### Deferred (depth pass)

- Real auth, real telemetry, mobile layouts.

See `docs/frontend/qcompass-gap-audit.md` for the full audit.
