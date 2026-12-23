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
   - *Decision.* 4 N · 2d² qubits, with d derived from the error budget. The runtime is one T state per d cycles. A small circuit also gets room for its factories, counted by the states each distillation of the paper's table makes. An explicit `code_distance` still works, and the plan says how likely the run is to fail there.
   - *Why.* The old one had no routing and no factories, took d as an input and returned the target error rate as if it were the result. The new one gives a published figure at all 71 points.
   - *Pinned by.* `test_the_closed_form_gives_the_papers_figure_of_physical_qubits`, `test_the_code_distance_follows_from_the_error_budget`, `test_a_small_circuit_has_room_for_its_factories`,
     `test_every_factory_costs_what_the_paper_says_for_each_state`.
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
- LOW, from the verification: `AzureMicrosoftEstimatorAdapter.run` does not check its error budget and error rate as `closed_form` does. A budget of 2 gives a
  failure probability of 1.9, and a NaN rate never returns.
- `test_molecule.py::test_the_most_expensive_molecule_is_cheap_to_build[ten-elements]` failed once at a load of 7 on four CPUs and passed in the next four runs. It limits CPU time to 1.5 s and is not touched here (R4).

## P2-06: core completion

Evidence: `docs/build/evidence/P2-06.md`. Status: **DONE**, base `0bedfdf`, merged with `c9c7659`, repaired after the verification. The CI job `container images (build · smoke)`
still has to confirm the image change.

### What exists now

| | |
|---|---|
| `qcompass_core.m11_hamiltonians` | a reader and a writer for FCIDUMP, lattice-gauge, nuclear-shell and LQCD files; the operators' arrays are in the HDF5 files, and `read_operators` loads them |
| `m13_classical_reference.problem` | the one Hamiltonian PySCF, block2, quimb and ipie solve: a molecule with an optional active space, or an `FCIDUMP` |
| `Block2Adapter`, `gpl-runners/block2` | DMRG in block2 0.5.4, in its own process |
| `QuimbAdapter` | DMRG in quimb, for molecules of up to 14 orbitals and for a `SpinHamiltonian` |
| `IpieAdapter` | phaseless AFQMC in ipie, with a standard error |
| `qfull_chem.classical` | FCI, CCSD(T) and DMRG honour `active_space`; DMRG runs in the hosted product |
| M12 | nothing to add: P2-05 made the three adapters live |

### Decisions (proposals for a Decision-by-build number)

1. **SCIENCE-13. block2 is in no image; quimb computes the hosted DMRG reference.**
   - *Decision.* PLAN's "block2 … installed in the CPU image" is not built. `gpl-runners/block2` is installed by the CI
     job `gpl runners` and by whoever wants it. Without it `qfull_chem` runs DMRG in quimb, and the API shows "Computed
     by quimb 1.15.0 (without block2: …)".
   - *Why.* R11: GPL code is in no distributed image. block2's x86-64 wheel also loads Intel MKL (proprietary). The scouting pass
     proposed a private image; `gpl-runners/README.md` (Decision-by-build 127) says the hosted product has no runner,
     and quimb gives the same energies.
   - *Pinned by.* `test_gpl_boundary.py`, `test_block2_is_never_imported_here`,
     `test_a_dmrg_energy_is_the_molecule_s_and_names_what_computed_it`, step 6 of `scripts/container_smoke.sh`.
2. **SCIENCE-14. Every M13 solver gets the same integrals, and targets the lowest state with the given electrons up and down.**
   - *Decision.* PySCF builds them in Hartree–Fock orbitals; they travel as an `FCIDUMP`. `spin` is 2 S_z, as the
     manifest says, not the total spin: O₂ or NH₂⁺ with `spin: 0` gives the triplet's S_z = 0 state. An FCIDUMP is of one set of real
     orbitals; a file of others is refused.
   - *Why.* The old DMRG path had its own integrals, and they were wrong. block2 could also target a total spin; then it would
     disagree with full CI for these molecules.
   - *Pinned by.* `test_dmrg_in_quimb_is_full_ci`, `test_dmrg_in_block2_is_full_ci`, `test_the_integrals_give_pyscf_s_hartree_fock_energy`,
     `test_orbitals_that_differ_by_spin_are_refused_by_the_header`, `test_no_integral_replaces_another`.
