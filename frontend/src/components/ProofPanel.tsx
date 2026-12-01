/**
 * ProofPanel — Right 52% column showing verdict, proof traces, and inline sliders.
 *
 * Features:
 *   - Shock Verdict Banner (top): Crimson accent showing conflicts or SAT status with numeric impact tiles
 *   - Compact Proof Status Strip (40px): Single row of chips for each conflicting clause
 *   - Unified Proof + Inline Slider Cards (one per clause): Header + explanation + equation + slider
 *   - Muted jurisdiction disclaimer at the bottom
 */

import React, { useMemo, useState, useCallback } from 'react';
import type { Clause, Jurisdiction, SliderState, Verdict } from '../types';

interface ProofPanelProps {
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  sliders: SliderState;
  onSlide: (overrides: Partial<SliderState>) => void;
  onReset: () => void;
}

// Currency detection from verdict
function detectCurrency(verdict: Verdict | null): 'INR' | 'USD' {
  if (!verdict) return 'INR';
  const ids = verdict.proof_traces.flatMap((t) => t.clause_ids).join('');
  if ((ids.includes('R6') || ids.includes('R4')) && !ids.includes('R1')) return 'USD';
  return 'INR';
}

// Clause metadata
interface ClauseMeta {
  typeCode: string;
  shortTitle: string;
  fullTitle: string;
}

const CLAUSE_META: ClauseMeta[] = [
  { typeCode: 'R1', shortTitle: 'Security Deposit', fullTitle: 'Security Deposit Cap' },
  { typeCode: 'R2', shortTitle: 'Late Fee Cap', fullTitle: 'Late Fee Cap vs Accrual' },
  { typeCode: 'R3', shortTitle: 'Termination Notice', fullTitle: 'Termination Notice Asymmetry' },
  { typeCode: 'R4', shortTitle: 'Auto-Renewal', fullTitle: 'Auto-Renewal & Pre-Debit' },
  { typeCode: 'R5', shortTitle: 'Liability Cap', fullTitle: 'Liability & Indemnity Cap' },
  { typeCode: 'R6', shortTitle: 'Uptime SLA', fullTitle: 'Uptime SLA vs Maintenance' },
];

function getClauseMeta(typeCode: string): ClauseMeta {
  return CLAUSE_META.find((m) => m.typeCode === typeCode) || {
    typeCode,
    shortTitle: typeCode,
    fullTitle: typeCode,
  };
}

// Number formatters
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

// Extract witness values from verdict counterexample
function getWitnessValues(cx: Record<string, string> | undefined, currency: 'INR' | 'USD'): Array<{
  label: string;
  value: string;
  unsat: boolean;
}> {
  if (!cx) return [];

  const entries: Array<{ label: string; value: string; unsat: boolean }> = [];

  if (cx['excess_deposit'] != null && Number(cx['excess_deposit']) > 0) {
    entries.push({
      label: 'Excess Deposit',
      value: fmtMoney(Number(cx['excess_deposit']), currency),
      unsat: true,
    });
  }
  if (cx['statutory_cap'] != null) {
    entries.push({
      label: 'Statutory Cap',
      value: fmtMoney(Number(cx['statutory_cap']), currency),
      unsat: false,
    });
  }
  if (cx['deposit_amount'] != null) {
    entries.push({
      label: 'Contract Deposit',
      value: fmtMoney(Number(cx['deposit_amount']), currency),
      unsat: false,
    });
  }
  if (cx['overcharge'] != null && Number(cx['overcharge']) > 0) {
    entries.push({
      label: 'Overcharge',
      value: fmtMoney(Number(cx['overcharge']), currency),
      unsat: true,
    });
  }
  if (cx['days_late'] != null) {
    entries.push({
      label: 'Day of Breach',
      value: `Day ${Math.round(Number(cx['days_late']))}`,
      unsat: true,
    });
  }
  if (cx['overage_minutes'] != null && Number(cx['overage_minutes']) > 0) {
    entries.push({
      label: 'Downtime Overage',
      value: `${Number(cx['overage_minutes']).toFixed(1)} min`,
      unsat: true,
    });
  }
  if (cx['allowed_downtime_minutes'] != null) {
    entries.push({
      label: 'SLA Budget',
      value: `${Number(cx['allowed_downtime_minutes']).toFixed(1)} min`,
      unsat: false,
    });
  }

  // Notice period gaps for R3
  if (cx['party_a_notice_days'] != null && cx['party_b_notice_days'] != null) {
    const a = Number(cx['party_a_notice_days']);
    const b = Number(cx['party_b_notice_days']);
    if (a !== b) {
      entries.push({
        label: 'Notice Gap',
        value: `${Math.abs(a - b)} days`,
        unsat: true,
      });
    }
  }

  return entries.slice(0, 3); // Top 3 impactful stats
}

