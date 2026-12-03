/**
 * VerdictScreen — Screen 3.
 * 46% ContractDoc | 54% right column (Verdict Summary, Proof+Slider Cards, Redlines).
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ContractDoc } from './ContractDoc';
import { RedlinesPanel } from './RedlinesPanel';
import type {
  Clause,
  Jurisdiction,
  RedlineEntry,
  RenderStatus,
  SliderState,
  Verdict,
} from '../types';

// ---- Currency helpers ---------------------------------------------------

function detectCurrency(jurisdiction: Jurisdiction): 'INR' | 'USD' {
  return jurisdiction === 'US_CA' ? 'USD' : 'INR';
}

function fmtRupee(n: number): string {
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
}
function fmtDollar(n: number): string {
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
}
function fmtMoney(n: number, currency: 'INR' | 'USD'): string {
  return currency === 'INR' ? fmtRupee(n) : fmtDollar(n);
}
function fmtMoneyExact(n: number, currency: 'INR' | 'USD'): string {
  const rounded = Math.round(n * 100) / 100;
  const isInt = Number.isInteger(rounded);
  const sym = currency === 'INR' ? '₹' : '$';
  const locale = currency === 'INR' ? 'en-IN' : 'en-US';
  return `${sym}${rounded.toLocaleString(locale, {
    minimumFractionDigits: isInt ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}
function fmtDays(n: number): string {
  const r = Math.round(n);
  return `${r} day${r !== 1 ? 's' : ''}`;
}

function r1Multiplier(c: Extract<Clause, { type: 'R1' }>, jurisdiction: Jurisdiction): number {
  if (jurisdiction === 'INDIA') return c.residential ? 2 : 6;
  if (jurisdiction === 'US_CA' && c.residential) return 1;
  return c.multiplier != null ? Number(c.multiplier) : 1;
}

// ---- Clause metadata ----------------------------------------------------

const CLAUSE_META: Record<string, { title: string }> = {
  R1: { title: 'Security Deposit' },
  R2: { title: 'Late Fee Cap' },
  R3: { title: 'Termination Notice' },
  R4: { title: 'Auto-Renewal' },
  R5: { title: 'Liability Cap' },
  R6: { title: 'Uptime SLA' },
};

const JURI_LABELS: Record<Jurisdiction, string> = {
  INDIA: 'India',
  US_CA: 'US/CA',
  INTERNAL: 'Internal',
};

function clauseTitle(id: string): string {
  const type = id.match(/^(R[1-6])/)?.[1] ?? '';
  return CLAUSE_META[type]?.title ?? id;
}

// ---- KPI tiles from counterexample -------------------------------------

interface KpiBlock {
  label: string;
  value: string;
  variant: 'unsat' | 'sat' | 'neutral';
}

function buildKpis(
  verdict: Verdict,
  sliders: SliderState,
  currency: 'INR' | 'USD',
): KpiBlock[] {
  const cx = verdict.counterexample?.values ?? {};
  const kpis: KpiBlock[] = [];

  // R1 — Deposit vs Cap
  if (cx['deposit_amount'] != null && cx['statutory_cap'] != null) {
    const dep = sliders.deposit_amount;
    const cap = Number(cx['statutory_cap']);
    kpis.push({
      label: 'Deposit',
      value: fmtMoney(dep, currency),
      variant: dep > cap ? 'unsat' : 'sat',
    });
    kpis.push({
      label: 'Legal Cap',
      value: fmtMoney(cap, currency),
      variant: 'neutral',
    });
    if (dep > cap) {
      kpis.push({
        label: 'Deposit Excess',
        value: fmtMoney(dep - cap, currency),
        variant: 'unsat',
      });
    }
  } else if (cx['deposit_amount'] != null) {
    kpis.push({
      label: 'Deposit',
      value: fmtMoney(sliders.deposit_amount, currency),
      variant: verdict.status === 'UNSAT' ? 'unsat' : 'sat',
    });
  }

  // R2 — Late fee overcharge
  if (cx['overcharge'] != null && Number(cx['overcharge']) > 0) {
    kpis.push({
      label: 'Late Fee Overcharge',
      value: fmtMoney(Number(cx['overcharge']), currency),
      variant: 'unsat',
    });
  }

  // R3 — Notice gap
  if (cx['party_a_notice_days'] != null && cx['party_b_notice_days'] != null) {
    const a = sliders.party_a_notice_days;
    const b = sliders.party_b_notice_days;
    const gap = Math.abs(a - b);
    if (gap > 0) {
      kpis.push({ label: 'Notice Gap', value: fmtDays(gap), variant: 'unsat' });
    }
  }

  // R6 — Downtime overage
  if (cx['overage_minutes'] != null && Number(cx['overage_minutes']) > 0) {
    kpis.push({
      label: 'Downtime Overage',
      value: `${Number(cx['overage_minutes']).toFixed(0)} min`,
      variant: 'unsat',
    });
  }

  // Fallback: conflict count
  if (kpis.length === 0 && verdict.conflicting_clause_ids.length > 0) {
    kpis.push({
      label: 'Violations',
      value: String(verdict.conflicting_clause_ids.length),
      variant: 'unsat',
    });
  }

  return kpis.slice(0, 3);
}

// ---- DocumentPreview (Original PDF View) -------------------------------

interface DocumentPreviewProps {
  pdfFile: File;
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  onShowText: () => void;
}

const DocumentPreview: React.FC<DocumentPreviewProps> = ({
  pdfFile,
  verdict,
  jurisdiction,
  onShowText,
}) => {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const isUnsat = verdict?.status === 'UNSAT';
  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;

  useEffect(() => {
    const url = URL.createObjectURL(pdfFile);
    setBlobUrl(url);
    return () => {
      URL.revokeObjectURL(url);
      setBlobUrl(null);
    };
  }, [pdfFile]);

  return (
    <div
      className="contract-sheet"
      style={{ display: 'flex', flexDirection: 'column', height: '100%' }}
    >
      <div className="contract-sheet-header">
        <div
          className="contract-sheet-title"
          style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
        >
          {pdfFile.name}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <button type="button" className="juri-btn" onClick={onShowText}>
            Highlighted Text
          </button>
          <span
            className="juri-btn active"
            title="Jurisdiction locked for custom uploads"
            style={{ cursor: 'default' }}
          >
            {JURI_LABELS[jurisdiction]}
          </span>
        </div>
      </div>

      {verdict && (
        <div
          style={{
            padding: '7px 18px',
            background: isUnsat ? 'rgba(220, 38, 38, 0.08)' : 'rgba(5, 150, 105, 0.08)',
            borderBottom: `2px solid ${isUnsat ? '#DC2626' : '#059669'}`,
            fontFamily: 'var(--mono)',
            fontSize: '0.7rem',
            fontWeight: 700,
            color: isUnsat ? '#DC2626' : '#059669',
            letterSpacing: '0.06em',
          }}
        >
          {isUnsat
            ? `[UNSAT] — ${conflictCount} VIOLATION${conflictCount === 1 ? '' : 'S'} DETECTED`
            : '[SAT] — ALL CLAUSES PROVEN SOUND'}
        </div>
      )}

      <div style={{ flex: 1, minHeight: 650, overflow: 'hidden' }}>
        {blobUrl ? (
          <iframe
            ref={iframeRef}
            src={`${blobUrl}#toolbar=0&navpanes=0&view=FitH`}
            style={{
              width: '100%',
              height: '100%',
              minHeight: 650,
              border: 'none',
              display: 'block',
            }}
            title="PDF Preview"
          />
        ) : (
          <div style={{ padding: '20px', color: 'var(--tx-muted)' }}>Loading PDF…</div>
        )}
      </div>
    </div>
  );
};

// ---- Single Clause proof+slider card -----------------------------------

interface ClauseCardProps {
  clauseId: string;
  num: number;
  clause: Clause | null;
  statuteId: string | null;
  explanation: string;
  isConflict: boolean;
  jurisdiction: Jurisdiction;
  currency: 'INR' | 'USD';
  sliders: SliderState;
  onSlide: (overrides: Partial<SliderState>) => void;
}

const ClauseProofCard: React.FC<ClauseCardProps> = ({
  clauseId,
  num,
  clause,
  statuteId,
  explanation,
  isConflict,
  jurisdiction,
  currency,
  sliders,
  onSlide,
}) => {
  const title = clauseTitle(clauseId);
  const variant = isConflict ? 'violation' : 'verified';

  // Build equation string from current slider values
  const equation = useMemo(() => {
    if (!clause) return null;
    if (clause.type === 'R1') {
      const cap = Number(clause.monthly_rent) * r1Multiplier(clause, jurisdiction);
      const dep = sliders.deposit_amount;
      const op = dep > cap ? '>' : '≤';
      const status = dep > cap ? 'UNSAT' : 'SAT';
      return `${fmtMoney(dep, currency)} ${op} ${fmtMoney(cap, currency)} cap → ${status}`;
    }
    if (clause.type === 'R2') {
      const rate = Number(clause.daily_accrual_rate);
      let capAmt = clause.late_fee_cap !== null ? Number(clause.late_fee_cap) : null;
      if (capAmt === null && clause.late_fee_cap_pct && clause.base_amount) {
        capAmt = (Number(clause.late_fee_cap_pct) / 100) * Number(clause.base_amount);
      }
      if (capAmt === null) {
        return `${fmtMoneyExact(rate, currency)}/day (no cap) → ${isConflict ? 'UNSAT' : 'SAT'}`;
      }
      const daysLate = sliders.days_late;
      const accrued = Math.round(rate * daysLate * 100) / 100;
      const op = accrued > capAmt ? '>' : '≤';
      const status = accrued > capAmt || isConflict ? 'UNSAT' : 'SAT';
      return `${fmtMoneyExact(rate, currency)}/day × Day ${daysLate} = ${fmtMoneyExact(accrued, currency)} ${op} ${fmtMoneyExact(capAmt, currency)} → ${status}`;
    }
    if (clause.type === 'R3') {
      const a = sliders.party_a_notice_days;
      const b = sliders.party_b_notice_days;
      const minDays = clause.minimum_notice_days;
      const belowMin = minDays != null && (a < minDays || b < minDays);
      if (clause.mutual_termination && a !== b) {
        return `Party A ${fmtDays(a)} ≠ Party B ${fmtDays(b)} → UNSAT`;
      }
      if (belowMin && minDays != null) {
        return `min(${fmtDays(a)}, ${fmtDays(b)}) < ${fmtDays(minDays)} floor → UNSAT`;
      }
      return clause.mutual_termination
        ? `Party A ${fmtDays(a)} = Party B ${fmtDays(b)} → SAT`
        : `Party A ${fmtDays(a)}, Party B ${fmtDays(b)} ≥ ${fmtDays(minDays ?? 0)} floor → SAT`;
    }
    if (clause.type === 'R6') {
      const uptime = Number(clause.uptime_percent);
      const allowed = (1 - uptime / 100) * 43200;
      const excluded = Number(clause.excluded_maintenance_minutes);
      const op = excluded > allowed ? '>' : '≤';
      const status = excluded > allowed ? 'UNSAT' : 'SAT';
      return `${Math.round(excluded)} min excl. ${op} ${Math.round(allowed)} min budget → ${status}`;
    }
    return null;
  }, [clause, jurisdiction, currency, sliders, isConflict]);

  // Build slider config
  const sliderConfig = useMemo(() => {
    if (!clause) return null;
    if (clause.type === 'R1') {
      const cap = Number(clause.monthly_rent) * r1Multiplier(clause, jurisdiction);
      const dep = Number(clause.deposit_amount);
      const upper = Math.max(dep, cap);
      const rawStep = upper / 50;
      const step =
        rawStep >= 10000 ? 10000 :
        rawStep >= 5000  ? 5000  :
        rawStep >= 1000  ? 1000  :
        rawStep >= 500   ? 500   :
        rawStep >= 100   ? 100   :
        rawStep >= 50    ? 50    : 10;
      const max = Math.ceil((upper * 1.5) / step) * step;
      return {
        key: 'deposit_amount' as const,
        label: 'Security Deposit',
        min: 0,
        max,
        step,
        format: (v: number) => fmtMoney(v, currency),
        hint: `${jurisdiction === 'INTERNAL' ? 'Contract cap' : 'Legal cap'}: ${fmtMoney(cap, currency)}`,
        currentKey: 'deposit_amount' as keyof SliderState,
      };
    }
    if (clause.type === 'R2') {
      const rate = Number(clause.daily_accrual_rate);
      let capAmt = clause.late_fee_cap !== null ? Number(clause.late_fee_cap) : null;
      if (capAmt === null && clause.late_fee_cap_pct && clause.base_amount) {
        capAmt = (Number(clause.late_fee_cap_pct) / 100) * Number(clause.base_amount);
      }
      if (capAmt === null) return null;

      const breachDay = rate > 0 ? Math.floor(capAmt / rate) + 1 : 30;
      return {
        key: 'days_late' as const,
        label: 'Days Payment Late',
        min: 1,
        max: Math.max(breachDay * 2, 60),
        step: 1,
        format: (v: number) => fmtDays(v),
        hint: `Breach at: Day ${breachDay}`,
        currentKey: 'days_late' as keyof SliderState,
      };
    }
    if (clause.type === 'R3') {
      const minHint =
        clause.minimum_notice_days != null
          ? `Min ${clause.minimum_notice_days}d`
          : '';
      return [
        {
          key: 'party_a_notice_days' as const,
          label: 'Party A Notice',
          min: 1,
          max: 120,
          step: 1,
          format: (v: number) => fmtDays(v),
          hint: clause.mutual_termination
            ? `Match Party B${minHint ? ` (${minHint})` : ''}`
            : minHint || 'Notice period',
          currentKey: 'party_a_notice_days' as keyof SliderState,
        },
        {
          key: 'party_b_notice_days' as const,
          label: 'Party B Notice',
          min: 1,
          max: 120,
          step: 1,
          format: (v: number) => fmtDays(v),
          hint: clause.mutual_termination
            ? `Match Party A${minHint ? ` (${minHint})` : ''}`
            : minHint || 'Notice period',
          currentKey: 'party_b_notice_days' as keyof SliderState,
        },
      ];
    }
    return null;
  }, [clause, jurisdiction, currency]);

  const sliderConfigs = Array.isArray(sliderConfig)
    ? sliderConfig
    : sliderConfig
      ? [sliderConfig]
      : [];

  return (
    <div className={`clause-proof-card ${variant}`} id={`proof-card-${clauseId}`}>
      <div className="clause-card-header">
        <div className="clause-card-left">
          <span className="clause-num">{String(num).padStart(2, '0')}</span>
          <span className="clause-card-title">{title}</span>
        </div>
        <div className="clause-card-right">
          <span className={`clause-status-pill ${variant}`}>
            {isConflict ? 'VIOLATION' : 'PASS'}
          </span>
          {statuteId && <span className="statute-badge">{statuteId}</span>}
        </div>
      </div>

      <div className="clause-card-body">
        <p className="clause-explanation">{explanation}</p>

        {equation && <div className={`clause-equation ${variant}`}>{equation}</div>}

        {sliderConfigs.map((cfg) => {
          const val = sliders[cfg.currentKey] as number;
          return (
            <div key={cfg.key} className="slider-group">
              <div className="slider-top">
                <div>
                  <div className="slider-label">{cfg.label}</div>
                  <div className="slider-hint">{cfg.hint}</div>
                </div>
                <div className={`slider-current ${variant}`}>{cfg.format(val)}</div>
              </div>
              <input
                type="range"
                className={variant}
                min={cfg.min}
                max={cfg.max}
                step={cfg.step}
                value={val}
                onChange={(e) => onSlide({ [cfg.key]: Number(e.target.value) })}
                aria-label={cfg.label}
              />
              <div className="slider-extremes">
                <span>{cfg.format(cfg.min)}</span>
                <span>{cfg.format(cfg.max)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

// ---- VerdictScreen ------------------------------------------------------

interface VerdictScreenProps {
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  sourceText: string;
  pdfFile: File | null;
  presetName: string;
  sliders: SliderState;
  baselineClauses: Clause[];
  redlines: RedlineEntry[];
  loading: boolean;
  analyzeMs: number | null;
  simulateMs: number | null;
  onSlide: (overrides: Partial<SliderState>) => void;
  onReset: () => void;
  onJurisdictionChange: (j: Jurisdiction) => void;
  onHighlightingStatus: (s: RenderStatus) => void;
}

export const VerdictScreen: React.FC<VerdictScreenProps> = ({
  verdict,
  jurisdiction,
  sourceText,
  pdfFile,
  presetName,
  sliders,
  baselineClauses,
  redlines,
  loading,
  simulateMs,
  onSlide,
  onReset,
  onJurisdictionChange,
  onHighlightingStatus,
}) => {
  const [showPdf, setShowPdf] = useState(false);
  const [baselineVerdict, setBaselineVerdict] = useState<Verdict | null>(
    () => (simulateMs === null ? verdict : null),
  );

  // Pin source document highlights to the original /api/analyze verdict (ignore slider simulations)
  if (verdict && simulateMs === null && baselineVerdict !== verdict) {
    setBaselineVerdict(verdict);
  } else if (!verdict && baselineVerdict !== null) {
    setBaselineVerdict(null);
  }

  const docVerdict = baselineVerdict ?? verdict;

  useEffect(() => {
    setShowPdf(false);
  }, [pdfFile]);

  const currency = detectCurrency(jurisdiction);
  const isUnsat = verdict?.status === 'UNSAT';
  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;

  const kpis = useMemo(() => {
    if (!verdict) return [];
    return buildKpis(verdict, sliders, currency);
  }, [verdict, sliders, currency]);

  // Keep card order stable across live slider flips (UNSAT <-> SAT)
  const clauseEntries = useMemo(() => {
    if (!verdict) return [];
    const conflictSet = new Set(verdict.conflicting_clause_ids);
    const traceByClause = new Map<string, { statuteId: string | null; explanation: string }>();
    verdict.proof_traces.forEach((trace) => {
      trace.clause_ids.forEach((cid) => {
        if (!traceByClause.has(cid)) {
          traceByClause.set(cid, {
            statuteId: trace.statute_id,
            explanation: trace.explanation,
          });
        }
      });
    });

    const seen = new Set<string>();
    const entries: Array<{
      clauseId: string;
      num: number;
      clause: Clause | null;
      statuteId: string | null;
      explanation: string;
      isConflict: boolean;
    }> = [];
    let num = 1;

    // 1. Preserve original redline ordering so resolved cards flip to PASS in place
    redlines.forEach((entry) => {
      const cid = entry.clause_id;
      if (seen.has(cid)) return;
      seen.add(cid);
      const isConflict = conflictSet.has(cid);
      const activeTrace = traceByClause.get(cid);
      const clause = baselineClauses.find((c) => c.clause_id === cid) ?? null;
      entries.push({
        clauseId: cid,
        num: num++,
        clause,
        statuteId: activeTrace?.statuteId ?? entry.statute_id,
        explanation: isConflict
          ? (activeTrace?.explanation ?? entry.explanation)
          : `Clause ${cid}: verified SAT under current simulated parameters.`,
        isConflict,
      });
    });

    // 2. Append any newly conflicting clauses not yet in redlines
    verdict.proof_traces.forEach((trace) => {
      trace.clause_ids.forEach((cid) => {
        if (seen.has(cid)) return;
        seen.add(cid);
        const clause = baselineClauses.find((c) => c.clause_id === cid) ?? null;
        entries.push({
          clauseId: cid,
          num: num++,
          clause,
          statuteId: trace.statute_id,
          explanation: trace.explanation,
          isConflict: conflictSet.has(cid),
        });
      });
    });

    return entries;
  }, [verdict, baselineClauses, redlines]);

  // Disclaimer
  const disclaimer =
    jurisdiction === 'INDIA'
      ? 'Tenancy is a state subject in India. The Model Tenancy Act 2021 applies only where enacted by the respective state legislature.'
      : jurisdiction === 'US_CA'
        ? 'Analysis based on California law. Laws differ across US states; consult a licensed attorney.'
        : 'Internal logic mode: no country statutes applied. Mathematical constraints only.';

  return (
    <div className="verdict-screen">
      {/* Left column — 46% */}
      <div className="verdict-col-left">
        {pdfFile && showPdf ? (
          <DocumentPreview
            pdfFile={pdfFile}
            verdict={docVerdict}
            jurisdiction={jurisdiction}
            onShowText={() => setShowPdf(false)}
          />
        ) : (
          <ContractDoc
            text={sourceText}
            title={presetName || pdfFile?.name || 'Contract'}
            verdict={docVerdict}
            jurisdiction={jurisdiction}
            onJurisdictionChange={onJurisdictionChange}
            onHighlightingStatus={onHighlightingStatus}
            isJurisdictionLocked={!presetName && (sourceText.length > 0 || pdfFile !== null)}
            onShowPdf={pdfFile ? () => setShowPdf(true) : undefined}
          />
        )}
      </div>

      {/* Right column — 54% */}
      <div className="verdict-col-right">
        {/* Loading overlay */}
        {loading && (
          <div className="loading-overlay" style={{ minHeight: 200 }}>
            <div className="loading-box" />
            <div className="loading-label">Running Z3 proof…</div>
          </div>
        )}

        {/* Verdict summary card */}
        {verdict && !loading && (
          <div className="verdict-summary-card">
            <div className={`verdict-stripe${isUnsat ? '' : ' sat'}`} />
            <div className="verdict-summary-body">
              <div className="verdict-label">
                <div className="verdict-title">
                  {isUnsat
                    ? `${conflictCount} Clause${conflictCount === 1 ? ' Fails' : 's Fail'} Proof`
                    : 'All Clauses Proven Sound'}
                </div>
                <span className={`verdict-pill ${isUnsat ? 'unsat' : 'sat'}`}>
                  {isUnsat ? '[UNSAT]' : '[SAT]'}
                </span>
              </div>

              {kpis.length > 0 && (
                <div className="verdict-kpis">
                  {kpis.map((kpi, i) => (
                    <div key={i} className="verdict-kpi">
                      <div className="verdict-kpi-label">{kpi.label}</div>
                      <div className={`verdict-kpi-value ${kpi.variant}`}>{kpi.value}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="verdict-summary-actions">
              <button className="btn btn-sm" onClick={onReset} title="Reset sliders to baseline">
                [RESET]
              </button>
            </div>
          </div>
        )}

        {/* Clause proof + slider cards */}
        {clauseEntries.length > 0 && !loading && (
          <div className="proof-cards">
            {clauseEntries.map((entry) => (
              <ClauseProofCard
                key={entry.clauseId}
                clauseId={entry.clauseId}
                num={entry.num}
                clause={entry.clause}
                statuteId={entry.statuteId}
                explanation={entry.explanation}
                isConflict={entry.isConflict}
                jurisdiction={jurisdiction}
                currency={currency}
                sliders={sliders}
                onSlide={onSlide}
              />
            ))}
          </div>
        )}

        {/* Redlines panel — stay visible whenever baseline violations exist, even after all flip SAT */}
        {verdict && !loading && (
          <>
            {isUnsat || redlines.length > 0 ? (
              <RedlinesPanel
                entries={redlines}
                verdict={verdict}
                jurisdiction={jurisdiction}
                contractName={presetName || pdfFile?.name || 'Contract'}
              />
            ) : (
              <div
                style={{
                  padding: '20px 18px',
                  fontFamily: 'var(--mono)',
                  fontSize: '0.65rem',
                  color: 'var(--tx-muted)',
                }}
              >
                No redlines required — all clauses verified.
              </div>
            )}
          </>
        )}

        {/* Disclaimer footnote */}
        {!loading && <div className="disclaimer-footnote">{disclaimer}</div>}
      </div>
    </div>
  );
};
