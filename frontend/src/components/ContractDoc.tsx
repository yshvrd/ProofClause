/**
 * ContractDoc — Left 48% column showing the full contract text with clause highlights.
 *
 * Features:
 *   - Spacious document sheet (28px padding, 15px font, 1.8 line-height)
 *   - Inline highlights for each clause's quote_span (soft red when conflicting, soft emerald when fixed)
 *   - Tiny clickable R1/R2/R3 badges that scroll to the proof card
 *   - Wrap offset slicing in try/catch calling onHighlightingStatus('failed') on error
 */

import React, { useCallback, useMemo } from 'react';
import type { Clause, Jurisdiction, RenderStatus, Verdict } from '../types';

interface ContractDocProps {
  text: string;
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  onHighlightingStatus: (s: RenderStatus) => void;
}

export const ContractDoc: React.FC<ContractDocProps> = ({
  text,
  verdict,
  jurisdiction,
  onHighlightingStatus,
}) => {
  // Build annotated nodes from contract text + verdict
  const { annotatedNodes, status } = useMemo(() => {
    if (!text) return { annotatedNodes: null, status: 'ok' };
    if (!verdict || verdict.conflicting_clause_ids.length === 0) {
      return { annotatedNodes: <>{text}</>, status: 'ok' };
    }

    const conflictSet = new Set(verdict.conflicting_clause_ids);

    try {
      type Span = { start: number; end: number; clauseId: string; isConflict: boolean };
      const spans: Span[] = [];

      // Find clause markers in text and map to verdict conflicts
      verdict.proof_traces.forEach((trace) => {
        trace.clause_ids.forEach((id) => {
          // Find clause header pattern like "1.", "2.", etc.
          const match = id.match(/^(R[1-6])/);
          if (!match) return;
          const clauseCode = match[1]; // R1, R2, etc.
          const clauseNum = clauseCode.replace('R', ''); // 1, 2, etc.

          // Search for "N." section header in the text
          const pattern = new RegExp(`\\b${clauseNum}\\.\\s`, 'g');
          let m: RegExpExecArray | null;
          while ((m = pattern.exec(text)) !== null) {
            const start = m.index;
            // Check if we already have a span nearby to avoid duplicates
            if (!spans.some((s) => Math.abs(s.start - start) < 5)) {
              spans.push({
                start,
                end: start + 2,
                clauseId: id,
                isConflict: conflictSet.has(id),
              });
            }
          }
        });
      });

      if (spans.length === 0) {
        return { annotatedNodes: <>{text}</>, status: 'failed' };
      }

      // Sort by position
      spans.sort((a, b) => a.start - b.start);

      // Build React nodes
      const nodes: React.ReactNode[] = [];
      let cursor = 0;
      spans.forEach((span, i) => {
        if (span.start > cursor) {
          nodes.push(<span key={`t${i}`}>{text.slice(cursor, span.start)}</span>);
        }
        nodes.push(
          <span
            key={`hl${i}`}
            className={span.isConflict ? 'hl-clause conflict' : 'hl-clause sat'}
            title={`Clause ${span.clauseId} — ${span.isConflict ? 'VIOLATION' : 'SATISFIED'}`}
          >
            {text.slice(span.start, span.end)}
            <span className={`clause-badge ${span.isConflict ? 'conflict' : 'sat'}`}>
              {span.clauseId}
            </span>
          </span>,
        );
        cursor = span.end;
      });
      if (cursor < text.length) {
        nodes.push(<span key="tail">{text.slice(cursor)}</span>);
      }

      return { annotatedNodes: <>{nodes}</>, status: 'ok' };
    } catch {
      return { annotatedNodes: <>{text}</>, status: 'failed' };
    }
  }, [text, verdict]);

  // Report render status after render (not during)
  React.useEffect(() => {
    onHighlightingStatus(status);
  }, [status, onHighlightingStatus]);

  // Click handler for clause badge to scroll to card
  const handleBadgeClick = useCallback((clauseId: string) => {
    const target = document.getElementById(`card-${clauseId}`);
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, []);

  return (
    <div className="pane pane-left">
      <div className="pane-header">
        <h2>Contract Doc</h2>
      </div>
      <div className="pane-scroll">
        <div className="pane-body">
          {text ? (
            <div
              className="contract-doc"
              onClick={(e) => {
                const badge = (e.target as HTMLElement).closest('.clause-badge');
                if (badge) {
                  const clauseId = badge.textContent;
                  if (clauseId) handleBadgeClick(clauseId);
                }
              }}
            >
              {annotatedNodes}
            </div>
          ) : (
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
              <div style={{ fontSize: '2rem', marginBottom: 12, opacity: .2 }}>📄</div>
              <p>No contract loaded.</p>
              <p style={{ fontSize: '.75rem', marginTop: 8 }}>
                Select a preset or upload a PDF/TXT file.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
