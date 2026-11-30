/**
 * CenterPane — Conflict Diagram (pure SVG) + Per-Clause Proof Cards.
 *
 * Layout:
 *   Top: compact SVG conflict diagram (clause nodes + statute nodes + edges).
 *   Bottom (scrollable): one proof card per clause, always visible.
 *
 * Graph status ('ok'|'failed') is reported via useEffect, never during render,
 * so it never triggers an infinite re-render loop (Req 11.5).
 */

import React, { useEffect, useRef, useState } from 'react';
import type { RenderStatus, Verdict } from '../types';

// ---- Clause metadata -------------------------------------------------------

interface ClauseMeta {
  typeCode: string;
  shortTitle: string;
  fullTitle: string;
}

const CLAUSE_META: ClauseMeta[] = [
  { typeCode: 'R1', shortTitle: 'Deposit',   fullTitle: 'Security Deposit' },
  { typeCode: 'R2', shortTitle: 'Late Fee',  fullTitle: 'Late Fee Cap' },
  { typeCode: 'R3', shortTitle: 'Notice',    fullTitle: 'Termination Notice' },
  { typeCode: 'R4', shortTitle: 'Renewal',   fullTitle: 'Auto-Renewal' },
  { typeCode: 'R5', shortTitle: 'Indemnity', fullTitle: 'Liability & Indemnity' },
  { typeCode: 'R6', shortTitle: 'Uptime',    fullTitle: 'SLA Uptime' },
];

function getClauseMeta(clauseId: string): ClauseMeta {
  const code = clauseId.match(/^(R[1-6])/)?.[1] ?? '';
  return (
    CLAUSE_META.find((m) => m.typeCode === code) ?? {
      typeCode: code,
      shortTitle: clauseId,
      fullTitle: clauseId,
    }
  );
}

// ---- Math comparison line --------------------------------------------------

function fmtAmt(raw: string): string {
  const n = parseFloat(raw.replace(/,/g, ''));
  if (isNaN(n)) return raw;
  return n.toLocaleString('en-IN', { maximumFractionDigits: 2 });
}

function MathLine({
  clauseId,
  explanation,
  currency,
}: {
  clauseId: string;
  explanation: string;
  currency: string;
}) {
  const sym = currency === 'USD' ? '$' : '₹';

  if (clauseId.startsWith('R1')) {
    // Match three currency amounts: contract, cap, excess
    const m = explanation.match(
      /[₹$]([\d,]+(?:\.\d+)?).+?[₹$]([\d,]+(?:\.\d+)?).+?[₹$]([\d,]+(?:\.\d+)?)/,
    );
    if (m) return (
      <div className="card-math">
        Contract:&nbsp;<span className="math-conflict">{sym}{fmtAmt(m[1])}</span>
        <span className="math-sep">|</span>
        Legal Cap:&nbsp;<span className="math-ok">{sym}{fmtAmt(m[2])}</span>
        <span className="math-sep">|</span>
        Excess:&nbsp;<span className="math-conflict">+{sym}{fmtAmt(m[3])}</span>
      </div>
    );
  }

  if (clauseId.startsWith('R2')) {
    // "₹166.67/day × 30 days = ₹5,000.10 exceeds … cap ₹5,000.00 (overcharge: ₹0.10)"
    const rate = explanation.match(/[₹$]([\d,.]+)\/day/)?.[1];
    const days = explanation.match(/×\s*([\d,]+(?:\.\d+)?)\s*days/)?.[1];
    const cap  = explanation.match(/cap\s+[₹$]([\d,.]+)/)?.[1];
    const over = explanation.match(/overcharge:\s*[₹$]([\d,.]+)/)?.[1];
    if (rate && days && cap) return (
      <div className="card-math">
        <span className="math-conflict">{sym}{fmtAmt(rate)}/day × {days} days</span>
        <span className="math-sep">|</span>
        Cap:&nbsp;<span className="math-ok">{sym}{fmtAmt(cap)}</span>
        {over && <><span className="math-sep">|</span>Over:&nbsp;<span className="math-conflict">+{sym}{fmtAmt(over)}</span></>}
      </div>
    );
  }

  if (clauseId.startsWith('R3')) {
    const m = explanation.match(/Party A:\s*(\d+)\s*days.*Party B:\s*(\d+)\s*days/);
    if (m) return (
      <div className="card-math">
        Party A:&nbsp;<span className="math-conflict">{m[1]} days</span>
        <span className="math-sep">≠</span>
        Party B:&nbsp;<span className="math-conflict">{m[2]} days</span>
        <span className="math-sep">|</span>
        <span className="math-ok">Must be equal</span>
      </div>
    );
  }

  if (clauseId.startsWith('R6')) {
    const nums = [...explanation.matchAll(/(\d+(?:\.\d+)?)\s*min/g)].map((x) => x[1]);
    if (nums.length >= 3) return (
      <div className="card-math">
        Excluded:&nbsp;<span className="math-conflict">{nums[0]} min</span>
        <span className="math-sep">|</span>
        Budget:&nbsp;<span className="math-ok">{nums[1]} min</span>
        <span className="math-sep">|</span>
        Over:&nbsp;<span className="math-conflict">+{nums[2]} min</span>
      </div>
    );
  }

  if (clauseId.startsWith('R5')) {
    const capM = explanation.match(/([\d,]+(?:\.\d+)?)/);
    return (
      <div className="card-math">
        <span className="math-conflict">Uncapped indemnity</span>
        <span className="math-sep">contradicts</span>
        {capM && <span className="math-ok">Liability cap {sym}{fmtAmt(capM[1])}</span>}
      </div>
    );
  }

  if (clauseId.startsWith('R4')) {
    return (
      <div className="card-math">
        <span className="math-conflict">Missing cancellation mechanism — FTC violation</span>
      </div>
    );
  }

  return null;
}

