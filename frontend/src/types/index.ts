/**
 * TypeScript types mirroring backend Pydantic v2 schemas exactly.
 * Field names, types, and optionality must match the wire JSON.
 */

// ---- Jurisdiction -------------------------------------------------------

export type Jurisdiction = 'INDIA' | 'US_CA' | 'INTERNAL';

// ---- Clause types -------------------------------------------------------

export type ClauseType = 'R1' | 'R2' | 'R3' | 'R4' | 'R5' | 'R6';

export interface BaseClause {
  clause_id: string;
  quote_span: [number, number] | null;
}

/** Security deposit cap */
export interface R1Clause extends BaseClause {
  type: 'R1';
  monthly_rent: string;         // Decimal serialised as string
  deposit_amount: string;
  multiplier: string | null;
  residential: boolean;
}

/** Late fee cap vs daily accrual */
export interface R2Clause extends BaseClause {
  type: 'R2';
  late_fee_cap: string | null;
  late_fee_cap_pct: string | null;
  base_amount: string | null;
  daily_accrual_rate: string;
  escalates_after_default: boolean;
  escalated_rate: string | null;
}

/** Termination notice asymmetry */
export interface R3Clause extends BaseClause {
  type: 'R3';
  mutual_termination: boolean;
  party_a_notice_days: number;
  party_b_notice_days: number;
  minimum_notice_days: number | null;
}

/** Auto-renewal and pre-debit rules */
export interface R4Clause extends BaseClause {
  type: 'R4';
  opt_out_days: number;
  billing_cycle_days: number;
  pre_debit_notice_hours: number | null;
  recurring_debit_amount: string | null;
  afa_enabled: boolean;
  cancellation_mechanism: string | null;
}

/** Liability cap vs uncapped indemnity */
export interface R5Clause extends BaseClause {
  type: 'R5';
  aggregate_liability_cap: string;
  indemnity_uncapped: boolean;
  carve_out_link: string | null;
}

/** SLA uptime vs excluded maintenance */
export interface R6Clause extends BaseClause {
  type: 'R6';
  uptime_percent: string;
  excluded_maintenance_minutes: string;
}

export type Clause = R1Clause | R2Clause | R3Clause | R4Clause | R5Clause | R6Clause;

// ---- Verdict & traces ---------------------------------------------------

/** Concrete numeric witness values */
export interface Counterexample {
  values: Record<string, string>;  // key → Decimal serialised as string
}

/** Plain-English explanation of one contradiction */
export interface ProofTrace {
  clause_ids: string[];
  statute_id: string | null;
  explanation: string;
}

/** Full Z3 verdict returned by /api/analyze and /api/simulate */
export interface Verdict {
  status: 'SAT' | 'UNSAT';
  conflicting_clause_ids: string[];
  proof_traces: ProofTrace[];
  counterexample: Counterexample | null;
  disclaimers: string[];
  session_id: string | null;
  clauses?: Clause[];
}

// ---- Preset summary (GET /api/presets) ----------------------------------

export interface PresetSummary {
  id: string;
  name: string;
  jurisdiction: Jurisdiction;
  currency: string;             // 'INR' | 'USD'
  text: string;                 // full contract text for ContractDoc highlighting
  clauses: Clause[];            // pre-validated clause objects for instant offline load
}

// ---- API request shapes -------------------------------------------------

export interface AnalyzeRequest {
  clauses?: Clause[];
  text?: string;
  preset_id?: string;
  jurisdiction: Jurisdiction;
}

export interface SimulateRequest {
  session_id: string;
  overrides: Record<string, number>;
}

// ---- Frontend-only state ------------------------------------------------

export type RenderStatus = 'ok' | 'failed';

export interface SliderState {
  days_late: number;
  deposit_amount: number;
  party_a_notice_days: number;
  party_b_notice_days: number;
}

/** One entry in the persistent Required Redlines log */
export interface RedlineEntry {
  /** Unique ID: "<clause_id>-<timestamp-ms>" */
  id: string;
  clause_id: string;
  statute_id: string | null;
  explanation: string;
  /** Original (baseline) human-readable value string from first analyze */
  baseline_value: string | null;
  /** Override that resolved or changed the entry (null = from analyze) */
  slider_override: Partial<SliderState> | null;
  /** true when a later simulate returns SAT for this clause */
  resolved: boolean;
  /** Human-readable resolved value string (after slider fix) */
  resolved_value: string | null;
  /** ISO timestamp when resolved */
  resolved_at: string | null;
}

export interface AnalysisState {
  /** Guided 4-screen flow: 0=Intro, 1=Country, 2=Contract, 3=Verdict */
  screen: 0 | 1 | 2 | 3;
  verdict: Verdict | null;
  presetId: string | null;
  jurisdiction: Jurisdiction;
  sliders: SliderState;
  sourceText: string;
  clauses: Clause[];
  presets: PresetSummary[];
  loading: boolean;
  error: string | null;
  /** Round-trip ms from the last /api/analyze call */
  analyzeMs: number | null;
  /** Round-trip ms from the last /api/simulate call */
  simulateMs: number | null;
  /** Independent partial-render tracking (Req 11.5) */
  highlighting: RenderStatus;
  graphEdges: RenderStatus;
  /** Persistent Required Redlines log — accumulates across analyze + simulate */
  redlines: RedlineEntry[];
  /** Original clause values captured at first analyze (for diff display) */
  baselineClauses: Clause[];
  /** Uploaded PDF file (if any) for preview on Verdict screen */
  pdfFile: File | null;
}
