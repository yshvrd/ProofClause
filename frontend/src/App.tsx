/**
 * App.tsx — ProofClause root component.
 *
 * Renders:
 *   TopBar (56px, white, 2px solid #09090B bottom border)
 *   Screen 0 — IntroScreen
 *   Screen 1 — CountryScreen
 *   Screen 2 — ContractScreen
 *   Screen 3 — VerdictScreen
 */

import React, { useEffect, useState } from 'react';
import { flushSync } from 'react-dom';
import { ContractScreen } from './components/ContractScreen';
import { CountryScreen } from './components/CountryScreen';
import { IntroScreen } from './components/IntroScreen';
import { VerdictScreen } from './components/VerdictScreen';
import { useAnalysis } from './hooks/useAnalysis';
import type { Jurisdiction } from './types';

// ---- Dark mode toggle ---------------------------------------------------

type ViewTransitionDoc = Document & {
  startViewTransition?: (cb: () => void) => { ready: Promise<void> };
};

function useDarkMode(): [boolean, (e?: React.MouseEvent<HTMLButtonElement>) => void] {
  const [dark, setDark] = useState(() => {
    try {
      return localStorage.getItem('pc-dark') === '1';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    try {
      localStorage.setItem('pc-dark', dark ? '1' : '0');
    } catch { /* ignore */ }
  }, [dark]);

  const toggle = (e?: React.MouseEvent<HTMLButtonElement>) => {
    const next = !dark;
    const apply = () => {
      document.documentElement.classList.toggle('dark', next);
      try {
        localStorage.setItem('pc-dark', next ? '1' : '0');
      } catch { /* ignore */ }
      flushSync(() => setDark(next));
    };

    const doc = document as ViewTransitionDoc;
    if (
      !doc.startViewTransition ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      apply();
      return;
    }

    const rect = e?.currentTarget.getBoundingClientRect();
    const x = rect ? rect.left + rect.width / 2 : window.innerWidth;
    const y = rect ? rect.top + rect.height / 2 : 0;
    const maxRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y),
    );

    const transition = doc.startViewTransition(apply);
    transition.ready
      .then(() => {
        document.documentElement.animate(
          {
            clipPath: [
              `circle(0px at ${x}px ${y}px)`,
              `circle(${maxRadius}px at ${x}px ${y}px)`,
            ],
          },
          {
            duration: 700,
            easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
            pseudoElement: '::view-transition-new(root)',
          },
        );
      })
      .catch(() => { /* ignore interrupted transition */ });
  };

  return [dark, toggle];
}

// ---- TopBar -------------------------------------------------------------

const STEP_LABELS = ['01 Country', '02 Contract', '03 Verdict'];

interface TopBarProps {
  screen: 0 | 1 | 2 | 3;
  dark: boolean;
  onToggleDark: (e: React.MouseEvent<HTMLButtonElement>) => void;
  onHome: () => void;
  analyzeMs: number | null;
  simulateMs: number | null;
  loading: boolean;
  onNewCheck: () => void;
}

const TopBar: React.FC<TopBarProps> = ({
  screen, dark, onToggleDark, onHome, analyzeMs, simulateMs, loading, onNewCheck,
}) => {
  const ms = simulateMs ?? analyzeMs;
  const msLabel = simulateMs != null ? 'Z3 sim' : 'Z3';

  return (
    <header className="topbar">
      {/* Brand */}
      <div className="topbar-brand" onClick={onHome} role="button" tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter') onHome(); }}
        aria-label="ProofClause home"
      >
        <div className="topbar-icon" aria-hidden="true" />
        <span className="topbar-name">ProofClause</span>
      </div>

      {/* Breadcrumb — only on screens 1-3 */}
      {screen >= 1 && screen <= 3 && (
        <nav className="topbar-breadcrumb" aria-label="Steps">
          {STEP_LABELS.map((label, i) => {
            const stepScreen = (i + 1) as 1 | 2 | 3;
            const isActive = screen === stepScreen;
            return (
              <React.Fragment key={label}>
                {i > 0 && <span className="breadcrumb-sep" aria-hidden="true">→</span>}
                <span className={`breadcrumb-step${isActive ? ' active' : ''}`}>
                  {label}
                </span>
              </React.Fragment>
            );
          })}
        </nav>
      )}

      {/* Right side */}
      <div className="topbar-right">
        {/* Z3 timing pill */}
        {ms != null && !loading && (
          <span className="pill pill-z3" title="Z3 round-trip time">
            [{msLabel} · {ms} ms]
          </span>
        )}
        {loading && (
          <span className="pill pill-z3">
            [solving…]
          </span>
        )}

        {/* [+ NEW CHECK] on screen 3 */}
        {screen === 3 && (
          <button
            className="pill pill-new"
            onClick={onNewCheck}
            title="Start a new check"
          >
            [+ NEW CHECK]
          </button>
        )}

        {/* [DARK] / [LIGHT] toggle */}
        <button
          className="pill pill-toggle"
          onClick={onToggleDark}
          aria-label="Toggle dark mode"
        >
          {dark ? '[LIGHT]' : '[DARK]'}
        </button>
      </div>
    </header>
  );
};

