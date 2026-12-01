"""Cached preset contracts for ProofClause.

Three realistic preset contracts that resolve deterministically from cached
extracted JSON with zero LLM calls. Each preset includes:
- id: unique identifier for /api/presets and preset_id selection
- name: human-readable title
- jurisdiction: active statutory overlay (INDIA, US_CA, or INTERNAL)
- currency: ISO 4217 currency code for UI display
- text: full plain-English contract text for highlighting in UI
- clauses: pre-validated typed JSON matching R1–R6 schemas

The text field contains realistic prose that includes verbatim quotes of
the clause fields. The clauses are extracted via exact quote_span
calculation (text.index(exact_quote)) so character offsets are guaranteed
100% accurate for frontend highlighting.

All three presets are designed to produce UNSAT verdicts with conflicting
clause IDs and proof traces.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .models import (
    Clause,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
)


# ------------------------------------------------------------------
# Quote span helper
# ------------------------------------------------------------------


def _span(text: str, needle: str) -> tuple[int, int]:
    """Find exact full-sentence/clause substring and return (start, end) indices.

    Raises ValueError if needle is not found or if it slices mid-word.
    """
    start = text.find(needle)
    if start == -1:
        raise ValueError(f"quote needle not found in text: {needle!r}")

    end = start + len(needle)

    # Validate: must not slice mid-word at boundaries
    # Check character before start (if any)
    if start > 0:
        prev_char = text[start - 1]
        if prev_char.isalnum():
            raise ValueError(
                f"quote {needle!r} starts mid-word at position {start-1}: {text[max(0, start-10):start+10]!r}"
            )

    # Check character at end (if any)
    if end < len(text):
        next_char = text[end]
        if next_char.isalnum():
            raise ValueError(
                f"quote {needle!r} ends mid-word at position {end}: {text[end:min(len(text), end+10)]!r}"
            )

    return (start, end)


# ------------------------------------------------------------------
# Preset 1: Indian Residential Lease
# ------------------------------------------------------------------
# Jurisdiction: INDIA
# Clauses: R1 (deposit exceeds 2× monthly rent), R3 (asymmetric notice), R2 (late fee cap)
# Expected: UNSAT with 3 conflicting clause IDs

INDIAN_RESIDENTIAL_LEASE_TEXT = """
INDIAN RESIDENTIAL TENANCY AGREEMENT

1. SECURITY DEPOSIT
The Tenant shall pay a security deposit of Rupees Six Hundred Thousand only
(₹600,000), being three times the monthly rent of Rupees Two Hundred Thousand
(₹200,000), to be held by the Landlord as security for performance of tenant
obligations under this Agreement.

2. LATE FEES
Tenant shall pay a late fee of Rupees Five Thousand (₹5,000) per month for
each day the rent payment is delayed beyond the fifth (5th) day of the month.
The late fee shall accrue at the rate of Rupees One Hundred Sixty-Six and
Sixty-Six Hundredths (₹166.67) per day until paid.

3. TERMINATION NOTICE
Either party may terminate this Agreement upon sixty (60) days' written notice.
The Tenant must provide sixty (60) days' notice, while the Landlord shall
provide only fifteen (15) days' notice. Both parties agree to mutual
termination rights under this Agreement.
"""

INDIAN_RESIDENTIAL_LEASE_CLAUSES: list[Clause] = [
    R1Clause(
        clause_id="R1-lease-deposit",
        monthly_rent=Decimal("200000"),
        deposit_amount=Decimal("600000"),
        multiplier=Decimal("3"),
        residential=True,
        quote_span=_span(INDIAN_RESIDENTIAL_LEASE_TEXT, "Rupees Six Hundred Thousand only\n(₹600,000)"),
    ),
    R2Clause(
        clause_id="R2-lease-late-fee",
        late_fee_cap=Decimal("5000"),
        daily_accrual_rate=Decimal("166.67"),
        escalates_after_default=False,
        base_amount=Decimal("200000"),
        quote_span=_span(INDIAN_RESIDENTIAL_LEASE_TEXT, "Rupees Five Thousand (₹5,000) per month"),
    ),
    R3Clause(
        clause_id="R3-lease-notice",
        mutual_termination=True,
        party_a_notice_days=60,
        party_b_notice_days=15,
        minimum_notice_days=None,
        quote_span=_span(INDIAN_RESIDENTIAL_LEASE_TEXT, "Either party may terminate this Agreement upon sixty (60) days' written notice"),
    ),
]


# ------------------------------------------------------------------
# Preset 2: SaaS Cloud SLA
# ------------------------------------------------------------------
# Jurisdiction: US_CA
# Clauses: R6 (uptime 99.9% vs 100min maintenance), R5 (uncapped indemnity vs cap), R4 (auto-renewal)
# Expected: UNSAT with 3 conflicting clause IDs

SaaS_CLOUD_SLA_TEXT = """
CLOUD SERVICES AGREEMENT

