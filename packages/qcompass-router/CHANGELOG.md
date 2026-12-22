# Changelog

## [0.2.0](https://github.com/jamesrhule/cosmic-forge/compare/qcompass-router-v0.1.0...qcompass-router-v0.2.0) (2026-12-22)


### Features

* **gravity+statmech+ft:** land 8th-domain set + FT estimator (PROMPT 9 v2) ([f5d4bd1](https://github.com/jamesrhule/cosmic-forge/commit/f5d4bd17c82c46bcca482a80563d8e41d7a9bfa1))
* **P0-01:** merge agent branch into main ([3d24b7b](https://github.com/jamesrhule/cosmic-forge/commit/3d24b7b0f0b1061f41797edc126d5e7a527822c3))
* **P0-02:** merge router branch history ([4b68d9b](https://github.com/jamesrhule/cosmic-forge/commit/4b68d9b9ceeb345c685dc929863c1a39d38269db))
* **P0-02:** unify qcompass-router across the 6A and 6B lineages ([45daef2](https://github.com/jamesrhule/cosmic-forge/commit/45daef2af031af248c4f2a888f21cf9801bf4018))
* **P3-01:** library-package stores on Postgres — router calibration, pricing cache, free-tier ledger, bench leaderboard ([53af517](https://github.com/jamesrhule/cosmic-forge/commit/53af51778c68acec8476209834b89676fb9140b2))
* **prompt10:** land auth + observability + verdict + release scaffolding (PROMPT 10 v2) ([f3cdb50](https://github.com/jamesrhule/cosmic-forge/commit/f3cdb502f00855155a0dcd9e0815a43e56736bc5))
* **qcompass-router:** calibration + transforms + audit (PROMPT 6B) ([15cce16](https://github.com/jamesrhule/cosmic-forge/commit/15cce162b70036a122c422376f4b4b5afea39fd8))
* **qcompass-router:** provider-adapter layer + routing skeleton (PROMPT 6A) ([65bb9ce](https://github.com/jamesrhule/cosmic-forge/commit/65bb9cef3f2d590d71c6b1eb05d6a8bc83984fc4))
* **router:** land PricingEngine + v2 calibration devices (PROMPT 6 v2) ([d18e5a9](https://github.com/jamesrhule/cosmic-forge/commit/d18e5a988d66343da6b92d7847b2a970ba268861))
* **viz:** land cosmic_forge_viz + per-domain panels (PROMPT 7 v2) ([1d4f474](https://github.com/jamesrhule/cosmic-forge/commit/1d4f4747abaa974ba84fd76bfc8f3dbfefe4a793))


### Bug Fixes

* **P0-02,P0-05:** full 6B kwarg passthrough for transforms (incl. aqc_tensor); absolute robots/sitemap from the Worker; /login crawlable ([f90fd90](https://github.com/jamesrhule/cosmic-forge/commit/f90fd90a5b698549b698768e8ff05efd48c15e4f))
* **P0-02:** restore 6A/6B APIs found by the Gate 0 review (budgets, Router pricing/seed_path, apply_transforms export, viz CLI forms, transform kwargs) ([56951b8](https://github.com/jamesrhule/cosmic-forge/commit/56951b895e2c1202b4771b16fb77332724c88f9a))
* **P0-05:** clear dependency review by fixing the dependencies ([ea9c677](https://github.com/jamesrhule/cosmic-forge/commit/ea9c677b1590659423f2ec431f0ae0f1a8cc3314))
* **P0-05:** drop proprietary qbraid-core and unlicensed classy; carry security floors into published extras ([65d8c8b](https://github.com/jamesrhule/cosmic-forge/commit/65d8c8b37bc41c8c01bd75d34a616a474c2dc523))
