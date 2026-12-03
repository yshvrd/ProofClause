"""Cached preset contracts for ProofClause.

Nine realistic preset contracts (3 INDIA, 3 US_CA, 3 INTERNAL) that resolve
deterministically from cached extracted JSON with zero LLM calls.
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

    if start > 0 and text[start - 1].isalnum():
        raise ValueError(
            f"quote {needle!r} starts mid-word at position {start - 1}: "
            f"{text[max(0, start - 10):start + 10]!r}"
        )

    if end < len(text) and text[end].isalnum():
        raise ValueError(
            f"quote {needle!r} ends mid-word at position {end}: "
            f"{text[end:min(len(text), end + 10)]!r}"
        )

    return (start, end)


# ------------------------------------------------------------------
# INDIA Preset 1: Indian Residential Lease (existing — preserved for tests)
# ------------------------------------------------------------------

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
        quote_span=_span(
            INDIAN_RESIDENTIAL_LEASE_TEXT,
            "Rupees Six Hundred Thousand only\n(₹600,000)",
        ),
    ),
    R2Clause(
        clause_id="R2-lease-late-fee",
        late_fee_cap=Decimal("5000"),
        daily_accrual_rate=Decimal("166.67"),
        escalates_after_default=False,
        base_amount=Decimal("200000"),
        quote_span=_span(
            INDIAN_RESIDENTIAL_LEASE_TEXT,
            "Rupees Five Thousand (₹5,000) per month",
        ),
    ),
    R3Clause(
        clause_id="R3-lease-notice",
        mutual_termination=True,
        party_a_notice_days=60,
        party_b_notice_days=15,
        minimum_notice_days=None,
        quote_span=_span(
            INDIAN_RESIDENTIAL_LEASE_TEXT,
            "Either party may terminate this Agreement upon sixty (60) days' written notice",
        ),
    ),
]


# ------------------------------------------------------------------
# INDIA Preset 2: Asymmetric Employment Offer (existing — preserved for tests)
# ------------------------------------------------------------------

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
        quote_span=_span(
            ASYMMETRIC_EMPLOYMENT_OFFER_TEXT,
            "Either party may mutually terminate this employment agreement by providing written\nnotice",
        ),
    ),
    R5Clause(
        clause_id="R5-indemnity-cap",
        aggregate_liability_cap=Decimal("500000"),
        indemnity_uncapped=True,
        carve_out_link=None,
        quote_span=_span(
            ASYMMETRIC_EMPLOYMENT_OFFER_TEXT,
            "your total liability for any claim shall not\nexceed Rupees Five Hundred Thousand",
        ),
    ),
    R2Clause(
        clause_id="R2-late-payment",
        late_fee_cap=None,
        daily_accrual_rate=Decimal("800"),
        escalates_after_default=False,
        base_amount=Decimal("250000"),
        quote_span=_span(
            ASYMMETRIC_EMPLOYMENT_OFFER_TEXT,
            "Late payments shall incur a fee\nof Rupees Eight Hundred (₹800) per day of delay",
        ),
    ),
]


# ------------------------------------------------------------------
# INDIA Preset 3: Fintech E-Mandate & API SLA (Hard Multi-Trap + SAT Decoy)
# ------------------------------------------------------------------

INDIA_FINTECH_MANDATE_SLA_TEXT = """
FINTECH PAYMENT GATEWAY & API SLA — BENGALURU, INDIA

1. RECURRING E-MANDATE BILLING
Merchant subscribes to the Enterprise Settlement Tier on a 30-day billing cycle
at Rupees Fifteen Thousand and One (₹15,001) per month, debited automatically
via e-NACH without Additional Factor of Authentication (AFA). Provider sends an
automated pre-debit alert eighteen (18) hours before each debit. Merchant may
opt out at least ten (10) days prior to cycle renewal via the Merchant Portal.

2. LATE SETTLEMENT FEES & PUNITIVE STEP-UP
Overdue platform fees accrue at Rupees Two Hundred (₹200) per day, capped at
two percent (2%) of the ₹100,000 monthly invoice (₹2,000). If default continues
past ten (10) days, the daily rate escalates after default to Rupees Five
Hundred (₹500) per day.