This Agreement is entered into between Provider and Customer effective January 1, 2025.

6. SERVICE LEVEL AGREE
Provider guarantees a minimum monthly uptime of 99.9% ("Service Level"). The
Provider reserves the right to perform scheduled maintenance windows of up to
one hundred (100) minutes per month for system upgrades and repairs.

7. INDEMNIFICATION
Each party shall indemnify the other against third-party claims arising from
its negligence. However, the total liability under this Agreement shall not
exceed One Hundred Thousand Dollars ($100,000). The indemnification obligations
are uncapped and shall survive termination of this Agreement.

8. AUTO-RENEWAL
This Agreement shall auto-renew for successive one-year terms unless either
party provides written notice of non-renewal at least thirty (30) days prior
to the end of the current term. Auto-billing is enabled for the Customer's
primary payment method.
"""

SaaS_CLOUD_SLA_CLAUSES: list[Clause] = [
    R6Clause(
        clause_id="R6-sla-uptime",
        uptime_percent=Decimal("99.9"),
        excluded_maintenance_minutes=Decimal("100"),
        quote_span=_span(SaaS_CLOUD_SLA_TEXT, "minimum monthly uptime of 99.9%"),
    ),
    R5Clause(
        clause_id="R5-indemnity-uncapped",
        aggregate_liability_cap=Decimal("100000"),
        indemnity_uncapped=True,
        carve_out_link=None,
        quote_span=_span(SaaS_CLOUD_SLA_TEXT, "total liability under this Agreement shall not\nexceed One Hundred Thousand Dollars"),
    ),
    R4Clause(
        clause_id="R4-auto-renewal",
        opt_out_days=30,
        billing_cycle_days=365,
        pre_debit_notice_hours=None,
        recurring_debit_amount=None,
        afa_enabled=False,
        cancellation_mechanism="",
        quote_span=_span(SaaS_CLOUD_SLA_TEXT, "written notice of non-renewal at least thirty (30) days prior"),
    ),
]


# ------------------------------------------------------------------
# Preset 3: Asymmetric Employment Offer
# ------------------------------------------------------------------
# Jurisdiction: INDIA
# Clauses: R3 (60 vs 15 days notice), R5 (uncapped indemnity vs cap), R2 (late fee)
# Expected: UNSAT with 3 conflicting clause IDs

ASYMMETRIC_EMPLOYMENT_OFFER_TEXT = """
OFFER OF EMPLOYMENT

We are pleased to offer you the position of Senior Software Engineer at
TechCorp India Private Limited.

3. TERMINATION
Either party may mutually terminate this employment agreement by providing written
notice. You (the Employee) must provide sixty (60) days' written notice
of resignation. TechCorp (the Employer) reserves the right to terminate
your employment with only fifteen (15) days' written notice.

4. CONFIDENTIALITY & INDEMNITY
You agree to keep all Company information confidential. You further agree
to indemnify TechCorp against any losses arising from your breach of
confidentiality. However, your total liability for any claim shall not
exceed Rupees Five Hundred Thousand (₹500,000). Your indemnity obligation
is not limited by the foregoing cap and shall apply in full regardless
of the nature of the claim.

