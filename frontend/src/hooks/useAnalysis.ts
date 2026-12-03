/**
 * useAnalysis — central state hook for ProofClause.
 *
 * Key invariants:
 *  - Screen 0 is the initial screen. Presets are prefetched in background on
 *    mount so Screen 2 loads instantly — the user is NOT auto-advanced past Screen 0.
 *  - Slider values are always seeded from the analyze counterexample so the
 *    first simulate call sends the actual contract values, not arbitrary defaults.
 *  - slideAndSimulate immediately updates local slider state (no waiting for the
 *    network round-trip) then fires POST /api/simulate with the full merged slider
 *    set at ~50ms debounce, guarded against out-of-order responses.
 *  - After a simulate response arrives, analyzeMs is cleared so the topbar shows
 *    "Z3 sim · X ms" not the stale analyze time.
 *  - On 404 session_expired, transparently re-runs /api/analyze, then retries.
 *  - baselineClauses stores the first analyze result so RedlinesPanel can diff
 *    original vs current simulated values accurately.
 *  - redlines accumulates UNSAT entries across both analyze and simulate calls;
 *    entries are marked resolved when a later call returns SAT for that clause.
 *  - highlighting / graphEdges tracked independently (Req 11.5).
 */

import { useCallback, useEffect, useReducer, useRef } from 'react';
import {
  ApiError,
  SessionExpiredError,
  getPresets,
  postAnalyze,
  postSimulate,
} from '../api/client';
import type {
  AnalysisState,
  Clause,
  Jurisdiction,
  RedlineEntry,
  RenderStatus,
  SliderState,
  Verdict,
} from '../types';

// ---- Defaults (used only before any analyze result arrives) -------------

const INITIAL_SLIDERS: SliderState = {
  days_late: 30,
  deposit_amount: 400000,
  party_a_notice_days: 60,
  party_b_notice_days: 15,
};

/** Seed slider values from the counterexample returned by /api/analyze. */
function slidersFromVerdict(v: Verdict, prev: SliderState): SliderState {
  const cx = v.counterexample?.values ?? {};
  return {
    days_late:
      cx['days_late'] != null ? Math.round(Number(cx['days_late'])) : prev.days_late,
    deposit_amount:
      cx['deposit_amount'] != null ? Number(cx['deposit_amount']) : prev.deposit_amount,
    party_a_notice_days:
      cx['party_a_notice_days'] != null
        ? Math.round(Number(cx['party_a_notice_days']))
        : prev.party_a_notice_days,
    party_b_notice_days:
      cx['party_b_notice_days'] != null
        ? Math.round(Number(cx['party_b_notice_days']))
        : prev.party_b_notice_days,
  };
}

// ---- Redline helpers ----------------------------------------------------

function fmtRupee(n: number): string {
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
}
function fmtDollar(n: number): string {
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
}
function fmtMoney(n: number, currency: 'INR' | 'USD'): string {
  return currency === 'INR' ? fmtRupee(n) : fmtDollar(n);
}
function detectCurrency(jurisdiction: Jurisdiction): 'INR' | 'USD' {
  return jurisdiction === 'US_CA' ? 'USD' : 'INR';
}

/** Build a human-readable baseline value string for a clause. */
function baselineValueForClause(
  clauseId: string,
  clauses: Clause[],
  currency: 'INR' | 'USD',
): string | null {
  const c = clauses.find((cl) => cl.clause_id === clauseId);
  if (!c) return null;
  if (c.type === 'R1') return fmtMoney(Number(c.deposit_amount), currency);
  if (c.type === 'R2') {
    let cap: number | null = c.late_fee_cap !== null ? Number(c.late_fee_cap) : null;
    if (cap === null && c.late_fee_cap_pct && c.base_amount) {
      cap = (Number(c.late_fee_cap_pct) / 100) * Number(c.base_amount);
    }
    if (cap === null) {
      return `${fmtMoney(Number(c.daily_accrual_rate), currency)}/day (no cap)`;
    }
    return `${fmtMoney(Number(c.daily_accrual_rate), currency)}/day cap ${fmtMoney(cap, currency)}`;
  }
  if (c.type === 'R3')
    return `A: ${c.party_a_notice_days}d / B: ${c.party_b_notice_days}d`;
  if (c.type === 'R6')
    return `${c.uptime_percent}% SLA, ${c.excluded_maintenance_minutes} min excl.`;
  return null;
}

