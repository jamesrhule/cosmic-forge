# Changelog

## [0.2.0](https://github.com/jamesrhule/cosmic-forge/compare/qfull-chemistry-v0.1.0...qfull-chemistry-v0.2.0) (2026-12-22)


### Features

* **gravity+statmech+ft:** land 8th-domain set + FT estimator (PROMPT 9 v2) ([f5d4bd1](https://github.com/jamesrhule/cosmic-forge/commit/f5d4bd17c82c46bcca482a80563d8e41d7a9bfa1))
* **P0-01:** merge agent branch into main ([3d24b7b](https://github.com/jamesrhule/cosmic-forge/commit/3d24b7b0f0b1061f41797edc126d5e7a527822c3))
* **qfull-chemistry:** chemistry domain plugin (Phase 1) ([6f0725d](https://github.com/jamesrhule/cosmic-forge/commit/6f0725dc10ce25d5b5369eb76fb10ad0c1a72c10))


### Bug Fixes

* **g1-geometry-eval:** a run's geometry and basis are never evaluated by PySCF ([af70867](https://github.com/jamesrhule/cosmic-forge/commit/af70867001c32cf7237853a17baef07a0d2bcde9))
* **g1-geometry-eval:** review points: linear number pattern, trailing comments, a stricter guard ([7d8931c](https://github.com/jamesrhule/cosmic-forge/commit/7d8931cf4e461e6bd096fb900f7b689bc23b1cc7))
* **g1res-unconverged:** an unconverged solver has no energy to report ([343042f](https://github.com/jamesrhule/cosmic-forge/commit/343042f446d393fe24f01dec5dd884486ad3097e))
* **gate-live-2, r2-capabilities-3, g1api-scans-500:** a number says what its kernel left out; no quantum result without a quantum kernel ([3113e66](https://github.com/jamesrhule/cosmic-forge/commit/3113e6654037c8d917b37d4517393cd6b65bcdd1))
* never let PySCF evaluate a run's geometry text ([182d3fc](https://github.com/jamesrhule/cosmic-forge/commit/182d3fc07b0990ae417ba549a1a2b4504445a4dc))
* **P0-05:** clear dependency review by fixing the dependencies ([ea9c677](https://github.com/jamesrhule/cosmic-forge/commit/ea9c677b1590659423f2ec431f0ae0f1a8cc3314))
* **P0-05:** dev framing, CSP sources, audit-gate canary, setuptools floor, in-range moderates ([5645187](https://github.com/jamesrhule/cosmic-forge/commit/5645187b343fe6c62dc3b28dcbb4ef507a8a9727))
* **P0-05:** drop proprietary qbraid-core and unlicensed classy; carry security floors into published extras ([65d8c8b](https://github.com/jamesrhule/cosmic-forge/commit/65d8c8b37bc41c8c01bd75d34a616a474c2dc523))
* **W1 R4-FEOPS:** every qfull-* package builds a wheel; CI runs publish-pypi's build step for real ([9210c95](https://github.com/jamesrhule/cosmic-forge/commit/9210c955470c1f3dd42523b43ea0c3a308153297))
