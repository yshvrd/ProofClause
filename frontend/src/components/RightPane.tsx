/**
 * RightPane — Live Simulator.
 *
 * Sliders use human labels + threshold hints.
 * Values formatted consistently: Indian ₹ commas, USD $, days with "days".
 * Counterexample card shows only currently failing values (or green SAT state).
 * Reset button restores original contract values.
 */

import React, { useMemo } from 'react';
import type { SliderState, Verdict } from '../types';

interface RightPaneProps {
  verdict: Verdict | null;
  sliders: SliderState;
  simulateMs: number | null;
  loading: boolean;
  onSlide: (overrides: Partial<SliderState>) => void;
  onReset: () => void;
}

// ---- Currency detection from verdict ------------------------------------

function detectCurrency(verdict: Verdict | null): 'INR' | 'USD' {
  if (!verdict) return 'INR';
  const clauseIds = verdict.proof_traces.flatMap((t) => t.clause_ids).join('');
  if ((clauseIds.includes('R6') || clauseIds.includes('R4')) && !clauseIds.includes('R1')) return 'USD';
  return 'INR';
}

// ---- Number formatters --------------------------------------------------

function fmtRupee(n: number): string {
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}
function fmtDollar(n: number): string {
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
}
function fmtMoney(n: number, currency: 'INR' | 'USD'): string {
  return currency === 'INR' ? fmtRupee(n) : fmtDollar(n);
}
function fmtDays(n: number): string {
  return `${Math.round(n)} day${Math.round(n) !== 1 ? 's' : ''}`;
}

// ---- Slider configuration -----------------------------------------------

interface SliderConfig {
  key: keyof SliderState;
  label: string;
  hint: (verdict: Verdict, sliders: SliderState, currency: 'INR' | 'USD') => string;
  formatValue: (n: number, currency: 'INR' | 'USD') => string;
  min: (verdict: Verdict | null) => number;
  max: (verdict: Verdict | null) => number;
  step: number;
  active: (verdict: Verdict | null) => boolean;
}

const SLIDER_CONFIGS: SliderConfig[] = [
  {
    key: 'deposit_amount',
    label: 'Security Deposit',
    hint: (verdict, _sliders, currency) => {
      const cx = verdict.counterexample?.values ?? {};
      const cap = cx['statutory_cap'];
      if (cap) return `Legal cap: ${fmtMoney(Number(cap), currency)}`;
      return 'Drag to test threshold';
    },
    formatValue: (n, currency) => fmtMoney(n, currency),
    min: () => 50000,
    max: (v) => {
      const dep = v?.counterexample?.values['deposit_amount'];
      return dep ? Math.max(Number(dep) * 2, 1000000) : 1000000;
    },
    step: 10000,
    active: (v) => v?.proof_traces.flatMap((t) => t.clause_ids).some((id) => id.startsWith('R1')) ?? false,
  },
  {
    key: 'days_late',
    label: 'Days Payment Late',
    hint: (verdict, _sliders) => {
      const cx = verdict.counterexample?.values ?? {};
      const minDay = cx['days_late'];
      if (minDay) return `Breach at: Day ${Math.round(Number(minDay))}`;
      return 'Drag to test threshold';
    },
    formatValue: (n) => fmtDays(n),
    min: () => 1,
    max: (v) => {
      const d = v?.counterexample?.values['days_late'];
      return d ? Math.max(Number(d) * 3, 60) : 60;
    },
    step: 1,
    active: (v) => v?.proof_traces.flatMap((t) => t.clause_ids).some((id) => id.startsWith('R2')) ?? false,
  },
  {
    key: 'party_a_notice_days',
    label: 'Tenant Notice Period',
    hint: () => 'Must equal Landlord notice (mutual)',
    formatValue: (n) => fmtDays(n),
    min: () => 1,
    max: () => 120,
    step: 1,
    active: (v) => {
      const traces = v?.proof_traces.flatMap((t) => t.clause_ids) ?? [];
      return traces.some((id) => id.startsWith('R3'));
    },
  },
  {
    key: 'party_b_notice_days',
    label: 'Landlord Notice Period',
    hint: () => 'Must equal Tenant notice (mutual)',
    formatValue: (n) => fmtDays(n),
    min: () => 1,
    max: () => 120,
    step: 1,
    active: (v) => {
      const traces = v?.proof_traces.flatMap((t) => t.clause_ids) ?? [];
      return traces.some((id) => id.startsWith('R3'));
    },
  },
];

