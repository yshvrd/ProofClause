# Implementation Plan: ProofClause

## Overview

Implement ProofClause — a neuro-symbolic contract and policy contradiction prover — by building the Python backend (FastAPI + Pydantic v2 + Z3), the Vite + React + TypeScript dark-blueprint frontend, the local Python MCP server, and the full test suite in sequential, dependency-ordered steps. Each task builds on the previous, ending with everything wired together and verified.

## Tasks

- [x] 1. Scaffold project structure and install dependencies
  - Create the top-level directory layout: `backend/`, `frontend/`, `mcp_server/`, `tests/`
  - Add `backend/pyproject.toml` (or `requirements.txt`) pinning `fastapi`, `uvicorn`, `pydantic>=2`, `z3-solver`, `pytest`, `hypothesis`, `httpx`
  - Add `frontend/package.json` with `vite`, `react`, `react-dom`, `typescript`, `@types/react`, `@types/react-dom`
  - Add root-level `pytest.ini` (or `pyproject.toml` `[tool.pytest.ini_options]`) pointing `testpaths = ["tests"]`
  - Create placeholder `__init__.py` files so all `backend/` modules are importable
  - _Requirements: 7.5, 13.5_

- [x] 2. Implement `backend/models.py` — Pydantic v2 schemas
  - [x] 2.1 Define `ClauseType`, `Jurisdiction`, `BaseClause` and all six typed clause models (`R1Clause`–`R6Clause`) with discriminator `type` field, including `R4Clause.afa_enabled` and `R2Clause.base_amount`
    - Enforce per-type field validators: `uptime_percent` in [0, 100], `billing_cycle_days >= 1`, non-empty `clause_id`
    - Use `Annotated[R1Clause | … | R6Clause, Field(discriminator="type")]` for the `Clause` union
    - _Requirements: 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1, 14.3_
  - [x] 2.2 Define `Counterexample`, `ProofTrace`, and `Verdict` models
    - `Verdict.session_id: str | None = None`
    - `Verdict.conflicting_clause_ids` with `min_length=1` guard on UNSAT paths
    - _Requirements: 1.5, 7.2, 7.3_
  - [x]* 2.3 Write unit tests for schema validation round-trip
    - Serialize each `R*Clause` to JSON and deserialize through the `Clause` discriminated union; assert equality
    - Assert `ValidationError` is raised for missing required fields, wrong types, and out-of-range values
    - _Requirements: 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1, 14.2, 14.3_

- [x] 3. Implement `backend/statutes.py` — jurisdiction statutory overlays
  - [x] 3.1 Define the `StatuteRule` frozen dataclass with `rule_id`, `jurisdiction`, `citation`, and `to_z3(ctx)` method
    - Implement all eight named rules: `IND_MTA_RES_DEPOSIT`, `IND_MTA_NONRES_DEPOSIT`, `IND_MTA_HOLDOVER_2X/_4X`, `IND_ICA_S74`, `IND_RBI_PREDEBIT_24H`, `IND_RBI_AFA_15K`, `US_CA_CIV_RES_DEPOSIT`, `US_FTC_NEGOPT`
    - `INTERNAL` maps to an empty overlay — no statutory assertions
    - _Requirements: 1.2, 1.3, 1.4, 2.3, 4.2, 4.3, 4.4, 10.3, 10.4, 10.5, 10.6_
  - [x] 3.2 Expose a `get_rules(jurisdiction: Jurisdiction) -> list[StatuteRule]` helper used by `compiler.py` and the MCP server
    - _Requirements: 10.3, 10.4, 10.5_
  - [x]* 3.3 Write `tests/test_statutes.py` — example-based statute rule tests
    - For each `StatuteRule`, supply one violating clause and one complying clause per jurisdiction and assert the correct Z3 assertion is added
    - _Requirements: 1.2, 1.3, 1.4, 2.3, 4.2, 4.3, 4.4, 10.3, 10.4, 10.5_