3. **SCIENCE-15. An active space is solved, by all three references of the chemistry plugin.**
   - *Decision.* FCI through PySCF's CASCI, CCSD(T) with frozen orbitals, DMRG on the reduced integrals. The API says how many
     electrons and orbitals the energy is of. An active space the molecule does not have is refused at submit (422). A registered molecule's
     default active space applies only in its own basis, geometry and charge.
   - *Why.* It was ignored, with a note next to the number. H₂'s default (2, 2) is all of STO-3G but half of 6-31G,
     so a run that only changed the basis would otherwise have lost orbitals.
   - *Pinned by.* `packages/qfull-chemistry/tests/test_active_space.py`, `test_an_active_space_or_solver_that_was_not_honoured_is_named`.
4. **SCIENCE-16. A solver's word "converged" is not enough: it says so of an excited state too.**
   - *Decision.* DMRG in block2 and in quimb must reach its lowest energy from two independent starts, the second of them random
     determinants of low energy. quimb's energy must also stay when the solution is shaken, and its solution must have the electrons it
     was given. block2 must agree with itself to 1e-8 Ha over the last two sweeps and discard less than 1e-7. Full CI in PySCF must stay when
     every other determinant is mixed in. Otherwise there is no energy.
   - *Why.* All of them keep the symmetry of their start. The verification found it in block2 (151 mHa for four H atoms); the repair found it in
     PySCF, whose full CI was the reference for the others: 48 mHa for C₂, 36 mHa for CH₂.
   - *Pinned by.* the NH₂ cation, methylene and the H₄ squares in both cross-checks, `test_full_ci_is_the_lowest_state_and_not_the_nearest`,
     `test_c2_is_not_48_mha_above_its_ground_state`, `test_block2_reports_an_energy_that_two_starts_reach`,
     `test_quimb_and_full_ci_agree_on_any_hamiltonian`, `test_a_problem_quimb_cannot_settle_has_no_energy`, `test_an_unconverged_block2_run_has_no_energy`.
5. **SCIENCE-17. AFQMC is guided by the first-order wavefunction, with 200 walkers, and its error is computed here.** ipie's error bars were two to
   three times too small, and a Hartree–Fock guide or 50 walkers cost 2 to 3 mHa of bias. The cross-check allows 1.6 mHa
   (chemical accuracy), because the method is neither exact nor variational. It finds the state its guide leads to, so it is refused where a small
   CI shows another ground state, and for integrals with an attractive part, which it would leave out. *Pinned by*
   `test_afqmc_in_ipie_is_within_chemical_accuracy_of_full_ci`, `test_afqmc_is_not_run_where_its_guide_is_another_state`,
   `test_afqmc_refuses_an_attraction_it_would_leave_out`.
6. **SCIENCE-18. CCSD(T) without a pair to excite is the Hartree–Fock energy, with the reason next to it** (rb-ccsd-one-electron).
   There are no doubles or triples, and singles turn the determinant into another one. *Pinned by*
   `test_ccsd_t_without_a_pair_to_excite_is_hartree_fock`, which compares eight cases with full CI.
7. **SCIENCE-19. The N₂ bench problem is the published one** (cite-n2-target): 2.118 bohr, all electrons,
   −109.28030 Ha from Table III of arXiv:2502.18843. The plugin's bundled N₂ stays at 1.0975 Å, for which we know of no
   published value. *Pinned by* `test_n2_at_2_118_bohr_gives_the_published_energies`, `test_citations.py`.
8. **SCIENCE-20. The HDF5 layout is our own, versioned, and refuses what it does not know.** A file of another program is
   still read by its attributes; what the model requires is no longer guessed. *Pinned by* `test_m11_files.py`.
9. **SCIENCE-21. No test may be only an `importorskip`** (base-hep4-sentinel; the class was there three times). It counts for
   `x = pytest.importorskip(...)` too. *Pinned by* `backend/tests/test_skip_sentinels.py`.

### Corrected tests

