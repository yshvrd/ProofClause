# Requirements Document

## Introduction

ProofClause is a neuro-symbolic contract and policy contradiction prover. It compiles plain-English contract clauses into six strictly typed numeric/temporal JSON predicates (R1–R6) and uses Microsoft Z3 SMT to mathematically prove internal contradictions and statutory violations. The system returns SAT or UNSAT verdicts accompanied by concrete numeric counterexamples, plain-English proof traces, and conflicting clause identifiers. ProofClause operates entirely offline for all three one-click presets and completes interactive slider re-evaluations via pure Z3 in under 50 ms with zero LLM calls.

---

## Glossary

- **Analyzer**: The FastAPI service layer that orchestrates extraction, compilation, and Z3 solving for a full contract analysis request.
- **Clause**: A single typed predicate extracted from a contract, classified as one of R1–R6.
- **Compiler**: The `compiler.py` module that translates validated Pydantic clause objects into Z3 assertions.
- **Contradiction**: An UNSAT result produced by Z3 when no assignment of variables simultaneously satisfies all asserted clause constraints.
- **Counterexample**: The concrete numeric witness values (e.g., exact days_late, ₹ overcharge, downtime minutes) that demonstrate a contradiction.
- **Extractor**: The `extractor.py` module that calls an external LLM to convert raw contract text into validated Pydantic clause JSON.
- **Jurisdiction**: The active statutory overlay (India, US/California, or Internal Logic Only) applied during Z3 encoding.
- **MCP_Server**: The local Python MCP server (`mcp_server/server.py`) exposing contract verification tools.
- **Preset**: One of three bundled contracts with pre-cached extracted JSON that resolve without any LLM call.
- **Proof_Trace**: The plain-English explanation of which clauses conflict and how the contradiction was derived.
- **R1**: Security Deposit Cap clause predicate.
- **R2**: Late Fee Cap vs. Daily Accrual clause predicate.
- **R3**: Termination Notice Asymmetry clause predicate.
- **R4**: Auto-Renewal and Pre-Debit Rules clause predicate.
- **R5**: Liability Cap vs. Uncapped Indemnity clause predicate.
- **R6**: SLA Uptime vs. Excluded Maintenance clause predicate.
- **SAT**: Satisfiable — Z3 found an assignment that satisfies all constraints; no contradiction detected.
- **Simulator**: The `simulator.py` module that re-evaluates a fixed clause set against updated slider values, producing a Z3 verdict in under 50 ms.
- **SMT**: Satisfiability Modulo Theories — the decision procedure used by Z3 to reason over numeric and temporal constraints.
- **Statute**: A statutory rule encoded in `statutes.py` that is added as an additional Z3 assertion when the matching jurisdiction is active.
- **UNSAT**: Unsatisfiable — Z3 proved no assignment satisfies all constraints; a contradiction is confirmed.
- **Verdict**: The SAT or UNSAT result returned by the Compiler or Simulator along with conflicting clause IDs, Proof_Trace, and Counterexample.

---

## Requirements

### Requirement 1: Security Deposit Cap (R1)

**User Story:** As a contract reviewer, I want the system to flag security deposit amounts that exceed statutory caps, so that I can identify potentially unenforceable deposit clauses.

#### Acceptance Criteria