- [x] 4. Implement `backend/compiler.py` — pure Z3 encoding
  - [x] 4.1 Define `CompileContext` dataclass with `solver: z3.Solver`, shared variable pool `var: dict[str, z3.ArithRef]`, and `name_of: dict[int, str]` for UNSAT core mapping
    - Configure the solver with `set_param(unsat_core=True)`
    - Declare shared variables: `days_late`, `deposit_amount`, `notice_days`, `recurring_debit_amount`, `downtime_minutes`
    - _Requirements: 1.1, 8.1, 14.4_
  - [x] 4.2 Implement R1 Z3 encoding in `compile_contract`
    - Assert `deposit_amount <= multiplier * monthly_rent` when `multiplier` is present
    - Assert the jurisdiction statutory cap via `statutes.get_rules(jurisdiction)` using named assertions `p("<clause_id>")` and `s("<rule_id>")`
    - Trigger the India holdover disclaimer when applicable
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_
  - [x] 4.3 Implement R2 Z3 encoding using `z3.Optimize.minimize` on the breach predicate
    - Declare `days_late = z3.Int("days_late")` with `days_late >= 1`
    - Assert the breach predicate `daily_accrual_rate * days_late > late_fee_cap` and call `Optimize.minimize(days_late)` to find the exact first contradiction day
    - When `late_fee_cap_pct` is set, derive flat cap as `late_fee_cap_pct / 100 * base_amount`
    - Assert `IND_ICA_S74` punitive escalation check when jurisdiction is India and `escalates_after_default` is true
    - _Requirements: 2.1, 2.2, 2.3, 2.4_
  - [x] 4.4 Implement R3, R4, R5, and R6 Z3 encodings
    - **R3**: assert `party_a == party_b` when `mutual_termination`; assert both `>= minimum_notice_days` when threshold is present; skip symmetry constraint when `mutual_termination` is false (Req 3.1–3.4)
    - **R4**: assert `opt_out_days < billing_cycle_days`; India pre-debit and AFA assertions; US/CA `cancellation_mechanism` non-empty check (Req 4.1–4.4)
    - **R5**: assert contradiction only when `indemnity_uncapped == True` and `carve_out_link` is absent/empty; skip when `carve_out_link` is present and non-empty (Req 5.1, 5.2)
    - **R6**: compute `allowed_downtime_minutes = (1 - uptime_percent/100) * 43200`; assert `excluded_maintenance_minutes <= allowed_downtime_minutes` (Req 6.1–6.3)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 6.1, 6.2, 6.3_
  - [x] 4.5 Implement `solve(ctx: CompileContext) -> Verdict`
    - On UNSAT: extract UNSAT core, map named assertions back to `conflicting_clause_ids` and violated `statute_id`s, produce concrete numeric counterexample via `z3.Optimize` binary search, populate `ProofTrace` with plain-English explanation
    - On SAT: return SAT Verdict with empty conflicts list
    - Raise `ClauseIdError` when a clause ID is missing or malformed at Verdict construction time
    - _Requirements: 1.5, 2.2, 2.4, 3.3, 4.5, 5.3, 6.4, 7.2, 7.3_
  - [x] 4.6 Implement `check_clause(clause, jurisdiction) -> SingleClauseResult` for the MCP path
    - _Requirements: 12.2, 12.4_
  - [x]* 4.7 Write property test P1 — clause permutation invariance
    - **Property 1: Clause permutation invariance**
    - Define Hypothesis strategies `st_r1()`–`st_r6()`, `st_clauses()`, `st_jurisdiction()`
    - For any generated clause list: compile+solve, permute, compile+solve; assert `set(conflicting_clause_ids)` is identical
    - Annotate: `# Feature: proof-clause, Property 1: permutation invariance`
    - **Validates: Requirements 13.1**
  - [x]* 4.8 Write property test P12 — compiler determinism
    - **Property 12: Compiler determinism**
    - For any clause list and jurisdiction: call `compile_contract` twice; assert Z3 assertion s-expressions are identical
    - **Validates: Requirements 14.4**