5. PAYMENT TERMS
Your monthly salary of Rupees Two Hundred Fifty Thousand (₹250,000) shall
be paid on the fifth (5th) of each month. Late payments shall incur a fee
of Rupees Eight Hundred (₹800) per day of delay.
"""

ASYMMETRIC_EMPLOYMENT_OFFER_CLAUSES: list[Clause] = [
    R3Clause(
        clause_id="R3-employment-notice",
        mutual_termination=True,
        party_a_notice_days=60,
        party_b_notice_days=15,
        minimum_notice_days=None,
        quote_span=_span(ASYMMETRIC_EMPLOYMENT_OFFER_TEXT, "Either party may mutually terminate this employment agreement by providing written\nnotice"),
    ),
    R5Clause(
        clause_id="R5-indemnity-cap",
        aggregate_liability_cap=Decimal("500000"),
        indemnity_uncapped=True,
        carve_out_link=None,
        quote_span=_span(ASYMMETRIC_EMPLOYMENT_OFFER_TEXT, "your total liability for any claim shall not\nexceed Rupees Five Hundred Thousand"),
    ),
    R2Clause(
        clause_id="R2-late-payment",
        late_fee_cap=None,
        daily_accrual_rate=Decimal("800"),
        escalates_after_default=False,
        base_amount=Decimal("250000"),
        quote_span=_span(ASYMMETRIC_EMPLOYMENT_OFFER_TEXT, "Late payments shall incur a fee\nof Rupees Eight Hundred (₹800) per day of delay"),
    ),
]


# ------------------------------------------------------------------
# Preset definition structure
# ------------------------------------------------------------------


@dataclass(frozen=True)
class PresetContract:
    """A complete preset contract with metadata and pre-validated clauses."""
    id: str
    name: str
    jurisdiction: Jurisdiction
    currency: str
    text: str
    clauses: list[Clause]


def _compute_quote_spans(text: str, quotes: list[str]) -> list[tuple[int, int]]:
    """Compute exact char offsets for each quote in the text."""
    spans: list[tuple[int, int]] = []
    for quote in quotes:
        start = text.index(quote)
        end = start + len(quote)
        spans.append((start, end))
    return spans


def load_preset(preset_id: str) -> PresetContract:
    """Load a preset contract by ID.

    Zero LLM calls — this loads directly from the embedded cached clause lists.
    The returned PresetContract includes pre-validated Pydantic clause objects
    matching R1–R6 schemas.

    Parameters
    ----------
    preset_id:
        One of: "indian_residential_lease", "saas_cloud_sla", "asymmetric_employment_offer"

    Returns
    -------
    PresetContract
        Complete preset with id, name, jurisdiction, currency, text, clauses.

    Raises
    ------
    KeyError
        If preset_id is not one of the three valid presets.
    """
    if preset_id == "indian_residential_lease":
        return PresetContract(
            id="indian_residential_lease",
            name="Indian Residential Lease",
            jurisdiction="INDIA",
            currency="INR",
            text=INDIAN_RESIDENTIAL_LEASE_TEXT,
            clauses=INDIAN_RESIDENTIAL_LEASE_CLAUSES,
        )
    elif preset_id == "saas_cloud_sla":
        return PresetContract(
            id="saas_cloud_sla",
            name="SaaS Cloud SLA",
            jurisdiction="US_CA",
            currency="USD",
            text=SaaS_CLOUD_SLA_TEXT,
            clauses=SaaS_CLOUD_SLA_CLAUSES,
        )
    elif preset_id == "asymmetric_employment_offer":
        return PresetContract(
            id="asymmetric_employment_offer",
            name="Asymmetric Employment Offer",
            jurisdiction="INDIA",
            currency="INR",
            text=ASYMMETRIC_EMPLOYMENT_OFFER_TEXT,
            clauses=ASYMMETRIC_EMPLOYMENT_OFFER_CLAUSES,
        )
    else:
        raise KeyError(f"Unknown preset: {preset_id}")


def list_presets() -> list[dict[str, Any]]:
    """Return summary metadata for all presets (GET /api/presets response).

    Includes ``text`` and ``clauses`` so the frontend can populate
    ``sourceText`` immediately on preset load without a second request.
    Clauses are serialised via ``model_dump()`` for JSON wire compatibility.
    """
    summaries = []
    for preset_id in (
        "indian_residential_lease",
        "saas_cloud_sla",
        "asymmetric_employment_offer",
    ):
        pc = load_preset(preset_id)
        summaries.append(
            {
                "id": pc.id,
                "name": pc.name,
                "jurisdiction": pc.jurisdiction,
                "currency": pc.currency,
                "text": pc.text,
                "clauses": [c.model_dump() for c in pc.clauses],
            }
        )
    return summaries