# Design Document — ProofClause

## Overview

ProofClause is a neuro-symbolic contract and policy contradiction prover. It compiles plain-English contract clauses into six strictly typed numeric/temporal JSON predicates (R1–R6), encodes them as Z3 SMT assertions together with jurisdiction-specific statutory overlays, and returns SAT/UNSAT verdicts with conflicting clause IDs, plain-English proof traces, and concrete numeric counterexamples.

The design is organized around three hard guarantees:

1. **Determinism and safety** (Requirements 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1–14.4): all LLM output is quarantined behind strict Pydantic v2 validation in `extractor.py`; the Z3 layer (`compiler.py`, `simulator.py`) only ever sees typed Pydantic objects and is a pure deterministic function.
2. **Offline preset guarantee** (Requirements 9.1–9.5, 14.5): all three presets resolve entirely from cached extracted JSON in `presets.py`, with zero LLM or network dependency.
3. **Interactive latency** (Requirements 8.1–8.5): `POST /api/simulate` re-solves a cached assertion set via Z3 push/pop in under 50 ms with zero external calls.

## Architecture

### Repository layout

```
ProofClause/
├── backend/
│   ├── models.py        # Pydantic v2 schemas: R1–R6, Verdict, Counterexample, ProofTrace
│   ├── statutes.py      # Jurisdiction statutory constants (India, US/California, None)
│   ├── compiler.py      # Pure clause → Z3 encoding + UNSAT core → clause ID mapping
│   ├── simulator.py     # <50ms re-solve path (push/pop on cached solver)
│   ├── extractor.py     # LLM adapter with Pydantic validation firewall
│   ├── presets.py       # 3 cached preset contracts (extracted clause JSON)
│   ├── analyzer.py      # Orchestration: extract → compile → solve → verdict
│   └── main.py          # FastAPI app: GET /api/presets, POST /api/analyze, POST /api/simulate
├── frontend/            # Vite + React + TypeScript (dark blueprint)
│   └── src/
│       ├── types/       # TS types mirroring backend Pydantic schemas
│       ├── api/         # fetch wrappers for the three endpoints
│       ├── components/  # panes, ConflictGraph, ProofTrace, Sliders
│       └── App.tsx
├── mcp_server/
│   └── server.py        # MCP tools: verify_contract_clauses, check_statutory_compliance
└── tests/
    ├── test_pbt_compiler.py    # Hypothesis property suite P1–P3
    ├── test_api.py             # example-based API tests
    └── test_statutes.py        # jurisdiction overlay tests
```

### Data flow

```mermaid
flowchart LR
    subgraph Frontend
        UI[3-pane React UI]
    end
    subgraph Backend
        A[FastAPI main.py]
        E[extractor.py]
        P[presets.py]
        AN[analyzer.py]
        C[compiler.py]
        S[simulator.py]
        ST[statutes.py]
        Z[(Z3 Solver)]
    end

    UI -- "POST /api/analyze (text)" --> A
    A --> E
    E -- "raw text" --> LLM((External LLM<br/>only for pasted text))
    LLM -- "JSON" --> E
    E -- "validated clauses (Pydantic)" --> AN
    A -- "preset_id" --> P
    P -- "cached clause JSON" --> AN
    AN --> C
    C -- "assertions" --> Z
    ST -- "statutory assertions (jurisdiction)" --> C
    Z -- "SAT model / UNSAT core" --> C
    C -- "Verdict" --> AN --> A --> UI
    UI -- "POST /api/simulate (slider deltas)" --> A --> S
    S -- "push/pop re-solve" --> Z
    S -- "updated Verdict" --> A --> UI
```

Key property: the LLM is on a leaf path used only for pasted contract text. Preset loading (Req 9.2–9.4) and simulation (Req 8.1, 8.5) never touch it.

### Module dependency diagram

```mermaid
flowchart TD
    models[models.py]
    statutes[statutes.py] --> models
    compiler[compiler.py] --> models
    compiler --> statutes
    simulator[simulator.py] --> compiler
    extractor[extractor.py] --> models
    presets[presets.py] --> models
    analyzer[analyzer.py] --> extractor
    analyzer --> presets
    analyzer --> compiler
    main[main.py] --> analyzer
    main --> simulator
    main --> presets
    mcp[mcp_server/server.py] --> compiler
    mcp --> statutes
    tests[tests/] --> compiler
    tests --> models
```

`compiler.py` and `statutes.py` have no dependency on FastAPI, the extractor, or the LLM. This is what allows the MCP server (Req 12.3) and the PBT suite (Req 13.5) to reuse the exact same encoding without I/O.