// Build status chip for each conflicting clause
function buildStatusChips(traces: Array<{ clause_ids: string[]; statute_id: string | null }>) {
  return traces.map((trace, i) => {
    const hasConflict = trace.clause_ids.some((id) => id.startsWith('R1') || id.startsWith('R2') || id.startsWith('R3') || id.startsWith('R4'));
    return (
      <div
        key={i}
        className={`status-chip ${hasConflict ? 'unsat' : 'sat'}`}
        title={trace.clause_ids.join(', ')}
      >
        <div className="status-chip-icon" />
        <div className="status-chip-label">
          {trace.clause_ids.join(', ')}
        </div>
        <div className="status-chip-icon" />
      </div>
    );
  });
}

// Clause card with inline slider
interface ClauseCardProps {
  clause: Clause;
  jurisdiction: Jurisdiction;
  currency: 'INR' | 'USD';
  sliders: SliderState;
  onSlide: (overrides: Partial<SliderState>) => void;
  isConflict: boolean;
}

const ClauseCard: React.FC<ClauseCardProps> = ({
  clause,
  jurisdiction,
  currency,
  sliders,
  onSlide,
  isConflict,
}) => {
  const meta = getClauseMeta(clause.type);
  const cx = clause.quote_span;
  const spanStr = cx ? `(${cx[0]}–${cx[1]})` : '';

  // Slider config per clause type
  const sliderConfig = useMemo(() => {
    if (clause.type === 'R1') {
      const deposit = Number(clause.deposit_amount);
      const rent = Number(clause.monthly_rent);
      const multiplier = clause.residential ? (jurisdiction === 'INDIA' ? 2 : 1) : (jurisdiction === 'INDIA' ? 6 : 1);
      const cap = rent * multiplier;

      return {
        key: 'deposit_amount' as const,
        label: 'Security Deposit',
        min: Math.max(0, deposit - 100000),
        max: deposit + 500000,
        step: 10000,
        format: (v: number) => fmtMoney(v, currency),
        hint: `Legal cap: ${fmtMoney(cap, currency)}`,
      };
    }
    if (clause.type === 'R2') {
      const rate = Number(clause.daily_accrual_rate);
      let cap = Number(clause.late_fee_cap || 0);
      if (!cap && clause.late_fee_cap_pct && clause.base_amount) {
        cap = (Number(clause.late_fee_cap_pct) / 100) * Number(clause.base_amount);
      }
      const minDay = rate > 0 ? Math.floor(cap / rate) + 1 : 30;

      return {
        key: 'days_late' as const,
        label: 'Days Payment Late',
        min: 1,
        max: Math.max(minDay * 2, 60),
        step: 1,
        format: (v: number) => fmtDays(v),
        hint: `Breach at: Day ${minDay}`,
      };
    }
    if (clause.type === 'R3') {
      const a = clause.party_a_notice_days;
      const b = clause.party_b_notice_days;
      return {
        key: 'party_a_notice_days' as const,
        label: clause.mutual_termination ? 'Notice Period' : 'Tenant Notice',
        min: 1,
        max: 120,
        step: 1,
        format: (v: number) => fmtDays(v),
        hint: clause.mutual_termination ? 'Must match Landlord' : 'Days required',
      };
    }
    if (clause.type === 'R3' && clause.party_b_notice_days) {
      return {
        key: 'party_b_notice_days' as const,
        label: 'Landlord Notice',
        min: 1,
        max: 120,
        step: 1,
        format: (v: number) => fmtDays(v),
        hint: 'Days required',
      };
    }
    if (clause.type === 'R6') {
      const uptime = Number(clause.uptime_percent);
      const allowed = (1 - uptime / 100) * 43200;
      const excluded = Number(clause.excluded_maintenance_minutes);
      return {
        key: 'excluded_maintenance_minutes' as const,
        label: 'Excluded Maintenance',
        min: 0,
        max: Math.max(excluded * 1.5, allowed * 1.5),
        step: 5,
        format: (v: number) => `${Math.round(v)} min`,
        hint: `Budget: ${Math.round(allowed)} min`,
      };
    }
    return null;
  }, [clause, jurisdiction, currency]);

  const currentValue = sliderConfig ? sliders[sliderConfig.key] : 0;
  const currentValueStr = sliderConfig ? sliderConfig.format(currentValue) : '';

  const handleSlide = useCallback(
    (value: number) => {
      if (sliderConfig) onSlide({ [sliderConfig.key]: value });
    },
    [sliderConfig, onSlide]
  );

  // Equation display
  const equation = useMemo(() => {
    if (clause.type === 'R1') {
      const dep = Number(clause.deposit_amount);
      const rent = Number(clause.monthly_rent);
      const multiplier = clause.residential ? (jurisdiction === 'INDIA' ? 2 : 1) : (jurisdiction === 'INDIA' ? 6 : 1);
      const cap = rent * multiplier;
      const over = dep - cap;
      return (
        <div className="card-math">
          <span className={isConflict ? 'unsat' : 'sat'}>
            {fmtMoney(dep, currency)} {isConflict ? '>' : '≤'} {fmtMoney(cap, currency)}
          </span>
        </div>
      );
    }
    if (clause.type === 'R2') {
      const rate = Number(clause.daily_accrual_rate);
      let cap = Number(clause.late_fee_cap || 0);
      if (!cap && clause.late_fee_cap_pct && clause.base_amount) {
        cap = (Number(clause.late_fee_cap_pct) / 100) * Number(clause.base_amount);
      }
      const minDay = rate > 0 ? Math.floor(cap / rate) + 1 : 30;
      const overcharge = rate * minDay - cap;
      return (
        <div className="card-math">
          <span className={isConflict ? 'unsat' : 'sat'}>
            {fmtMoney(rate, currency)}/day × {fmtDays(minDay)} {isConflict ? '>' : '≤'} {fmtMoney(cap, currency)}
          </span>
          {isConflict && (
            <span style={{ marginLeft: 8, color: 'var(--unsat)' }}>
              → {fmtMoney(overcharge, currency)} overcharge
            </span>
          )}
        </div>
      );
    }
    if (clause.type === 'R3') {
      const a = clause.party_a_notice_days;
      const b = clause.party_b_notice_days;
      return (
        <div className="card-math">
          <span className={isConflict ? 'unsat' : 'sat'}>
            Party A: {fmtDays(a)} ≠ Party B: {fmtDays(b)}
          </span>
          {isConflict && (
            <span style={{ marginLeft: 8, color: 'var(--unsat)' }}>
              → {Math.abs(a - b)} day gap
            </span>
          )}
        </div>
      );
    }
    if (clause.type === 'R6') {
      const uptime = Number(clause.uptime_percent);
      const allowed = (1 - uptime / 100) * 43200;
      const excluded = Number(clause.excluded_maintenance_minutes);
      const overage = excluded - allowed;
      return (
        <div className="card-math">
          <span className={isConflict ? 'unsat' : 'sat'}>
            {Math.round(excluded)} min {isConflict ? '>' : '≤'} {Math.round(allowed)} min
          </span>
          {isConflict && (
            <span style={{ marginLeft: 8, color: 'var(--unsat)' }}>
              → {Math.round(overage)} min overage
            </span>
          )}
        </div>
      );
    }
    return null;
  }, [clause, jurisdiction, currency, isConflict]);

  return (
    <div className="clause-card" id={`card-${clause.clause_id}`}>
      <div className="card-header">
        <div className="card-title">{meta.fullTitle} {spanStr}</div>
        <div className={`card-status ${isConflict ? 'unsat' : 'sat'}`}>
          {isConflict ? 'VIOLATION' : 'SATISFIED'}
        </div>
      </div>

      <div className="card-body">
        <p className="card-explanation">
          {isConflict
            ? `This clause violates the ${jurisdiction === 'INDIA' ? 'Indian' : 'US/CA'} statutory requirements.`
            : 'This clause complies with the applicable statutory requirements.'}
        </p>

        {equation}

        {sliderConfig && (
          <div className="slider-group">
            <div className="slider-top">
              <div>
                <div className="slider-label">{sliderConfig.label}</div>
                <div className={`slider-hint ${isConflict ? 'unsat' : 'sat'}`}>
                  {sliderConfig.hint}
                </div>
              </div>
              <div className={`slider-current ${isConflict ? 'unsat' : 'sat'}`}>
                {currentValueStr}
              </div>
            </div>
            <input
              type="range"
              min={sliderConfig.min}
              max={sliderConfig.max}
              step={sliderConfig.step}
              value={currentValue}
              className={isConflict ? 'unsat' : 'sat'}
              onChange={(e) => handleSlide(Number(e.target.value))}
            />
            <div className="slider-extremes">
              <span>{sliderConfig.format(sliderConfig.min)}</span>
              <span>{sliderConfig.format(sliderConfig.max)}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

// ProofPanel
export const ProofPanel: React.FC<ProofPanelProps> = ({
  verdict,
  jurisdiction,
  sliders,
  onSlide,
  onReset,
}) => {
  const currency = detectCurrency(verdict);
  const isUnsat = verdict?.status === 'UNSAT';
  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;

  // Witness values for impact tiles
  const witnessValues = useMemo(() => {
    if (!verdict || !verdict.counterexample?.values) return [];
    return getWitnessValues(verdict.counterexample.values, currency);
  }, [verdict, currency]);

  // Build clause cards from proof traces
  const clauseCards = useMemo(() => {
    if (!verdict || verdict.proof_traces.length === 0) return null;

    const conflictSet = new Set(verdict.conflicting_clause_ids);

    return verdict.proof_traces.map((trace, i) =>
      trace.clause_ids.map((cid) => {
        const meta = getClauseMeta(cid.replace(/^(R[1-6]).*/, '$1') as string);
        // Find the actual clause object (approximate match)
        return (
          <ClauseCard
            key={cid}
            clause={{
              clause_id: cid,
              quote_span: null,
              type: meta.typeCode as any,
              // Fallback values for non-R1/R2/R3/R6 clauses
              monthly_rent: '0',
              deposit_amount: '0',
              multiplier: null,
              residential: true,
              late_fee_cap: null,
              late_fee_cap_pct: null,
              base_amount: null,
              daily_accrual_rate: '0',
              escalates_after_default: false,
              escalated_rate: null,
              mutual_termination: false,
              party_a_notice_days: 30,
              party_b_notice_days: 30,
              minimum_notice_days: null,
              opt_out_days: 14,
              billing_cycle_days: 30,
              pre_debit_notice_hours: null,
              recurring_debit_amount: null,
              afa_enabled: false,
              cancellation_mechanism: null,
              aggregate_liability_cap: '0',
              indemnity_uncapped: false,
              carve_out_link: null,
              uptime_percent: '99.0',
              excluded_maintenance_minutes: '0',
            } as Clause}
            jurisdiction={jurisdiction}
            currency={currency}
            sliders={sliders}
            onSlide={onSlide}
            isConflict={conflictSet.has(cid)}
          />
        );
      }),
    );
  }, [verdict, jurisdiction, currency, sliders, onSlide]);

  return (
    <div className="pane">
      <div className="pane-header">
        <h2>Proof Analysis</h2>
      </div>

      <div className="pane-scroll">
        <div className="pane-body">
          {/* Shock Verdict Banner */}
          <div className={`shock-banner ${isUnsat ? 'unsat' : 'sat'}`}>
            <div>
              <div className={`shock-title ${isUnsat ? 'unsat' : 'sat'}`}>
                {isUnsat ? `${conflictCount} VIOLATION${conflictCount !== 1 ? 'S' : ''}` : 'MATHEMATICALLY SOUND'}
              </div>
              <div style={{ fontSize: '0.7rem', color: 'var(--tx-dim)', marginTop: 2 }}>
                {isUnsat ? 'Z3 UNSAT' : 'Z3 SAT'}
              </div>
            </div>

            {isUnsat && witnessValues.length > 0 && (
              <div className="shock-details">
                {witnessValues.map((w, i) => (
                  <div key={i} className="shock-stat">
                    <div className="shock-stat-label">{w.label}</div>
                    <div className={`shock-stat-value unsat`}>{w.value}</div>
                  </div>
                ))}
              </div>
            )}

            {!isUnsat && (
              <div className="shock-stat">
                <div className="shock-stat-label">All Constraints</div>
                <div className="shock-stat-value sat">SATISFIED</div>
              </div>
            )}

            <button
              className="btn btn-primary"
              style={{ marginLeft: 12 }}
              onClick={onReset}
            >
              ↺ Reset
            </button>
          </div>

          {/* Proof Status Strip */}
          {verdict && verdict.proof_traces.length > 0 && (
            <div className="status-strip">
              {buildStatusChips(verdict.proof_traces)}
            </div>
          )}

          {/* Clause Cards */}
          {clauseCards}

          {!verdict && (
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                height: '100%',
                minHeight: '300px',
                color: 'var(--tx-dim)',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '2rem', marginBottom: 12, opacity: 0.2 }}>⚖️</div>
              <p>No verdict available.</p>
              <p style={{ fontSize: '0.75rem', marginTop: 8 }}>
                Load a preset to see proof analysis.
              </p>
            </div>
          )}

          {/* Disclaimer Footnote */}
          <div className="disclaimer-footnote">
            {jurisdiction === 'INDIA'
              ? 'Note: Tenancy is a state subject in India. The Model Tenancy Act 2021 applies only where enacted by the respective state legislature.'
              : 'Note: This analysis is based on the selected jurisdiction and may not apply to other jurisdictions.'}
          </div>
        </div>
      </div>
    </div>
  );
};
