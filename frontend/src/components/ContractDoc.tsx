/**
 * ContractDoc — Left 46% column showing the full contract sheet with
 * inline clause highlights.
 *
 * - Pure white sheet, 2px solid border, 28px padding, 15px / 1.8 line-height.
 * - Each clause's quote_span highlighted: soft crimson when violating,
 *   soft emerald when fixed. Clicking a badge scrolls to its proof card.
 * - try/catch guard calling onHighlightingStatus('failed') on offset error.
 * - Jurisdiction switcher at top re-runs analyze live.
 */

import React, { useCallback, useMemo } from 'react';
import type { Jurisdiction, RenderStatus, Verdict } from '../types';

const JURI_OPTIONS: { value: Jurisdiction; label: string }[] = [
  { value: 'INDIA',    label: 'India' },
  { value: 'US_CA',   label: 'US/CA' },
  { value: 'INTERNAL', label: 'Internal' },
];

interface ContractDocProps {
  text: string;
  title: string;
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  onJurisdictionChange: (j: Jurisdiction) => void;
  onHighlightingStatus: (s: RenderStatus) => void;
}

interface HighlightSpan {
  start: number;
  end: number;
  clauseId: string;
  num: number;         // 1-based display number
  isConflict: boolean;
}

function buildSpans(
  text: string,
  verdict: Verdict,
): { spans: HighlightSpan[]; status: RenderStatus } {
  if (!verdict || verdict.conflicting_clause_ids.length === 0) {
    return { spans: [], status: 'ok' };
  }

  try {
    const conflictSet = new Set(verdict.conflicting_clause_ids);
    const rawSpans: HighlightSpan[] = [];
    let num = 1;

    // Collect all clause_ids from proof_traces that have a quote_span in the text
    // (The backend embeds quote_span in clauses, not directly in verdict, so we
    // fall back to scanning for section markers in the raw text.)
    verdict.proof_traces.forEach((trace) => {
      trace.clause_ids.forEach((id) => {
        const clauseCode = id.match(/^(R[1-6])/)?.[1];
        if (!clauseCode) return;
        const clauseNum = clauseCode.replace('R', '');

        // Look for a section header like "1." or "1 " at the start of a line
        const pattern = new RegExp(`(?:^|\\n)(${clauseNum}[.)][ \\t])`, 'gm');
        let m: RegExpExecArray | null;
        while ((m = pattern.exec(text)) !== null) {
          const start = m.index + (m[0].startsWith('\n') ? 1 : 0);
          // Find end of this numbered section (next numbered section or EOF)
          const nextMatch = new RegExp(`\\n\\d+[.)][ \\t]`).exec(text.slice(start + 2));
          const end = nextMatch ? start + 2 + nextMatch.index : text.length;

          if (!rawSpans.some((s) => Math.abs(s.start - start) < 5)) {
            rawSpans.push({
              start,
              end: Math.min(end, start + 600), // cap highlight length
              clauseId: id,
              num: num++,
              isConflict: conflictSet.has(id),
            });
          }
        }
      });
    });

    if (rawSpans.length === 0) {
      return { spans: [], status: 'failed' };
    }

    rawSpans.sort((a, b) => a.start - b.start);
    return { spans: rawSpans, status: 'ok' };
  } catch {
    return { spans: [], status: 'failed' };
  }
}

export const ContractDoc: React.FC<ContractDocProps> = ({
  text,
  title,
  verdict,
  jurisdiction,
  onJurisdictionChange,
  onHighlightingStatus,
}) => {
  const { spans, status } = useMemo(() => {
    if (!text || !verdict) return { spans: [] as HighlightSpan[], status: 'ok' as RenderStatus };
    return buildSpans(text, verdict);
  }, [text, verdict]);

  // Report render status
  React.useEffect(() => {
    onHighlightingStatus(status);
  }, [status, onHighlightingStatus]);

  const handleBadgeClick = useCallback((clauseId: string) => {
    const target = document.getElementById(`proof-card-${clauseId}`);
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, []);

  // Build annotated React nodes
  const annotatedContent = useMemo(() => {
    if (!text) return null;
    if (spans.length === 0) {
      return <span>{text}</span>;
    }

    const nodes: React.ReactNode[] = [];
    let cursor = 0;

    spans.forEach((span, i) => {
      // Guard: skip if span is out of bounds
      if (span.start > text.length || span.end > text.length) return;

      if (span.start > cursor) {
        nodes.push(
          <span key={`t${i}`}>{text.slice(cursor, span.start)}</span>,
        );
      }
      const isConflict = span.isConflict;
      nodes.push(
        <span
          key={`hl${i}`}
          className={`hl-clause ${isConflict ? 'violation' : 'fixed'}`}
          title={`${span.clauseId} — ${isConflict ? 'VIOLATION' : 'VERIFIED'}`}
        >
          {text.slice(span.start, span.end)}
          <span
            className={`hl-badge ${isConflict ? 'violation' : 'fixed'}`}
            role="button"
            tabIndex={0}
            onClick={() => handleBadgeClick(span.clauseId)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleBadgeClick(span.clauseId);
            }}
            aria-label={`Go to ${span.clauseId} proof card`}
          >
            {String(span.num).padStart(2, '0')}
          </span>
        </span>,
      );
      cursor = span.end;
    });

    if (cursor < text.length) {
      nodes.push(<span key="tail">{text.slice(cursor)}</span>);
    }

    return <>{nodes}</>;
  }, [text, spans, handleBadgeClick]);

  return (
    <div className="contract-sheet">
      <div className="contract-sheet-header">
        <div className="contract-sheet-title">{title || 'Contract'}</div>
        <div className="juri-switcher" role="group" aria-label="Jurisdiction">
          {JURI_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              className={`juri-btn${jurisdiction === opt.value ? ' active' : ''}`}
              onClick={() => onJurisdictionChange(opt.value)}
              aria-pressed={jurisdiction === opt.value}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      <div className="contract-sheet-body">
        {text ? (
          annotatedContent
        ) : (
          <span style={{ color: 'var(--tx-muted)', fontFamily: 'var(--mono)', fontSize: '0.75rem' }}>
            No contract text loaded.
          </span>
        )}
      </div>
    </div>
  );
};