## UI Design — Usability-Driven Redesign

### Visual Theme: Architectural Brutalist Light Grid

| Token | Value | Usage |
|---|---|---|
| `--canvas` | `#F8F8F6` | Page background grid canvas |
| `--card` | `#FFFFFF` | Card and pane backgrounds |
| `--border` | `2px solid #000` | All card and section borders |
| `--shadow-hard` | `4px 4px 0 #000` | Key card offset shadow (TopBar, Verdict card, Redlines panel) |
| `--mono` | `ui-monospace, Menlo, Consolas` | Clause IDs, statute pills, verdict badges |
| `--accent-unsat` | `#FF3B3B` | UNSAT verdict badge fill |
| `--accent-sat` | `#1A7F37` | SAT verdict badge fill |
| `--tx` | `#1A1A1A` | Primary text |
| `--tx-dim` | `#5A5A5A` | Secondary text, labels |

A `[DARK]` toggle in the top-right corner switches to the original dark blueprint palette (`--bg: #090d16`, `--border: #1f2937`). The toggle state is persisted in `localStorage`.

Grid canvas: `body` has `background: var(--canvas)` with a subtle `1px` CSS grid pattern at 24px spacing using `repeating-linear-gradient`.

---

### Guided 4-Screen Flow

```
Screen 0 (Intro)
  │
  ▼
Screen 01 (Country / Jurisdiction)
  │
  ▼
Screen 02 (Contract — Upload PDF/Paste  |  Instant Presets)
  │  ┌─────────────────────────────────────────────────────────┐
  │  │  [Upload PDF]  [Paste Text]          [Preset 1]         │
  │  │  ─────────────────────────          [Preset 2]         │
  │  │  Dropzone / Textarea                 [Preset 3]         │
  │  └─────────────────────────────────────────────────────────┘
  │
  ▼
Screen 03 (Proof Verdict & Live Redline Fixer)
  ┌───────────────┬─────────────────────┬────────────────────┐
  │ ContractDoc   │   Z3 ProofPanel     │  Redlines / Sliders│
  │ (highlighted  │   (Proof Traces +   │  (counterexample   │
  │  contract)    │    Conflict Graph)  │   sliders + log)   │
  └───────────────┴─────────────────────┴────────────────────┘
```

**Screen 0 — Intro**
- Full-screen card: ProofClause wordmark (monospace, 48px), one-sentence pitch ("Formal Z3 proof of contract contradictions — in under 50 ms."), single `[START →]` button with hard black shadow.

**Screen 01 — Country**
- Three jurisdiction cards side-by-side: India (₹ MTA/RBI rules), US/California ($ CivCode/FTC rules), Internal Logic Only.
- Each card shows the governing statutes in small monospace text.
- Selecting one advances to Screen 02.

**Screen 02 — Contract**
- Two-column grid: left card = "Upload PDF / Paste Text"; right card = "Instant Presets".
- Left card: mode toggle (PDF | Text), dropzone/textarea, `[Verify Contract]` button.
- Right card: three preset pills. Clicking any preset immediately triggers `POST /api/analyze` and skips to Screen 03.
- Jurisdiction badge shown at top; click to go back to Screen 01.

**Screen 03 — Proof Verdict & Live Redline Fixer**
- Three-pane workspace (see existing layout).
- TopBar: ProofClause wordmark · Z3 timing badge · UNSAT/SAT verdict badge · preset pills · jurisdiction badge · `[DARK]` toggle.
- Right pane gains a **Required Redlines / Changes Log** section below the sliders (see Requirement 16).

---

### Required Redlines / Changes Log (Requirement 16)

Located in the right pane below the Counterexample Sliders. Rendered as a bordered card with hard black shadow.

```
┌────────────────────────────────────────────────────────────┐  ← 2px solid #000, 4px shadow
│  REQUIRED REDLINES                   [COPY REDLINES] [EXPORT .MD]  │
├────────────────────────────────────────────────────────────┤
│  ☐  R1-lease-deposit · IND_MTA_RES_DEPOSIT                │
│     Security deposit ₹600,000 exceeds the 2× cap...       │
│     → Fix: reduce deposit to ≤ ₹400,000                   │
├────────────────────────────────────────────────────────────┤
│  ☑  R2-lease-late-fee  [RESOLVED ✓]  ~~daily accrual...~~ │  ← strikethrough when slider resolves
└────────────────────────────────────────────────────────────┘
```