- [ ] 5. Checkpoint — verify compiler unit tests pass
  - Run `pytest tests/test_statutes.py` and any compiler unit tests; ensure all pass and Z3 is correctly installed
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement `backend/simulator.py` — <50 ms incremental re-solve
  - [x] 6.1 Implement `SimSession.__init__` to build the base solver with only relational/statutory constraints — no concrete values for slider-overridable variables (`deposit_amount`, `days_late`, `party_a_notice_days`, `party_b_notice_days`)
    - Reuse `compile_contract` but strip slider-variable concrete assertions before storing
    - _Requirements: 8.1, 8.5_
  - [x] 6.2 Implement `SimSession.simulate(overrides: dict[str, Decimal]) -> Verdict`
    - Assert concrete slider values inside `push()/pop()` blocks only
    - Extract verdict using the same `extract_verdict` helper as `compiler.py`
    - Return updated Verdict with revised counterexample values
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_
  - [x]* 6.3 Write property test P10 — simulate consistency with fresh analyze
    - **Property 10: Simulate consistency with fresh analyze**
    - For any clause set and slider overrides: assert `simulator.simulate(overrides)` Verdict equals fresh `compile_contract + solve` with overrides substituted into clause fields
    - **Validates: Requirements 8.1, 8.3, 8.4**

- [ ] 7. Implement `backend/presets.py` — three cached preset contracts
  - [ ] 7.1 Define three preset JSON constants: `indian_residential_lease` (R1 + R3 + R2, India), `saas_cloud_sla` (R6 + R5 + R4, India/US_CA), `asymmetric_employment_offer` (R3 + R5 + R2, India/US_CA)
    - Each preset: `{"id", "name", "jurisdiction", "currency", "text", "clauses"}` where `clauses` is pre-validated typed JSON
    - _Requirements: 9.1, 9.2, 9.4_
  - [ ] 7.2 Implement `load_preset(preset_id: str) -> PresetContract` that parses cached JSON through the `Clause` discriminated union — zero LLM calls
    - _Requirements: 9.2, 9.3, 9.4, 14.5_
  - [ ] 7.3 Verify each preset produces an UNSAT Verdict when compiled (the design intends each to demonstrate a contradiction)
    - Add a `tests/test_presets_determinism.py` asserting identical Verdict on repeated preset loads
    - _Requirements: 9.4_

- [ ] 8. Implement `backend/extractor.py` — LLM adapter with Pydantic validation firewall
  - [ ] 8.1 Implement `async extract_clauses(text: str, jurisdiction: Jurisdiction) -> list[Clause]`
    - Build a schema-constrained prompt embedding all six typed clause schemas plus verbatim quote-span instructions
    - Parse LLM JSON response clause-by-clause through the `Clause` discriminated union
    - Return `ExtractionError(field, expected, received)` on validation failure — never invoke the compiler
    - _Requirements: 14.1, 14.2, 14.3_
  - [ ] 8.2 Short-circuit to `presets.load_preset` when the request names a preset (skip LLM entirely)
    - _Requirements: 14.5, 9.2_
  - [ ]* 8.3 Write property test P4 — schema validation round-trip
    - **Property 4: Schema validation round-trip**
    - For any Pydantic-generated valid R1–R6 clause: serialize to JSON and deserialize; assert equality
    - For any payload violating the clause schema: assert `ValidationError` raised and compiler not invoked
    - **Validates: Requirements 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1, 14.2, 14.3**

- [ ] 9. Implement `backend/analyzer.py` — orchestration layer
  - [ ] 9.1 Implement `analyze(request: AnalyzeRequest) -> Verdict`
    - Route to `extractor.extract_clauses` (text path), `presets.load_preset` (preset path), or use provided clauses directly
    - Call `compiler.compile_contract` → `compiler.solve` → build Verdict
    - Validate every clause ID against the input clause set before constructing Verdict; raise `ClauseIdError` on mismatch
    - Assign `Verdict.session_id` from a newly created `SimSession` stored in the app-level session cache
    - _Requirements: 1.5, 7.1, 7.2, 7.3, 9.2, 9.5_
  - [ ] 9.2 Implement `simulate(request: SimulateRequest) -> Verdict`
    - Look up `SimSession` by `session_id`; return HTTP 404 with `session_expired` when not found
    - Delegate to `SimSession.simulate(overrides)` and return updated Verdict
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