3. UPTIME SLA & MAINTENANCE WINDOWS
Provider guarantees 99.95% Monthly Uptime Percentage per 30-day month (43,200
minutes), excluding thirty (30) minutes of scheduled monthly gateway maintenance.

4. LIABILITY CAP & CARVE-OUT
4.1 Except as expressly carved out in Section 4.2, Provider's aggregate
liability under this Agreement shall not exceed Rupees Ten Lakh (₹10,00,000).
4.2 Provider's indemnification obligations for statutory RBI data breaches are
uncapped and expressly carved out from the cap in Section 4.1.
"""

INDIA_FINTECH_MANDATE_SLA_CLAUSES: list[Clause] = [
    R4Clause(
        clause_id="R4-mandate-afa",
        opt_out_days=10,
        billing_cycle_days=30,
        pre_debit_notice_hours=18,
        recurring_debit_amount=Decimal("15001"),
        afa_enabled=False,
        cancellation_mechanism="Merchant Portal",
        quote_span=_span(
            INDIA_FINTECH_MANDATE_SLA_TEXT,
            "Rupees Fifteen Thousand and One (₹15,001) per month",
        ),
    ),
    R2Clause(
        clause_id="R2-punitive-escalation",
        late_fee_cap=None,
        late_fee_cap_pct=Decimal("2"),
        base_amount=Decimal("100000"),
        daily_accrual_rate=Decimal("200"),
        escalates_after_default=True,
        escalated_rate=Decimal("500"),
        quote_span=_span(
            INDIA_FINTECH_MANDATE_SLA_TEXT,
            "escalates after default to Rupees Five\nHundred (₹500) per day",
        ),
    ),
    R6Clause(
        clause_id="R6-api-sla",
        uptime_percent=Decimal("99.95"),
        excluded_maintenance_minutes=Decimal("30"),
        quote_span=_span(
            INDIA_FINTECH_MANDATE_SLA_TEXT,
            "guarantees 99.95% Monthly Uptime Percentage",
        ),
    ),
    R5Clause(
        clause_id="R5-indemnity-carveout",
        aggregate_liability_cap=Decimal("1000000"),
        indemnity_uncapped=True,
        carve_out_link="Section 4.2",
        quote_span=_span(
            INDIA_FINTECH_MANDATE_SLA_TEXT,
            "expressly carved out from the cap in Section 4.1",
        ),
    ),
]


# ------------------------------------------------------------------
# US_CA Preset 1: SaaS Cloud SLA (existing — preserved for tests)
# ------------------------------------------------------------------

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
        quote_span=_span(
            SaaS_CLOUD_SLA_TEXT,
            "total liability under this Agreement shall not\nexceed One Hundred Thousand Dollars",
        ),
    ),
    R4Clause(
        clause_id="R4-auto-renewal",
        opt_out_days=30,
        billing_cycle_days=365,
        pre_debit_notice_hours=None,
        recurring_debit_amount=None,
        afa_enabled=False,
        cancellation_mechanism="",
        quote_span=_span(
            SaaS_CLOUD_SLA_TEXT,
            "written notice of non-renewal at least thirty (30) days prior",
        ),
    ),
]


# ------------------------------------------------------------------
# US_CA Preset 2: California Residential Lease (AB 12 §1950.5 + FTC)
# ------------------------------------------------------------------

US_CA_SF_RESIDENTIAL_LEASE_TEXT = """
CALIFORNIA RESIDENTIAL LEASE AGREEMENT (SAN FRANCISCO, CA)

1. RENT & SECURITY DEPOSIT
Tenant shall pay Monthly Rent of Four Thousand Two Hundred Dollars ($4,200) on
the first of each month. Upon signing, Tenant shall remit a refundable
residential security deposit of Eight Thousand Four Hundred Dollars ($8,400),
equal to two (2) times Monthly Rent.

2. LATE PAYMENT CHARGES
Rent unpaid after the 5th incurs a daily late fee of Forty-Five Dollars ($45)
per day, subject to a contractual late-fee cap of five percent (5%) of the
$4,200 Monthly Rent ($210).