Each entry renders:
- `clause_id` in a monospace pill.
- `statute_id` in a smaller monospace badge (or `INTERNAL` if none).
- Numbers-first `explanation` from `ProofTrace`.
- Slider-triggered entries append the override value that caused the state.

`[COPY REDLINES]` calls `navigator.clipboard.writeText(formattedText)`.

`[EXPORT .MD]` generates a Markdown blob:
```markdown
# ProofClause Redlines — session <session_id>
Generated: <ISO timestamp>

## Required Changes

- [ ] **R1-lease-deposit** · IND_MTA_RES_DEPOSIT
  Security deposit ₹600,000 exceeds the 2× monthly rent cap of ₹400,000 under Model Tenancy Act 2021 §11 (excess: ₹200,000).

- [x] **R2-lease-late-fee** ~~RESOLVED~~
  Daily accrual ₹166.67/day × 30 days exceeds cap ₹5,000.
```

---

### Frontend State Changes for Redesign

Add to `AnalysisState`:

```typescript
// Guided flow
screen: 0 | 1 | 2 | 3;

// Redlines log (persists across analyze + simulate calls)
redlines: RedlineEntry[];
```

```typescript
export interface RedlineEntry {
  id: string;               // "<clause_id>-<timestamp>"
  clause_id: string;
  statute_id: string | null;
  explanation: string;
  slider_override: Partial<SliderState> | null;  // null = from analyze
  resolved: boolean;        // true when a later simulate returns SAT for this clause
  resolved_at: string | null;  // ISO timestamp
}
```

`redlines` accumulates entries on every UNSAT response. An entry is marked `resolved: true` when a subsequent simulate response's `conflicting_clause_ids` no longer contains that `clause_id`.

---

### `models.py` — Pydantic v2 schemas (Requirements 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.3)

```python
ClauseType = Literal["R1", "R2", "R3", "R4", "R5", "R6"]
Jurisdiction = Literal["INDIA", "US_CA", "INTERNAL"]

class BaseClause(BaseModel):
    clause_id: str                      # e.g. "R1-a"; must be non-empty
    quote_span: tuple[int, int] | None  # verbatim char offsets into source text

class R1Clause(BaseClause):            # security deposit cap
    monthly_rent: Decimal
    deposit_amount: Decimal
    multiplier: Decimal | None         # contract-claimed cap, e.g. 3
    residential: bool

class R2Clause(BaseClause):            # late fee cap vs daily accrual
    late_fee_cap: Decimal              # flat amount
    late_fee_cap_pct: Decimal | None   # percentage of monthly rent
    base_amount: Decimal | None        # ref monthly rent / base used to convert late_fee_cap_pct to flat cap;
                                       # required when late_fee_cap_pct is set and no R1 clause is present
    daily_accrual_rate: Decimal
    escalates_after_default: bool
    escalated_rate: Decimal | None

class R3Clause(BaseClause):            # termination notice asymmetry
    mutual_termination: bool
    party_a_notice_days: int
    party_b_notice_days: int
    minimum_notice_days: int | None

class R4Clause(BaseClause):            # auto-renewal / pre-debit
    opt_out_days: int
    billing_cycle_days: int
    pre_debit_notice_hours: int | None
    recurring_debit_amount: Decimal | None
    afa_enabled: bool = False           # AFA explicitly enabled in the clause; IND_RBI_AFA_15K flags UNSAT
                                       # when recurring_debit_amount > 15000 and afa_enabled is False
    cancellation_mechanism: str | None

class R5Clause(BaseClause):            # liability cap vs uncapped indemnity
    aggregate_liability_cap: Decimal
    indemnity_uncapped: bool
    carve_out_link: str | None

class R6Clause(BaseClause):            # SLA uptime vs excluded maintenance
    uptime_percent: Decimal
    excluded_maintenance_minutes: Decimal

Clause = Annotated[R1Clause | R2Clause | R3Clause | R4Clause | R5Clause | R6Clause,
                   Field(discriminator="type")]

class Counterexample(BaseModel):
    values: dict[str, Decimal]     # e.g. {"days_late": 34, "overcharge": "₹2,300"}

class ProofTrace(BaseModel):
    clause_ids: list[str]
    statute_id: str | None
    explanation: str               # plain-English derivation

class Verdict(BaseModel):
    status: Literal["SAT", "UNSAT"]
    conflicting_clause_ids: list[str]
    proof_traces: list[ProofTrace]
    counterexample: Counterexample | None
    disclaimers: list[str]          # e.g. India state-subject note (Req 1.6)
    session_id: str | None = None   # populated by /api/analyze; returned to frontend for SimSession lookup
```

