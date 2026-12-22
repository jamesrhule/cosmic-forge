# Locked reference values

`locked/<arXiv id>.yaml` holds the published values that the derivations in `physics/sympy_harness/derivations/` must recover, and the thresholds the memos compare with. Every value was read in the paper it cites.

| Field | Meaning |
|---|---|
| `value` | The number, as a fraction or a decimal. |
| `unit` | Its unit. `1` is a pure number; `M_Pl`, `yr` and `meV` are units. |
| `mass_dimension` | The power of mass of the quantity in natural units. |
| `tolerance` | 0 when the recovery must be exact. Otherwise relative, and never wider than half of the last printed digit. For a value of 0 it is absolute. |
| `printed` | What the paper prints. |
| `where`, `says` | Where, and what the number is. |

`locked/SHA256SUMS` pins every file. To add or change a value:

1. Read it in the paper. If you cannot read the paper, leave the value out.
2. Edit the file, and add the file's record to `backend/tests/data/citations.json` (`backend/tests/test_citations.py` explains the format).
3. Run `python -m physics.sympy_harness lock`.
4. Record the change in the build ledger, with the old and the new value and the reason.

`python -m physics.sympy_harness verify` fails (INV-082) when a file does not have its recorded hash, or cites a paper without a record.