3. AUTOMATIC UTILITY BILLING
Tenant is enrolled in a recurring 30-day utility auto-renewal program requiring
written non-renewal notice at least five (5) days before cycle end. No online
or written cancellation mechanism is specified in this Agreement.
"""

US_CA_SF_RESIDENTIAL_LEASE_CLAUSES: list[Clause] = [
    R1Clause(
        clause_id="R1-ca-deposit",
        monthly_rent=Decimal("4200"),
        deposit_amount=Decimal("8400"),
        multiplier=Decimal("2"),
        residential=True,
        quote_span=_span(
            US_CA_SF_RESIDENTIAL_LEASE_TEXT,
            "refundable\nresidential security deposit of Eight Thousand Four Hundred Dollars ($8,400)",
        ),
    ),
    R2Clause(
        clause_id="R2-ca-late-fee",
        late_fee_cap=None,
        late_fee_cap_pct=Decimal("5"),
        base_amount=Decimal("4200"),
        daily_accrual_rate=Decimal("45"),
        escalates_after_default=False,
        quote_span=_span(
            US_CA_SF_RESIDENTIAL_LEASE_TEXT,
            "daily late fee of Forty-Five Dollars ($45)\nper day",
        ),
    ),
    R4Clause(
        clause_id="R4-ca-autopay",
        opt_out_days=5,
        billing_cycle_days=30,
        pre_debit_notice_hours=None,
        recurring_debit_amount=None,
        afa_enabled=False,
        cancellation_mechanism="",
        quote_span=_span(
            US_CA_SF_RESIDENTIAL_LEASE_TEXT,
            "No online\nor written cancellation mechanism is specified in this Agreement",
        ),
    ),
]


# ------------------------------------------------------------------
# US_CA Preset 3: Enterprise AI Platform MSA (99.99% Trap + Impossible Opt-Out)
# ------------------------------------------------------------------

US_CA_ENTERPRISE_AI_MSA_TEXT = """
ENTERPRISE AI PLATFORM MASTER SERVICES AGREEMENT (CALIFORNIA)

1. AVAILABILITY SLA & MAINTENANCE
Provider guarantees 99.99% Monthly Uptime Percentage across each 30-day month
(43,200 minutes), excluding fifteen (15) minutes per month for scheduled GPU
cluster maintenance windows.

2. SUBSCRIPTION AUTO-RENEWAL
This subscription auto-renews every thirty (30) days. Customer may cancel
online via the Self-Service Billing Portal, provided opt-out notice is
submitted at least thirty (30) days prior to the end of the 30-day cycle.

3. MUTUAL TERMINATION
Either Party may mutually terminate this Agreement for convenience; however,
Customer (Party A) must provide ninety (90) days' written notice whereas
Provider (Party B) may terminate on fourteen (14) days' notice, despite a
contractual minimum notice period of fifteen (15) days.

4. LIABILITY CAP & IP CARVE-OUT
4.1 Except as expressly carved out in Section 4.2, aggregate liability under
this Agreement shall not exceed Two Hundred Fifty Thousand Dollars ($250,000).
4.2 Provider's IP infringement indemnity is uncapped and expressly carved out
from Section 4.1.
"""

US_CA_ENTERPRISE_AI_MSA_CLAUSES: list[Clause] = [
    R6Clause(
        clause_id="R6-ai-uptime",
        uptime_percent=Decimal("99.99"),
        excluded_maintenance_minutes=Decimal("15"),
        quote_span=_span(
            US_CA_ENTERPRISE_AI_MSA_TEXT,
            "guarantees 99.99% Monthly Uptime Percentage",
        ),
    ),
    R4Clause(
        clause_id="R4-impossible-optout",
        opt_out_days=30,
        billing_cycle_days=30,
        pre_debit_notice_hours=None,
        recurring_debit_amount=None,
        afa_enabled=False,
        cancellation_mechanism="Self-Service Billing Portal",
        quote_span=_span(
            US_CA_ENTERPRISE_AI_MSA_TEXT,
            "opt-out notice is\nsubmitted at least thirty (30) days prior to the end of the 30-day cycle",
        ),
    ),
    R3Clause(
        clause_id="R3-mutual-asymmetry",
        mutual_termination=True,
        party_a_notice_days=90,
        party_b_notice_days=14,
        minimum_notice_days=15,
        quote_span=_span(
            US_CA_ENTERPRISE_AI_MSA_TEXT,
            "Either Party may mutually terminate this Agreement for convenience",
        ),
    ),
    R5Clause(
        clause_id="R5-ip-carveout",
        aggregate_liability_cap=Decimal("250000"),
        indemnity_uncapped=True,
        carve_out_link="Section 4.2",
        quote_span=_span(
            US_CA_ENTERPRISE_AI_MSA_TEXT,
            "uncapped and expressly carved out\nfrom Section 4.1",
        ),
    ),
]


# ------------------------------------------------------------------
# INTERNAL Preset 1: Global Supply Chain MSA (Pure Internal Math)
# ------------------------------------------------------------------

INTERNAL_SUPPLY_CHAIN_MSA_TEXT = """
GLOBAL SUPPLY CHAIN MASTER AGREEMENT (INTERNAL LOGIC)