Each `R*Clause` carries a `type: Literal[...]` discriminator, so a tagged union validates in one pass and an unknown type fails with 422 at the FastAPI boundary (Req 7.4). Validators enforce per-type invariants (e.g. `uptime_percent` in [0, 100], `billing_cycle_days >= 1`).

**Clause ID integrity (Req 1.5):** the `Verdict` model declares `conflicting_clause_ids` with `min_length=1` on UNSAT construction paths, and `analyzer.py` checks every clause ID against the input clause set before building a Verdict. A missing or malformed ID raises `ClauseIdError`, a structured error listing the offending field — never an ID-less Verdict.

### `statutes.py` — jurisdiction overlays (Requirements 1.2–1.4, 2.3, 4.2–4.4, 10.3–10.6)

Named constants, each with an inline citation:

| Rule ID | Jurisdiction | Assertion added to Z3 context |
|---|---|---|
| `IND_MTA_RES_DEPOSIT` | India, residential | `deposit_amount <= 2 * monthly_rent` (Model Tenancy Act 2021 §11) |
| `IND_MTA_NONRES_DEPOSIT` | India, non-residential | `deposit_amount <= 6 * monthly_rent` (MTA 2021) |
| `IND_MTA_HOLDOVER_2X` / `_4X` | India, holdover | holdover deposit 2×/4× caps (state-variable disclaimer) |
| `IND_ICA_S74` | India | punitive-escalation check for R2 (Contract Act 1872 §74) |
| `IND_RBI_PREDEBIT_24H` | India | `pre_debit_notice_hours >= 24` (RBI E-mandate Framework 2026) |
| `IND_RBI_AFA_15K` | India | `recurring_debit_amount > 15000 ⟹ AFA required` flag |
| `US_CA_CIV_RES_DEPOSIT` | US/California, residential | `deposit_amount <= 1 * monthly_rent` (Cal. Civ. Code §1950.5) |
| `US_FTC_NEGOPT` | US/California | `cancellation_mechanism` present and non-empty (FTC negative-option rule) |

`INTERNAL` (Req 10.3) maps to an empty overlay: only clause-vs-clause constraints are asserted. Each rule is exposed as:

```python
@dataclass(frozen=True)
class StatuteRule:
    rule_id: str
    jurisdiction: Jurisdiction
    citation: str
    def to_z3(self, ctx: CompileContext) -> z3.BoolRef | None: ...
```

`check_statutory_compliance` in the MCP server (Req 12.2, 12.4) evaluates each rule against a single clause and returns `{rule_id, violated: bool, field_value, threshold, citation}`.

### `compiler.py` — pure Z3 encoding (Requirements 1.1–1.7, 2.1–2.5, 3.1–3.5, 4.1, 4.6, 5.1–5.4, 6.1–6.5, 14.4)

```python
class CompileContext:
    solver: z3.Solver
    var: dict[str, z3.ArithRef]      # shared numeric vars: days_late, deposit_amount, ...
    name_of: dict[int, str]           # assertion name → clause_id (for UNSAT cores)

def compile_contract(clauses: Sequence[Clause], jurisdiction: Jurisdiction) -> CompileContext
def solve(ctx: CompileContext) -> Verdict
def check_clause(clause: Clause, jurisdiction: Jurisdiction) -> SingleClauseResult  # MCP path
```

**Shared variable pool.** Fields that appear in sliders or across clauses (`days_late`, `deposit_amount`, `notice_days`, `recurring_debit_amount`, `downtime_minutes`) are declared once in `ctx.var`, so slider re-evaluation can tighten a bound without rebuilding the encoding.

**UNSAT cores.** Every clause assertion is pushed with a name `p("<clause_id>")` and every statute with `s("<rule_id>")`. On UNSAT, `solver.unsat_core()` returns the named assertions; mapping names back through `ctx.name_of` yields `conflicting_clause_ids` and violated `statute_id`s (Req 7.2, 1.5). Z3 is configured with `set(unsat_core=True)`.

**Counterexample extraction.** On UNSAT, the compiler finds the concrete witness by re-solving: drop to the minimal conflicting subset (the core), then use `z3.Optimize` / manual binary search on the free numeric variable to produce the *minimum* violating value (e.g. first `days_late` where accrual exceeds the cap — Req 2.2). On SAT (for exploration mode), `solver.model()` values populate the Counterexample. Every Verdict from an UNSAT path carries numeric witnesses (Req 2.4, 4.5, 6.4).

**Per-type encoding.**