- [ ] 10. Implement `backend/main.py` — FastAPI application
  - [ ] 10.1 Wire `GET /api/presets`, `POST /api/analyze`, and `POST /api/simulate` endpoints
    - `AnalyzeRequest` requires exactly one of `clauses`, `text`, or `preset_id` plus `jurisdiction`
    - Use FastAPI's discriminated-union validation so unknown clause types are rejected 422 before the analyzer runs
    - Return 404 `{"detail": "session_expired"}` when `session_id` is not in the session cache
    - _Requirements: 7.1, 7.4, 8.1, 9.1_
  - [ ] 10.2 Implement in-memory LRU session cache (cap ≈ 32 sessions) for `SimSession` objects keyed by `(clause_set_hash, jurisdiction)`
    - _Requirements: 8.1_
  - [ ] 10.3 Add server-side latency guard: measure `time.perf_counter` around each `simulate` call; log a warning when it exceeds 50 ms
    - _Requirements: 8.2_
  - [ ]* 10.4 Write `tests/test_api.py` — example-based API integration tests
    - 422 on unknown clause type (Req 7.4)
    - SAT Verdict on a clean clause set (Req 7.3)
    - UNSAT Verdict with proof traces and counterexamples (Req 7.2)
    - Preset determinism: identical Verdict on two sequential loads (Req 9.4)
    - Preset load with LLM dependency patched to raise (Req 9.3)
    - 2-second wall-clock budget for a 10-clause analyze request (Req 7.5)
    - 100 sequential `/api/simulate` calls each under 50 ms server-side (Req 8.2)
    - _Requirements: 7.2, 7.3, 7.4, 7.5, 8.2, 9.3, 9.4_

- [ ] 11. Checkpoint — full backend test suite passes
  - Run `pytest tests/` and confirm all example-based and property-based tests pass with zero external network calls
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 12. Write remaining PBT properties in `tests/test_pbt_compiler.py`
  - [ ] 12.1 Write property test P2 — UNSAT counterexample witnesses numeric falsification
    - **Property 2: UNSAT counterexample witnesses numeric falsification**
    - For any UNSAT Verdict: substitute counterexample values back into the encoded Z3 formula via a `z3.Solver` re-check on the negated bound; assert at least one constraint is numerically falsified
    - **Validates: Requirements 1.5, 2.2, 2.4, 3.3, 4.5, 5.3, 6.4, 13.2**
  - [ ] 12.2 Write property test P3 — bound relaxation restores SAT
    - **Property 3: Bound relaxation restores SAT**
    - For any UNSAT Verdict on a single-conflict clause set: relax the most-binding field to the exact satisfying boundary (R2: `late_fee_cap = daily_accrual_rate * min_days_late`; R1: `deposit_amount = k * monthly_rent`; R6: `excluded_maintenance_minutes = allowed_downtime_minutes`); re-compile and re-solve; assert SAT
    - **Validates: Requirements 2.2, 13.3**
  - [ ] 12.3 Write property test P5 — jurisdiction overlay completeness and exclusivity
    - **Property 5: Jurisdiction overlay completeness and exclusivity**
    - For any clause type and jurisdiction: assert the assertion set contains exactly the statutory rules for that jurisdiction and no cross-jurisdiction assertions
    - **Validates: Requirements 1.2, 1.3, 1.4, 2.3, 4.2, 4.3, 4.4, 10.3, 10.4, 10.5**
  - [ ] 12.4 Write property tests P6–P9 — per-clause encoding invariants
    - **Property 6**: R2 `days_late` minimality — the reported minimum is the smallest positive integer `d` such that `daily_accrual_rate * d > late_fee_cap`; **Validates: Requirements 2.2**
    - **Property 7**: R3 violation-kind accuracy — UNSAT proof trace identifies *asymmetry* iff `mutual_termination == True ∧ party_a ≠ party_b`; *sub-minimum* iff any party is below threshold; **Validates: Requirements 3.3**
    - **Property 8**: R5 carve-out SAT invariant — when `carve_out_link` is present and non-empty the R5 constraint alone always yields SAT; **Validates: Requirements 5.2**
    - **Property 9**: R6 downtime budget formula consistency — UNSAT/SAT result agrees with `excluded > (1 − uptime/100) × 43200`; counterexample overage equals the difference; **Validates: Requirements 6.1, 6.2, 6.3, 6.4**
    - _Requirements: 2.2, 3.3, 5.2, 6.1, 6.2, 6.3, 6.4, 13.4_
  - [ ]* 12.5 Write property test P11 — MCP tool equivalence (skeleton, completed after MCP task)
    - **Property 11: MCP tool equivalence**
    - For any clause list and jurisdiction: assert `verify_contract_clauses` Verdict equals `compile_contract + solve` Verdict
    - **Validates: Requirements 12.1, 12.3**

