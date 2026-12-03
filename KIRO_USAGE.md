# Kiro Usage Log — ProofClause

> Engineering log documenting how Kiro IDE, Specs, Steering, Agent Hooks, Property-Based Testing, and MCP shaped **ProofClause** (Kiroween 2026 — Frankenstein).

---

## 1. Steering Architecture (`.kiro/steering/`)

Created two scoped workspace steering files **before** generating specs or code:

- **`architecture.md` (`inclusion: always`)** — Locks the minimal stack (`FastAPI`, `Pydantic v2`, `z3-solver`, `Hypothesis`, `Vite + React + TS`), restricts scope strictly to 6 clause types (`R1`–`R6`), and enforces the `<50ms` simulation latency budget.
- **`z3-invariants.md` (`inclusion: fileMatch` → `backend/**/*.py`)** — Enforces the neuro-symbolic firewall: LLM output is restricted to validated Pydantic JSON, `compiler.py`/`simulator.py` remain 100% deterministic pure functions, and every `UNSAT` verdict must return concrete numeric witnesses.

---

## 2. Spec-Driven Development vs. Vibe Coding (`.kiro/specs/proof-clause/`)

Used Kiro's **Requirements-First Feature Spec** workflow to lock `requirements.md` (14 EARS requirements), `design.md` (12 correctness properties `P1`–`P12`), and `tasks.md` (17 dependency-ordered tasks) before writing application code.

### Bugs Caught Before Line 1 of Code

**Via Kiro `Analyze Requirements` (5 formal edge cases resolved):**
1. **`R5` Z3 soundness:** Conditioned the contradiction assertion on `carve_out_link` being absent/empty so valid carve-outs evaluate to `SAT` natively inside Z3.
2. **`R1 AC5` fail-fast integrity:** Enforced raising `ClauseIdError` on missing/malformed clause IDs instead of emitting partial verdicts.
3. **`R4 AC4` solver determinism:** Scoped FTC `cancellation_mechanism` verification to a mechanical non-empty check in Z3, keeping prose judgment isolated in the extractor.
4. **`R7 AC4` atomic rejection:** Locked whole-request HTTP `422` rejection when any clause type is unknown, preventing unsound partial `SAT` verdicts.
5. **`R11 AC5` UI resilience:** Decoupled left-pane quote highlighting from proof card rendering so text-offset mismatches never hide a valid Z3 proof.

**Via `design.md` Review (5 architecture & math bugs fixed prior to `tasks.md`):**
1. **`R2` breach encoding:** Fixed an inverted cap check to assert `daily_accrual_rate * days_late > late_fee_cap` with `z3.Optimize.minimize(days_late)`.
2. **`SimSession` `push/pop` isolation:** Excluded concrete slider values (`deposit_amount`, `days_late`, notice days) from permanent base solver assertions so lowering values restores `SAT`.
3. **Wire & schema completeness:** Added `Verdict.session_id`, `R4Clause.afa_enabled` (RBI ₹15,000 AFA enforcement), and `R2Clause.base_amount` (standalone `R2` percentage caps).
4. **Property 3 precision:** Tightened bound-relaxation PBT to target the exact satisfying boundary.
5. **Test layout alignment:** Standardized test root at `tests/test_pbt_compiler.py`.

---

## 3. Implementation Catches & Spec-Driven Fixes

- **Z3Py tracking API (`statutes.py`):** Caught `solver.add(expr, label)` raising `Z3Exception` across 6 statute tests; fixed to `solver.assert_and_track(expr, label)`.
- **Pydantic SAT regression (`models.py`):** Caught unconditional `min_length=1` on `Verdict.conflicting_clause_ids` breaking valid `SAT` verdicts; moved the non-empty check to `ClauseIdError` enforcement on `UNSAT` construction.
- **Multi-clause UNSAT core masking (`compiler.py`, `simulator.py`):** A single Z3 `unsat_core()` call returns only one minimal core, hiding simultaneous breaches in multi-clause contracts. Added deterministic per-clause core aggregation alongside the combined check and replaced the R2 floor shortcut with `z3.Optimize.minimize(days_late)`.
- **Frontend UX & Jurisdiction Safety:** Locked jurisdiction badges on the Verdict screen to prevent accidental cross-currency re-analysis (`₹` vs `$`), added loading states, highlighted clause matching for custom PDFs, and pure ASCII `.md` redline export.

---

## 4. Agent Hooks (`.kiro/hooks/run-pbt.json`)

- Configured a shell save hook (`run-pbt.json`) that automatically runs `.venv/bin/python -m pytest tests/ -q` on edits inside `backend/**/*.py`, catching regressions immediately without spending LLM credits.

---

## 5. Property-Based Testing & Anti-Lie Verification (`tests/`)

- **101 passing tests** across 5 suites:
  - `tests/test_pbt_compiler.py` — Hypothesis strategies `st_r1()`–`st_r6()`, clause permutation invariance, `SimSession` equivalence, compiler determinism, and threshold-flip properties.
  - `tests/test_statutes.py` — India (MTA 2021, ICA §74, RBI E-Mandate) and US_CA (AB 12 §1950.5, FTC) statutory boundary tests.
  - `tests/test_presets_determinism.py` — Determinism and `quote_span` integrity across cached presets.
  - `tests/test_truthfulness.py` — Ground-truth anti-lie suite verifying exact numerical alignment between contract prose, clauses, and Z3 verdicts.
  - `tests/test_api.py` — FastAPI endpoint and session lifecycle tests.

---

## 6. MCP Server (`mcp_server/server.py` & `.kiro/settings/mcp.json`)

- Built a local Model Context Protocol server exposing ProofClause's Z3 verification engine directly to Kiro and MCP-compatible agents, registered via `.kiro/settings/mcp.json`.

---

## 7. Build Summary

| Milestone | Kiro Features Used | Status |
| :--- | :--- | :---: |
| **Spec & Steering Foundation** | Workspace Steering (2), Feature Spec (`requirements`, `design`, `tasks`), `Analyze Requirements` | Complete |
| **Models, Statutes & Z3 Engine** | Pydantic `R1`–`R6`, India/US/Internal rules, Z3 compiler + `z3.Optimize`, `SimSession` push/pop | Complete |
| **Extractor, API & 9 Presets** | Groq LLM extraction, PDF parser, 9 hardened jurisdiction-specific presets | Complete |
| **PBT, Hooks & MCP Server** | `run-pbt.json` hook, 101 passing tests (Hypothesis + anti-lie), `mcp_server/server.py` | Complete |
| **Frontend UI & Docker** | 4-step React/TS app, live sliders, highlighted PDF/text view, ASCII export, Docker Compose | Complete |