- **R1 (Req 1.1–1.4):**
  - `contract_cap`: `deposit_amount <= multiplier * monthly_rent` (if `multiplier` present)
  - statute cap per jurisdiction/residential flag: `deposit_amount <= k * monthly_rent` with k ∈ {2, 6, 1}
  - contradiction: `deposit_amount > k * monthly_rent` makes the conjunction UNSAT; counterexample reports `excess = deposit_amount − k*monthly_rent` (Req 1.5).
  - India holdover triggers the state-subject disclaimer (Req 1.6).

- **R2 (Req 2.1–2.4):** the encoding checks whether the breach condition is ever *reachable*, not whether the cap is currently exceeded. Declare `days_late = z3.Int("days_late")` with `days_late >= 1`. Assert the breach predicate `daily_accrual_rate * days_late > late_fee_cap` and run `z3.Optimize.minimize(days_late)` on this assertion set (with the breach predicate, not its negation) to find the minimum `days_late` at which a breach first occurs. If `Optimize.check()` returns `sat`, a breach is reachable: the minimum model value of `days_late` is the exact first contradiction day and the Verdict is UNSAT (contradiction proven); overcharge at that day = `daily_accrual_rate * days_late − late_fee_cap` (Req 2.2, 2.4). If `daily_accrual_rate <= 0`, the breach predicate is UNSAT for all positive `days_late` — no contradiction exists and the Verdict is SAT. When `late_fee_cap_pct` is provided instead of a flat `late_fee_cap`, the flat cap is derived as `late_fee_cap_pct / 100 * base_amount` using the `base_amount` field on `R2Clause` (see models.py). India: if `escalates_after_default`, `IND_ICA_S74` asserts the escalated rate must not be punitive (compensation-only); a punitive escalation flags the clause (Req 2.3). For `/api/simulate` with a specific slider value `d` for `days_late`: assert `days_late == d` and check `daily_accrual_rate * d <= late_fee_cap`. If this is UNSAT (the cap is exceeded at day `d`), return UNSAT; if SAT, return SAT. This ensures sliding `days_late` below the threshold cleanly flips to SAT.

- **R3 (Req 3.1–3.4):** if `mutual_termination`: `party_a_notice_days == party_b_notice_days`. If `minimum_notice_days` present: `party_a_notice_days >= min ∧ party_b_notice_days >= min` (asserted regardless of mutuality — Req 3.4 evaluates the minimum-notice constraint when `mutual_termination` is false). Notice values are fixed constants in the clause, so UNSAT is decided at assertion time; the proof trace distinguishes *asymmetry* vs *sub-minimum* by which named assertion appears in the core (Req 3.3).

- **R4 (Req 4.1–4.4):**
  - `opt_out_days < billing_cycle_days`; violation of this is an immediate UNSAT witness (impossible window).
  - India: `pre_debit_notice_hours >= 24`; `recurring_debit_amount > 15000` requires AFA (flagged in the proof trace).
  - US/CA: `cancellation_mechanism` non-empty; absent/empty ⇒ UNSAT.
  - The proof trace names the specific violation type from which named assertion is in the core (Req 4.5).

- **R5 (Req 5.1–5.2):** contradiction asserted **iff** `aggregate_liability_cap` covers all claims ∧ `indemnity_uncapped == true` ∧ `carve_out_link` is absent/empty. Encoding: an auxiliary Boolean `all_claims_under_cap` with the constraint `all_claims_under_cap == False` (an uncapped indemnity means at least one claim escapes the cap, so "all claims ≤ cap" is false while the cap clause asserts it true). When `carve_out_link` is present and non-empty, no contradiction is asserted and the R5 constraint alone is SAT (Req 5.2).

- **R6 (Req 6.1–6.3):** `allowed_downtime_minutes = (1 − uptime_percent/100) * 43200` (30-day month, 43,200 minutes). Constraint: `excluded_maintenance_minutes <= allowed_downtime_minutes`. UNSAT when excluded exceeds budget; counterexample shows both values plus the overage (Req 6.4).

### `simulator.py` — <50 ms re-solve (Requirements 8.1–8.5)

```python
class SimSession:
    base_solver: z3.Solver           # holds ONLY relational + statutory assertions
    base_clauses: list[Clause]       # original clause objects (for re-compile if needed)
    jurisdiction: Jurisdiction

    def __init__(self, clauses, jurisdiction):
        # compile relational/statutory constraints only — no concrete slider values
        self.base_solver = build_base_solver(clauses, jurisdiction)
        self.base_clauses = clauses
        self.jurisdiction = jurisdiction

    def simulate(self, overrides: dict[str, Decimal]) -> Verdict:
        self.base_solver.push()
        try:
            # assert concrete slider values as temp assertions inside push/pop
            for field, value in overrides.items():
                var = ctx.var[field]
                self.base_solver.add(var == value)
            result = self.base_solver.check()
            return extract_verdict(self.base_solver, result)
        finally:
            self.base_solver.pop()
```