/** Build a human-readable resolved value string from current sliders. */
function resolvedValueFromSliders(
  clauseId: string,
  clauses: Clause[],
  sliders: SliderState,
  currency: 'INR' | 'USD',
): string | null {
  const type =
    clauses.find((cl) => cl.clause_id === clauseId)?.type ??
    clauseId.replace(/^(R[1-6]).*/, '$1');
  if (type === 'R1') return fmtMoney(sliders.deposit_amount, currency);
  if (type === 'R2') return `Day ${sliders.days_late}`;
  if (type === 'R3')
    return `A: ${sliders.party_a_notice_days}d / B: ${sliders.party_b_notice_days}d`;
  return null;
}

/**
 * Update the redlines log based on a new verdict.
 * - New UNSAT clause_ids not yet in log → add entry.
 * - Clause_ids in log that are no longer conflicting → mark resolved.
 */
function updateRedlines(
  existing: RedlineEntry[],
  verdict: Verdict,
  baselineClauses: Clause[],
  sliders: SliderState,
  currency: 'INR' | 'USD',
  fromSimulate: boolean,
): RedlineEntry[] {
  const conflictSet = new Set(verdict.conflicting_clause_ids);
  const now = new Date().toISOString();

  // Build map of existing entries by clause_id
  const byClause = new Map<string, RedlineEntry>();
  existing.forEach((e) => byClause.set(e.clause_id, e));

  // Update existing entries: resolve, keep SAT values live while dragging, or re-open on UNSAT
  const updated = existing.map((entry) => {
    if (!conflictSet.has(entry.clause_id)) {
      return {
        ...entry,
        resolved: true,
        resolved_at: entry.resolved_at ?? now,
        resolved_value: fromSimulate
          ? resolvedValueFromSliders(entry.clause_id, baselineClauses, sliders, currency)
          : entry.resolved_value,
        slider_override: fromSimulate ? sliders : entry.slider_override,
      };
    }
    if (entry.resolved && conflictSet.has(entry.clause_id)) {
      return {
        ...entry,
        resolved: false,
        resolved_at: null,
        resolved_value: null,
        slider_override: fromSimulate ? sliders : null,
      };
    }
    return entry;
  });

  // Add new entries for clause_ids not yet seen
  verdict.proof_traces.forEach((trace) => {
    trace.clause_ids.forEach((cid) => {
      if (!byClause.has(cid) && conflictSet.has(cid)) {
        updated.push({
          id: `${cid}-${Date.now()}`,
          clause_id: cid,
          statute_id: trace.statute_id,
          explanation: trace.explanation,
          baseline_value: baselineValueForClause(cid, baselineClauses, currency),
          slider_override: fromSimulate ? sliders : null,
          resolved: false,
          resolved_value: null,
          resolved_at: null,
        });
        byClause.set(cid, updated[updated.length - 1]);
      } else if (byClause.has(cid)) {
        const idx = updated.findIndex((e) => e.clause_id === cid);
        if (idx !== -1 && updated[idx].explanation !== trace.explanation) {
          updated[idx] = { ...updated[idx], explanation: trace.explanation };
        }
      }
    });
  });

  return updated;
}

// ---- Reducer ------------------------------------------------------------

type Action =
  | { type: 'SET_SCREEN'; payload: AnalysisState['screen'] }
  | { type: 'SET_PRESETS'; payload: AnalysisState['presets'] }
  | { type: 'SET_LOADING'; payload: boolean }
  | { type: 'SET_ERROR'; payload: string | null }
  | {
      type: 'SET_VERDICT';
      payload: { verdict: Verdict; ms: number; clauses: Clause[]; jurisdiction: Jurisdiction };
    }
  | { type: 'SET_SIMULATE_VERDICT'; payload: { verdict: Verdict; ms: number; sliders: SliderState } }
  | { type: 'SET_PRESET_ID'; payload: string | null }
  | { type: 'SET_JURISDICTION'; payload: Jurisdiction }
  | { type: 'SET_SOURCE_TEXT'; payload: string }
  | { type: 'SET_CLAUSES'; payload: Clause[] }
  | { type: 'SET_SLIDER'; payload: Partial<SliderState> }
  | { type: 'SET_HIGHLIGHTING'; payload: RenderStatus }
  | { type: 'SET_GRAPH_EDGES'; payload: RenderStatus }
  | { type: 'SET_PDF_FILE'; payload: File | null };