| Test | Old | New |
|---|---|---|
| `test_s_chem_2.py::test_lih_6_31g_dmrg_in_band` → `test_lih_6_31g_dmrg_within_1_mha` | skipped without `pyblock2`, so always; `-8.5 <= energy <= -7.5` | always runs; `exact - 1e-6 <= energy < exact + 1e-3` against full CI. The docstring promised 1 mHa, and the old band is 1000 times that |
| `test_s_hep_4.py::test_classical_mps_path_skips_when_quimb_absent` → `test_schwinger_l10_dense_ed_agrees_with_quimb_mps` | the body was `pytest.importorskip("quimb")`: with quimb installed it passed and compared nothing | the energy at L = 10 against DMRG in quimb, within 1e-6 |
| `test_s_nuc_4.py::test_pyblock2_path_documents_install` → `test_the_l8_diagonalisation_agrees_with_dmrg`, `test_the_kernel_itself_refuses_a_longer_chain_and_names_dmrg` | the body was `pytest.importorskip("pyblock2")` | the energy at L = 8 against DMRG in quimb; the kernel's refusal |
| `test_s_amo_4.py::test_netket_optional_path_documents_install` → `test_the_kernel_itself_refuses_a_longer_chain_and_names_netket` | the body was `pytest.importorskip("netket")` | the kernel's refusal at 15 sites, which the file's first docstring promised |
| `test_m13_other.py::test_unwired_adapters_raise` → `test_a_problem_without_a_molecule_is_refused` | the same call and exception, for adapters that always raised | also the message; the adapters now compute, and `test_an_absent_backend_says_how_to_install_it` has the missing library |
| `test_domain_result_labels.py::test_an_active_space_or_solver_that_was_not_honoured_is_named` | a real H₂/6-31G run: `"(2, 2) was not applied" in classical_note` | the same run: "2 electrons in 2 active orbitals; …". The old note is asserted for a stored result of the old kernel, as is the DMRG one |
| `test_molecule.py` `_COMPUTES` | `{"scf", "cc", "fci"}` | and `"mcscf"`, which takes a computed molecule and reads no text (its source was read) |

`test_s_chem_3.py` keeps its assertion and has a second test, against published values. Skip markers in the repository:
121 with P1-06 merged, six fewer than the ratchet's 127.

The repair after the verification corrected no test; it added cases and assertions.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `import pyblock2` in this process (`Block2Adapter`, `qfull_chem.classical`, `qfull_nuc.classical`) | the runner `gpl-runners/block2`. A `pyblock2` somebody installed into their own environment is no longer used |
| `qfull_nuc.classical._dmrg_unavailable`, which nothing called | `Block2Adapter`'s own message |
| `write_fcidump_stub` raising `NotImplementedError` | `write_fcidump`; the `*_stub` names stay as aliases of the writers |
| `lattice_shape = (0, 0, 0, 0)` for an LQCD file without one, `gauge_group = "U(1)"` and `dimension = 1` for a lattice file without them | a `HamiltonianFormatError` that names the attribute |
| the message "Install qfull-hep[classical] for the quimb MPS reference", which was not true | "longer chains need a matrix-product-state reference, which is not wired yet" |
| the loop in `m12_resource_estimator.electronic.integrals` | `FCIDUMP.arrays`, which it calls |
| the argument `seed` of the block2 runner and its `get_random_mps`, which made the Hartree–Fock determinant for every seed | `start`, a sum of determinants; `Block2Adapter` makes them from its own `seed` |
| the second full CI in `qfull_chem.viz_arrays` (P4-04), without the active space and with one start | `full_ci_state`, the run's own |
| quimb's random determinants of any energy | `problem.random_low_determinants`, for quimb and block2 |

### Shared files changed

- `docker/Dockerfile.cpu`, `docker/Dockerfile.cuda12`: `--extra tn --extra afqmc` in `uv sync`. No lock change: W2-BASE had
  both extras in `UV_SYNC` and in the root lock.
- `packages/{qcompass-core,qfull-chemistry,qfull-nuclear}/pyproject.toml`: the comments about block2; in the last two also
  the unused marker `needs_block2` and mypy's `block2.*`, `pyblock2.*`. No dependency and no lock changed (`uv lock --check`).