The base `z3.Solver` in `SimSession` MUST only contain relational/statutory constraints — it MUST NOT contain concrete assertions on slider-overridable variables (`deposit_amount`, `days_late`, `party_a_notice_days`, `party_b_notice_days`). These concrete values are asserted only inside `push()/pop()` blocks during each simulate call. This guarantees that sliding a conflicting value (e.g. `deposit_amount`) below the contradiction threshold actually restores SAT, because the base solver contains no concrete value assertions that would continue to force the contradiction.

The expensive part (encoding + first solve) happens once at analyze time. Each simulate call uses incremental Z3 via push/pop — no encoding rebuild, no network, no LLM (Req 8.1, 8.5). The session cache is keyed by `(clause_set_hash, jurisdiction)` in the FastAPI app; sliders reference the active session. Budget check: a 6-clause incremental check on presolved state measures single-digit ms; the design targets < 20 ms headroom, and the test suite asserts a wall-clock budget (see Testing Strategy).

### `extractor.py` — LLM adapter with validation firewall (Requirements 14.1–14.5)

```python
async def extract_clauses(text: str, jurisdiction: Jurisdiction) -> list[Clause]
```

- Sends the raw text with a schema-constrained prompt (six typed schemas, plus verbatim quote spans).
- The LLM response is parsed as JSON and validated clause-by-clause against the discriminated `Clause` union (Req 14.1).
- On validation failure: return `ExtractionError(field, expected, received)`; the compiler is never invoked (Req 14.2).
- The extractor structurally cannot return Python or Z3 expressions: its return type is `list[Clause]`, i.e. validated Pydantic objects only (Req 14.3).
- When the request names a preset, `extract_clauses` delegates to `presets.py` and the LLM call is skipped entirely (Req 14.5, 9.2).

### `presets.py` (Requirements 9.1–9.5)

Three cached contracts, each a JSON file embedded as Python constants, already in validated clause form:

1. `indian_residential_lease` — jurisdiction India; R1 (deposit 3× monthly rent vs 2× cap), R3 (asymmetric notice), R2 (late fee accrual).
2. `saas_cloud_sla` — jurisdiction India or US/CA; R6 (99.9% uptime vs excluded maintenance), R5 (uncapped indemnity vs cap), R4 (auto-renewal).
3. `asymmetric_employment_offer` — India/US; R3 (notice asymmetry 60 vs 15 days), R5, R2.

Each preset stores `{"id", "name", "jurisdiction", "currency", "text", "clauses"}` where `clauses` is the extracted typed JSON. Loading a preset compiles the cached clauses directly — zero LLM calls, identical results every invocation (Req 9.2–9.4). The jurisdiction is the preset's own unless overridden by the switcher (Req 9.5).

### `main.py` — FastAPI app (Requirements 7.1–7.5, 8.2, 9.1)

```python
app = FastAPI()

GET  /api/presets                       → list[PresetSummary]
POST /api/analyze  AnalyzeRequest       → Verdict | 422
POST /api/simulate SimulateRequest      → Verdict | 404 | 422
```

`AnalyzeRequest = {clauses?: list[Clause], text?: str, preset_id?: str, jurisdiction: Jurisdiction}` — exactly one of clauses/text/preset. FastAPI's discriminated-union validation rejects any clause whose type is not R1–R6 with a 422 **before** the analyzer runs, so no clause in a malformed request is analyzed (Req 7.4). `SimulateRequest = {session_id, overrides: dict[str, Decimal]}` where `session_id` references the SimSession created by the preceding analyze.

## Data Models

The wire-level data models are the Pydantic schemas above; the persistent data model is intentionally minimal:

- **Preset store**: 3 static JSON payloads embedded in `presets.py` (no database — scope guard).
- **Session store**: in-memory `dict[session_id, SimSession]`, created by `/api/analyze`, consumed and refreshed by `/api/simulate`. Session eviction: simple LRU cap (e.g. 32 sessions) to bound memory; no persistence required.
- **Frontend state**: `AnalysisState = {verdict, presetId?, jurisdiction, sliders, sourceText}` held in React; TS types in `frontend/src/types/` are generated to mirror the backend schemas (single manual mirror, kept in sync via a schema snapshot test).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