1. PERFORMANCE ESCROW DEPOSIT
Buyer commits to a monthly logistics commitment of 100,000. Buyer shall place
a refundable performance security deposit of 350,000, which under this Section
shall not exceed three (3) times the monthly commitment.

2. INVOICE LATE FEE SCHEDULE
Overdue invoices accrue a daily penalty of 1,200 per day, subject to a strict
five percent (5%) monthly invoice cap of 5,000 on the 100,000 monthly base.

3. LIABILITY & INDEMNIFICATION
Supplier's aggregate liability under this Agreement shall not exceed 500,000.
Notwithstanding the foregoing, Supplier's indemnification obligations for
customs and freight claims are completely uncapped.
"""

INTERNAL_SUPPLY_CHAIN_MSA_CLAUSES: list[Clause] = [
    R1Clause(
        clause_id="R1-escrow-cap",
        monthly_rent=Decimal("100000"),
        deposit_amount=Decimal("350000"),
        multiplier=Decimal("3"),
        residential=False,
        quote_span=_span(
            INTERNAL_SUPPLY_CHAIN_MSA_TEXT,
            "refundable performance security deposit of 350,000",
        ),
    ),
    R2Clause(
        clause_id="R2-invoice-late-fee",
        late_fee_cap=None,
        late_fee_cap_pct=Decimal("5"),
        base_amount=Decimal("100000"),
        daily_accrual_rate=Decimal("1200"),
        escalates_after_default=False,
        quote_span=_span(
            INTERNAL_SUPPLY_CHAIN_MSA_TEXT,
            "daily penalty of 1,200 per day",
        ),
    ),
    R5Clause(
        clause_id="R5-uncapped-indemnity",
        aggregate_liability_cap=Decimal("500000"),
        indemnity_uncapped=True,
        carve_out_link=None,
        quote_span=_span(
            INTERNAL_SUPPLY_CHAIN_MSA_TEXT,
            "aggregate liability under this Agreement shall not exceed 500,000",
        ),
    ),
]


# ------------------------------------------------------------------
# INTERNAL Preset 2: Managed Cloud & Failover Retainer (Non-Mutual Floor + SLA)
# ------------------------------------------------------------------

INTERNAL_MANAGED_CLOUD_SLA_TEXT = """
MANAGED CLOUD & FAILOVER RETAINER (INTERNAL LOGIC)

1. UPTIME & BI-WEEKLY MAINTENANCE
Operator guarantees 99.95% Monthly Uptime Percentage per 30-day month (43,200
minutes), excluding two 15-minute scheduled maintenance windows totaling thirty
(30) minutes per month.

2. NON-MUTUAL TERMINATION FLOOR
Termination rights are expressly non-mutual: Client (Party A) must provide
forty-five (45) days' notice while Operator (Party B) may terminate on ten (10)
days' notice. Under Section 2.2, no termination notice by either party may be
less than fifteen (15) days.