// ---- Pure SVG Conflict Diagram --------------------------------------------

const SVG_W = 440;
const SVG_H = 190;
const NODE_R = 24;

interface GraphNode {
  id: string;
  label: string;
  subLabel: string;
  x: number;
  y: number;
  isConflict: boolean;
  isStatute: boolean;
}

interface GraphEdge {
  from: string;
  to: string;
  isConflict: boolean;
}

function buildGraphData(verdict: Verdict): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const conflictSet = new Set(verdict.conflicting_clause_ids);
  const nodeMap = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];

  verdict.proof_traces.forEach((trace) => {
    trace.clause_ids.forEach((id) => {
      if (!nodeMap.has(id)) {
        const meta = getClauseMeta(id);
        nodeMap.set(id, {
          id,
          label: meta.typeCode,
          subLabel: meta.shortTitle,
          x: 0,
          y: 0,
          isConflict: conflictSet.has(id),
          isStatute: false,
        });
      }
    });

    if (trace.statute_id) {
      const sid = trace.statute_id;
      if (!nodeMap.has(sid)) {
        const short = sid.split('_').slice(-2).join('_');
        nodeMap.set(sid, {
          id: sid,
          label: short,
          subLabel: 'statute',
          x: 0,
          y: 0,
          isConflict: false,
          isStatute: true,
        });
      }
      trace.clause_ids.forEach((id) => {
        if (!edges.some((e) => e.from === sid && e.to === id)) {
          edges.push({ from: sid, to: id, isConflict: conflictSet.has(id) });
        }
      });
    }

    for (let i = 0; i < trace.clause_ids.length; i++) {
      for (let j = i + 1; j < trace.clause_ids.length; j++) {
        const a = trace.clause_ids[i];
        const b = trace.clause_ids[j];
        if (!edges.some((e) => (e.from === a && e.to === b) || (e.from === b && e.to === a))) {
          edges.push({ from: a, to: b, isConflict: conflictSet.has(a) && conflictSet.has(b) });
        }
      }
    }
  });

  // Layout: clause nodes in a row, statute nodes in a row below
  const clauseNodes = Array.from(nodeMap.values()).filter((n) => !n.isStatute);
  const statuteNodes = Array.from(nodeMap.values()).filter((n) => n.isStatute);
  const rowY = SVG_H / 2 - (statuteNodes.length > 0 ? 24 : 0);
  const cx = SVG_W / 2;

  clauseNodes.forEach((node, i) => {
    const count = clauseNodes.length;
    const spacing = count < 2 ? 0 : Math.min(90, (SVG_W - NODE_R * 2 - 20) / (count - 1));
    const totalWidth = spacing * (count - 1);
    node.x = cx - totalWidth / 2 + i * spacing;
    node.y = rowY;
  });

  statuteNodes.forEach((node, i) => {
    const count = statuteNodes.length;
    const spacing = count < 2 ? 0 : 100;
    const totalWidth = spacing * (count - 1);
    node.x = cx - totalWidth / 2 + i * spacing;
    node.y = rowY + 72;
  });

  return { nodes: Array.from(nodeMap.values()), edges };
}

