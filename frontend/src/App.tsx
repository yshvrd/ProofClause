/**
 * App.tsx — ProofClause root component.
 *
 * Layout:
 *   TopBar  — wordmark + Z3 timing badge + verdict badge
 *   Workspace — 3-pane grid (LeftPane | CenterPane | RightPane)
 */

import React from 'react';
import { CenterPane } from './components/CenterPane';
import { LeftPane } from './components/LeftPane';
import { RightPane } from './components/RightPane';
import { useAnalysis } from './hooks/useAnalysis';

// ---- TopBar -------------------------------------------------------------

interface TopBarProps {
  status: 'SAT' | 'UNSAT' | null;
  conflictCount: number;
  analyzeMs: number | null;
  simulateMs: number | null;
  loading: boolean;
}

const TopBar: React.FC<TopBarProps> = ({
  status, conflictCount, analyzeMs, simulateMs, loading,
}) => {
  // Show simulate time when available; fall back to analyze time
  const ms = simulateMs ?? analyzeMs;
  const msLabel = simulateMs != null ? 'Z3 simulate' : 'Z3 analyze';

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="topbar-name">ProofClause</div>
        <div className="topbar-sub">Formal Contract Verifier (Z3)</div>
      </div>

      <div className="topbar-gap" />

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
          {conflictCount} CONFLICT{conflictCount !== 1 ? 'S' : ''} · UNSAT
        </div>
      )}
      {status === 'SAT' && (
        <div className="verdict-badge sat">
          <div className="verdict-dot" />
          VERIFIED · SAT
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

// ---- PartialRenderWarning -----------------------------------------------

const PartialRenderWarning: React.FC<{
  highlighting: 'ok' | 'failed';
  graphEdges: 'ok' | 'failed';
}> = ({ highlighting, graphEdges }) => {
  if (highlighting === 'ok' && graphEdges === 'ok') return null;
  if (highlighting === 'failed' && graphEdges === 'failed') return null; // full failure handled elsewhere

  const failedPart = highlighting === 'failed' ? 'clause highlighting' : 'conflict graph';
  const okPart = highlighting === 'ok' ? 'clause highlighting' : 'conflict graph';
  return (
    <div className="partial-warn" style={{ padding: '5px 18px', borderRadius: 0, borderLeft: 'none', borderRight: 'none' }}>
      ⚠&nbsp;
      <span>
        {`${failedPart.charAt(0).toUpperCase() + failedPart.slice(1)} unavailable — ${okPart} rendered successfully.`}
      </span>
    </div>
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
    setGraphEdges,
  } = useAnalysis();

  const {
    verdict, presetId, jurisdiction, sliders, sourceText,
    presets, loading, error, analyzeMs, simulateMs,
    highlighting, graphEdges,
  } = state;

  const conflictCount = verdict?.conflicting_clause_ids.length ?? 0;
  const bothFailed = highlighting === 'failed' && graphEdges === 'failed';

  return (
    <>
      <TopBar
        status={verdict?.status ?? null}
        conflictCount={conflictCount}
        analyzeMs={analyzeMs}
        simulateMs={simulateMs}
        loading={loading}
      />

      <PartialRenderWarning highlighting={highlighting} graphEdges={graphEdges} />

      {error && !loading && (
        <div className="error-banner" style={{ margin: '0', borderRadius: 0, borderLeft: 'none', borderRight: 'none' }}>
          {error}
        </div>
      )}

      {bothFailed && verdict && (
        <div className="error-banner" style={{ margin: '0', borderRadius: 0 }}>
          Graph and highlighting unavailable. Verdict: {verdict.status}
          {verdict.conflicting_clause_ids.length > 0 && ` — conflicts: ${verdict.conflicting_clause_ids.join(', ')}`}
        </div>
      )}

      <div className="workspace">
        <LeftPane
          presets={presets}
          activePresetId={presetId}
          jurisdiction={jurisdiction}
          sourceText={sourceText}
          verdict={verdict}
          loading={loading}
          onLoadPreset={loadPreset}
          onSetJurisdiction={setJurisdiction}
          onSetSourceText={setSourceText}
          onAnalyzeText={analyzeText}
          onHighlightingStatus={setHighlighting}
        />

        <CenterPane
          verdict={verdict}
          loading={loading}
          onGraphEdgesStatus={setGraphEdges}
        />

        <RightPane
          verdict={verdict}
          sliders={sliders}
          simulateMs={simulateMs}
          loading={loading}
          onSlide={slideAndSimulate}
          onReset={resetSliders}
        />
      </div>
    </>
  );
};

export default App;