3. BILLING CYCLE OPT-OUT WINDOW
This retainer renews on a 30-day billing cycle. To prevent automatic renewal,
Client must deliver written opt-out notice at least thirty-five (35) days
before the end of the current 30-day cycle via the Client Portal.
"""

INTERNAL_MANAGED_CLOUD_SLA_CLAUSES: list[Clause] = [
    R6Clause(
        clause_id="R6-failover-sla",
        uptime_percent=Decimal("99.95"),
        excluded_maintenance_minutes=Decimal("30"),
        quote_span=_span(
            INTERNAL_MANAGED_CLOUD_SLA_TEXT,
            "guarantees 99.95% Monthly Uptime Percentage",
        ),
    ),
    R3Clause(
        clause_id="R3-min-notice-floor",
        mutual_termination=False,
        party_a_notice_days=45,
        party_b_notice_days=10,
        minimum_notice_days=15,
        quote_span=_span(
            INTERNAL_MANAGED_CLOUD_SLA_TEXT,
            "no termination notice by either party may be\nless than fifteen (15) days",
        ),
    ),
    R4Clause(
        clause_id="R4-cycle-trap",
        opt_out_days=35,
        billing_cycle_days=30,
        pre_debit_notice_hours=None,
        recurring_debit_amount=None,
        afa_enabled=False,
        cancellation_mechanism="Client Portal",
        quote_span=_span(
            INTERNAL_MANAGED_CLOUD_SLA_TEXT,
            "opt-out notice at least thirty-five (35) days\nbefore the end of the current 30-day cycle",
        ),
    ),
]


# ------------------------------------------------------------------
# INTERNAL Preset 3: Enterprise Vendor Retainer (Asymmetry + Flat Cap + Indemnity)
# ------------------------------------------------------------------

INTERNAL_VENDOR_RETAINER_TEXT = """
ENTERPRISE VENDOR RETAINER AGREEMENT (INTERNAL LOGIC)

1. MUTUAL TERMINATION COVENANT
Both Parties agree to mutual termination rights for convenience. However,
Company (Party A) must give sixty (60) days' written notice while Vendor
(Party B) may terminate on fifteen (15) days' notice, with a 30-day floor.

2. ACCRUING LATE FEE CAP
Late milestone payments accrue a daily charge of 450 per day, capped at a flat
maximum of 3,000 per billing period on the 150,000 retainer base.