// ConflictDiagram reports its render status via useEffect (never during render)
// to avoid the infinite loop: render → dispatch → re-render → repeat.
interface ConflictDiagramProps {
  verdict: Verdict;
  onStatus: (s: RenderStatus) => void;
}

const ConflictDiagram: React.FC<ConflictDiagramProps> = ({ verdict, onStatus }) => {
  const [hovered, setHovered] = useState<string | null>(null);
  const statusRef = useRef<RenderStatus>('ok');

  let nodes: GraphNode[] = [];
  let edges: GraphEdge[] = [];
  let buildError = false;

  try {
    const g = buildGraphData(verdict);
    nodes = g.nodes;
    edges = g.edges;
    statusRef.current = 'ok';
  } catch {
    statusRef.current = 'failed';
    buildError = true;
  }

  // Report status after render, not during — avoids dispatch-during-render loop.
  useEffect(() => {
    onStatus(statusRef.current);
  }, [verdict, onStatus]);

  if (buildError) {
    return (
      <div className="partial-warn" style={{ marginBottom: 8 }}>
        ⚠ Graph render error — proof cards still available below.
      </div>
    );
  }

  if (nodes.length === 0) return null;

  return (
    <div className="graph-wrap" style={{ marginBottom: 10 }}>
      <svg viewBox={`0 0 ${SVG_W} ${SVG_H}`} style={{ width: '100%', height: 'auto' }}>
        <defs>
          <filter id="glow-r" x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="3" result="b" />
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
          <filter id="glow-g" x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="2.5" result="b" />
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
          <marker id="arr-r" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
            <path d="M0,1 L0,6 L6,3.5z" fill="#f43f5e" opacity=".8"/>
          </marker>
          <marker id="arr-g" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
            <path d="M0,1 L0,6 L6,3.5z" fill="#10b981" opacity=".8"/>
          </marker>
        </defs>

        {/* Edges */}
        {edges.map((edge, i) => {
          const from = nodes.find((n) => n.id === edge.from);
          const to   = nodes.find((n) => n.id === edge.to);
          if (!from || !to) return null;
          const dx = to.x - from.x, dy = to.y - from.y;
          const len = Math.sqrt(dx * dx + dy * dy) || 1;
          const x1 = from.x + (dx / len) * (NODE_R + 1);
          const y1 = from.y + (dy / len) * (NODE_R + 1);
          const x2 = to.x   - (dx / len) * (NODE_R + 7);
          const y2 = to.y   - (dy / len) * (NODE_R + 7);

          return edge.isConflict ? (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2}
              stroke="#f43f5e" strokeWidth={1.5} strokeDasharray="6 3"
              markerEnd="url(#arr-r)" filter="url(#glow-r)" opacity={0.85}>
              <animate attributeName="stroke-opacity" values=".5;1;.5" dur="2s" repeatCount="indefinite"/>
            </line>
          ) : (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2}
              stroke="#10b981" strokeWidth={1.2}
              markerEnd="url(#arr-g)" filter="url(#glow-g)" opacity={0.65}/>
          );
        })}

        {/* Nodes */}
        {nodes.map((node) => {
          const isHovered = hovered === node.id;
          const fill   = node.isStatute ? 'rgba(56,189,248,.08)'
                       : node.isConflict ? 'rgba(244,63,94,.12)' : 'rgba(16,185,129,.10)';
          const stroke = node.isStatute ? '#38bdf8'
                       : node.isConflict ? '#f43f5e' : '#10b981';
          const filter = node.isConflict ? 'url(#glow-r)'
                       : node.isStatute ? undefined : 'url(#glow-g)';

          return (
            <g key={node.id}
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => setHovered(node.id)}
              onMouseLeave={() => setHovered(null)}
            >
              {(isHovered || node.isConflict) && (
                <circle cx={node.x} cy={node.y} r={NODE_R + 7}
                  fill="none" stroke={stroke} strokeWidth={1} opacity={.25} filter={filter}/>
              )}
              <circle cx={node.x} cy={node.y} r={NODE_R}
                fill={fill} stroke={stroke}
                strokeWidth={isHovered ? 2.2 : 1.5} filter={filter}/>
              <text x={node.x} y={node.y - 4}
                textAnchor="middle" dominantBaseline="central"
                fill={stroke} fontSize={node.isStatute ? 7 : 11}
                fontFamily="ui-monospace,monospace" fontWeight="700"
                style={{ userSelect: 'none', pointerEvents: 'none' }}>
                {node.label}
              </text>
              <text x={node.x} y={node.y + 10}
                textAnchor="middle"
                fill={node.isStatute ? '#38bdf8' : '#64748b'} fontSize={7}
                fontFamily="system-ui,sans-serif"
                style={{ userSelect: 'none', pointerEvents: 'none' }}>
                {node.subLabel.length > 10 ? node.subLabel.slice(0, 10) + '…' : node.subLabel}
              </text>
              {!node.isStatute && (
                <text x={node.x + NODE_R - 1} y={node.y - NODE_R + 1}
                  textAnchor="middle" dominantBaseline="central"
                  fill={node.isConflict ? '#f43f5e' : '#10b981'}
                  fontSize={9} fontWeight="700"
                  style={{ userSelect: 'none', pointerEvents: 'none' }}>
                  {node.isConflict ? '✗' : '✓'}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
};

// ---- Per-Clause Proof Cards ------------------------------------------------

const ProofCards: React.FC<{ verdict: Verdict }> = ({ verdict }) => {
  const conflictSet = new Set(verdict.conflicting_clause_ids);

  // Determine currency: USD when only R4/R5/R6 present without R1
  const allIds = verdict.proof_traces.flatMap((t) => t.clause_ids);
  const hasR1 = allIds.some((id) => id.startsWith('R1'));
  const currency = !hasR1 && allIds.some((id) => id.startsWith('R6') || id.startsWith('R4'))
    ? 'USD' : 'INR';

  if (verdict.proof_traces.length === 0) return null;

  return (
    <div className="clause-cards">
      {verdict.proof_traces.map((trace) =>
        trace.clause_ids.map((clauseId) => {
          const isConflict = conflictSet.has(clauseId);
          const meta = getClauseMeta(clauseId);

          return (
            <div key={clauseId} className={`clause-card ${isConflict ? 'card-conflict' : 'card-ok'}`}>
              <div className="card-top">
                <span className="card-title">{meta.fullTitle}</span>
                <span className={`status-pill ${isConflict ? 'conflict' : 'ok'}`}>
                  {isConflict ? 'CONFLICT' : 'PASS'}
                </span>
                {trace.statute_id && (
                  <span className="statute-pill">{trace.statute_id.replace(/_/g, ' ')}</span>
                )}
              </div>

              {trace.explanation && (
                <div className="card-explanation">{trace.explanation}</div>
              )}

              {isConflict && (
                <MathLine
                  clauseId={clauseId}
                  explanation={trace.explanation}
                  currency={currency}
                />
              )}
            </div>
          );
        }),
      )}
    </div>
  );
};

// ---- CenterPane ------------------------------------------------------------

interface CenterPaneProps {
  verdict: Verdict | null;
  loading: boolean;
  onGraphEdgesStatus: (s: RenderStatus) => void;
}

export const CenterPane: React.FC<CenterPaneProps> = ({ verdict, loading, onGraphEdgesStatus }) => {
  const isUnsat = verdict?.status === 'UNSAT';
  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;

  return (
    <div className="pane">
      <div className="pane-header">
        <h2>Proof Analysis</h2>
        {loading && <span className="spinner" />}
        {verdict && !loading && (
          <span style={{
            marginLeft: 'auto',
            fontFamily: 'var(--mono)', fontSize: '.68rem', fontWeight: 700,
            color: isUnsat ? 'var(--unsat)' : 'var(--sat)',
          }}>
            {isUnsat
              ? `${conflictCount} clause${conflictCount !== 1 ? 's' : ''} in conflict`
              : 'All constraints satisfied'}
          </span>
        )}
      </div>

      <div className="pane-scroll">
        <div className="pane-body">
          {!verdict && !loading && (
            <div className="empty-state">
              <div className="empty-icon">⬡</div>
              <p>Load a preset to see the conflict graph and proof traces.</p>
            </div>
          )}

          {loading && (
            <div className="empty-state">
              <span className="spinner" style={{ width: 22, height: 22 }} />
              <p>Running Z3 proof…</p>
            </div>
          )}

          {verdict && !loading && (
            <>
              <ConflictDiagram verdict={verdict} onStatus={onGraphEdgesStatus} />
              <ProofCards verdict={verdict} />
              {verdict.disclaimers.map((d, i) => (
                <div key={i} className="disclaimer" style={{ marginTop: 10 }}>{d}</div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