// When R3 is in conflict but mutual=false (employment offer), show both notice
// sliders under generic "Notice Period" labels
function getActiveSliders(verdict: Verdict | null, _sliders: SliderState, _currency: 'INR' | 'USD'): SliderConfig[] {
  if (!verdict) return [];
  return SLIDER_CONFIGS.filter((cfg) => cfg.active(verdict));
}

// ---- Witness value label mapping ----------------------------------------

interface WitnessEntry {
  key: string;
  label: string;
  format: (val: string, currency: 'INR' | 'USD') => string;
  priority: number;
}

const WITNESS_MAP: WitnessEntry[] = [
  { key: 'excess_deposit',      label: 'Excess Deposit',       format: (v, c) => fmtMoney(Number(v), c), priority: 1 },
  { key: 'statutory_cap',       label: 'Legal Cap',            format: (v, c) => fmtMoney(Number(v), c), priority: 2 },
  { key: 'deposit_amount',      label: 'Contract Deposit',     format: (v, c) => fmtMoney(Number(v), c), priority: 3 },
  { key: 'overcharge',          label: 'Overcharge',           format: (v, c) => fmtMoney(Number(v), c), priority: 1 },
  { key: 'late_fee_cap',        label: 'Late Fee Cap',         format: (v, c) => fmtMoney(Number(v), c), priority: 4 },
  { key: 'overage_minutes',     label: 'Downtime Overage',     format: (v) => `${Number(v).toFixed(1)} min`, priority: 1 },
  { key: 'allowed_downtime_minutes', label: 'SLA Budget',      format: (v) => `${Number(v).toFixed(1)} min`, priority: 3 },
  { key: 'party_a_notice_days', label: 'Tenant Notice',        format: (v) => fmtDays(Number(v)), priority: 2 },
  { key: 'party_b_notice_days', label: 'Landlord Notice',      format: (v) => fmtDays(Number(v)), priority: 3 },
];

function formatCEEntries(
  cx: Record<string, string>,
  currency: 'INR' | 'USD',
): Array<{ label: string; value: string; priority: number }> {
  return WITNESS_MAP
    .filter((e) => cx[e.key] != null && Number(cx[e.key]) > 0)
    .sort((a, b) => a.priority - b.priority)
    .slice(0, 5)
    .map((e) => ({ label: e.label, value: e.format(cx[e.key], currency), priority: e.priority }));
}

// ---- RightPane ---------------------------------------------------------