1. WHEN an R1 clause is compiled, THE Compiler SHALL assert a Z3 constraint comparing `deposit_amount` against `monthly_rent * multiplier` and against the active jurisdiction's statutory cap.
2. WHEN the active jurisdiction is India and the tenancy is residential, THE Compiler SHALL assert that `deposit_amount <= 2 * monthly_rent`.
3. WHEN the active jurisdiction is India and the tenancy is non-residential, THE Compiler SHALL assert that `deposit_amount <= 6 * monthly_rent`.
4. WHEN the active jurisdiction is US/California and the tenancy is residential, THE Compiler SHALL assert that `deposit_amount <= 1 * monthly_rent`.
5. WHEN Z3 returns UNSAT for an R1 clause, THE Analyzer SHALL return a Verdict containing the conflicting R1 clause ID, a Proof_Trace identifying the violated statutory cap, and a Counterexample with the exact excess deposit amount in the contract's currency; IF the R1 clause ID is missing or malformed at the point of Verdict construction, THEN THE Analyzer SHALL reject the Verdict entirely and raise a structured error identifying the missing or malformed clause ID field rather than emitting a Verdict with an absent clause ID.
6. WHEN the active jurisdiction is India and an R1 holdover scenario is detected, THE Analyzer SHALL include a UI disclaimer stating that tenancy is a state subject in India and the Model Tenancy Act 2021 applies only where enacted by the respective state.
7. THE Compiler SHALL accept R1 clause input that conforms to the R1 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 2: Late Fee Cap vs. Daily Accrual (R2)

**User Story:** As a contract reviewer, I want the system to detect contradictions between aggregate late-fee caps and daily accrual rates, so that I can identify clauses that become internally inconsistent after a calculable number of days.

#### Acceptance Criteria

1. WHEN an R2 clause is compiled, THE Compiler SHALL assert a Z3 constraint encoding the relationship between `late_fee_cap` (percentage or flat amount), `daily_accrual_rate`, and `days_late`.
2. WHEN the Z3 solver determines that `daily_accrual_rate * days_late > late_fee_cap` becomes satisfiable for some positive integer `days_late`, THE Compiler SHALL return an UNSAT Verdict containing the exact minimum `days_late` value at which the contradiction first occurs.
3. WHEN the active jurisdiction is India and an R2 clause specifies an interest rate that escalates after a default event, THE Compiler SHALL assert an additional Z3 constraint checking that escalation against Indian Contract Act 1872 Section 74 and SHALL flag the clause if the escalated rate is punitive.
4. WHEN Z3 returns UNSAT for an R2 clause, THE Analyzer SHALL return a Verdict containing the conflicting R2 clause ID, a Proof_Trace explaining which cap and which accrual rate conflict, and a Counterexample with the exact `days_late` value and the resulting overcharge amount in the contract's currency.
5. THE Compiler SHALL accept R2 clause input that conforms to the R2 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 3: Termination Notice Asymmetry (R3)

**User Story:** As a contract reviewer, I want the system to detect contradictions in termination clauses that claim mutual rights but assign unequal or sub-minimum notice periods, so that I can identify potentially unfair or legally deficient terms.

#### Acceptance Criteria

1. WHEN an R3 clause is compiled and `mutual_termination` is `true`, THE Compiler SHALL assert a Z3 constraint requiring `party_a_notice_days == party_b_notice_days`.
2. WHEN an R3 clause specifies a `minimum_notice_days` threshold, THE Compiler SHALL assert a Z3 constraint requiring both `party_a_notice_days >= minimum_notice_days` and `party_b_notice_days >= minimum_notice_days`.
3. WHEN Z3 returns UNSAT for an R3 clause, THE Analyzer SHALL return a Verdict containing the conflicting R3 clause ID, a Proof_Trace identifying whether the contradiction is due to notice asymmetry or sub-minimum notice, and a Counterexample with the exact notice-period values from the contract.
4. WHEN an R3 clause has `mutual_termination` set to `false`, THE Compiler SHALL not assert the symmetry constraint and SHALL evaluate only the minimum-notice constraint if a threshold is present.
5. THE Compiler SHALL accept R3 clause input that conforms to the R3 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 4: Auto-Renewal and Pre-Debit Rules (R4)

**User Story:** As a contract reviewer, I want the system to detect impossible cancellation windows and statutory pre-debit violations in auto-renewal clauses, so that I can flag contracts that trap consumers or violate RBI/FTC mandates.

#### Acceptance Criteria