function initialState(): AnalysisState {
  return {
    screen: 0,
    verdict: null,
    presetId: null,
    jurisdiction: 'INDIA',
    sliders: INITIAL_SLIDERS,
    sourceText: '',
    clauses: [],
    presets: [],
    loading: false,
    error: null,
    analyzeMs: null,
    simulateMs: null,
    highlighting: 'ok',
    graphEdges: 'ok',
    redlines: [],
    baselineClauses: [],
    pdfFile: null,
  };
}

function reducer(state: AnalysisState, action: Action): AnalysisState {
  switch (action.type) {
    case 'SET_SCREEN':
      return { ...state, screen: action.payload };
    case 'SET_PRESETS':
      return { ...state, presets: action.payload };
    case 'SET_LOADING':
      return { ...state, loading: action.payload, error: action.payload ? null : state.error };
    case 'SET_ERROR':
      return { ...state, error: action.payload, loading: false };

    case 'SET_VERDICT': {
      const { verdict, ms, clauses, jurisdiction } = action.payload;
      const newSliders = slidersFromVerdict(verdict, INITIAL_SLIDERS);
      const currency = detectCurrency(jurisdiction);
      const newRedlines = updateRedlines(
        [],
        verdict,
        clauses,
        newSliders,
        currency,
        false,
      );
      return {
        ...state,
        verdict,
        jurisdiction,
        analyzeMs: ms,
        simulateMs: null,
        sliders: newSliders,
        loading: false,
        error: null,
        highlighting: 'ok',
        graphEdges: 'ok',
        baselineClauses: clauses,
        redlines: newRedlines,
      };
    }

    case 'SET_SIMULATE_VERDICT': {
      const { verdict, ms, sliders } = action.payload;
      const currency = detectCurrency(state.jurisdiction);
      const updatedRedlines = updateRedlines(
        state.redlines,
        verdict,
        state.baselineClauses,
        sliders,
        currency,
        true,
      );
      return {
        ...state,
        verdict,
        simulateMs: ms,
        analyzeMs: null,
        loading: false,
        error: null,
        redlines: updatedRedlines,
      };
    }

    case 'SET_PRESET_ID':
      return { ...state, presetId: action.payload };
    case 'SET_JURISDICTION':
      return { ...state, jurisdiction: action.payload };
    case 'SET_SOURCE_TEXT':
      return { ...state, sourceText: action.payload };
    case 'SET_CLAUSES':
      return { ...state, clauses: action.payload };
    case 'SET_SLIDER':
      return { ...state, sliders: { ...state.sliders, ...action.payload } };
    case 'SET_HIGHLIGHTING':
      return { ...state, highlighting: action.payload };
    case 'SET_GRAPH_EDGES':
      return { ...state, graphEdges: action.payload };
    case 'SET_PDF_FILE':
      return { ...state, pdfFile: action.payload };
    default:
      return state;
  }
}

// ---- Hook ---------------------------------------------------------------

export interface UseAnalysisReturn {
  state: AnalysisState;
  setScreen: (s: AnalysisState['screen']) => void;
  loadPreset: (presetId: string) => Promise<void>;
  setJurisdiction: (j: Jurisdiction) => void;
  setSourceText: (t: string) => void;
  analyzeText: () => Promise<void>;
  slideAndSimulate: (overrides: Partial<SliderState>) => void;
  resetSliders: () => void;
  setHighlighting: (s: RenderStatus) => void;
  setGraphEdges: (s: RenderStatus) => void;
  setPdfFile: (f: File | null) => void;
}

