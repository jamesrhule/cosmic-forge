# W2, lane science (`build/w2-science`)

Base `32fda95` (`build/w2-integration`).

## P2-05: fault-tolerant plans

Evidence: `docs/build/evidence/P2-05.md`. Status: **DONE**, with four measured gaps listed there.

### What exists now

| | |
|---|---|
| `qfull_chem.femoco_ft` | FeMoco's Toffoli and qubit counts, computed by the THC paper's own cost function in OpenFermion; `FemocoQPETemplate()` (Li) and `.reiher()` |
| `qfull_hep.ft` | `SchwingerFTTemplate`: lattice QED in 3+1D (arXiv:2107.12769). New `Schwinger1DFTTemplate`: the 1+1D model (arXiv:2311.17388). Both computed from the papers' formulas |
| `qcompass_router.ft` | `surface_code_compile` takes a circuit or a `LogicalCounts`, asks the Microsoft estimator, and falls back to the closed form with the reason |
| `qcompass_core` M12 | `AzureMicrosoftEstimatorAdapter` runs `qdk` locally; `QREChemAdapter` and `TFermionAdapter` estimate an `FCIDUMP`; `closed_form` needs no SDK |

### Decisions (proposals for a Decision-by-build number)

1. **SCIENCE-1. "Azure Resource Estimator through a workspace" is Microsoft's estimator run on this machine.**
   - *Decision.* `qdk.qre` 1.35.0 replaces it (R10 substitution). The adapter keeps its name and its `workspace` argument, and an estimate made with one says that it was not used. No Azure key is needed for this ticket.
   - *Why.* Microsoft removed the estimator from the azure-quantum SDK: 2.2.0 has it, 2.3.0 does not, the locked 3.12.0 and the current 3.14.0 have nothing of it.
   - *Pinned by.* `test_the_microsoft_estimator_runs_on_this_machine`, `test_a_workspace_is_accepted_and_said_not_to_be_used`.
2. **SCIENCE-2. A pinned vector holds what a paper prints next to what is computed here, and says which is which.**
   - *Decision.* `published` has the paper, the place and the number as printed; `computed_by` names the program for the rest.
   - *Why.* The old pins credited papers that do not contain them. A computed pin guards against change; only the published part is evidence.
   - *Pinned by.* `test_every_pinned_number_says_where_it_is_from`, `test_the_counts_are_computed_and_round_to_what_the_paper_prints`, `test_citations.py::test_every_paper_behind_a_fault_tolerant_number_is_verified`.
3. **SCIENCE-3. "Schwinger 3+1D" is U(1) lattice gauge theory with staggered fermions.**
   - *Decision.* The first example of arXiv:2107.12769: 10³ sites for a time of 1. "n = 128" is gone, and the 1+1D model has 128 sites in a template of its own.
   - *Why.* The Schwinger model is QED in 1+1D; in 3+1D that is this theory, and the paper gives gate counts for it. 128 is not a cubic lattice. Both algorithms are time evolutions, so the templates no longer claim phase-estimation bits.
   - *Pinned by.* `test_the_lattice_qed_formulas_give_the_papers_examples`, `test_schwinger_template_emits_qir_and_plan`.
4. **SCIENCE-4. The closed form is the method of arXiv:2311.17388, Sec. 4.4.**
   - *Decision.* 4 N · 2d² qubits, with d derived from the error budget. The runtime is one T state per d cycles. A small circuit also gets room for its factories. An explicit `code_distance` still works, and the plan says how likely the run is to fail there.
   - *Why.* The old one had no routing and no factories, took d as an input and returned the target error rate as if it were the result. The new one gives a published figure at all 71 points.
   - *Pinned by.* `test_the_closed_form_gives_the_papers_figure_of_physical_qubits`, `test_the_code_distance_follows_from_the_error_budget`, `test_a_small_circuit_has_room_for_its_factories`.