- `gpl-runners/block2/{pyproject.toml,uv.lock}` are new; the job `gpl runners` picks them up by itself.
- `backend/tests/data/citations.json`: two papers and three uses at the end of their lists.
- The merge with P1-06 had conflicts in `NOTICE`, `citations.json`, both Dockerfiles, `optional-backends.md` and
  `gpl-runners/README.md`. Both sides are kept in each: the images have `--extra cosmo --extra ft --extra tn --extra afqmc`.
- `backend/src/ucgle_f1/m8_agent/domain_results.py` (`_chemistry_note`), `scripts/gen_domain_results.py` (a DMRG run) and
  the regenerated `api-runs.json`.

### What others need

- **P2-07.** `random_low_determinants` and `small_ci` are there for a first set of determinants of any symmetry. `quantum_sqd.py` calls PySCF's
  full CI itself, with one start; its placeholder energy is not shown, and a real kernel should go through `PySCFAdapter`.
- **P2-07.** `electronic_problem` gives the integrals of any molecule or active space, `first_order_determinants` a
  first set of determinants. The SQD placeholder still ignores `active_space`; its result is not shown.
- **P2-08.** `QuimbAdapter().compute({"spin_hamiltonian": …})` is the MPS ground state of a spin-1/2 chain.
- **P2-09.** When the Schwinger kernel gets its electric field, S-hep-4's chain needs the same terms. They are long-range
  ZZ pairs, which `SpinHamiltonian` holds.
- **P2-10.** The runner solves molecules only. For the 0νββ toy use quimb as S-nuc-4 does, or add an operation to `run.py`.
- **Lane api (worker).** A job that hits its memory limit inside OpenBLAS ends as `JOB_CRASHED` instead of
  `JOB_OUT_OF_MEMORY`: OpenBLAS prints "Memory allocation still failed after 10 retries" and exits with 1. Seen once in six runs of
  `test_worker_memory.py::test_a_real_domain_job_runs_under_the_cap[180-failed]`, so that test can fail in CI.
- **Coordinator.** `gen_domain_results.py` must be run again if another lane changed a plugin's output.

### Remaining

- Nothing here needs James. CI-PENDING: `container images (build · smoke)`.
- LOW, from the verification: a failed HDF5 write destroys the file it was replacing (`m11_hamiltonians/_hdf5.py`). Write to a temporary file and `os.replace` it.
- AFQMC's check of its guide uses 400 determinants. Where those show the wrong state it can refuse a good guide or pass a bad one.
- Hosted DMRG (quimb) takes up to 14 orbitals, but not every molecule of that size: H₂O in 6-31G (13 orbitals, 10
  electrons) was not done after 25 minutes of CPU time. A run that reaches the worker's limit (3600 s) ends without an energy.
- The two AFQMC tests add 5 to 6 minutes to the CI job `packages` on idle CPUs (it takes 2 to 3 now; its limit is 30).
- block2 needs about 1.2 GB on disk in the job `gpl runners`.

## P2-04: transforms with real add-ons

Evidence: `docs/build/evidence/P2-04.md`. Status: **DONE**, merged with `build/w2-integration` at `4f69ea8`. The CI job
`container images (build · smoke)` still has to confirm the image change.

### What exists now

| | |
|---|---|
| `qcompass_router.transforms` | `pytket`, `aqc_tensor`, `obp`, `mpf`, `cutting` on the libraries' real interfaces. Before, none of the four did anything; `cutting` said "applied" and had not |
| `transforms.program.Program` | what to run when the answer is no single circuit, and how to read the values from the counts of any provider |
| `TransformRecord` | `applied`, `error_bound`, `sampling_overhead`, `circuits`, two-qubit and compiled depths, the libraries' versions. Every number is measured |
| `Router.plan` | the decision and the program to submit. `decide` threw the transformed circuit away |
| `error_mitigation_config`, `enqueue_qpu_job(error_mitigation_config=…)` | the records travel with the transformed circuit through `qpu.submit` into the run's provenance |
| `qcompass_bench.circuits`, `scripts/transform_depths.py` | three manifests as circuits, and the recorded measurements |
| placeholders | in all five plugins a placeholder's energy is no `quantum_energy`; "auto" takes no placeholder path (condmat, hep, nuclear) |

