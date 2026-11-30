/**
 * LeftPane — Contract Source.
 *
 * Mode A (Presets): preset buttons + jurisdiction toggle + contract text
 *   with inline conflict highlights that flip SAT ↔ UNSAT live.
 * Mode B (Paste): textarea + Analyze button.
 *
 * Highlight logic is wrapped in try/catch; failures set highlighting='failed'
 * without crashing the pane (Req 11.5).
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Jurisdiction, PresetSummary, RenderStatus, Verdict } from '../types';

const PRESET_TEXTS: Record<string, string> = {
  indian_residential_lease: `INDIAN RESIDENTIAL TENANCY AGREEMENT

1. SECURITY DEPOSIT
The Tenant shall pay a security deposit of Rupees Six Hundred Thousand only
(₹6,00,000), being three times the monthly rent of Rupees Two Hundred Thousand
(₹2,00,000), to be held by the Landlord as security for performance of tenant
obligations under this Agreement.

2. LATE FEES
Tenant shall pay a late fee of Rupees Five Thousand (₹5,000) per month for
each day the rent payment is delayed beyond the fifth (5th) day of the month.
The late fee shall accrue at the rate of Rupees One Hundred Sixty-Six and
Sixty-Six Hundredths (₹166.67) per day until paid.

3. TERMINATION NOTICE
Either party may terminate this Agreement upon sixty (60) days' written notice.
The Tenant must provide sixty (60) days' notice, while the Landlord shall
provide only fifteen (15) days' notice. Both parties agree to mutual
termination rights under this Agreement.`,

  saas_cloud_sla: `CLOUD SERVICES AGREEMENT

6. SERVICE LEVEL
Provider guarantees a minimum monthly uptime of 99.9% ("Service Level"). The
Provider reserves the right to perform scheduled maintenance windows of up to
one hundred (100) minutes per month for system upgrades and repairs.

7. INDEMNIFICATION
Each party shall indemnify the other against third-party claims arising from
its negligence. However, the total liability under this Agreement shall not
exceed One Hundred Thousand Dollars ($100,000). The indemnification obligations
are uncapped and shall survive termination of this Agreement.

8. AUTO-RENEWAL
This Agreement shall auto-renew for successive one-year terms unless either
party provides written notice of non-renewal at least thirty (30) days prior
to the end of the current term. Auto-billing is enabled with no cancellation
mechanism specified.`,

  asymmetric_employment_offer: `OFFER OF EMPLOYMENT

3. TERMINATION
Either party may terminate this employment agreement by providing written
notice. You (the Employee) must provide sixty (60) days' written notice
of resignation. TechCorp (the Employer) reserves the right to terminate
your employment with only fifteen (15) days' written notice.

4. CONFIDENTIALITY & INDEMNITY
You agree to keep all Company information confidential. You further agree
to indemnify TechCorp against any losses arising from your breach of
confidentiality. However, your total liability for any claim shall not
exceed Rupees Five Hundred Thousand (₹5,00,000). Your indemnity obligation
is not limited by the foregoing cap and shall apply in full regardless
of the nature of the claim.

5. PAYMENT TERMS
Your monthly salary of Rupees Two Hundred Fifty Thousand (₹2,50,000) shall
be paid on the fifth (5th) of each month. Late payments shall incur a fee
of Rupees Eight Hundred (₹800) per day of delay.`,
};

const JURISDICTIONS: { value: Jurisdiction; label: string }[] = [
  { value: 'INDIA',    label: 'India' },
  { value: 'US_CA',   label: 'US / CA' },
  { value: 'INTERNAL', label: 'Internal' },
];

interface LeftPaneProps {
  presets: PresetSummary[];
  activePresetId: string | null;
  jurisdiction: Jurisdiction;
  sourceText: string;
  verdict: Verdict | null;
  loading: boolean;
  onLoadPreset: (id: string) => void;
  onSetJurisdiction: (j: Jurisdiction) => void;
  onSetSourceText: (t: string) => void;
  onAnalyzeText: () => void;
  onHighlightingStatus: (s: RenderStatus) => void;
}

// Build annotated nodes from contract text + verdict.
// Returns both the React nodes and a render status — never calls any
// callback directly (that would dispatch state during render and cause
// an infinite re-render loop in React 18/19 concurrent mode).
function buildAnnotatedNodes(
  text: string,
  verdict: Verdict | null,
): { nodes: React.ReactNode; status: RenderStatus } {
  if (!text) return { nodes: null, status: 'ok' };
  if (!verdict) return { nodes: <>{text}</>, status: 'ok' };

  const conflictSet = new Set(verdict.conflicting_clause_ids);

  try {
    type Span = { start: number; end: number; typeCode: string; isConflict: boolean };
    const spans: Span[] = [];

    verdict.proof_traces.forEach((trace) => {
      trace.clause_ids.forEach((id) => {
        const typeCode = id.match(/^(R[1-6])/)?.[1];
        if (!typeCode) return;
        const clauseNum = typeCode.replace('R', '');
        // Find "N." section header in the text
        const pattern = new RegExp(`\\b${clauseNum}\\.\\s`, 'g');
        let m: RegExpExecArray | null;
        while ((m = pattern.exec(text)) !== null) {
          const start = m.index;
          if (!spans.some((s) => Math.abs(s.start - start) < 10)) {
            spans.push({
              start,
              end: start + 2,
              typeCode,
              isConflict: conflictSet.has(id),
            });
          }
        }
      });
    });

    if (spans.length === 0) {
      return { nodes: <>{text}</>, status: 'failed' };
    }

    spans.sort((a, b) => a.start - b.start);

    const nodes: React.ReactNode[] = [];
    let cursor = 0;
    spans.forEach((span, i) => {
      if (span.start > cursor) {
        nodes.push(<span key={`t${i}`}>{text.slice(cursor, span.start)}</span>);
      }
      nodes.push(
        <span
          key={`hl${i}`}
          className={span.isConflict ? 'hl-conflict' : 'hl-sat'}
          title={`Clause ${span.typeCode} · ${span.isConflict ? 'CONFLICT' : 'PASS'}`}
        >
          {text.slice(span.start, span.end)}
          <span className={`clause-pill ${span.isConflict ? 'conflict' : 'ok'}`}>
            {span.typeCode}
          </span>
        </span>,
      );
      cursor = span.end;
    });
    if (cursor < text.length) {
      nodes.push(<span key="tail">{text.slice(cursor)}</span>);
    }

    return { nodes: <>{nodes}</>, status: 'ok' };
  } catch {
    return { nodes: <>{text}</>, status: 'failed' };
  }
}

export const LeftPane: React.FC<LeftPaneProps> = ({
  presets,
  activePresetId,
  jurisdiction,
  sourceText,
  verdict,
  loading,
  onLoadPreset,
  onSetJurisdiction,
  onSetSourceText,
  onAnalyzeText,
  onHighlightingStatus,
}) => {
  const [mode, setMode] = useState<'presets' | 'paste'>('presets');

  const contractText = activePresetId ? (PRESET_TEXTS[activePresetId] ?? '') : sourceText;

  // Compute annotated nodes + status synchronously in a memo (pure, no side effects).
  // We use a ref to track the last-reported status so the effect below only
  // fires onHighlightingStatus when it actually changes — prevents unnecessary
  // parent re-renders.
  const { annotatedNodes, highlightStatus } = useMemo(() => {
    const { nodes, status } = buildAnnotatedNodes(contractText, verdict);
    return { annotatedNodes: nodes, highlightStatus: status };
  }, [contractText, verdict]);

  // Report the render status AFTER render via useEffect — never during render,
  // which would dispatch parent state mid-render and trigger an infinite loop.
  const lastReportedStatus = useRef<RenderStatus | null>(null);
  useEffect(() => {
    if (highlightStatus !== lastReportedStatus.current) {
      lastReportedStatus.current = highlightStatus;
      onHighlightingStatus(highlightStatus);
    }
  }, [highlightStatus, onHighlightingStatus]);

  const fallbackPresets: PresetSummary[] = presets.length > 0 ? presets : [
    { id: 'indian_residential_lease',   name: 'Indian Residential Lease',   jurisdiction: 'INDIA',    currency: 'INR' },
    { id: 'saas_cloud_sla',             name: 'SaaS Cloud SLA',             jurisdiction: 'US_CA',    currency: 'USD' },
    { id: 'asymmetric_employment_offer', name: 'Asymmetric Employment Offer', jurisdiction: 'INDIA',   currency: 'INR' },
  ];

  return (
    <div className="pane">
      <div className="pane-header">
        <h2>Contract Source</h2>
        <div style={{ flex: 1 }} />
        {loading && <span className="spinner" />}
        <div className="mode-toggle">
          <button className={`mode-btn ${mode === 'presets' ? 'active' : ''}`} onClick={() => setMode('presets')}>
            Presets
          </button>
          <button className={`mode-btn ${mode === 'paste' ? 'active' : ''}`} onClick={() => setMode('paste')}>
            Paste
          </button>
        </div>
      </div>

      <div className="pane-scroll">
        <div className="pane-body">

          {/* Jurisdiction — always visible */}
          <div className="section">
            <div className="section-title">Jurisdiction</div>
            <div className="juri-seg">
              {JURISDICTIONS.map((j) => (
                <button
                  key={j.value}
                  className={`juri-btn ${jurisdiction === j.value ? 'active' : ''}`}
                  onClick={() => onSetJurisdiction(j.value)}
                  disabled={loading}
                >
                  {j.label}
                </button>
              ))}
            </div>
          </div>

          {/* PRESETS MODE */}
          {mode === 'presets' && (
            <>
              <div className="section">
                <div className="section-title">One-Click Presets</div>
                <div className="preset-list">
                  {fallbackPresets.map((p, i) => (
                    <button
                      key={p.id}
                      className={`preset-card ${activePresetId === p.id ? 'active' : ''}`}
                      onClick={() => onLoadPreset(p.id)}
                      disabled={loading}
                    >
                      <span className="preset-num">{i + 1}</span>
                      <span className="preset-info">
                        <span className="preset-name">{p.name}</span>
                        <span className="preset-meta">{p.jurisdiction} · {p.currency}</span>
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="section">
                <div className="section-title" style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Contract Text</span>
                  {verdict && (
                    <span style={{
                      color: verdict.status === 'UNSAT' ? 'var(--unsat)' : 'var(--sat)',
                      fontSize: '.6rem', fontWeight: 700, letterSpacing: '.06em',
                    }}>
                      {verdict.status === 'UNSAT'
                        ? `${verdict.conflicting_clause_ids.length} conflict${verdict.conflicting_clause_ids.length !== 1 ? 's' : ''}`
                        : 'verified'}
                    </span>
                  )}
                </div>
                {contractText ? (
                  <div className="contract-text">{annotatedNodes}</div>
                ) : (
                  <div className="empty-state" style={{ padding: '16px 0' }}>
                    <p>Select a preset above to view its contract text.</p>
                  </div>
                )}
              </div>
            </>
          )}

          {/* PASTE MODE */}
          {mode === 'paste' && (
            <div className="section">
              <div className="section-title">Paste Contract Text</div>
              <textarea
                className="paste-area"
                placeholder="Paste contract clauses here — the LLM extractor will identify R1–R6 predicates…"
                value={sourceText}
                onChange={(e) => onSetSourceText(e.target.value)}
                rows={8}
              />
              <div style={{ marginTop: 7 }}>
                <button
                  className="btn btn-primary"
                  style={{ width: '100%' }}
                  onClick={onAnalyzeText}
                  disabled={loading || !sourceText.trim()}
                >
                  {loading ? <><span className="spinner" />&nbsp;Analyzing…</> : 'Analyze Contract'}
                </button>
              </div>
            </div>
          )}

        </div>
      </div>
    </div>
  );
};
