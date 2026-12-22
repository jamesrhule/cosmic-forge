# g1-geometry-eval: a run's geometry is never evaluated (2026-12-22)

- **Before** (`c849377`): a geometry with `__import__('pathlib').Path(<marker>).touch()` as a coordinate, given to `compute_reference`, created the marker file. `pytest -q` of the two new test files with the old sources: 14 failed, 26 passed, exit 1.
- **After**: `uv run --frozen pytest -q packages/qfull-chemistry/tests/test_geometry_text.py packages/qcompass-core/tests/test_molecule.py --import-mode=importlib`: 40 passed, exit 0. The same payload is refused with "geometry: every coordinate, distance and angle must be a plain number".
- **Through the product**: `backend/tests/test_request_text_is_not_code.py` submits the payload to the API and runs the job. Old sources: 2 failed. New: 2 passed, exit 0; the run fails with the reason and shows no energy.
- **Is anything else like it?** Every free-text field of the nine plugin schemas was listed (`manifest_schema()`), and each followed: chemistry's `geometry` and `basis` were the only ones that reached an evaluator or a file. `fcidump_path` is stored and never opened; cosmology's `customPython` goes through its allow-list parser; the rest are labels and notes.
- **Exposure**: no deployed service runs this code. The deploy run on `c849377` skipped every step and named the missing secrets.
- Known limit: PySCF looks for a file with the basis set's name in the worker's working directory first. The name can hold no `/` and no `.`, and a tenant cannot place a file there.
- Python 3.12.13, PySCF 2.14.0.
