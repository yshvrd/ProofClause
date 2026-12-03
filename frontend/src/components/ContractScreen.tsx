/**
 * ContractScreen — Screen 2.
 *
 * Mirrors the Intro / Country hierarchy:
 *   brand label → tag → heading → subtitle → jurisdiction back-pill →
 *   two-box grid (custom contract | instant presets) → Run Formal Proof CTA
 */

import React, { useCallback, useMemo, useRef, useState } from 'react';
import { extractPdf } from '../api/client';
import type { ClauseType, Jurisdiction, PresetSummary } from '../types';

const CLAUSE_TAG_LABELS: Record<ClauseType, string> = {
  R1: 'Security Deposit',
  R2: 'Late Fee Cap',
  R3: 'Termination Notice',
  R4: 'Auto-Renewal',
  R5: 'Liability Cap',
  R6: 'Uptime SLA',
};

function presetTags(preset: PresetSummary): string[] {
  const seen = new Set<string>();
  const tags: string[] = [];
  for (const clause of preset.clauses) {
    const label = CLAUSE_TAG_LABELS[clause.type];
    if (label && !seen.has(label)) {
      seen.add(label);
      tags.push(label);
    }
  }
  return tags;
}

function juriLabel(j: Jurisdiction): string {
  if (j === 'INDIA') return 'India · INR ₹';
  if (j === 'US_CA') return 'US/CA · USD $';
  return 'Internal Logic';
}

function currencyLabel(p: PresetSummary): string {
  if (p.jurisdiction === 'INDIA') return 'IN · INR ₹';
  if (p.jurisdiction === 'US_CA') return 'US · USD $';
  return 'LOGIC ONLY';
}

interface ContractScreenProps {
  jurisdiction: Jurisdiction;
  presets: PresetSummary[];
  sourceText: string;
  loading: boolean;
  extracting?: boolean;
  onChangeText: (t: string) => void;
  onSelectPreset: (presetId: string) => void;
  onRunProof: () => void;
  onBackToCountry: () => void;
  selectedPresetId: string | null;
  error: string | null;
  onExtractingChange?: (extracting: boolean) => void;
  onPdfSelect?: (file: File | null) => void;
}