export function useAnalysis(): UseAnalysisReturn {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);

  // Always-current ref so closures never capture stale state.
  const stateRef = useRef(state);
  stateRef.current = state;

  // Pending slider overrides for the debounce — stored as the FULL current
  // slider state so we never send a partial set.
  const pendingSliders = useRef<SliderState | null>(null);
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const simSeqRef = useRef(0);
  const initialSlidersRef = useRef<SliderState>(INITIAL_SLIDERS);

  // ---- Core analyze runner (stable ref) ----------------------------------
  const runAnalyzeRef = useRef<((params: {
    preset_id?: string;
    text?: string;
    clauses?: AnalysisState['clauses'];
    jurisdiction?: Jurisdiction;
  }) => Promise<Verdict>) | undefined>(undefined);

  runAnalyzeRef.current = async function runAnalyze(params: {
    preset_id?: string;
    text?: string;
    clauses?: AnalysisState['clauses'];
    jurisdiction?: Jurisdiction;
  }): Promise<Verdict> {
    if (debounceTimer.current) {
      clearTimeout(debounceTimer.current);
      debounceTimer.current = null;
    }
    pendingSliders.current = null;
    simSeqRef.current += 1;

    const jurisdiction = params.jurisdiction ?? stateRef.current.jurisdiction;
    dispatch({ type: 'SET_LOADING', payload: true });
    const req =
      params.preset_id != null
        ? { preset_id: params.preset_id, jurisdiction }
        : params.text != null
          ? { text: params.text, jurisdiction }
          : { clauses: params.clauses ?? [], jurisdiction };

    const { data, ms } = await postAnalyze(req);
    initialSlidersRef.current = slidersFromVerdict(data, INITIAL_SLIDERS);

    const resolvedClauses =
      data.clauses && data.clauses.length > 0
        ? data.clauses
        : params.preset_id != null
          ? (stateRef.current.presets.find((p) => p.id === params.preset_id)?.clauses ?? [])
          : params.clauses ?? [];
    dispatch({
      type: 'SET_VERDICT',
      payload: { verdict: data, ms, clauses: resolvedClauses, jurisdiction },
    });
    return data;
  };

  const runAnalyze = useCallback(
    (params: Parameters<NonNullable<typeof runAnalyzeRef.current>>[0]) =>
      runAnalyzeRef.current!(params),
    [],
  );

  // ---- Core simulate runner (stable ref) ---------------------------------
  const doSimulateRef = useRef<((sessionId: string, sliders: SliderState) => Promise<void>) | undefined>(undefined);

  doSimulateRef.current = async function doSimulate(
    sessionId: string,
    sliders: SliderState,
  ): Promise<void> {
    const seq = ++simSeqRef.current;
    const overrides: Record<string, number> = {
      deposit_amount: sliders.deposit_amount,
      days_late: sliders.days_late,
      party_a_notice_days: sliders.party_a_notice_days,
      party_b_notice_days: sliders.party_b_notice_days,
    };
    try {
      const { data, ms } = await postSimulate({ session_id: sessionId, overrides });
      if (seq !== simSeqRef.current) return;
      if (!data.session_id) data.session_id = sessionId;
      dispatch({ type: 'SET_SIMULATE_VERDICT', payload: { verdict: data, ms, sliders } });
    } catch (err) {
      if (seq !== simSeqRef.current) return;
      if (err instanceof SessionExpiredError) {
        try {
          const { presetId, sourceText, clauses, jurisdiction } = stateRef.current;
          const refreshed = await runAnalyze({
            preset_id: presetId ?? undefined,
            text: sourceText || undefined,
            clauses,
            jurisdiction,
          });
          const newSid = refreshed?.session_id;
          if (newSid) await doSimulateRef.current!(newSid, sliders);
        } catch (refreshErr) {
          dispatch({ type: 'SET_ERROR', payload: errMsg(refreshErr) });
        }
      } else {
        dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
      }
    }
  };

  const doSimulate = useCallback(
    (sessionId: string, sliders: SliderState) =>
      doSimulateRef.current!(sessionId, sliders),
    [],
  );

  // ---- Init: prefetch presets in background — do NOT auto-advance screen --
  useEffect(() => {
    let cancelled = false;
    async function prefetchPresets() {
      try {
        const { data: presets } = await getPresets();
        if (cancelled) return;
        dispatch({ type: 'SET_PRESETS', payload: presets });
      } catch {
        // Non-fatal: presets will be retried when user reaches Screen 2
      }
    }
    prefetchPresets();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---- Public API --------------------------------------------------------

  const setScreen = useCallback((s: AnalysisState['screen']) => {
    dispatch({ type: 'SET_SCREEN', payload: s });
  }, []);

  const loadPreset = useCallback(async (presetId: string) => {
    const preset = stateRef.current.presets.find((p) => p.id === presetId);
    const jurisdiction = preset?.jurisdiction ?? stateRef.current.jurisdiction;
    dispatch({ type: 'SET_PDF_FILE', payload: null });
    dispatch({ type: 'SET_PRESET_ID', payload: presetId });
    dispatch({ type: 'SET_JURISDICTION', payload: jurisdiction });
    if (preset?.text) {
      dispatch({ type: 'SET_SOURCE_TEXT', payload: preset.text });
    }
    if (preset?.clauses) {
      dispatch({ type: 'SET_CLAUSES', payload: preset.clauses });
    }
    try {
      await runAnalyze({ preset_id: presetId, jurisdiction });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
    }
  }, [runAnalyze]);

  const setJurisdiction = useCallback((j: Jurisdiction) => {
    dispatch({ type: 'SET_JURISDICTION', payload: j });
  }, []);

  const setSourceText = useCallback((t: string) => {
    dispatch({ type: 'SET_SOURCE_TEXT', payload: t });
  }, []);

  const analyzeText = useCallback(async () => {
    const { sourceText, jurisdiction } = stateRef.current;
    if (!sourceText.trim()) return;
    dispatch({ type: 'SET_PRESET_ID', payload: null });
    dispatch({ type: 'SET_CLAUSES', payload: [] });
    try {
      await runAnalyze({ text: sourceText, jurisdiction });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
    }
  }, [runAnalyze]);

  /**
   * Called by VerdictScreen on every slider onChange.
   * 1. Immediately update local slider state so the UI responds instantly.
   * 2. Debounce the actual simulate call at ~50ms.
   */
  const slideAndSimulate = useCallback((overrides: Partial<SliderState>) => {
    dispatch({ type: 'SET_SLIDER', payload: overrides });
    const base = pendingSliders.current ?? stateRef.current.sliders;
    pendingSliders.current = { ...base, ...overrides };
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    debounceTimer.current = setTimeout(() => {
      const sessionId = stateRef.current.verdict?.session_id;
      const sliders = pendingSliders.current;
      pendingSliders.current = null;
      debounceTimer.current = null;
      if (sessionId && sliders) doSimulate(sessionId, sliders);
    }, 50);
  }, [doSimulate]);

  /** Reset sliders back to the initial analyze baseline values. */
  const resetSliders = useCallback(() => {
    const v = stateRef.current.verdict;
    if (!v) return;
    if (debounceTimer.current) {
      clearTimeout(debounceTimer.current);
      debounceTimer.current = null;
    }
    pendingSliders.current = null;
    const reset = initialSlidersRef.current;
    dispatch({ type: 'SET_SLIDER', payload: reset });
    const sessionId = v.session_id;
    if (sessionId) doSimulate(sessionId, reset);
  }, [doSimulate]);

  const setHighlighting = useCallback((s: RenderStatus) => {
    dispatch({ type: 'SET_HIGHLIGHTING', payload: s });
  }, []);

  const setGraphEdges = useCallback((s: RenderStatus) => {
    dispatch({ type: 'SET_GRAPH_EDGES', payload: s });
  }, []);

  const setPdfFile = useCallback((f: File | null) => {
    dispatch({ type: 'SET_PDF_FILE', payload: f });
  }, []);

  return {
    state,
    setScreen,
    loadPreset,
    setJurisdiction,
    setSourceText,
    analyzeText,
    slideAndSimulate,
    resetSliders,
    setHighlighting,
    setGraphEdges,
    setPdfFile,
  };
}

function errMsg(err: unknown): string {
  if (err instanceof ApiError) return `API ${err.status}: ${err.message}`;
  if (err instanceof Error) return err.message;
  return String(err);
}
