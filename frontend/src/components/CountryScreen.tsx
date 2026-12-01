/**
 * CountryScreen — Screen 1.
 * Mirrors IntroScreen hierarchy: brand label → tag → headline → subtitle →
 * three selectable jurisdiction cards → Continue button.
 */

import React from 'react';
import type { Jurisdiction } from '../types';

interface JurisdictionCard {
  value: Jurisdiction;
  flag: string;
  title: string;
  code: string;
  statutes: string;
}

const CARDS: JurisdictionCard[] = [
  {
    value: 'INDIA',
    flag: '🇮🇳',
    title: 'India',
    code: 'IN · INR ₹',
    statutes:
      'Model Tenancy Act 2021\nIndian Contract Act §74\nRBI Auto-Debit Circular 2016\nConsumer Protection Act 2019',
  },
  {
    value: 'US_CA',
    flag: '🇺🇸',
    title: 'United States (CA)',
    code: 'US · USD $',
    statutes:
      'CA Civil Code §1950.5\nFTC Negative Option Rule\nCA CLRA / UCL\nFTC Act §5',
  },
  {
    value: 'INTERNAL',
    flag: '⊢',
    title: 'Internal Logic Only',
    code: 'LOGIC ONLY',
    statutes:
      'Pure Z3 satisfiability\nNo country statutes applied\nMathematical constraints only',
  },
];

interface CountryScreenProps {
  selected: Jurisdiction;
  onSelect: (j: Jurisdiction) => void;
  onContinue: () => void;
}

export const CountryScreen: React.FC<CountryScreenProps> = ({
  selected,
  onSelect,
  onContinue,
}) => {
  return (
    <main className="country-screen">
      <div className="country-inner">

        {/* Brand label */}
        <div className="country-brand-label">ProofClause</div>

        {/* Monospace tag */}
        <div className="country-tag mono">[ STEP 01 / GOVERNING LAW ]</div>

        {/* Headline */}
        <h1 className="country-heading">Choose governing law</h1>

        {/* Subtitle */}
        <p className="country-subtitle">
          Select the jurisdiction whose statutes ProofClause will apply when
          checking your contract clauses.
        </p>

        {/* Jurisdiction cards */}
        <div className="country-cards">
          {CARDS.map((card) => (
            <div
              key={card.value}
              className={`country-card${selected === card.value ? ' selected' : ''}`}
              onClick={() => onSelect(card.value)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') onSelect(card.value);
              }}
              aria-pressed={selected === card.value}
            >
              {selected === card.value && (
                <div className="country-card-check" aria-hidden="true">✓</div>
              )}
              <div className="country-card-flag" aria-hidden="true">{card.flag}</div>
              <div className="country-card-title">{card.title}</div>
              <div className="country-card-code">{card.code}</div>
              <div className="country-card-statutes">
                {card.statutes.split('\n').map((line, i) => (
                  <div key={i}>{line}</div>
                ))}
              </div>
            </div>
          ))}
        </div>

        {/* Continue */}
        <div className="screen-nav">
          <button
            className="btn btn-primary intro-cta-btn"
            onClick={onContinue}
            disabled={!selected}
          >
            Continue to Contract →
          </button>
        </div>

      </div>
    </main>
  );
};