1. WHEN an R4 clause is compiled, THE Compiler SHALL assert a Z3 constraint requiring `opt_out_days < billing_cycle_days`; WHEN `opt_out_days >= billing_cycle_days`, THE Compiler SHALL return UNSAT.
2. WHEN the active jurisdiction is India and an R4 clause specifies a `pre_debit_notice_hours` value, THE Compiler SHALL assert that `pre_debit_notice_hours >= 24` per RBI E-mandate Framework 2026.
3. WHEN the active jurisdiction is India and an R4 clause specifies a `recurring_debit_amount`, THE Compiler SHALL assert that amounts exceeding ₹15,000 require Additional Factor of Authentication per RBI E-mandate Framework 2026.
4. WHEN the active jurisdiction is US/California and an R4 clause describes auto-renewal terms, THE Compiler SHALL assert that `cancellation_mechanism` is present and non-empty, and SHALL return UNSAT when `cancellation_mechanism` is absent or empty per FTC negative-option rules.
5. WHEN Z3 returns UNSAT for an R4 clause, THE Analyzer SHALL return a Verdict containing the conflicting R4 clause ID, a Proof_Trace identifying the specific violation (impossible window, insufficient pre-debit notice, or missing cancellation mechanism), and a Counterexample with the exact offending field values.
6. THE Compiler SHALL accept R4 clause input that conforms to the R4 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 5: Liability Cap vs. Uncapped Indemnity (R5)

**User Story:** As a contract reviewer, I want the system to detect contradictions between aggregate liability caps and uncapped indemnification obligations, so that I can identify clauses where the indemnity silently voids the cap.

#### Acceptance Criteria

1. WHEN an R5 clause is compiled with an `aggregate_liability_cap` covering all claims, an `indemnity_uncapped` flag set to `true`, and `carve_out_link` absent or empty, THE Compiler SHALL assert a Z3 contradiction constraint treating the uncapped indemnity and the aggregate cap as mutually exclusive.
2. WHEN `carve_out_link` is present and non-empty, THE Compiler SHALL treat the indemnity as a named carve-out and SHALL assert SAT for the R5 constraint alone.
3. WHEN Z3 returns UNSAT for an R5 clause, THE Analyzer SHALL return a Verdict containing the conflicting R5 clause ID, a Proof_Trace explaining that the uncapped indemnity contradicts the aggregate cap in the absence of a carve-out, and a Counterexample identifying the cap amount and the indemnity obligation.
4. THE Compiler SHALL accept R5 clause input that conforms to the R5 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 6: SLA Uptime vs. Excluded Maintenance (R6)

**User Story:** As a contract reviewer, I want the system to compute the allowed monthly downtime budget from a headline uptime percentage and flag contracts where excluded maintenance windows exceed that budget, so that I can identify SLAs that are mathematically impossible to honor.

#### Acceptance Criteria

1. WHEN an R6 clause is compiled, THE Compiler SHALL compute `allowed_downtime_minutes = (1 - uptime_percent / 100) * 43200` using a 30-day month of 43,200 total minutes.
2. WHEN an R6 clause specifies `excluded_maintenance_minutes`, THE Compiler SHALL assert a Z3 constraint requiring `excluded_maintenance_minutes <= allowed_downtime_minutes`.
3. WHEN `excluded_maintenance_minutes > allowed_downtime_minutes`, THE Compiler SHALL return UNSAT.
4. WHEN Z3 returns UNSAT for an R6 clause, THE Analyzer SHALL return a Verdict containing the conflicting R6 clause ID, a Proof_Trace showing the computed `allowed_downtime_minutes`, the asserted `excluded_maintenance_minutes`, and the exact overage in minutes, and a Counterexample with the numeric values derived directly from the clause fields.
5. THE Compiler SHALL accept R6 clause input that conforms to the R6 Pydantic schema defined in `models.py` and SHALL reject input that does not conform.

---

### Requirement 7: Multi-Clause Contradiction Analysis

**User Story:** As a contract reviewer, I want the system to analyze a full contract containing multiple clause types simultaneously, so that I can discover cross-clause contradictions in a single request.

#### Acceptance Criteria