// ---- App ----------------------------------------------------------------

const App: React.FC = () => {
  const {
    state,
    setScreen,
    loadPreset,
    setJurisdiction,
    setSourceText,
    analyzeText,
    slideAndSimulate,
    resetSliders,
    setHighlighting,
    setPdfFile,
  } = useAnalysis();

  const {
    screen,
    verdict,
    presetId,
    jurisdiction,
    sliders,
    sourceText,
    presets,
    loading,
    error,
    analyzeMs,
    simulateMs,
    redlines,
    baselineClauses,
    pdfFile,
  } = state;

  const [dark, toggleDark] = useDarkMode();
  const [extracting, setExtracting] = useState(false);
  const [pendingPresetId, setPendingPresetId] = useState<string | null>(null);

  // Derive preset name for display
  const presetName =
    presets.find((p) => p.id === presetId)?.name ?? (sourceText ? 'Custom Contract' : '');

  // ---- Screen 2 handlers ----------------------------------------------

  const handleChangeText = (t: string) => {
    if (pendingPresetId) setPendingPresetId(null);
    setSourceText(t);
  };

  const handleSelectPreset = (pid: string) => {
    setPendingPresetId(pid);
    setSourceText('');
    setPdfFile(null);
  };

  const handleRunProof = async () => {
    if (pendingPresetId) {
      await loadPreset(pendingPresetId);
      setScreen(3);
      return;
    }
    if (sourceText.trim()) {
      await analyzeText();
      setScreen(3);
    }
  };

  const handleJurisdictionChange = (j: Jurisdiction) => {
    setPendingPresetId(null);
    setJurisdiction(j);
  };

  // ---- New check: return to Screen 1 ----------------------------------
  const handleNewCheck = () => {
    setPendingPresetId(null);
    setSourceText('');
    setPdfFile(null);
    setScreen(1);
  };

  return (
    <>
      <TopBar
        screen={screen}
        dark={dark}
        onToggleDark={toggleDark}
        onHome={() => setScreen(0)}
        analyzeMs={analyzeMs}
        simulateMs={simulateMs}
        loading={loading}
        onNewCheck={handleNewCheck}
      />

      {error && !loading && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      {screen === 0 && (
        <IntroScreen onStart={() => setScreen(1)} />
      )}

      {screen === 1 && (
        <CountryScreen
          selected={jurisdiction}
          onSelect={(j) => setJurisdiction(j)}
          onContinue={() => setScreen(2)}
        />
      )}

      {screen === 2 && (
        <ContractScreen
          jurisdiction={jurisdiction}
          presets={presets}
          sourceText={sourceText}
          loading={loading}
          extracting={extracting}
          onChangeText={handleChangeText}
          onSelectPreset={handleSelectPreset}
          onRunProof={handleRunProof}
          onBackToCountry={() => {
            setPendingPresetId(null);
            setScreen(1);
          }}
          selectedPresetId={pendingPresetId}
          error={error}
          onExtractingChange={setExtracting}
          onPdfSelect={setPdfFile}
        />
      )}

      {screen === 3 && (
        <VerdictScreen
          verdict={verdict}
          jurisdiction={jurisdiction}
          sourceText={sourceText}
          pdfFile={pdfFile}
          presetName={presetName}
          sliders={sliders}
          baselineClauses={baselineClauses}
          redlines={redlines}
          loading={loading}
          analyzeMs={analyzeMs}
          simulateMs={simulateMs}
          onSlide={slideAndSimulate}
          onReset={resetSliders}
          onJurisdictionChange={handleJurisdictionChange}
          onHighlightingStatus={setHighlighting}
        />
      )}
    </>
  );
};

export default App;
