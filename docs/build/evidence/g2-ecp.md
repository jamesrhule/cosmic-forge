# g2-ecp: a basis set without core functions gets its core potential, or is refused (2026-12-22)

- **Before** (`main` @ `182d3fc` and earlier): HI at 1.609 Å with `def2-svp` ran as 54 electrons in valence functions and was shown as valid at -1996.90 Ha (RHF). With the potential that belongs to the set (28 core electrons of I), PySCF gives -297.231531663 Ha.
- **Light elements too**: carbon and oxygen with `ccecp-cc-pvdz` or `bfd-vtz` had the same fault, and PySCF knows no potential under those names. They are refused with the reason.
- **How a missing potential is seen.** One electron at a bare nucleus has the energy -Z²/2. The s functions of a set for all electrons reach at least 0.92 of it; sets made for a core potential reach 0.8 at most. Measured over all 316 sets PySCF 2.14.0 ships, for H, C, O, Si, Ti, Fe, Br, I and Au (1835 pairs); the limit is 0.9. Three relativistic families for gold (`ano`, `ano-rcc`, `cc-p(wc)vtz-dk`: 0.68 to 0.70) are refused as well, which is right for the non-relativistic methods used here.
- **On the page**: "The basis set's core potential stands for the 28 core electrons of I: this energy cannot be compared with one for all electrons."
- `uv run --frozen pytest -q packages/qfull-chemistry/tests/test_core_potentials.py --import-mode=importlib`: before 6 failed, 18 passed, exit 1; after 24 passed, exit 0. Eighteen of them show that all-electron sets are left alone.
- `packages/qfull-chemistry packages/qcompass-core/tests/test_molecule.py packages/qcompass-core/tests/test_m13_pyscf.py`: all passed after the last change (the three that failed on the way were an import, and one molecule in the test).
- Cost: 0.1 to 0.2 s of CPU for each molecule.
- Python 3.12.13, PySCF 2.14.0, NumPy from the lock.