The properties below are derived from the acceptance criteria via property-based testing (PBT) using **Hypothesis**. Each property admits a "for all" framing over generated inputs and is implemented as a single Hypothesis `@given` test in `tests/test_pbt_compiler.py`.

---

### Property 1: Clause permutation invariance

*For any* valid list of clause objects and any jurisdiction, the **set** of conflicting clause IDs returned by `compile_contract` + `solve` is identical regardless of the order in which the clauses appear in the input list.

**Validates: Requirements 13.1**

---

### Property 2: UNSAT counterexample witnesses numeric falsification

*For any* UNSAT Verdict returned by the Compiler, substituting the Counterexample field values back into the encoded Z3 formula shall numerically falsify at least one clause constraint or statutory bound — i.e. the witness proves the contradiction rather than merely labeling it.

**Validates: Requirements 1.5, 2.2, 2.4, 3.3, 4.5, 5.3, 6.4, 13.2**

---

### Property 3: Bound relaxation restores SAT

*For any* UNSAT Verdict returned by the Compiler on a clause set containing a single conflict, relaxing the most-binding conflicting numeric field **past the computed witness overage** — that is, setting the field to exactly the satisfying boundary value (not merely decrementing by 1 unit) — shall yield a SAT result when the clause set is re-compiled and re-solved with the updated value. For R2: set `late_fee_cap` to `daily_accrual_rate * min_days_late` (the exact boundary). For R1: set `deposit_amount` to `k * monthly_rent`. For R6: set `excluded_maintenance_minutes` to `allowed_downtime_minutes`. The relaxed value must reach the precise satisfying boundary, not merely approach it.

**Validates: Requirements 2.2, 13.3**

---

### Property 4: Schema validation round-trip

*For any* Pydantic-generated valid R1–R6 clause object, serializing it to JSON and deserializing it through the discriminated `Clause` union shall produce an equal object; *for any* payload that violates the clause schema (missing required field, wrong type, out-of-range value), deserialization shall raise a `ValidationError` and the Compiler shall not be invoked.

**Validates: Requirements 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1, 14.2, 14.3**

---

### Property 5: Jurisdiction overlay completeness and exclusivity

*For any* clause type and any jurisdiction, the assertion set produced by `compile_contract` shall contain exactly the statutory rules associated with that jurisdiction: the India overlay for `INDIA`, the US/California overlay for `US_CA`, and no statutory assertions for `INTERNAL` — with no cross-jurisdiction assertions present.

**Validates: Requirements 1.2, 1.3, 1.4, 2.3, 4.2, 4.3, 4.4, 10.3, 10.4, 10.5**

---

### Property 6: R2 days_late minimality

*For any* R2 clause where the UNSAT Verdict reports a minimum `days_late` value, that value shall be the smallest positive integer `d` such that `daily_accrual_rate * d > late_fee_cap`, and no smaller positive integer shall yield a contradiction.

**Validates: Requirements 2.2**

---

### Property 7: R3 violation-kind accuracy

*For any* UNSAT R3 clause, the proof trace shall identify the violation kind as *asymmetry* if and only if `mutual_termination == true ∧ party_a_notice_days ≠ party_b_notice_days`, and as *sub-minimum* if and only if at least one party's notice days falls below `minimum_notice_days`.

**Validates: Requirements 3.3**

---

### Property 8: R5 carve-out SAT invariant

*For any* R5 clause where `carve_out_link` is present and non-empty, the R5 constraint alone shall always yield SAT — regardless of `aggregate_liability_cap` and `indemnity_uncapped` values.

**Validates: Requirements 5.2**

---

### Property 9: R6 downtime budget formula consistency

*For any* R6 clause with given `uptime_percent` and `excluded_maintenance_minutes`, the UNSAT/SAT result shall agree with the inequality `excluded_maintenance_minutes > (1 − uptime_percent/100) × 43200`, and the Counterexample overage value shall equal the difference when UNSAT.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4**

---

### Property 10: Simulate consistency with fresh analyze

*For any* combination of a compiled clause set and a set of slider override values, the Verdict returned by `simulator.simulate(overrides)` shall equal the Verdict that would be returned by a fresh `compile_contract` + `solve` call with the override values substituted into the corresponding clause fields.

**Validates: Requirements 8.1, 8.3, 8.4**

---

### Property 11: MCP tool equivalence

*For any* list of clause objects and any jurisdiction, `verify_contract_clauses(clauses, jurisdiction)` called through the MCP server shall return a Verdict equal to the Verdict returned by `compile_contract` + `solve` called directly with the same inputs.