export const RightPane: React.FC<RightPaneProps> = ({
  verdict,
  sliders,
  simulateMs,
  loading,
  onSlide,
  onReset,
}) => {
  const currency = detectCurrency(verdict);
  const isUnsat = verdict?.status === 'UNSAT';
  const cx = verdict?.counterexample?.values ?? {};

  const activeSliders = useMemo(
    () => getActiveSliders(verdict, sliders, currency),
    // getActiveSliders only uses verdict and currency; sliders param is unused.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [verdict, currency],
  );

  const conflictSet = new Set(verdict?.conflicting_clause_ids ?? []);

  // Determine whether a specific slider's current value is in a "conflicting" state
  function isSliderConflict(key: keyof SliderState): boolean {
    if (!isUnsat) return false;
    if (key === 'deposit_amount') return conflictSet.size > 0 && verdict?.conflicting_clause_ids.some((id) => id.startsWith('R1')) === true;
    if (key === 'days_late') return verdict?.conflicting_clause_ids.some((id) => id.startsWith('R2')) === true;
    if (key === 'party_a_notice_days' || key === 'party_b_notice_days') return verdict?.conflicting_clause_ids.some((id) => id.startsWith('R3')) === true;
    return false;
  }

  const ceEntries = useMemo(() => formatCEEntries(cx, currency), [cx, currency]);

  return (
    <div className="pane">
      <div className="pane-header">
        <div>
          <h2>Live Simulator</h2>
        </div>
        {loading && <span className="spinner" style={{ marginLeft: 4 }} />}
        {simulateMs != null && !loading && (
          <span
            style={{
              marginLeft: 'auto',
              fontFamily: 'var(--mono)', fontSize: '.66rem', color: 'var(--tx-dim)',
            }}
          >
            Z3: <span style={{ color: 'var(--accent)', fontWeight: 600 }}>{simulateMs} ms</span>
          </span>
        )}
      </div>

      <div className="pane-scroll">
        <div className="pane-body">

          {!verdict && !loading && (
            <div className="empty-state">
              <div className="empty-icon">⇄</div>
              <p>Load a preset to enable live simulation.</p>
            </div>
          )}

          {verdict && (
            <>
              {/* ---- Subtitle + Reset ---- */}
              <div className="section" style={{ paddingBottom: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
                  <div>
                    <div style={{ fontSize: '.82rem', fontWeight: 600, color: 'var(--tx-bright)' }}>
                      Drag to Fix Conflicts
                    </div>
                    <div style={{ fontSize: '.64rem', color: 'var(--tx-dim)', marginTop: 2 }}>
                      Z3 re-solves in &lt;50 ms per change
                    </div>
                  </div>
                  <button className="btn btn-ghost" onClick={onReset} disabled={loading}>
                    ↺ Reset
                  </button>
                </div>
              </div>

              {/* ---- Sliders ---- */}
              {activeSliders.length > 0 && (
                <div className="section">
                  <div className="sliders">
                    {activeSliders.map((cfg) => {
                      const val = sliders[cfg.key];
                      const conflict = isSliderConflict(cfg.key);
                      const minV = cfg.min(verdict);
                      const maxV = cfg.max(verdict);
                      const hintText = cfg.hint(verdict, sliders, currency);

                      return (
                        <div key={cfg.key} className="slider-group">
                          <div className="slider-top">
                            <div>
                              <div className="slider-label">{cfg.label}</div>
                              <div className={`slider-hint ${conflict ? 'breach' : 'ok'}`}>
                                {hintText}
                              </div>
                            </div>
                            <div className={`slider-current ${conflict ? 'conflict' : 'ok'}`}>
                              {cfg.formatValue(val, currency)}
                            </div>
                          </div>
                          <input
                            type="range"
                            min={minV}
                            max={maxV}
                            step={cfg.step}
                            value={val}
                            className={conflict ? 'conflict-thumb' : 'ok-thumb'}
                            onChange={(e) => onSlide({ [cfg.key]: Number(e.target.value) } as Partial<SliderState>)}
                          />
                          <div className="slider-extremes">
                            <span>{cfg.formatValue(minV, currency)}</span>
                            <span>{cfg.formatValue(maxV, currency)}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* ---- Counterexample card ---- */}
              <div className="section">
                <div className="ce-card">
                  <div className={`ce-card-head ${isUnsat ? 'conflict' : 'ok'}`}>
                    <div className="verdict-dot" />
                    {isUnsat ? 'Active Counterexample' : 'All Constraints Satisfied'}
                  </div>

                  {isUnsat && ceEntries.length > 0 && ceEntries.map(({ label, value }) => (
                    <div key={label} className="ce-row">
                      <span className="ce-key">{label}</span>
                      <span className="ce-val conflict">{value}</span>
                    </div>
                  ))}

                  {isUnsat && ceEntries.length === 0 && (
                    <div className="ce-row">
                      <span className="ce-key" style={{ fontStyle: 'italic' }}>
                        Contradiction in structural constraints
                      </span>
                    </div>
                  )}

                  {!isUnsat && (
                    <div className="ce-sat-msg">
                      <span style={{ color: 'var(--sat)', fontSize: '1rem' }}>✓</span>
                      No counterexample — all constraints satisfiable at current values.
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