5. **SCIENCE-5. Default assumptions: physical error rate 1e-3, error budget 1 %, 50 ns gates and 100 ns measurements** (1 µs cycles in the closed form). They are the error rate of the papers used, the budget of arXiv:2011.03494 and Azure's profile for superconducting qubits. Every plan carries them. *Pinned by* `test_the_plans_reproduce_the_pinned_vectors`.
6. **SCIENCE-6. `provider` is the engine that ran, `microsoft` or `closed_form_litinski`, and nothing else.** A caller's `provider_hint` goes into the breakdown. The templates used to set "qrechem_femoco_template" without QREChem. *Pinned by* `test_a_label_of_the_caller_never_replaces_the_engine`.
7. **SCIENCE-7. A runtime the Microsoft estimator cannot count is refused.** Its nanoseconds wrap around at 2⁶⁴ without a word. The adapter recomputes the runtime from depth, distance and cycle time and refuses a difference. *Pinned by* `test_a_run_longer_than_the_library_can_count_is_refused`.
8. **SCIENCE-8. QREChem and TFermion are adapted formulas in `m12_resource_estimator/_vendor`, at pinned commits (R11).**
   - *Decision.* QREChem's arithmetic, and the four of TFermion's twelve methods that need only the integrals. The other eight need plane-wave grids or orbital maxima, which QCompass does not compute.
   - *Why.* Neither is a package, both read files and parse molecule text themselves, and QREChem's counting step is a retired .NET sample. Jordan–Wigner strings are counted here instead, exactly, for up to 100 orbitals.
   - *Pinned by.* `test_the_adapted_formulas_give_tfermions_stored_results`, `test_pauli_strings_are_counted_as_openfermion_makes_them`, `test_adapted_code_has_its_licence_its_commit_and_a_notice`.
9. **SCIENCE-9. TFermion's error budget is divided by a minimiser that finds the minimum.** We find that TFermion's stored table equals the median over its random starting points (32 of 32 within 6 %). With the cheapest split the same formulas give 2.5 to 9 times fewer T gates at the same accuracy, and the adapter reports that. *Pinned by* the same test and `test_the_error_budget_is_divided_and_not_exceeded`.
10. **SCIENCE-10. QREChem's Trotter steps are its script's N^2.5, not the N^(3/2) of its paper's text.** With 3/2 the paper's FeMoco table would need 3.9e9 rotations per step, and a Hamiltonian of 76 orbitals has at most 5e7 Pauli strings. *Pinned by* `test_the_papers_femoco_table_fits_the_scripts_exponent`.
11. **SCIENCE-11. The `.qir.txt` file stays and says in its first line that it is a placeholder, not a circuit.** *Pinned by* the two `emits_qir_and_plan` tests.
12. **SCIENCE-12. The images get the `ft` extra**, as W2-base's decision 12 asks of the ticket that uses it.

### Corrected tests

All assert a pin that has no source (R4: provably wrong; the proof is the table "The old vectors" in the evidence).