1. WHEN a `POST /api/analyze` request is received containing a list of one or more clause objects, THE Analyzer SHALL compile each clause into Z3 assertions and run the solver over the combined assertion set.
2. WHEN the combined Z3 assertion set is UNSAT, THE Analyzer SHALL return a Verdict listing all conflicting clause IDs, a Proof_Trace for each contradiction, and Counterexample values for all involved numeric fields.
3. WHEN the combined Z3 assertion set is SAT, THE Analyzer SHALL return a Verdict with status SAT and an empty conflicts list.
4. WHEN a `POST /api/analyze` request contains any clause object whose type does not match R1–R6, THE Analyzer SHALL reject the entire request with an HTTP 422 response and SHALL not analyze any clause in that request.
5. THE Analyzer SHALL complete a `POST /api/analyze` request for a contract containing up to 10 clauses within 2 seconds on a standard development machine.

---

### Requirement 8: Interactive Slider Simulation

**User Story:** As a contract reviewer, I want to adjust numeric parameters via sliders and see the Z3 verdict update in real time, so that I can explore the boundary conditions of a contradiction interactively.

#### Acceptance Criteria

1. WHEN a `POST /api/simulate` request is received, THE Simulator SHALL re-evaluate the provided clause set using updated slider values (`days_late`, `deposit_amount`, `notice_days`, or equivalent fields) using pure Z3 with zero LLM calls.
2. THE Simulator SHALL complete each `POST /api/simulate` request in under 50 milliseconds as measured from request receipt to response dispatch on the server.
3. WHEN the Simulator returns UNSAT, THE Analyzer SHALL return the updated Verdict including revised Counterexample values reflecting the slider-adjusted inputs.
4. WHEN the Simulator returns SAT after a slider adjustment that moves a parameter away from the contradiction boundary, THE Analyzer SHALL return a SAT Verdict and an empty conflicts list.
5. THE Simulator SHALL make zero external network calls during `POST /api/simulate` execution.

---

### Requirement 9: One-Click Presets

**User Story:** As a contract reviewer, I want to load a realistic pre-analyzed contract with a single click, so that I can explore the system's capabilities without needing to paste or extract any contract text.

#### Acceptance Criteria

1. THE Analyzer SHALL provide exactly three presets accessible via `GET /api/presets`: (1) Indian Urban Residential Lease (₹), (2) Indian/Global Annual SaaS and Cloud SLA (₹/$), and (3) Asymmetric Employment Offer (₹/$).
2. WHEN a preset is loaded, THE Analyzer SHALL use the preset's pre-cached extracted JSON clause objects stored in `presets.py` and SHALL make zero LLM calls.
3. WHEN a preset is loaded while the external LLM API is unavailable, THE Analyzer SHALL return the full analysis result using only the cached data without error.
4. THE Analyzer SHALL return identical analysis results for the same preset on every invocation regardless of external service availability.
5. WHEN a preset is loaded, THE Analyzer SHALL apply the jurisdiction associated with that preset (India for preset 1, Internal Logic Only or India/US for preset 2 and 3 as appropriate) unless the user has explicitly overridden the jurisdiction via the jurisdiction switcher.

---

### Requirement 10: Jurisdiction Switcher

**User Story:** As a contract reviewer, I want to switch between India, US/California, and Internal Logic Only jurisdictions, so that I can apply the correct statutory overlay for the contract under review.

#### Acceptance Criteria

1. THE Frontend SHALL display a jurisdiction toggle allowing the user to select one of three values: India, US/California, or Internal Logic Only.
2. WHEN the user changes the active jurisdiction, THE Frontend SHALL re-submit the current clause set to `POST /api/analyze` with the updated jurisdiction value.
3. WHEN the jurisdiction is set to Internal Logic Only, THE Compiler SHALL apply only internal clause-vs-clause contradiction constraints with no statutory assertions.
4. WHEN the jurisdiction is set to India, THE Compiler SHALL apply Model Tenancy Act 2021 caps for R1 clauses, RBI E-mandate Framework 2026 rules for R4 clauses, and Indian Contract Act 1872 Section 74 checks for R2 clauses.
5. WHEN the jurisdiction is set to US/California, THE Compiler SHALL apply California Civil Code residential security deposit caps for R1 clauses and FTC negative-option rules for R4 clauses.
6. THE Backend SHALL encode all jurisdiction-specific statutory rules as Z3 assertions in `statutes.py` as named constants with inline source citations.

