# Changelog

## [0.2.0](https://github.com/jamesrhule/cosmic-forge/compare/qcompass-core-v0.1.0...qcompass-core-v0.2.0) (2026-12-22)


### Features

* **hep+nuclear:** land particle-research surface (PROMPT 5 v2) ([6ef7116](https://github.com/jamesrhule/cosmic-forge/commit/6ef7116ae841bb90e4af013eaa20976e47e80ff0))
* **P0-01:** merge agent branch into main ([3d24b7b](https://github.com/jamesrhule/cosmic-forge/commit/3d24b7b0f0b1061f41797edc126d5e7a527822c3))
* **P3-01:** library-package stores on Postgres — router calibration, pricing cache, free-tier ledger, bench leaderboard ([53af517](https://github.com/jamesrhule/cosmic-forge/commit/53af51778c68acec8476209834b89676fb9140b2))
* **P4-01:** close the endpoint contract — run list, DomainRunResult run detail, /api/qcompass/scans, tenants, literature; admin-only verdict API via verified Supabase session (correction 9); frontend contract test ([4fd1356](https://github.com/jamesrhule/cosmic-forge/commit/4fd135699bdbe8dd79bef3c04d5e6055458a629e))
* **qcompass-core:** protocols, registry, manifest envelope + M11-M14 ([801ca3d](https://github.com/jamesrhule/cosmic-forge/commit/801ca3d806afa5ad6906bd04ba084a6b65b62623))


### Bug Fixes

* **g1-geometry-eval:** a run's geometry and basis are never evaluated by PySCF ([af70867](https://github.com/jamesrhule/cosmic-forge/commit/af70867001c32cf7237853a17baef07a0d2bcde9))
* **g1-geometry-eval:** review points: linear number pattern, trailing comments, a stricter guard ([7d8931c](https://github.com/jamesrhule/cosmic-forge/commit/7d8931cf4e461e6bd096fb900f7b689bc23b1cc7))
* **g1res-unconverged:** an unconverged solver has no energy to report ([343042f](https://github.com/jamesrhule/cosmic-forge/commit/343042f446d393fe24f01dec5dd884486ad3097e))
* **gate-live-2, r2-capabilities-3, g1api-scans-500:** a number says what its kernel left out; no quantum result without a quantum kernel ([3113e66](https://github.com/jamesrhule/cosmic-forge/commit/3113e6654037c8d917b37d4517393cd6b65bcdd1))
* **gate-live-2, r2-capabilities-3, gate-live-4, gate-live-6, r2-capabilities-7, r2-capabilities-16:** real runs reach the UI ([406bf79](https://github.com/jamesrhule/cosmic-forge/commit/406bf790c72d4c131f723a058732b844aa36a50b))
* never let PySCF evaluate a run's geometry text ([182d3fc](https://github.com/jamesrhule/cosmic-forge/commit/182d3fc07b0990ae417ba549a1a2b4504445a4dc))
* **P0-05:** clear dependency review by fixing the dependencies ([ea9c677](https://github.com/jamesrhule/cosmic-forge/commit/ea9c677b1590659423f2ec431f0ae0f1a8cc3314))
* **P0-05:** dev framing, CSP sources, audit-gate canary, setuptools floor, in-range moderates ([5645187](https://github.com/jamesrhule/cosmic-forge/commit/5645187b343fe6c62dc3b28dcbb4ef507a8a9727))
* **P0-05:** drop proprietary qbraid-core and unlicensed classy; carry security floors into published extras ([65d8c8b](https://github.com/jamesrhule/cosmic-forge/commit/65d8c8b37bc41c8c01bd75d34a616a474c2dc523))
* **r2-capabilities-5:** serve the verdict pipeline's report, never the sample ([dbee735](https://github.com/jamesrhule/cosmic-forge/commit/dbee735369ad9fe8c56c818bfb27e8a0b1f458dc))
* **W1-API3:** custom-potential shape (D17), Float caps, bounded submit compile, submit-time refusals, eta_B adiabatic refusal, engine kwargs parity ([0096bae](https://github.com/jamesrhule/cosmic-forge/commit/0096bae18f157507e854fc96ae2a189f3eefbd2e))