### Decisions (proposals for a Decision-by-build number)

1. **SCIENCE-22. A record says what happened, and counts a gain only against a compiler.**
   - *Decision.* `applied` is true only when the program changed. Depths are given as the adapters send the circuit and
     after Qiskit's default compiler. A transform that costs accuracy or shots is kept only if it also wins after compiling.
     `fidelity_loss` is what was reached, `error_bound` null where nobody knows one (MPF).
   - *Why.* R7. Measured on unoptimised circuits, pytket halves them; Qiskit's compiler does the same for nothing.
   - *Pinned by.* `test_a_circuit_no_transform_can_improve_is_left_as_it_is`, `test_aqc_records_the_fidelity_it_reached`,
     `test_pytket_gives_the_same_circuit_with_fewer_two_qubit_layers`.
2. **SCIENCE-23. Observables are needed for three of the five transforms, and a program of several circuits is a type of its own.**
   - *Decision.* MPF, OBP and cutting are not maps from a circuit to a circuit. They return a `Program`. Without
     observables they do nothing and say so. `apply_transforms` still returns a circuit where that is the whole answer.
     A program's observables follow its qubits: through a compiler that moved them, and without those that have no gate.
   - *Why.* A shorter circuit whose observable changed is a wrong answer to the old question.
   - *Pinned by.* `test_a_circuit_read_as_counts_says_what_the_others_need`, `test_transforms_chain_and_their_bounds_carry_the_weights`,
     `test_cutting_measures_the_qubits_it_was_asked_for_when_a_swap_has_moved_them`, `test_random_circuits_keep_their_values_within_the_recorded_bound`.
3. **SCIENCE-24. OBP's own budgets are not used, and are refused when a caller passes one.** The truncation drops terms it reports as kept
   (evidence, "Two defects"). The add-on moves one slice at a time; dropping and counting is done here. *Pinned by*
   `test_obp_takes_no_budget_of_the_add_on_s`,
   `test_obp_moves_an_expectation_value_by_no_more_than_it_records`,
   `test_obp_s_own_budgets_are_not_used_because_they_misreport_the_error`, which fails when upstream repairs it.
4. **SCIENCE-25. Transforms run before the job is queued, in a worker.** `qpu.submit` gets the finished circuit and the
   records. *Why.* An attempt that is repeated must send the same program, and compiling takes minutes. *Pinned by*
   `test_the_provenance_keeps_what_was_done_to_the_program`.
5. **SCIENCE-26. The automatic stack is `obp`, `pytket`, `cutting`.** It was `cutting`, `obp`. *Why.* Cutting has to be last, and for
   a circuit read as counts only pytket can do anything; the adapters other than IBM's send a circuit without optimising it.
   *Pinned by* `test_the_router_shortens_a_circuit_too_deep_for_every_device`.
6. **SCIENCE-27. "auto" takes no path whose kernel is a placeholder, and no plugin returns a placeholder's energy.**
   - *Decision.* Each kernel's name is a constant, `KERNEL`; `qcompass_core.quantum_path` decides. A ticket that builds a real
     kernel gives it a name, and "auto" takes it again. An explicit `ibm` still runs and says that nothing ran there.
   - *Why.* Qiskit in the image switches condmat, hep and nuclear to `ibm`. The API and the bench already withheld the
     number; the plugin's result and its sidecar file did not.
   - *Pinned by.* `test_a_placeholder_quantum_path_never_reports_a_quantum_result` (every plugin and preference),
     `test_resolve_path_hubbard_auto_falls_back`, `test_auto_takes_no_path_that_computes_nothing` (hep, nuclear).
7. **SCIENCE-28. The bench circuits are written well.** Even bonds before odd ones; the time, the start and the
   observables are chosen here, because the manifests have none. The Schwinger circuit has the electric field that the plugin's
   kernel lacks (P2-09). *Pinned by* `test_the_circuits_are_written_well_before_they_are_measured`,
   `test_the_schwinger_hamiltonian_gives_the_paper_s_vacuum`.