**Validates: Requirements 12.1, 12.3**

---

### Property 12: Compiler determinism

*For any* clause list and jurisdiction, calling `compile_contract` twice with the same inputs shall produce Z3 assertion sets that are textually identical (as s-expressions), with no randomness or external state.

**Validates: Requirements 14.4**

## Error Handling

| Failure | Detection | Behavior | Req |
|---|---|---|---|
| Malformed / unknown clause type | Pydantic discriminated union at request boundary | HTTP 422, whole request rejected, nothing analyzed | 7.4 |
| LLM response fails schema validation | Extractor post-validation | Structured `ExtractionError` (field, expected, received); compiler not invoked | 14.2 |
| LLM API unavailable / rate-limited | Extractor call timeout | Only affects pasted-text path; presets and simulate unaffected | 9.3 |
| Missing/malformed clause ID at Verdict construction | Analyzer pre-check | `ClauseIdError`; Verdict rejected entirely with structured field identification | 1.5 |
| Slider adjust on unknown/expired session | Simulate request validation | HTTP 404 with `session_expired`; frontend re-runs analyze | 8.1 |
| Zero clauses in analyze | Request schema (`min_length=1`) | 422 | 7.1 |
| Z3 internal error | Solver wrapper | 500 with structured error; never a partial Verdict | — |
| Partial frontend render (highlighting vs graph) | Per-pane try/catch in React | Successful pane treated as partial success; the other pane shows its own inline error, response not treated as failed | 11.5 |

The frontend partial-success rule (Req 11.5): `useAnalysis` state tracks `highlighting: 'ok' | 'failed'` and `graphEdges: 'ok' | 'failed'` independently; a response is only surfaced as failed if both render paths fail.

## Testing Strategy

**Dual approach: Hypothesis property tests (P1–P3) plus example-based unit/integration tests.**

### Property-based tests — `tests/test_pbt_compiler.py` (Requirement 13)

Library: **Hypothesis**. Each test runs ≥ 100 examples (`@settings(max_examples=100)`), makes zero network/LLM calls (Req 13.5), and is tagged with the design property (e.g. `# Feature: proof-clause, Property 1: permutation invariance`).

- **Strategies**: `st_r1()…st_r6()` generate valid clause objects per type (bounded Decimals/ints with sign constraints and, for each contradiction-capable type, generators biased to both satisfying and violating regions); `st_clauses()` composes them into lists of 1–10 clauses; `st_jurisdiction()` picks INDIA / US_CA / INTERNAL.
- **P1 (Req 13.1)**: for any generated clause list, compile+solve, then permute the list, compile+solve, and assert the **set** of `conflicting_clause_ids` is identical.
- **P2 (Req 13.2)**: for any UNSAT verdict, substitute the counterexample values back into the encoded formula (via a `z3.Solver` re-check on the negated bound) and assert at least one constraint is numerically falsified.
- **P3 (Req 13.3)**: for any UNSAT verdict, identify the most-binding conflicting field from the proof trace, relax it one unit toward the satisfying direction, re-solve, and assert SAT.
- **Coverage (Req 13.4)**: strategy composition guarantees every run exercises all six types; the P1–P3 test bodies are type-generic over the shared clause strategy.

### Example-based tests

- `test_statutes.py`: each statutory rule with one violating and one complying clause, per jurisdiction (Req 1.2–1.4, 2.3, 4.2–4.4, 10.3–10.5).
- `test_api.py`: FastAPI `TestClient` — 422 on unknown clause type (Req 7.4), SAT on clean contract (Req 7.3), UNSAT verdict with traces + counterexamples (Req 7.2), preset determinism across repeated invocations (Req 9.4), preset load with the LLM dependency forcibly failing (Req 9.3), 2-second budget for 10 clauses (Req 7.5).
- **Latency test** (Req 8.2): 100 sequential `/api/simulate` calls on a preset session; assert each completes server-side in < 50 ms (measured inside the endpoint via `time.perf_counter`, plus an end-to-end percentile check with generous network allowance).
- **MCP tests**: invoke `verify_contract_clauses` and `check_statutory_compliance` and assert results equal the FastAPI path's for the same input (Req 12.1–12.4).

### Frontend tests

- Vitest component tests for the three panes: slider → simulate call, jurisdiction toggle → analyze call, UNSAT rendering of traces and counterexample (Req 11.1–11.4). Visual style (Req 11.4) is reviewed, snapshot-tested for layout regressions.