---

### Requirement 11: Frontend Three-Pane Layout

**User Story:** As a contract reviewer, I want a structured three-pane interface, so that I can view the contract inputs, contradiction graph, and counterexample sliders simultaneously.

#### Acceptance Criteria

1. THE Frontend SHALL render a left pane containing the preset selector, jurisdiction toggle, a plain-text contract paste area, and colliding clause quotes highlighted with conflict indicators.
2. THE Frontend SHALL render a center pane containing an interactive Conflict Graph showing nodes for each clause and edges for each detected contradiction, and a Z3 Proof_Trace panel displaying the plain-English proof text.
3. THE Frontend SHALL render a right pane containing Counterexample Sliders for the fields `days_late`, `deposit_amount`, and `notice_days`; each slider SHALL trigger a `POST /api/simulate` call and display the updated verdict and ₹/$ overcharge amount in real time.
4. THE Frontend SHALL apply an architectural brutalist light theme: `#F8F8F6` grid canvas background, pure white (`#FFFFFF`) cards, `2px solid #000` sharp borders, hard black offset box-shadows (`4px 4px 0 #000`) on key cards, monospace status pills, and an optional `[DARK]` mode toggle that switches to the existing dark blueprint palette.
5. WHEN a `POST /api/analyze` or `POST /api/simulate` response contains an UNSAT Verdict, THE Frontend SHALL attempt to highlight the colliding clause quotes in the left pane and render the corresponding contradiction edges in the Conflict Graph independently; WHEN clause highlighting fails while Conflict Graph edges render successfully, THE Frontend SHALL treat the successfully rendered graph edges as a partial success without treating the full response as a failure; WHEN Conflict Graph edge rendering fails while clause highlighting succeeds, THE Frontend SHALL treat the successfully highlighted clause quotes as a partial success without treating the full response as a failure.

---

### Requirement 15: Guided Onboarding Flow

**User Story:** As a first-time user, I want a guided step-by-step onboarding flow, so that I can reach a meaningful proof result without reading documentation.

#### Acceptance Criteria

1. THE Frontend SHALL present a guided 4-screen flow on first visit: (a) **Intro** — ProofClause wordmark, one-sentence value proposition, and a "Start" CTA; (b) **Screen 01 Country** — jurisdiction picker (India, US/California, Internal Logic Only) with brief statutory context per choice; (c) **Screen 02 Contract** — side-by-side "Upload PDF / Paste Text" card and "Instant Presets" card, so users can either upload their own document or load one of the three cached presets; (d) **Screen 03 Proof Verdict & Live Redline Fixer** — the full three-pane analysis workspace.
2. WHEN a user selects a preset in Screen 02, THE Frontend SHALL advance directly to Screen 03 without requiring any additional action.
3. WHEN a user uploads or pastes contract text in Screen 02 and clicks "Verify", THE Frontend SHALL POST to `/api/analyze` and advance to Screen 03 on success.
4. THE Frontend SHALL allow navigating back to any previous screen via breadcrumb or back-arrow without losing jurisdiction selection.

---

### Requirement 16: Required Redlines / Changes Log

**User Story:** As a contract reviewer, I want a persistent log of all required redlines identified during the proof session, so that I can export an actionable legal checklist.

#### Acceptance Criteria