8. **SCIENCE-29. The four add-ons and pytket stay as PLAN names them (R10), although their upstream ends.** mpf, obp, cutting and utils are archived
   at the beginning of 2027; `qiskit-addon-aqc-tensor` 0.3.2 of 2026-12-11 is the last release under that name and goes
   on as `qiskit-aqc`. The scouting pass did not see the second. All work today and are pinned; look again when
   Qiskit 3 comes, when `qiskit-ibm-runtime` moves the module obp imports (its warning says it will), or at an advisory. `pytket-qiskit` is the
   bridge between the two, not named in PLAN.

### Corrected tests

| Test | Old | New |
|---|---|---|
| `test_gate0_restorations.py::test_module_apply_forwards_kwargs_to_addon` (3 cases → 6) | patched a stand-in with `cut_wires(circuit, **kwargs)`, `backpropagate(circuit, **kwargs)`, `trotter_circuit(circuit, **kwargs)`, and `assert seen == {"custom_option": 3}` | the real functions with a spy: each keyword reaches the one that takes it, and the call works. The old ones do not exist or have other signatures (`backpropagate(observables, slices, *, …)`, `cut_wires(circuit, /)`; mpf has no `trotter_circuit`), so the test passed while no transform ran |
| `…::test_module_apply_forwards_named_parameters_like_6b` (3 → 4) | `assert seen == named` on the same stand-in | a named parameter changes the result, for all four, and the record has its value |
| `…::test_aqc_tensor_apply_forwards_kwargs_to_optimise` | `assert out == "compiled"` from a stand-in `optimise` | the keywords arrive in SciPy's `minimize`; the add-on has no `optimise` and keeps its objective in a submodule |
| `test_domain_result_labels.py::test_a_placeholder_quantum_path_never_reports_a_quantum_result` | a run that took the classical path had to be gravity or statmech | or "auto" (SCIENCE-27). Added: `stored["quantum_energy"] is None` |
| `qfull-condmat …::test_resolve_path_hubbard_auto_falls_back` | `in {"ibm", "classical"}`, true for every environment | with the SDKs importable: classical while the kernel is a placeholder, `ibm` and `analog` once it has a name |

| `test_provider_soft_import.py::test_list_backends_raises_when_sdk_absent_for_local_aer` | skipped where qiskit-aer is installed, which is every CI job now; `raises((ImportError, NotImplementedError))` | always runs, with the module hidden: `is_available()` is false, and `submit` raises an `ImportError` that names the extra |

Both copies of A-router-6 keep their tests and have three new ones with the real add-ons. No skip marker was added, and one is gone.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `transforms._common.call_first`, which looked for functions by name | the real calls in each module |
| `apply_mpf`'s default `order=4` | `order=2`, that of the formula given, as the add-on means it |
| `fidelity_loss = 1 - target_fidelity` | the fidelity reached |
| `auto_select_transforms`' lists, in an order that cannot run (`mpf` last) | the same thresholds, `mpf` first, `cutting` last, and `pytket` |
| `Router._transform_records` | `Router._transformed`, which also keeps the circuit |

### Shared files changed

- `docker/Dockerfile.cpu`, `docker/Dockerfile.cuda12`: `--extra transforms`. The merge with P2-01 had a conflict in
  that line; `${QPU}` is kept.
  With P1-05 merged the images have `--extra boltzmann --extra cosmo --extra ft --extra tn --extra afqmc --extra transforms`, and the
  step that removes NumbaQuadpack is kept.
- `.github/workflows/ci.yml`: `--extra transforms` in `UV_SYNC` and in the job `providers`, whose environment runs the same
  router tests; the two comments that said why it was left out.
- `scripts/container_smoke.sh`: step 7 runs all five transforms in the worker image.
- `scripts/python_audit_exceptions.toml`: the review of orjson that its entry asked for. obp needs `qiskit-ibm-runtime`, which brings
  orjson (one critical advisory, no fixed release) into every image. The transforms never call it
  (`test_the_transforms_never_reach_orjson`).