| Test | Old | New |
|---|---|---|
| `test_ft.py::test_pinned_test_vectors_present` | `"schwinger_3plus1d_n128" in PINNED_TEST_VECTORS` | `"schwinger_3plus1d_l10"` and `"schwinger_1plus1d_n128"`; the key check is unchanged |
| `test_ft.py::test_azure_re_pin_for_picks_closest_vector` | `azure_re_pin_for(152, 6_300_000)`, `pin["logical_qubits"] == 152` | `azure_re_pin_for(2196, 4 * 31_938_980_976)`, `== 2196`; a second lookup, and that the caller gets a copy |
| `test_ft.py::test_femoco_template_emits_qir_and_plan` | `plan.toffoli_count == 6_300_000` | `== 31_938_980_976`; also the steps and bits of the phase estimation |
| `test_ft.py::test_schwinger_template_emits_qir_and_plan` | `plan.toffoli_count == 4_400_000`, `plan.code_distance == 15`, `pin["toffoli_count"]` of `schwinger_3plus1d_n128` | `plan.t_count == 748_278_180_330_138_086`, `plan.code_distance == 41`, `pin["t_count"]` of `schwinger_3plus1d_l10` |
| `test_ft.py::test_surface_code_compile_returns_plan_for_femoco_shape` | `magic_state_factory.startswith("ZX_15to1")` | `startswith("(15-to-1)")`, and the engine, distance, T count and failure probability. "ZX_15to1_d3" to "_d9" were labels from a table keyed on the T count, of no source |
| `test_prompt9_v2.py::test_fault_tolerant_plan_femoco_template_matches_pin` | `plan.magic_state_factory == pin["magic_state_factory"]` | the same against the engine that ran, and the physical qubits |
| `test_prompt9_v2.py::test_fault_tolerant_plan_schwinger_template_matches_pin` | the pin `schwinger_3plus1d_n128` | `schwinger_3plus1d_l10`, and the T count |
| `test_m12.py::test_azure_adapter_raises_without_workspace` | skipped where `azure.quantum` is missing, so in every CI run | the same assertion, always run |

`test_qrechem_adapter_raises_when_unavailable` and `test_tfermion_adapter_raises_when_unavailable` keep their assertion
and got more. Skip markers in the repository: 126, one fewer than the ratchet's 127.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `ft.surface_code._try_azure_re` (always `None`) | `AzureMicrosoftEstimatorAdapter.run` |
| `ft.surface_code._factory_for_t_budget` and its "ZX_15to1_dN" labels | `m12_resource_estimator.surface_code.factory_for`, Table 1 of arXiv:1905.06903 |
| the old closed form: (2d² + d) N qubits, seven T gates a Toffoli, no rotations | `qcompass_core.closed_form` |
| pin `schwinger_3plus1d_n128` | `schwinger_3plus1d_l10` and `schwinger_1plus1d_n128` |
| `FemocoQPETemplate.qpe_bits` as an input (28) | a property computed from λ and the energy error (21) |
| `SchwingerFTTemplate.n_qubits`, `.toffoli_count`, `.qpe_bits` | the lattice's parameters; `surface_code_compile(LogicalCounts(...))` for a count of one's own |
| breakdown keys `azure_re_pin`, `cycle_us`, `t_count` | `t_states`, `engine`, `operations`; the notes give the cycle time. `azure_re_pin` put FeMoco's numbers on an 8-qubit circuit |
| default `provider="azure_re"`, `logical_error_rate=1e-10`, `code_distance=7` of `FaultTolerantPlan` | `"unspecified"`, `None`, `None`: a plan nobody computed claims nothing |

### Shared files changed

- `docker/Dockerfile.cpu`, `docker/Dockerfile.cuda12`: `--extra ft` in `uv sync`.
- `packages/qcompass-core/pyproject.toml`: the comment of the `research` extra, which stays empty. No lock change (`uv lock --check`).
- `backend/tests/data/citations.json`: seven papers and twelve uses added at the end of their lists; `backend/tests/test_citations.py`: two tests.
- `NOTICE` is new. P1-06 adds CAMB to it (Decision-by-build 3).

### What others need

- **P2-06.** The M12 adapters are live. An `FCIDUMP` is the payload of `QREChemAdapter` and `TFermionAdapter`; `LogicalCounts` that of the Microsoft one.
- **P2-04 and anyone who imports `qdk`.** Go through the adapter, or set `QDK_PYTHON_TELEMETRY=none` first. `pytest.importorskip("qdk")` reports to Microsoft; use `find_spec`.
- **Coordinator.** The scouting pass's 273 logical qubits for the Schwinger model are 294.

### Remaining

- Gaps 1, 2 and 4 of the evidence. Nothing here needs James.
- `test_molecule.py::test_the_most_expensive_molecule_is_cheap_to_build[ten-elements]` failed once at a load of 7 on four CPUs and passed in the next four runs. It limits CPU time to 1.5 s and is not touched here (R4).
