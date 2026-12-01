/**
 * IntroScreen — Screen 0.
 * Minimal tag + bold headline + CTA + three horizontal preview cards.
 */

import React from 'react';

interface IntroScreenProps {
  onStart: () => void;
}

export const IntroScreen: React.FC<IntroScreenProps> = ({ onStart }) => {
  return (
    <main className="intro-screen">
      <div className="intro-tag mono">[ MATHEMATICAL CONTRACT VERIFICATION ]</div>

      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
        <h1 className="intro-headline">
          Don't guess if a contract is legal. Prove it.
        </h1>
        <p className="intro-subtitle">
          ProofClause runs formal Z3 proofs against real statutes — finding contradictions
          in under 50 ms, with no logins and no guesswork.
        </p>
      </div>

      <div className="intro-cta">
        <button className="btn btn-primary" onClick={onStart} style={{ padding: '14px 36px', fontSize: '0.8rem' }}>
          Start Verification →
        </button>
      </div>

      <div className="intro-preview">
        <div className="intro-preview-card">
          <div className="intro-preview-num">01 /</div>
          <div className="intro-preview-label">CHOOSE COUNTRY</div>
          <div className="intro-preview-desc">
            India · MTA 2021 &amp; RBI rules
            <br />
            US/CA · CivCode &amp; FTC rules
            <br />
            Internal logic only
          </div>
        </div>
        <div className="intro-preview-card">
          <div className="intro-preview-num">02 /</div>
          <div className="intro-preview-label">ADD CONTRACT</div>
          <div className="intro-preview-desc">
            Drop a PDF or paste text
            <br />
            Or pick an instant sample
            <br />
            Pre-loaded &amp; offline-safe
          </div>
        </div>
        <div className="intro-preview-card">
          <div className="intro-preview-num">03 /</div>
          <div className="intro-preview-label">PROVE &amp; EXPORT REDLINES</div>
          <div className="intro-preview-desc">
            Z3 verdict in &lt;50 ms
            <br />
            Live clause sliders
            <br />
            Export Markdown redlines
          </div>
        </div>
      </div>
    </main>
  );
};