- `packages/qcompass-router/pyproject.toml`: mypy's list of untyped modules. No lock changed.
- `packages/qcompass-router/src/qcompass_router/{router,decision,__init__}.py` and `backend/src/ucgle_f1/qpu_jobs.py`
  (lane router; its tickets were merged when this was done): the diff is in the ticket's result.
- `backend/tests/data/citations.json`: two uses of arXiv:2308.04481.

### What others need

- **P2-07 to P2-11.** Set `KERNEL` to the new kernel's name. To send a circuit: `Router.plan(…, circuit=Expectation(…),
  transforms=[…])`, one `enqueue_qpu_job` for each of `program.circuits()`, and `program.expectation_values(counts)`. No
  plugin calls it yet, and there is no parent run that gathers the jobs of one program.
- **P2-08.** The OTOC manifest's signal has not crossed the chain at t = 2 (0.99998), and the plugin's kernel starts from a
  state that does not move. For hardware choose a later time or a nearer site.
- **P2-14.** `bench_circuits()` can go into the nightly run; `mqt_bench.py` still calls a signature that mqt-bench 2.4 does not have.
- **Frontend.** `transforms_applied` on the wire is still null; the records are in `error_mitigation_config`, which the
  provenance panel shows as JSON. If names are listed, take those with `applied`.

### Remaining

- Nothing here needs James. CI-PENDING: `container images (build · smoke)`.
- Some cut circuits measure or reset a qubit before the end. Every cloud adapter refuses those (`circuits.gate_program`),
  so a cut program runs only on the local simulator; its record says how many. IBM's devices could run them.
- NIT, from the verification: the docstring of `scripts/transform_depths.py` names `test_transform_depths.py`; the file is `test_bench_circuits.py`.
- For the router's lane, LOW: `circuits.parse_qasm` gives a gate that a source defines itself Qiskit's meaning when it has a standard gate's name. `gate h a { U(pi,0,pi) a; }`
  without `qelib1.inc` is sent as a Hadamard gate.
- MPF assumes short enough steps and has no error bound; nothing here checks the assumption for a user's circuit.
- `aqc_tensor` took 20 s to 2 minutes on the bench circuits, on a machine shared with three other lanes. It gives up after 120 s unless told otherwise.

## At the merge, by the coordinator (2026-12-23)

The recheck of `971babd` left one MEDIUM and two LOW; they are fixed here, with the three small points the lane had left.

| Finding | Now | Test |
|---|---|---|
| MEDIUM, P2-04: rounding decided whether `aqc_tensor` counts as exact. A loss of −2e-15 became a bound of 0, and the rule that such a transform must beat Qiskit's compiler was skipped on some processors | a method that costs accuracy says so itself (`Outcome.approximate`), whatever it lost this time (SCIENCE-22 extended) | `test_a_loss_that_rounds_to_nothing_does_not_make_a_method_exact` |
| LOW, P2-06: two starts of DMRG in quimb could agree on an excited state (seed 4 of the H₄ square, 1.5 mHa too high; the product uses seed 0) | an energy above that of a few hundred determinants is no result (SCIENCE-16 extended) | `test_two_starts_that_agree_on_an_excited_state_are_not_believed` |
| LOW, P2-06: SciPy's `ArpackNoConvergence` reached the caller | that start has no result | `test_a_start_the_eigenvalue_solver_gives_up_on_is_no_result` |
| LOW, P2-05: the Microsoft adapter took any error budget and error rate; from NaN it never returned | the closed form's two checks, in one place (`surface_code.check_ranges`) | `test_the_microsoft_estimator_is_not_asked_what_has_no_meaning` |
| LOW, P2-06: a failed HDF5 write destroyed the file it was replacing | the new file is written beside the old one and moved when it is whole | `test_a_write_that_fails_leaves_the_file_that_was_there` |
| NIT, P2-04: a docstring named a test file that does not exist | corrected | – |

Each test fails on `971babd`; the NaN case there had not returned after 40 s. The total depths that `P2-04-depths.json` records for `aqc_tensor` still depend on the processor by about 1 %; its two-qubit layers do not, and no test compares the former.