3. DATA BREACH INDEMNITY VS CAP
Vendor's aggregate liability for all claims under this Retainer shall not
exceed 1,200,000. Vendor's indemnification obligations for data breaches are
uncapped and apply in full.
"""

INTERNAL_VENDOR_RETAINER_CLAUSES: list[Clause] = [
    R3Clause(
        clause_id="R3-mutual-gap",
        mutual_termination=True,
        party_a_notice_days=60,
        party_b_notice_days=15,
        minimum_notice_days=30,
        quote_span=_span(
            INTERNAL_VENDOR_RETAINER_TEXT,
            "Both Parties agree to mutual termination rights for convenience",
        ),
    ),
    R2Clause(
        clause_id="R2-flat-cap-breach",
        late_fee_cap=Decimal("3000"),
        daily_accrual_rate=Decimal("450"),
        escalates_after_default=False,
        base_amount=Decimal("150000"),
        quote_span=_span(
            INTERNAL_VENDOR_RETAINER_TEXT,
            "daily charge of 450 per day, capped at a flat\nmaximum of 3,000",
        ),
    ),
    R5Clause(
        clause_id="R5-data-indemnity",
        aggregate_liability_cap=Decimal("1200000"),
        indemnity_uncapped=True,
        carve_out_link=None,
        quote_span=_span(
            INTERNAL_VENDOR_RETAINER_TEXT,
            "aggregate liability for all claims under this Retainer shall not\nexceed 1,200,000",
        ),
    ),
]


# ------------------------------------------------------------------
# Preset registry & loaders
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


_PRESET_REGISTRY: dict[str, PresetContract] = {
    # INDIA (3)
    "indian_residential_lease": PresetContract(
        id="indian_residential_lease",
        name="Indian Residential Lease",
        jurisdiction="INDIA",
        currency="INR",
        text=INDIAN_RESIDENTIAL_LEASE_TEXT,
        clauses=INDIAN_RESIDENTIAL_LEASE_CLAUSES,
    ),
    "asymmetric_employment_offer": PresetContract(
        id="asymmetric_employment_offer",
        name="Asymmetric Employment Offer",
        jurisdiction="INDIA",
        currency="INR",
        text=ASYMMETRIC_EMPLOYMENT_OFFER_TEXT,
        clauses=ASYMMETRIC_EMPLOYMENT_OFFER_CLAUSES,
    ),
    "india_fintech_mandate_sla": PresetContract(
        id="india_fintech_mandate_sla",
        name="Fintech E-Mandate & API SLA",
        jurisdiction="INDIA",
        currency="INR",
        text=INDIA_FINTECH_MANDATE_SLA_TEXT,
        clauses=INDIA_FINTECH_MANDATE_SLA_CLAUSES,
    ),
    # US_CA (3)
    "saas_cloud_sla": PresetContract(
        id="saas_cloud_sla",
        name="SaaS Cloud SLA",
        jurisdiction="US_CA",
        currency="USD",
        text=SaaS_CLOUD_SLA_TEXT,
        clauses=SaaS_CLOUD_SLA_CLAUSES,
    ),
    "us_ca_sf_residential_lease": PresetContract(
        id="us_ca_sf_residential_lease",
        name="California Residential Lease (AB 12)",
        jurisdiction="US_CA",
        currency="USD",
        text=US_CA_SF_RESIDENTIAL_LEASE_TEXT,
        clauses=US_CA_SF_RESIDENTIAL_LEASE_CLAUSES,
    ),
    "us_ca_enterprise_ai_msa": PresetContract(
        id="us_ca_enterprise_ai_msa",
        name="Enterprise AI Platform MSA",
        jurisdiction="US_CA",
        currency="USD",
        text=US_CA_ENTERPRISE_AI_MSA_TEXT,
        clauses=US_CA_ENTERPRISE_AI_MSA_CLAUSES,
    ),
    # INTERNAL (3)
    "internal_supply_chain_msa": PresetContract(
        id="internal_supply_chain_msa",
        name="Global Supply Chain MSA",
        jurisdiction="INTERNAL",
        currency="INR",
        text=INTERNAL_SUPPLY_CHAIN_MSA_TEXT,
        clauses=INTERNAL_SUPPLY_CHAIN_MSA_CLAUSES,
    ),
    "internal_managed_cloud_sla": PresetContract(
        id="internal_managed_cloud_sla",
        name="Managed Cloud & Failover Retainer",
        jurisdiction="INTERNAL",
        currency="INR",
        text=INTERNAL_MANAGED_CLOUD_SLA_TEXT,
        clauses=INTERNAL_MANAGED_CLOUD_SLA_CLAUSES,
    ),
    "internal_vendor_retainer": PresetContract(
        id="internal_vendor_retainer",
        name="Enterprise Vendor Retainer",
        jurisdiction="INTERNAL",
        currency="INR",
        text=INTERNAL_VENDOR_RETAINER_TEXT,
        clauses=INTERNAL_VENDOR_RETAINER_CLAUSES,
    ),
}


def _compute_quote_spans(text: str, quotes: list[str]) -> list[tuple[int, int]]:
    """Compute exact char offsets for each quote in the text."""
    spans: list[tuple[int, int]] = []
    for quote in quotes:
        start = text.index(quote)
        end = start + len(quote)
        spans.append((start, end))
    return spans


def load_preset(preset_id: str) -> PresetContract:
    """Load a preset contract by ID with zero LLM calls."""
    if preset_id not in _PRESET_REGISTRY:
        raise KeyError(f"Unknown preset: {preset_id}")
    return _PRESET_REGISTRY[preset_id]


def list_presets() -> list[dict[str, Any]]:
    """Return summary metadata for all presets (GET /api/presets response)."""
    return [
        {
            "id": pc.id,
            "name": pc.name,
            "jurisdiction": pc.jurisdiction,
            "currency": pc.currency,
            "text": pc.text,
            "clauses": [c.model_dump() for c in pc.clauses],
        }
        for pc in _PRESET_REGISTRY.values()
    ]
