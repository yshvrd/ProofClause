/**
 * App.tsx — ProofClause root component.
 *
 * Layout:
 *   TopBar  — wordmark + Z3 timing badge + verdict badge + preset pills + jurisdiction switch
 *   Workspace — 2-column grid (ContractDoc 48% | ProofPanel 52%)
 *   UploadModal — for PDF/TXT upload or text paste
 */

import React, { useState } from 'react';
import { ContractDoc } from './components/ContractDoc';
import { ProofPanel } from './components/ProofPanel';
import { UploadModal } from './components/UploadModal';
import { useAnalysis } from './hooks/useAnalysis';

// ---- TopBar -------------------------------------------------------------

interface TopBarProps {
  status: 'SAT' | 'UNSAT' | null;
  conflictCount: number;
  analyzeMs: number | null;
  simulateMs: number | null;
  loading: boolean;
  jurisdiction: string;
  presets: any[];
  activePresetId: string | null;
  onJurisdictionChange: (j: string) => void;
  onOpenUpload: () => void;
  onLoadPreset: (presetId: string) => void;
}

const TopBar: React.FC<TopBarProps> = ({
  status, conflictCount, analyzeMs, simulateMs, loading,
  jurisdiction, presets, activePresetId, onJurisdictionChange, onOpenUpload,
  onLoadPreset,
}) => {
  // Show simulate time when available; fall back to analyze time
  const ms = simulateMs ?? analyzeMs;
  const msLabel = simulateMs != null ? 'Z3 simulate' : 'Z3 analyze';

  const JURISDICTIONS = ['INDIA', 'US_CA', 'INTERNAL'];

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="topbar-name">ProofClause</div>
        <div className="topbar-sub">Formal Contract Verifier (Z3)</div>
      </div>

      <div className="preset-pills">
        {presets.map((p) => (
          <button
            key={p.id}
            className={`preset-pill ${activePresetId === p.id ? 'active' : ''}`}
            onClick={() => onLoadPreset(p.id)}
          >
            {p.name}
          </button>
        ))}
        <button
          className="preset-pill"
          onClick={onOpenUpload}
          style={{ borderColor: 'var(--tx-dim)', color: 'var(--tx-dim)' }}
        >
          + Upload
        </button>
      </div>

      <div className="juri-switch">
        {JURISDICTIONS.map((j) => (
          <button
            key={j}
            className={`juri-btn ${jurisdiction === j ? 'active' : ''}`}
            onClick={() => onJurisdictionChange(j)}
          >
            {j === 'INDIA' ? 'India' : j === 'US_CA' ? 'US / CA' : 'Internal'}
          </button>
        ))}
      </div>

      {loading && (
        <div className="timing-badge">
          <span className="spinner" />
          solving…
        </div>
      )}

      {ms != null && !loading && (
        <div className="timing-badge">
          <span>{msLabel}:</span>
          <span className="t-sep">|</span>
          <span className="t-val">{ms} ms</span>
        </div>
      )}

      {status === 'UNSAT' && (
        <div className="verdict-badge unsat">
          <div className="verdict-dot" />
          {conflictCount} VIOLATION{conflictCount !== 1 ? 'S' : ''} · UNSAT
        </div>
      )}
      {status === 'SAT' && (
        <div className="verdict-badge sat">
          <div className="verdict-dot" />
          SATISFIED · SAT
        </div>
      )}
      {status === null && !loading && (
        <div className="verdict-badge idle">
          <div className="verdict-dot" />
          IDLE
        </div>
      )}
    </header>
  );
};

// ---- App ----------------------------------------------------------------

const App: React.FC = () => {
  const {
    state,
    loadPreset,
    setJurisdiction,
    setSourceText,
    analyzeText,
    slideAndSimulate,
    resetSliders,
    setHighlighting,
  } = useAnalysis();

  const {
    verdict, presetId, jurisdiction, sliders, sourceText,
    presets, loading, error, analyzeMs, simulateMs,
    highlighting,
  } = state;

  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;
  const [uploadModalOpen, setUploadModalOpen] = useState(false);

  const handleJurisdictionChange = (j: string) => {
    setJurisdiction(j as any);
  };

  const handleUploadExtracted = (text: string, j: string) => {
    setSourceText(text);
    setJurisdiction(j as any);
    analyzeText();
  };

  return (
    <>
      <TopBar
        status={verdict?.status ?? null}
        conflictCount={conflictCount}
        analyzeMs={analyzeMs}
        simulateMs={simulateMs}
        loading={loading}
        jurisdiction={jurisdiction}
        presets={presets}
        activePresetId={presetId}
        onJurisdictionChange={handleJurisdictionChange}
        onOpenUpload={() => setUploadModalOpen(true)}
        onLoadPreset={loadPreset}
      />

      {error && !loading && (
        <div className="error-banner" style={{ margin: '0', borderRadius: 0 }}>
          {error}
        </div>
      )}

      <div className="workspace">
        <ContractDoc
          text={sourceText}
          verdict={verdict}
          jurisdiction={jurisdiction}
          onHighlightingStatus={setHighlighting}
        />

        <ProofPanel
          verdict={verdict}
          jurisdiction={jurisdiction}
          sliders={sliders}
          onSlide={slideAndSimulate}
          onReset={resetSliders}
        />
      </div>

      <UploadModal
        isOpen={uploadModalOpen}
        onClose={() => setUploadModalOpen(false)}
        onExtracted={handleUploadExtracted}
        onPasted={(text, j) => {
          setSourceText(text);
          setJurisdiction(j);
          analyzeText();
        }}
        defaultJurisdiction={jurisdiction}
      />
    </>
  );
};

export default App;