1. THE Frontend SHALL render a **Required Redlines / Changes Log** panel in Screen 03 that accumulates one entry per conflicting clause across all UNSAT verdicts returned during the session (from both `/api/analyze` and `/api/simulate`).
2. EACH log entry SHALL display: the clause ID, the violated statute_id (if any), the numbers-first plain-English explanation from the ProofTrace, and the slider value that triggered the entry (if from a simulate call).
3. THE Frontend SHALL provide a `[COPY REDLINES]` button that copies all log entries as plain text to the clipboard.
4. THE Frontend SHALL provide an `[EXPORT .MD]` button that downloads all log entries as a Markdown file named `redlines-<session_id>.md`, formatted as a checklist with `- [ ]` prefix per entry.
5. WHEN a slider adjustment resolves a previously logged conflict (the simulate response returns SAT for that clause), THE Frontend SHALL mark that log entry as resolved with a strikethrough style rather than removing it, so the full revision history is preserved.

---

### Requirement 12: MCP Server Tool Exposure

**User Story:** As an AI agent or tooling consumer, I want the contract verification logic exposed as MCP tools, so that I can call ProofClause verification from an agentic workflow.

#### Acceptance Criteria

1. THE MCP_Server SHALL expose a tool named `verify_contract_clauses` that accepts a list of clause objects and a jurisdiction value and returns a Verdict.
2. THE MCP_Server SHALL expose a tool named `check_statutory_compliance` that accepts a single clause object and a jurisdiction value and returns whether the clause violates any statutory rule encoded in `statutes.py`.
3. WHEN `verify_contract_clauses` is called, THE MCP_Server SHALL delegate execution to the same Compiler and Simulator logic used by the FastAPI backend without duplicating the Z3 encoding.
4. WHEN `check_statutory_compliance` is called, THE MCP_Server SHALL return a structured result identifying the specific statute violated, the violated field value, and the statutory threshold.
5. THE MCP_Server SHALL run as a local process with no external network dependencies beyond the host machine's Python environment.

---

### Requirement 13: Property-Based Testing Suite

**User Story:** As a backend developer, I want a Hypothesis-driven property-based test suite covering all six clause predicates, so that I can verify Z3 encoding correctness across the full input space.

#### Acceptance Criteria

1. THE Test_Suite SHALL contain a property test P1 asserting clause permutation invariance: for any valid list of clause objects, the set of conflicting clause IDs returned by the Compiler SHALL be identical regardless of the order in which clauses appear in the input list.
2. THE Test_Suite SHALL contain a property test P2 asserting numeric witness validity: for every UNSAT Verdict produced by the Compiler, the Counterexample values SHALL numerically falsify at least one clause constraint or statutory bound when substituted back into the encoded Z3 formula.
3. THE Test_Suite SHALL contain a property test P3 asserting bound relaxation restores SAT: for every UNSAT Verdict produced by the Compiler, relaxing the most-binding conflicting field value by at least one unit toward the satisfying direction SHALL yield a SAT result from the Compiler.
4. THE Test_Suite SHALL cover all six clause types R1–R6 within the P1, P2, and P3 property definitions.
5. THE Test_Suite SHALL be located at `tests/test_pbt_compiler.py` and SHALL be runnable via `pytest` without any external network calls or LLM API access.

---

### Requirement 14: Pydantic Schema Validation and LLM Isolation

**User Story:** As a backend developer, I want all LLM-generated clause extraction output to be validated against strict Pydantic schemas before it reaches the Z3 compiler, so that the solver never operates on malformed or adversarial input.

#### Acceptance Criteria

1. THE Extractor SHALL validate every LLM response against the corresponding R1–R6 Pydantic schema defined in `models.py` before passing the clause to the Compiler.
2. WHEN the LLM response fails schema validation, THE Extractor SHALL return a structured error identifying the failing field and SHALL not invoke the Compiler.
3. THE Extractor SHALL never emit raw Python expressions or raw Z3 expressions; all output SHALL be validated JSON matching one of the six typed clause schemas plus optional verbatim quote spans.
4. THE Compiler SHALL be a pure deterministic function: given the same clause input and jurisdiction, THE Compiler SHALL always produce the same Z3 assertion set with zero network calls or randomness.
5. WHEN the Extractor is invoked for a preset contract, THE Extractor SHALL load from the pre-cached JSON in `presets.py` and SHALL skip the LLM call entirely.
