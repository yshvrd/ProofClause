/**
 * RedlinesPanel — Persistent Required Redlines log.
 *
 * Shows every violation from baseline analyze, with resolved entries in
 * emerald and open entries in crimson. Never erases history when sliders move.
 *
 * [COPY REDLINES] — copies Markdown checklist to clipboard.
 * [EXPORT .MD]    — downloads proofclause-redlines.md.
 */

import React, { useCallback, useState } from 'react';
import type { Jurisdiction, RedlineEntry, Verdict } from '../types';

// ---- ASCII Sanitizer ----------------------------------------------------

function toAscii(str: string): string {
  if (!str) return str;
  return str
    // Smart quotes and dashes
    .replace(/—/g, '-')       // em-dash
    .replace(/–/g, '-')       // en-dash
    // Symbols
    .replace(/·/g, '|')       // middle dot
    .replace(/×/g, 'x')       // multiplication
    .replace(/§/g, 'Sec. ')   // section sign (with trailing space)
    .replace(/₹/g, 'INR ')    // rupee (with trailing space)
    // Checkmarks and symbols
    .replace(/✗/g, '[FAIL]')
    .replace(/✓/g, '[PASS]')
    // Comparison operators
    .replace(/≥/g, '>=')
    .replace(/≤/g, '<=')
    .replace(/≠/g, '!=')
    // Strip any remaining non-ASCII printable characters
    // Keep: tab (09), newline (0A), carriage return (0D), space-tilde (20-7E)
    .replace(/[^\x09\x0A\x0D\x20-\x7E]/g, '');
}

interface RedlinesPanelProps {
  entries: RedlineEntry[];
  verdict: Verdict | null;
  jurisdiction: Jurisdiction;
  contractName: string;
}

function formatMarkdown(
  entries: RedlineEntry[],
  verdict: Verdict | null,
  contractName: string,
  jurisdiction: Jurisdiction,
): string {
  const statusLine = verdict
    ? `Z3 Verdict: ${verdict.status}${verdict.session_id ? ` (session ${verdict.session_id})` : ''}`
    : 'Z3 Verdict: —';

  const lines = [
    `# ProofClause Redlines — ${contractName}`,
    `Generated: ${new Date().toISOString()}`,
    '',
    `Jurisdiction: ${jurisdiction}`,
    statusLine,
    '',
    '## Required Changes',
    '',
  ];

  if (entries.length === 0) {
    lines.push('_No violations found._');
  } else {
    entries.forEach((e) => {
      const checkbox = e.resolved ? '[x]' : '[ ]';
      const resolvedSuffix = e.resolved && e.resolved_value
        ? ` → ${e.resolved_value} [PASS]`
        : '';
      const statuteLabel = e.statute_id ? ` · ${e.statute_id}` : '';
      const baselineLabel = e.baseline_value ? ` (was: ${e.baseline_value})` : '';
      lines.push(
        `- ${checkbox} **[${e.clause_id}]**${statuteLabel}${baselineLabel}${resolvedSuffix}`,
        `  ${e.explanation}`,
        '',
      );
    });
  }

  return toAscii(lines.join('\n'));
}

export const RedlinesPanel: React.FC<RedlinesPanelProps> = ({
  entries,
  verdict,
  jurisdiction,
  contractName,
}) => {
  const [copyLabel, setCopyLabel] = useState('[COPY REDLINES]');

  const handleCopy = useCallback(async () => {
    const md = formatMarkdown(entries, verdict, contractName, jurisdiction);
    try {
      await navigator.clipboard.writeText(md);
      setCopyLabel('Copied ✓');
      setTimeout(() => setCopyLabel('[COPY REDLINES]'), 2000);
    } catch {
      setCopyLabel('Copy failed');
      setTimeout(() => setCopyLabel('[COPY REDLINES]'), 2000);
    }
  }, [entries, verdict, contractName, jurisdiction]);

  const handleExport = useCallback(() => {
    const md = formatMarkdown(entries, verdict, contractName, jurisdiction);
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'proofclause-redlines.md';
    a.click();
    URL.revokeObjectURL(url);
  }, [entries, verdict, contractName, jurisdiction]);

  return (
    <div className="redlines-panel" aria-label="Required Redlines Log">
      <div className="redlines-header">
        <div className="redlines-title">Required Redlines</div>
        <div className="redlines-actions">
          <button className="btn btn-sm" onClick={handleCopy}>
            {copyLabel}
          </button>
          <button className="btn btn-sm" onClick={handleExport}>
            [EXPORT .MD]
          </button>
        </div>
      </div>

      <div className="redlines-entries">
        {entries.length === 0 ? (
          <div
            style={{
              padding: '20px 18px',
              fontFamily: 'var(--mono)',
              fontSize: '0.65rem',
              color: 'var(--tx-muted)',
            }}
          >
            No violations detected — all clauses verified.
          </div>
        ) : (
          entries.map((entry) => {
            const isResolved = entry.resolved;
            return (
              <div key={entry.id} className="redline-entry">
                <div className="redline-entry-header">
                  <span className={`redline-icon ${isResolved ? 'resolved' : 'open'}`}>
                    {isResolved ? '✓' : '✗'}
                  </span>
                  <span className="redline-clause-id">{entry.clause_id}</span>
                  {entry.statute_id && (
                    <span className="redline-statute">{entry.statute_id}</span>
                  )}
                </div>
                <div className={`redline-text ${isResolved ? 'resolved' : 'open'}`}>
                  {isResolved ? (
                    <>
                      {entry.baseline_value && entry.resolved_value
                        ? `${entry.clause_id}: ${entry.baseline_value} → ${entry.resolved_value} — Satisfies ${entry.statute_id ?? 'constraint'}`
                        : entry.explanation}
                    </>
                  ) : (
                    <>
                      {entry.baseline_value
                        ? `${entry.clause_id}: ${entry.baseline_value} — ${entry.explanation}`
                        : entry.explanation}
                    </>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
