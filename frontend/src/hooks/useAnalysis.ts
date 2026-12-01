/**
 * useAnalysis — central state hook for ProofClause.
 *
 * Key invariants:
 *  - Slider values are always seeded from the analyze counterexample so the
 *    first simulate call sends the actual contract values, not arbitrary defaults.
 *  - slideAndSimulate immediately updates local slider state (no waiting for
 *    the network round-trip) then fires POST /api/simulate with the full merged
 *    slider set at ~50ms debounce.
 *  - After a simulate response arrives, analyzeMs is cleared so the topbar
 *    shows "Z3 simulate: X ms" not the stale analyze time.
 *  - On 404 session_expired, transparently re-runs /api/analyze, then retries.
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

/**
 * Seed slider values from the counterexample returned by /api/analyze so
 * the first simulate call sends the real contract values, not arbitrary guesses.
 */
function slidersFromVerdict(v: Verdict, prev: SliderState): SliderState {
  const cx = v.counterexample?.values ?? {};
  return {
    days_late:
      cx['days_late'] != null ? Math.round(Number(cx['days_late'])) : prev.days_late,
    deposit_amount:
      cx['deposit_amount'] != null
        ? Number(cx['deposit_amount'])
        : prev.deposit_amount,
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

// ---- Reducer ------------------------------------------------------------

type Action =
  | { type: 'SET_PRESETS'; payload: AnalysisState['presets'] }
  | { type: 'SET_LOADING'; payload: boolean }
  | { type: 'SET_ERROR'; payload: string | null }
  | { type: 'SET_VERDICT'; payload: { verdict: Verdict; ms: number } }
  | { type: 'SET_SIMULATE_VERDICT'; payload: { verdict: Verdict; ms: number } }
  | { type: 'SET_PRESET_ID'; payload: string | null }
  | { type: 'SET_JURISDICTION'; payload: Jurisdiction }
  | { type: 'SET_SOURCE_TEXT'; payload: string }
  | { type: 'SET_CLAUSES'; payload: Clause[] }
  | { type: 'SET_SLIDER'; payload: Partial<SliderState> }
  | { type: 'SET_HIGHLIGHTING'; payload: RenderStatus }
  | { type: 'SET_GRAPH_EDGES'; payload: RenderStatus };

function initialState(): AnalysisState {
  return {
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
  };
}

function reducer(state: AnalysisState, action: Action): AnalysisState {
  switch (action.type) {
    case 'SET_PRESETS':
      return { ...state, presets: action.payload };
    case 'SET_LOADING':
      return { ...state, loading: action.payload, error: action.payload ? null : state.error };
    case 'SET_ERROR':
      return { ...state, error: action.payload, loading: false };

    case 'SET_VERDICT': {
      // Seed sliders from the new counterexample so the first simulate call
      // sends actual contract values.
      const newSliders = slidersFromVerdict(action.payload.verdict, state.sliders);
      return {
        ...state,
        verdict: action.payload.verdict,
        analyzeMs: action.payload.ms,
        simulateMs: null,          // clear stale simulate time
        sliders: newSliders,
        loading: false,
        error: null,
        highlighting: 'ok',
        graphEdges: 'ok',
      };
    }

    case 'SET_SIMULATE_VERDICT':
      return {
        ...state,
        verdict: action.payload.verdict,
        simulateMs: action.payload.ms,
        analyzeMs: null,           // topbar shows simulate time, not analyze time
        loading: false,
        error: null,
      };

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
    default:
      return state;
  }
}

// ---- Hook ---------------------------------------------------------------

export interface UseAnalysisReturn {
  state: AnalysisState;
  loadPreset: (presetId: string) => Promise<void>;
  setJurisdiction: (j: Jurisdiction) => void;
  setSourceText: (t: string) => void;
  analyzeText: () => Promise<void>;
  slideAndSimulate: (overrides: Partial<SliderState>) => void;
  resetSliders: () => void;
  setHighlighting: (s: RenderStatus) => void;
  setGraphEdges: (s: RenderStatus) => void;
}

export function useAnalysis(): UseAnalysisReturn {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);

  // Always-current ref so closures never capture stale state.
  const stateRef = useRef(state);
  stateRef.current = state;

  // Pending slider overrides for the debounce — stored as the FULL current
  // slider state, not just the changed key, so we never send a partial set.
  const pendingSliders = useRef<SliderState | null>(null);
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ---- Core analyze runner (stable ref — never causes stale closure bugs) --
  const runAnalyzeRef = useRef<(params: {
    preset_id?: string;
    text?: string;
    clauses?: AnalysisState['clauses'];
    jurisdiction?: Jurisdiction;
  }) => Promise<Verdict>>();

  runAnalyzeRef.current = async function runAnalyze(params: {
    preset_id?: string;
    text?: string;
    clauses?: AnalysisState['clauses'];
    jurisdiction?: Jurisdiction;
  }): Promise<Verdict> {
    const jurisdiction = params.jurisdiction ?? stateRef.current.jurisdiction;
    dispatch({ type: 'SET_LOADING', payload: true });
    const req =
      params.preset_id != null
        ? { preset_id: params.preset_id, jurisdiction }
        : params.text != null
          ? { text: params.text, jurisdiction }
          : { clauses: params.clauses ?? [], jurisdiction };

    const { data, ms } = await postAnalyze(req);
    dispatch({ type: 'SET_VERDICT', payload: { verdict: data, ms } });
    return data;
  };

  // Stable wrapper so callers never get a stale reference.
  const runAnalyze = useCallback(
    (params: Parameters<NonNullable<typeof runAnalyzeRef.current>>[0]) =>
      runAnalyzeRef.current!(params),
    [],
  );

  // ---- Core simulate runner (stable ref) ----------------------------------
  const doSimulateRef = useRef<(sessionId: string, sliders: SliderState) => Promise<void>>();

  doSimulateRef.current = async function doSimulate(sessionId: string, sliders: SliderState): Promise<void> {
    const overrides: Record<string, number> = {
      deposit_amount: sliders.deposit_amount,
      days_late: sliders.days_late,
      party_a_notice_days: sliders.party_a_notice_days,
      party_b_notice_days: sliders.party_b_notice_days,
    };
    try {
      const { data, ms } = await postSimulate({ session_id: sessionId, overrides });
      if (!data.session_id) data.session_id = sessionId;
      dispatch({ type: 'SET_SIMULATE_VERDICT', payload: { verdict: data, ms } });
    } catch (err) {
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
          if (newSid) await doSimulateRef.current!(newSid, stateRef.current.sliders);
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

  // ---- Init: load presets then auto-load Preset 1 ----------------------
  useEffect(() => {
    let cancelled = false;
    async function init() {
      try {
        const { data: presets } = await getPresets();
        if (cancelled) return;
        dispatch({ type: 'SET_PRESETS', payload: presets });
        // Seed sourceText from the preset's cached text before analyze fires.
        const firstPreset = presets.find((p) => p.id === 'indian_residential_lease');
        if (firstPreset && (firstPreset as any).text) {
          dispatch({ type: 'SET_SOURCE_TEXT', payload: (firstPreset as any).text as string });
        }
        dispatch({ type: 'SET_JURISDICTION', payload: 'INDIA' });
        await runAnalyze({ preset_id: 'indian_residential_lease', jurisdiction: 'INDIA' });
        if (!cancelled) dispatch({ type: 'SET_PRESET_ID', payload: 'indian_residential_lease' });
      } catch (err) {
        if (!cancelled) dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
      }
    }
    init();
    return () => { cancelled = true; };
    // runAnalyze is stable (useCallback with [] deps via ref pattern).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---- Public API -------------------------------------------------------

  const loadPreset = useCallback(async (presetId: string) => {
    const preset = stateRef.current.presets.find((p) => p.id === presetId);
    const jurisdiction = preset?.jurisdiction ?? stateRef.current.jurisdiction;
    dispatch({ type: 'SET_PRESET_ID', payload: presetId });
    dispatch({ type: 'SET_JURISDICTION', payload: jurisdiction });
    // Seed sourceText immediately from cached preset data so ContractDoc
    // renders the contract before the analyze response arrives.
    if (preset && (preset as any).text) {
      dispatch({ type: 'SET_SOURCE_TEXT', payload: (preset as any).text as string });
    }
    try {
      await runAnalyze({ preset_id: presetId, jurisdiction });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
    }
  }, [runAnalyze]);

  const setJurisdiction = useCallback((j: Jurisdiction) => {
    dispatch({ type: 'SET_JURISDICTION', payload: j });
    const { presetId, sourceText, clauses } = stateRef.current;
    async function resubmit() {
      try {
        if (presetId) await runAnalyze({ preset_id: presetId, jurisdiction: j });
        else if (sourceText.trim()) await runAnalyze({ text: sourceText, jurisdiction: j });
        else if (clauses.length > 0) await runAnalyze({ clauses, jurisdiction: j });
      } catch (err) {
        dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
      }
    }
    resubmit();
  }, [runAnalyze]);

  const setSourceText = useCallback((t: string) => {
    dispatch({ type: 'SET_SOURCE_TEXT', payload: t });
  }, []);

  const analyzeText = useCallback(async () => {
    const { sourceText, jurisdiction } = stateRef.current;
    if (!sourceText.trim()) return;
    dispatch({ type: 'SET_PRESET_ID', payload: null });
    try {
      await runAnalyze({ text: sourceText, jurisdiction });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', payload: errMsg(err) });
    }
  }, [runAnalyze]);

  /**
   * Called by RightPane on every slider onChange.
   * 1. Immediately update local slider state so the UI responds instantly.
   * 2. Debounce the actual simulate call at ~50ms, always using the LATEST
   *    full slider state (not just the changed key).
   */
  const slideAndSimulate = useCallback((overrides: Partial<SliderState>) => {
    // Update local state immediately for instant UI feedback
    dispatch({ type: 'SET_SLIDER', payload: overrides });

    // Merge override into the current pending set (or current sliders)
    const base = pendingSliders.current ?? stateRef.current.sliders;
    pendingSliders.current = { ...base, ...overrides };

    // Debounce: cancel any pending timer and restart
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    debounceTimer.current = setTimeout(() => {
      const sessionId = stateRef.current.verdict?.session_id;
      const sliders = pendingSliders.current;
      pendingSliders.current = null;
      debounceTimer.current = null;
      if (sessionId && sliders) doSimulate(sessionId, sliders);
    }, 50);
  }, [doSimulate]);

  /** Reset sliders back to the values from the latest analyze counterexample. */
  const resetSliders = useCallback(() => {
    const v = stateRef.current.verdict;
    if (!v) return;
    const reset = slidersFromVerdict(v, INITIAL_SLIDERS);
    dispatch({ type: 'SET_SLIDER', payload: reset });
    // Re-simulate with the original values
    const sessionId = v.session_id;
    if (sessionId) doSimulate(sessionId, reset);
  }, [doSimulate]);

  const setHighlighting = useCallback((s: RenderStatus) => {
    dispatch({ type: 'SET_HIGHLIGHTING', payload: s });
  }, []);

  const setGraphEdges = useCallback((s: RenderStatus) => {
    dispatch({ type: 'SET_GRAPH_EDGES', payload: s });
  }, []);

  return {
    state,
    loadPreset,
    setJurisdiction,
    setSourceText,
    analyzeText,
    slideAndSimulate,
    resetSliders,
    setHighlighting,
    setGraphEdges,
  };
}

function errMsg(err: unknown): string {
  if (err instanceof ApiError) return `API ${err.status}: ${err.message}`;
  if (err instanceof Error) return err.message;
  return String(err);
}