- [ ] 13. Implement `mcp_server/server.py` — local Python MCP server
  - [ ] 13.1 Implement the `verify_contract_clauses(clauses: list[Clause], jurisdiction: Jurisdiction) -> Verdict` MCP tool
    - Import and delegate directly to `backend.compiler.compile_contract` + `solve` — no Z3 encoding duplication
    - _Requirements: 12.1, 12.3_
  - [ ] 13.2 Implement the `check_statutory_compliance(clause: Clause, jurisdiction: Jurisdiction) -> list[ComplianceResult]` MCP tool
    - Delegate to `backend.compiler.check_clause`; return `{rule_id, violated, field_value, threshold, citation}` per applicable rule
    - _Requirements: 12.2, 12.4_
  - [ ] 13.3 Wire the MCP server to run as a local process with no external network dependencies; add `mcp_server/pyproject.toml` or `requirements.txt` if needed
    - _Requirements: 12.5_
  - [ ]* 13.4 Complete `tests/test_pbt_compiler.py` P11 — MCP tool equivalence
    - Run `verify_contract_clauses` via the MCP server and assert Verdict equals the FastAPI path for the same input
    - _Requirements: 12.1, 12.3_

- [ ] 14. Checkpoint — backend + MCP tests pass
  - Run the full `pytest tests/` suite including MCP and PBT tests; ensure all pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 15. Scaffold and implement `frontend/` — TypeScript types and API client
  - [ ] 15.1 Run `npm create vite@latest frontend -- --template react-ts`; configure dark-blueprint base theme in `frontend/src/index.css`
    - Add a blueprint-grid CSS background and dark colour tokens (`--bg`, `--surface`, `--accent`, `--conflict`)
    - _Requirements: 11.4_
  - [ ] 15.2 Create `frontend/src/types/index.ts` manually mirroring all backend Pydantic schemas
    - `ClauseType`, `Jurisdiction`, `R1Clause`–`R6Clause`, `Clause`, `Counterexample`, `ProofTrace`, `Verdict`
    - _Requirements: 11.1, 11.2, 11.3_
  - [ ] 15.3 Create `frontend/src/api/client.ts` with typed fetch wrappers for `GET /api/presets`, `POST /api/analyze`, `POST /api/simulate`
    - _Requirements: 7.1, 8.1, 9.1_

