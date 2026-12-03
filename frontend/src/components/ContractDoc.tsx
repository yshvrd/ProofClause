/**
 * ContractDoc — Left 46% column showing the full contract sheet with
 * inline clause highlights.
 *
 * - Pure white sheet, 2px solid border, 28px padding, 15px / 1.8 line-height.
 * - Each clause's quote_span highlighted: soft crimson when violating,
 *   soft emerald when fixed. Clicking a badge scrolls to its proof card.
 * - try/catch guard calling onHighlightingStatus('failed') on offset error.
 * - Jurisdiction switcher at top re-runs analyze live (locked for custom uploads).
 */

import React, { useCallback, useMemo } from 'react';
import type { Jurisdiction, RenderStatus, Verdict } from '../types';

const JURI_OPTIONS: { value: Jurisdiction; label: string }[] = [
  { value: 'INDIA', label: 'India' },
  { value: 'US_CA', label: 'US/CA' },
  { value: 'INTERNAL', label: 'Internal' },
];

const CLAUSE_KEYWORDS: Record<string, RegExp> = {
  R1: /security\s+deposit|refundable[\w\s-]*deposit|deposit/i,
  R2: /late\s+fee|daily\s+accrual|overdue|escalat|penalty/i,
  R3: /termination|notice\s+period|written\s+notice/i,
  R4: /auto[-\s]?(?:renewal|debit|pay)|pre[-\s]?debit|recurring|mandate|e-nach|\bafa\b|opt[-\s]?out|cancel/i,
  R5: /indemnif|liability\s+cap|aggregate\s+liability/i,
  R6: /uptime|\bsla\b|maintenance|downtime/i,
};

interface ContractDocProps {
  text: string;
  title: string;
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  onJurisdictionChange: (j: Jurisdiction) => void;
  onHighlightingStatus: (s: RenderStatus) => void;
  isJurisdictionLocked?: boolean;
  onShowPdf?: () => void;
}

interface HighlightSpan {
  start: number;
  end: number;
  clauseId: string;
  num: number; // 1-based display number
  isConflict: boolean;
}

function extractAmountPatterns(explanation: string): RegExp[] {
  const matches = explanation.match(/\d[\d,]*(?:\.\d+)?/g) ?? [];
  const seen = new Set<string>();
  const patterns: RegExp[] = [];
  for (const raw of matches) {
    const clean = raw.replace(/,/g, '').replace(/\.00$/, '');
    const num = Number(clean);
    if (
      !Number.isFinite(num) ||
      (num < 10 && !clean.includes('.')) ||
      (num >= 1800 && num <= 2099)
    ) {
      continue;
    }
    if (seen.has(clean)) continue;
    seen.add(clean);
    const [intPart, decPart] = clean.split('.');
    const flexInt = intPart.split('').join(',?');
    const pat = decPart ? `${flexInt}\\.${decPart}` : flexInt;
    patterns.push(new RegExp(`(^|[^\\d,])${pat}(?![\\d,])`));
  }
  return patterns;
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

    // Split text into numbered-clause / paragraph chunks with exact offsets
    const chunks: { start: number; end: number; slice: string }[] = [];
    const splitRe = /\n(?=\s*\d+(?:\.\d+)*[.)]?\s)|\n{2,}/g;
    let last = 0;
    let sm: RegExpExecArray | null;
    while ((sm = splitRe.exec(text)) !== null) {
      const raw = text.slice(last, sm.index);
      const lead = raw.length - raw.trimStart().length;
      const trail = raw.length - raw.trimEnd().length;
      if (sm.index - trail > last + lead) {
        chunks.push({ start: last + lead, end: sm.index - trail, slice: raw.trim() });
      }
      last = sm.index + sm[0].length;
    }
    if (last < text.length) {
      const raw = text.slice(last);
      const lead = raw.length - raw.trimStart().length;
      const trail = raw.length - raw.trimEnd().length;
      if (text.length - trail > last + lead) {
        chunks.push({ start: last + lead, end: text.length - trail, slice: raw.trim() });
      }
    }

    const usedStarts = new Set<number>();
    let num = 1;

    verdict.proof_traces.forEach((trace) => {
      const amountPats = extractAmountPatterns(trace.explanation);
      trace.clause_ids.forEach((id) => {
        const clauseCode = id.match(/^(R[1-6])/)?.[1] ?? '';
        const kwRe = CLAUSE_KEYWORDS[clauseCode];

        let best: { start: number; end: number; slice: string } | null = null;
        let bestScore = 0;

        for (const ch of chunks) {
          if (usedStarts.has(ch.start) || ch.slice.length < 25) continue;
          let score = 0;
          if (kwRe && kwRe.test(ch.slice)) score += 2;
          for (const pat of amountPats) {
            if (pat.test(ch.slice)) score += 3;
          }
          if (score > bestScore) {
            bestScore = score;
            best = ch;
          }
        }

        if (best && bestScore >= 2) {
          usedStarts.add(best.start);
          rawSpans.push({
            start: best.start,
            end: Math.min(best.end, best.start + 650),
            clauseId: id,
            num: num++,
            isConflict: conflictSet.has(id),
          });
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
  onHighlightingStatus,
  onShowPdf,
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
      // Guard: skip if span is out of bounds or overlaps a previous span
      if (span.start < cursor || span.start > text.length || span.end > text.length) return;

      if (span.start > cursor) {
        nodes.push(<span key={`t${i}`}>{text.slice(cursor, span.start)}</span>);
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

  const juriLabel = JURI_OPTIONS.find((o) => o.value === jurisdiction)?.label ?? jurisdiction;
  const isUnsat = verdict?.status === 'UNSAT';
  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;

  return (
    <div className="contract-sheet">
      <div className="contract-sheet-header">
        <div
          className="contract-sheet-title"
          style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
        >
          {title || 'Contract'}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          {onShowPdf && (
            <button type="button" className="juri-btn" onClick={onShowPdf}>
              Original PDF
            </button>
          )}
          <span
            className="juri-btn active"
            title="Start a new check to change jurisdiction"
            style={{ cursor: 'default' }}
          >
            {juriLabel}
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

      <div className="contract-sheet-body">
        {text ? (
          annotatedContent
        ) : (
          <span
            style={{
              color: 'var(--tx-muted)',
              fontFamily: 'var(--mono)',
              fontSize: '0.75rem',
            }}
          >
            No contract text loaded.
          </span>
        )}
      </div>
    </div>
  );
};