export const ContractScreen: React.FC<ContractScreenProps> = ({
  jurisdiction,
  presets,
  sourceText,
  loading,
  onChangeText,
  onSelectPreset,
  onRunProof,
  onBackToCountry,
  selectedPresetId,
  error,
  onExtractingChange,
  onPdfSelect,
}) => {
  const [dragOver, setDragOver] = useState(false);
  const [extractingLocal, setExtractingLocal] = useState(false);
  const [extractError, setExtractError] = useState<string | null>(null);
  const [fileBadge, setFileBadge] = useState<{ name: string; pages: number } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const filteredPresets = useMemo(
    () => presets.filter((p) => p.jurisdiction === jurisdiction),
    [presets, jurisdiction],
  );

  const handleFile = useCallback(async (file: File) => {
    setExtractError(null);
    setExtractingLocal(true);
    onExtractingChange?.(true);
    setFileBadge(null);
    try {
      const result = await extractPdf(file);
      onChangeText(result.text);
      setFileBadge({ name: result.filename, pages: result.pages });
      onPdfSelect?.(file);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to extract file';
      setExtractError(msg);
      onPdfSelect?.(null);
    } finally {
      setExtractingLocal(false);
      onExtractingChange?.(false);
    }
  }, [onChangeText, onExtractingChange, onPdfSelect]);

  const handleDrop = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files[0];
    if (file) handleFile(file);
  }, [handleFile]);

  const handleBrowse = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) handleFile(file);
  }, [handleFile]);

  const canRunProof = !loading && (sourceText.trim().length > 0 || selectedPresetId != null);

  return (
    <main className="contract-screen">
      <div className="contract-inner">

        {/* Brand label */}
        <div className="contract-brand-label">ProofClause</div>

        {/* Monospace tag */}
        <div className="contract-tag mono">[ STEP 02 / ADD CONTRACT ]</div>

        {/* Heading */}
        <h1 className="contract-heading">Add a contract to verify</h1>

        {/* Subtitle */}
        <p className="contract-subtitle">
          Drop a PDF, paste text, or pick an instant sample contract to run a
          formal Z3 proof against.
        </p>

        {/* Jurisdiction back-pill */}
        <div className="contract-juri-back">
          <div
            className="pill pill-toggle"
            onClick={onBackToCountry}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => { if (e.key === 'Enter') onBackToCountry(); }}
            title="Click to change jurisdiction"
          >
            ← {juriLabel(jurisdiction)}
          </div>
        </div>

        {/* Two-box grid */}
        <div className="contract-screen-grid">

          {/* Left box — Custom contract */}
          <div className="contract-box">
            <div className="contract-box-title">Custom Contract</div>

            <div
              className={`dropzone${dragOver ? ' drag-over' : ''}`}
              onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current?.click()}
            >
              <div className="dropzone-label">
                {extractingLocal ? 'Extracting…' : '↓ Drop .pdf / .txt here'}
              </div>
              <div className="dropzone-sub">or click to browse</div>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.txt"
                className="visually-hidden"
                onChange={handleBrowse}
              />
            </div>

            {fileBadge && (
              <div className="file-badge">
                <span>📄</span>
                <span className="file-badge-name">{fileBadge.name}</span>
                <span className="text-mono text-dim" style={{ fontSize: '0.65rem' }}>
                  {fileBadge.pages} page{fileBadge.pages !== 1 ? 's' : ''}
                </span>
              </div>
            )}

            {extractError && (
              <div className="inline-error">{extractError}</div>
            )}

            <textarea
              className="contract-textarea"
              placeholder="…or paste contract text here"
              value={sourceText}
              onChange={(e) => {
                onChangeText(e.target.value);
                if (fileBadge) {
                  setFileBadge(null);
                  onPdfSelect?.(null);
                }
              }}
              rows={10}
              spellCheck={false}
            />
          </div>

          {/* Right box — Instant sample contracts */}
          <div className="contract-box">
            <div className="contract-box-title">Instant Sample Contracts</div>

            {presets.length === 0 ? (
              <div style={{ color: 'var(--tx-dim)', fontSize: '0.8rem', fontFamily: 'var(--mono)', padding: '12px 0' }}>
                Loading presets…
              </div>
            ) : (
              <div className="preset-list">
                {filteredPresets.map((preset) => (
                  <div
                    key={preset.id}
                    className={`preset-item${selectedPresetId === preset.id ? ' selected' : ''}`}
                    onClick={() => onSelectPreset(preset.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') onSelectPreset(preset.id); }}
                    aria-pressed={selectedPresetId === preset.id}
                  >
                    <div className="preset-item-header">
                      <div className="preset-item-name">{preset.name}</div>
                      {selectedPresetId === preset.id && (
                        <div className="preset-check" aria-hidden="true">✓</div>
                      )}
                    </div>
                    <div className="preset-item-meta">{currencyLabel(preset)}</div>
                    <div className="preset-item-tags">
                      {presetTags(preset).map((tag) => (
                        <span key={tag} className="preset-tag">{tag}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

        </div>

        {/* API error */}
        {error && (
          <div className="inline-error" style={{ maxWidth: 980, width: '100%', marginTop: '1rem' }}>
            {error}
          </div>
        )}

        {/* Run proof CTA */}
        <div className="contract-screen-nav">
          {(loading || extractingLocal) && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div
                className="spinner"
                style={{
                  width: '16px',
                  height: '16px',
                  border: '2px solid var(--tx-muted)',
                  borderTopColor: 'var(--tx-primary)',
                  borderRadius: '50%',
                  animation: 'spin 0.6s linear infinite',
                }}
                aria-hidden="true"
              />
              <span
                className="text-mono text-dim"
                style={{
                  fontSize: '0.8rem',
                  animation: loading || extractingLocal ? 'pulse 1.5s ease-in-out infinite' : 'none',
                }}
              >
                {extractingLocal ? 'Extracting clauses…' : 'Extracting clauses & running Z3 formal proof…'}
              </span>
            </div>
          )}
          <button
            className="btn btn-primary intro-cta-btn"
            onClick={onRunProof}
            disabled={!canRunProof || loading || extractingLocal}
          >
            {loading || extractingLocal ? '…' : 'Run Formal Proof →'}
          </button>
        </div>

      </div>
    </main>
  );
};