- [ ] 16. Implement the three-pane React layout and components
  - [ ] 16.1 Implement the left pane (`frontend/src/components/LeftPane.tsx`)
    - Preset selector dropdown (`GET /api/presets`), jurisdiction toggle (India / US/California / Internal Logic Only), plain-text contract paste area, colliding-clause quote highlights with conflict indicators
    - On jurisdiction change re-submit current clause set to `POST /api/analyze`
    - _Requirements: 11.1, 10.1, 10.2_
  - [ ] 16.2 Implement the center pane (`frontend/src/components/CenterPane.tsx`)
    - `ConflictGraph` component: nodes per clause, edges per detected contradiction using SVG or a lightweight graph lib
    - `ProofTrace` panel: render `Verdict.proof_traces` as plain-English cards
    - _Requirements: 11.2_
  - [ ] 16.3 Implement the right pane (`frontend/src/components/RightPane.tsx`)
    - Counterexample Sliders for `days_late`, `deposit_amount`, `notice_days`; each change fires `POST /api/simulate` with the active `session_id`
    - Display updated verdict, SAT/UNSAT badge, and ₹/$ overcharge amount in real time
    - _Requirements: 11.3, 8.1_
  - [ ] 16.4 Implement `useAnalysis` hook (`frontend/src/hooks/useAnalysis.ts`)
    - Track `highlighting: 'ok' | 'failed'` and `graphEdges: 'ok' | 'failed'` independently
    - Render partial success when one pane fails but the other succeeds; surface full failure only when both fail
    - Store `AnalysisState = {verdict, presetId?, jurisdiction, sliders, sourceText}` in React state
    - _Requirements: 11.5_
  - [ ] 16.5 Wire `App.tsx` to compose all three panes, pass shared `AnalysisState` down, and add CORS origin config to FastAPI so the Vite dev server can reach the backend
    - _Requirements: 11.1, 11.2, 11.3_
  - [ ]* 16.6 Write Vitest component tests for the three panes
    - Slider change triggers `POST /api/simulate`
    - Jurisdiction toggle triggers `POST /api/analyze`
    - UNSAT Verdict correctly renders proof traces and counterexample values
    - Snapshot test for dark-blueprint layout regression
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

- [ ] 17. Final checkpoint — full system integration
  - Run `pytest tests/` to confirm all backend, MCP, and PBT tests pass
  - Run `npm run test -- --run` in `frontend/` to confirm all Vitest component tests pass
  - Confirm `tests/test_api.py` latency assertions hold (2 s for 10 clauses, <50 ms per simulate call)
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP; core logic tasks are never optional
- Each task references specific requirements from `requirements.md` for full traceability
- Property tests P1–P12 correspond to the Correctness Properties section in `design.md`
- The frontend is intentionally deferred until the backend API is stable to avoid churn
- `tests/` lives at the repo root (not inside `backend/`); all test files are runnable via `pytest` from the workspace root
- `Verdict.session_id`, `R4Clause.afa_enabled`, and `R2Clause.base_amount` are new model fields introduced in the design — ensure they are added in task 2 before any downstream module uses them

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["2.3"] },
    { "id": 3, "tasks": ["3.1", "3.2"] },
    { "id": 4, "tasks": ["3.3"] },
    { "id": 5, "tasks": ["4.1"] },
    { "id": 6, "tasks": ["4.2", "4.3", "4.4"] },
    { "id": 7, "tasks": ["4.5", "4.6"] },
    { "id": 8, "tasks": ["4.7", "4.8"] },
    { "id": 9, "tasks": ["5"] },
    { "id": 10, "tasks": ["6.1"] },
    { "id": 11, "tasks": ["6.2"] },
    { "id": 12, "tasks": ["6.3", "7.1"] },
    { "id": 13, "tasks": ["7.2"] },
    { "id": 14, "tasks": ["7.3", "8.1"] },
    { "id": 15, "tasks": ["8.2"] },
    { "id": 16, "tasks": ["8.3", "9.1"] },
    { "id": 17, "tasks": ["9.2"] },
    { "id": 18, "tasks": ["10.1", "10.2", "10.3"] },
    { "id": 19, "tasks": ["10.4"] },
    { "id": 20, "tasks": ["11"] },
    { "id": 21, "tasks": ["12.1", "12.2", "12.3", "12.4"] },
    { "id": 22, "tasks": ["12.5", "13.1", "13.2"] },
    { "id": 23, "tasks": ["13.3"] },
    { "id": 24, "tasks": ["13.4"] },
    { "id": 25, "tasks": ["14"] },
    { "id": 26, "tasks": ["15.1"] },
    { "id": 27, "tasks": ["15.2", "15.3"] },
    { "id": 28, "tasks": ["16.1", "16.2", "16.3"] },
    { "id": 29, "tasks": ["16.4"] },
    { "id": 30, "tasks": ["16.5"] },
    { "id": 31, "tasks": ["16.6"] },
    { "id": 32, "tasks": ["17"] }
  ]
}
```
