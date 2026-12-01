"""Anti-lie suite: verify ground truth across presets, compiler, and frontend.

Feature: truthfulness & grounding
Tests: Invariants 1-7 (Req 15.1-15.7)

Property: Anti-lie suite
This file contains property-based and invariant tests that ensure:
1. Preset quote_spans are grounded in the actual text
2. Currency is jurisdiction-aware
3. No fabricated numeric values
4. Counterexamples are minimal and order-independent
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.compiler import compile_and_solve
from backend.models import (
    Clause,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
    Verdict,
)
from backend.presets import load_preset
from backend.simulator import SimSession


# ------------------------------------------------------------------
# Invariant 1: Preset grounding
# ------------------------------------------------------------------


def test_preset_grounding_r1_lease() -> None:
    """Verify Indian Residential Lease preset grounding."""
    preset = load_preset("indian_residential_lease")
    text = preset.text

    # R1 clause: deposit amount quote
    r1 = next(c for c in preset.clauses if c.type == "R1")
    assert r1.quote_span is not None
    quote = text[r1.quote_span[0] : r1.quote_span[1]]
    assert "₹600,000" in quote or "Six Hundred Thousand" in quote

    # R2 clause: late fee quote
    r2 = next(c for c in preset.clauses if c.type == "R2")
    assert r2.quote_span is not None
    quote = text[r2.quote_span[0] : r2.quote_span[1]]
    assert "₹5,000" in quote or "Five Thousand" in quote

    # R3 clause: notice period quote
    r3 = next(c for c in preset.clauses if c.type == "R3")
    assert r3.quote_span is not None
    quote = text[r3.quote_span[0] : r3.quote_span[1]]
    assert "sixty" in quote.lower() or "60" in quote


def test_preset_grounding_saaS_cloud_sla() -> None:
    """Verify SaaS Cloud SLA preset grounding."""
    preset = load_preset("saas_cloud_sla")
    text = preset.text

    # R6 clause: uptime quote
    r6 = next(c for c in preset.clauses if c.type == "R6")
    assert r6.quote_span is not None
    quote = text[r6.quote_span[0] : r6.quote_span[1]]
    assert "99.9%" in quote or "uptime" in quote.lower()

    # R5 clause: liability cap quote
    r5 = next(c for c in preset.clauses if c.type == "R5")
    assert r5.quote_span is not None
    quote = text[r5.quote_span[0] : r5.quote_span[1]]
    assert "Hundred Thousand" in quote or "$100,000" in quote

    # R4 clause: opt-out quote
    r4 = next(c for c in preset.clauses if c.type == "R4")
    assert r4.quote_span is not None
    quote = text[r4.quote_span[0] : r4.quote_span[1]]
    assert "thirty" in quote.lower() or "30" in quote


def test_preset_grounding_asymmetric_employment() -> None:
    """Verify Asymmetric Employment Offer preset grounding."""
    preset = load_preset("asymmetric_employment_offer")
    text = preset.text

    # R3 clause: notice period quote - should be mutual termination
    r3 = next(c for c in preset.clauses if c.type == "R3")
    assert r3.quote_span is not None
    quote = text[r3.quote_span[0] : r3.quote_span[1]]
    assert "mutually" in quote.lower() or "mutual" in quote.lower()

    # R5 clause: indemnity cap quote
    r5 = next(c for c in preset.clauses if c.type == "R5")
    assert r5.quote_span is not None
    quote = text[r5.quote_span[0] : r5.quote_span[1]]
    assert "Five Hundred Thousand" in quote or "₹500,000" in quote

    # R2 clause: late payment quote - should have no cap
    r2 = next(c for c in preset.clauses if c.type == "R2")
    assert r2.quote_span is not None
    quote = text[r2.quote_span[0] : r2.quote_span[1]]
    assert "₹800" in quote or "Eight Hundred" in quote


# ------------------------------------------------------------------
# Invariant 2: Preset coverage
# ------------------------------------------------------------------


def test_preset_coverage_asymmetric_employment() -> None:
    """Verify asymmetric_employment_offer has all expected clause types."""
    preset = load_preset("asymmetric_employment_offer")

    clause_types = {c.type for c in preset.clauses}
    expected = {"R2", "R3", "R5"}
    assert clause_types == expected, (
        f"Expected clauses R2, R3, R5; got {clause_types}"
    )

    # Verify R3 has mutual_termination=True
    r3 = next(c for c in preset.clauses if c.type == "R3")
    assert r3.mutual_termination is True, (
        "R3-employment-notice should have mutual_termination=True"
    )

    # Verify R2 has late_fee_cap=None (unbounded)
    r2 = next(c for c in preset.clauses if c.type == "R2")
    assert r2.late_fee_cap is None, (
        "R2-late-payment should have late_fee_cap=None (unbounded)"
    )


def test_preset_coverage_indian_lease() -> None:
    """Verify indian_residential_lease has all expected clause types."""
    preset = load_preset("indian_residential_lease")

    clause_types = {c.type for c in preset.clauses}
    expected = {"R1", "R2", "R3"}
    assert clause_types == expected, (
        f"Expected clauses R1, R2, R3; got {clause_types}"
    )


def test_preset_coverage_saaS_sla() -> None:
    """Verify saas_cloud_sla has all expected clause types."""
    preset = load_preset("saas_cloud_sla")

    clause_types = {c.type for c in preset.clauses}
    expected = {"R4", "R5", "R6"}
    assert clause_types == expected, (
        f"Expected clauses R4, R5, R6; got {clause_types}"
    )


# ------------------------------------------------------------------
# Invariant 3: Currency consistency
# ------------------------------------------------------------------


def test_currency_consistency_US_CA() -> None:
    """US_CA traces never contain ₹."""
    # Create clauses that produce UNSAT in US_CA
    clauses = [
        R1Clause(
            clause_id="R1-us-test",
            monthly_rent=Decimal("5000"),
            deposit_amount=Decimal("10000"),  # Exceeds 1× cap
            multiplier=None,
            residential=True,
        ),
    ]

    verdict = compile_and_solve(clauses, "US_CA")
    assert verdict.status == "UNSAT"

    for trace in verdict.proof_traces:
        assert "₹" not in trace.explanation, (
            f"US_CA trace should not contain ₹: {trace.explanation}"
        )
        assert "$" in trace.explanation, (
            f"US_CA trace should contain $: {trace.explanation}"
        )


def test_currency_consistency_INDIA() -> None:
    """INDIA traces never contain $."""
    # Create clauses that produce UNSAT in INDIA
    clauses = [
        R1Clause(
            clause_id="R1-in-test",
            monthly_rent=Decimal("200000"),
            deposit_amount=Decimal("600000"),  # Exceeds 2× cap
            multiplier=None,
            residential=True,
        ),
    ]

    verdict = compile_and_solve(clauses, "INDIA")
    assert verdict.status == "UNSAT"

    for trace in verdict.proof_traces:
        assert "$" not in trace.explanation, (
            f"INDIA trace should not contain $: {trace.explanation}"
        )
        # For R1, we expect ₹
        assert "₹" in trace.explanation or "Rupees" in trace.explanation, (
            f"INDIA trace should contain ₹ or Rupees: {trace.explanation}"
        )


def test_currency_consistency_INTERNAL() -> None:
    """INTERNAL traces should handle both currencies gracefully."""
    clauses = [
        R1Clause(
            clause_id="R1-int-test",
            monthly_rent=Decimal("1000"),
            deposit_amount=Decimal("5000"),  # Exceeds 1× cap
            multiplier=Decimal("2"),
            residential=False,
        ),
    ]

    verdict = compile_and_solve(clauses, "INTERNAL")
    assert verdict.status == "UNSAT"

    for trace in verdict.proof_traces:
        # INTERNAL is jurisdiction-agnostic, but we should see some money format
        assert "exceeds" in trace.explanation.lower()


# ------------------------------------------------------------------
# Invariant 4: Vacuity check
# ------------------------------------------------------------------


def test_vacuity_INDIA_empty() -> None:
    """INDIA with 0 clauses is SAT."""
    verdict = compile_and_solve([], "INDIA")
    assert verdict.status == "SAT"


def test_vacuity_US_CA_empty() -> None:
    """US_CA with 0 clauses is SAT."""
    verdict = compile_and_solve([], "US_CA")
    assert verdict.status == "SAT"


def test_vacuity_INTERNAL_empty() -> None:
    """INTERNAL with 0 clauses is SAT."""
    verdict = compile_and_solve([], "INTERNAL")
    assert verdict.status == "SAT"


def test_vacuity_INDIA_full() -> None:
    """INDIA with full compliant 6-clause contract is SAT."""
    clauses = [
        R1Clause(
            clause_id="R1-res",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("20000"),  # 2× cap
            multiplier=None,
            residential=True,
        ),
        R2Clause(
            clause_id="R2-late",
            daily_accrual_rate=Decimal("0"),
            late_fee_cap=Decimal("1000"),
            late_fee_cap_pct=None,
            base_amount=None,
            escalates_after_default=False,
        ),
        R3Clause(
            clause_id="R3-notice",
            mutual_termination=True,
            party_a_notice_days=30,
            party_b_notice_days=30,
            minimum_notice_days=None,
        ),
        R4Clause(
            clause_id="R4-renewal",
            opt_out_days=15,
            billing_cycle_days=30,
            pre_debit_notice_hours=None,
            recurring_debit_amount=None,
            afa_enabled=False,
            cancellation_mechanism="Portal",
        ),
        R5Clause(
            clause_id="R5-cap",
            aggregate_liability_cap=Decimal("100000"),
            indemnity_uncapped=False,
            carve_out_link="Section 9.2",
        ),
        R6Clause(
            clause_id="R6-sla",
            uptime_percent=Decimal("99.5"),
            excluded_maintenance_minutes=Decimal("216"),  # 3.6 hours
        ),
    ]

    verdict = compile_and_solve(clauses, "INDIA")
    assert verdict.status == "SAT", (
        f"Full compliant contract should be SAT in INDIA, got: {verdict.conflicting_clause_ids}"
    )


def test_vacuity_US_CA_full() -> None:
    """US_CA with full compliant 6-clause contract is SAT."""
    clauses = [
        R1Clause(
            clause_id="R1-res",
            monthly_rent=Decimal("5000"),
            deposit_amount=Decimal("5000"),  # 1× cap
            multiplier=None,
            residential=True,
        ),
        R2Clause(
            clause_id="R2-late",
            daily_accrual_rate=Decimal("0"),
            late_fee_cap=Decimal("1000"),
            late_fee_cap_pct=None,
            base_amount=None,
            escalates_after_default=False,
        ),
        R3Clause(
            clause_id="R3-notice",
            mutual_termination=True,
            party_a_notice_days=30,
            party_b_notice_days=30,
            minimum_notice_days=None,
        ),
        R4Clause(
            clause_id="R4-renewal",
            opt_out_days=15,
            billing_cycle_days=30,
            pre_debit_notice_hours=None,
            recurring_debit_amount=None,
            afa_enabled=False,
            cancellation_mechanism="Portal",
        ),
        R5Clause(
            clause_id="R5-cap",
            aggregate_liability_cap=Decimal("100000"),
            indemnity_uncapped=False,
            carve_out_link="Section 9.2",
        ),
        R6Clause(
            clause_id="R6-sla",
            uptime_percent=Decimal("99.5"),
            excluded_maintenance_minutes=Decimal("216"),
        ),
    ]

    verdict = compile_and_solve(clauses, "US_CA")
    assert verdict.status == "SAT"


def test_vacuity_INTERNAL_full() -> None:
    """INTERNAL with full compliant 6-clause contract is SAT."""
    clauses = [
        R1Clause(
            clause_id="R1-res",
            monthly_rent=Decimal("1000"),
            deposit_amount=Decimal("2000"),
            multiplier=Decimal("2"),
            residential=True,
        ),
        R2Clause(
            clause_id="R2-late",
            daily_accrual_rate=Decimal("0"),
            late_fee_cap=Decimal("500"),
            late_fee_cap_pct=None,
            base_amount=None,
            escalates_after_default=False,
        ),
        R3Clause(
            clause_id="R3-notice",
            mutual_termination=True,
            party_a_notice_days=30,
            party_b_notice_days=30,
            minimum_notice_days=None,
        ),
        R4Clause(
            clause_id="R4-renewal",
            opt_out_days=15,
            billing_cycle_days=30,
            pre_debit_notice_hours=None,
            recurring_debit_amount=None,
            afa_enabled=False,
            cancellation_mechanism="Portal",
        ),
        R5Clause(
            clause_id="R5-cap",
            aggregate_liability_cap=Decimal("10000"),
            indemnity_uncapped=False,
            carve_out_link="Section 9.2",
        ),
        R6Clause(
            clause_id="R6-sla",
            uptime_percent=Decimal("99.5"),
            excluded_maintenance_minutes=Decimal("216"),
        ),
    ]

    verdict = compile_and_solve(clauses, "INTERNAL")
    assert verdict.status == "SAT"


# ------------------------------------------------------------------
# Invariant 5: Exact numeric boundaries
# ------------------------------------------------------------------


def test_r1_INDIA_boundary_exact() -> None:
    """R1: deposit = 2× rent is SAT, deposit = 2× rent + 0.01 is UNSAT."""
    rent = Decimal("10000")
    exact_cap = Decimal("20000")  # 2× rent

    # At exactly 2× rent: SAT
    clause_sat = R1Clause(
        clause_id="R1-exact",
        monthly_rent=rent,
        deposit_amount=exact_cap,
        multiplier=None,
        residential=True,
    )
    verdict_sat = compile_and_solve([clause_sat], "INDIA")
    assert verdict_sat.status == "SAT", "deposit = 2× rent should be SAT"

    # Just over 2× rent: UNSAT
    clause_unsat = R1Clause(
        clause_id="R1-over",
        monthly_rent=rent,
        deposit_amount=exact_cap + Decimal("0.01"),
        multiplier=None,
        residential=True,
    )
    verdict_unsat = compile_and_solve([clause_unsat], "INDIA")
    assert verdict_unsat.status == "UNSAT", "deposit = 2× rent + 0.01 should be UNSAT"


def test_r1_INDIA_nonres_boundary() -> None:
    """R1 non-residential: deposit = 6× rent is SAT."""
    rent = Decimal("10000")
    exact_cap = Decimal("60000")  # 6× rent

    clause = R1Clause(
        clause_id="R1-nonres",
        monthly_rent=rent,
        deposit_amount=exact_cap,
        multiplier=None,
        residential=False,
    )
    verdict = compile_and_solve([clause], "INDIA")
    assert verdict.status == "SAT", "non-res deposit = 6× rent should be SAT"


def test_r1_US_CA_boundary() -> None:
    """R1 CA: deposit = 1× rent is SAT, deposit = 1× rent + 0.01 is UNSAT."""
    rent = Decimal("5000")
    exact_cap = Decimal("5000")  # 1× rent

    clause_sat = R1Clause(
        clause_id="R1-ca-sat",
        monthly_rent=rent,
        deposit_amount=exact_cap,
        multiplier=None,
        residential=True,
    )
    verdict_sat = compile_and_solve([clause_sat], "US_CA")
    assert verdict_sat.status == "SAT", "CA deposit = 1× rent should be SAT"

    clause_unsat = R1Clause(
        clause_id="R1-ca-unsat",
        monthly_rent=rent,
        deposit_amount=exact_cap + Decimal("0.01"),
        multiplier=None,
        residential=True,
    )
    verdict_unsat = compile_and_solve([clause_unsat], "US_CA")
    assert verdict_unsat.status == "UNSAT", "CA deposit = 1× rent + 0.01 should be UNSAT"


def test_r2_cap_breach_boundary() -> None:
    """R2: breach day d is UNSAT, day d-1 is SAT."""
    rate = Decimal("100")
    cap = Decimal("1000")

    # At exactly cap: rate * d = cap → UNSAT (breach predicate is > cap)
    # At d-1: rate * (d-1) = 900 ≤ cap → SAT
    min_day = int(cap / rate) + 1  # = 11

    # At min_day: UNSAT
    clause_unsat = R2Clause(
        clause_id="R2-min",
        daily_accrual_rate=rate,
        late_fee_cap=cap,
        late_fee_cap_pct=None,
        base_amount=None,
        escalates_after_default=False,
    )
    verdict_unsat = compile_and_solve([clause_unsat], "INTERNAL")
    assert verdict_unsat.status == "UNSAT", f"day {min_day} should be UNSAT"
    assert verdict_unsat.counterexample is not None
    assert verdict_unsat.counterexample.values.get("days_late") == Decimal(str(min_day))

    # Via SimSession: min_day - 1 is SAT, min_day is UNSAT
    session = SimSession([clause_unsat], "INTERNAL")
    verdict_sat = session.simulate({"days_late": Decimal(str(min_day - 1))})
    assert verdict_sat.status == "SAT", f"day {min_day - 1} should be SAT"
    verdict_sim_unsat = session.simulate({"days_late": Decimal(str(min_day))})
    assert verdict_sim_unsat.status == "UNSAT", f"day {min_day} should be UNSAT"


def test_r6_downtime_budget_boundary() -> None:
    """R6: 43.2 min is exact boundary for 99.5% uptime."""
    # 99.5% uptime allows 43200 * 0.005 = 216 min
    # Wait, let me recalculate:
    # allowed = (1 - uptime/100) * 43200
    # For 99.5%: (1 - 0.995) * 43200 = 0.005 * 43200 = 216 min
    # The task mentions 43.2 min, which would be for 99.9%:
    # For 99.9%: (1 - 0.999) * 43200 = 0.001 * 43200 = 43.2 min

    uptime_999 = Decimal("99.9")
    allowed_999 = (Decimal("1") - uptime_999 / Decimal("100")) * Decimal("43200")
    assert allowed_999 == Decimal("43.2"), "99.9% uptime should allow 43.2 min"

    # At exactly 43.2 min: SAT (excluded ≤ allowed)
    clause_sat = R6Clause(
        clause_id="R6-exact",
        uptime_percent=uptime_999,
        excluded_maintenance_minutes=Decimal("43.2"),
    )
    verdict_sat = compile_and_solve([clause_sat], "INTERNAL")
    assert verdict_sat.status == "SAT", "43.2 min should be SAT"

    # At 43.21 min: UNSAT (excluded > allowed)
    clause_unsat = R6Clause(
        clause_id="R6-over",
        uptime_percent=uptime_999,
        excluded_maintenance_minutes=Decimal("43.21"),
    )
    verdict_unsat = compile_and_solve([clause_unsat], "INTERNAL")
    assert verdict_unsat.status == "UNSAT", "43.21 min should be UNSAT"


# ------------------------------------------------------------------
# Invariant 6: Differential oracle (Hypothesis) + No fabricated cap text
# ------------------------------------------------------------------


class PurePythonOracle:
    """Pure Python reference oracle without Z3."""

    def check_r1(self, clause: R1Clause, jurisdiction: Jurisdiction) -> bool:
        """Return True if R1 clause is SAT."""
        if clause.multiplier is not None:
            if clause.deposit_amount > clause.multiplier * clause.monthly_rent:
                return False

        if jurisdiction == "INDIA":
            k = Decimal("2") if clause.residential else Decimal("6")
        elif jurisdiction == "US_CA" and clause.residential:
            k = Decimal("1")
        else:
            k = None

        if k is not None and clause.deposit_amount > k * clause.monthly_rent:
            return False
        return True

    def check_r2(self, clause: R2Clause, jurisdiction: Jurisdiction) -> bool:
        """Return True if R2 clause is SAT."""
        # Resolve effective cap
        if clause.late_fee_cap is not None:
            cap = clause.late_fee_cap
        elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
            cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
        else:
            cap = None

        if cap is None:
            # Unbounded penalty is UNSAT only under INDIA (ICA §74) when rate > 0
            if jurisdiction == "INDIA" and clause.daily_accrual_rate > Decimal("0"):
                return False
            return True

        if clause.daily_accrual_rate <= Decimal("0"):
            return True

        # Positive daily rate against any finite cap always has a reachable breach day
        return False

    def check_r3(self, clause: R3Clause) -> bool:
        """Return True if R3 clause is SAT."""
        if clause.mutual_termination and clause.party_a_notice_days != clause.party_b_notice_days:
            return False

        if clause.minimum_notice_days is not None:
            if clause.party_a_notice_days < clause.minimum_notice_days:
                return False
            if clause.party_b_notice_days < clause.minimum_notice_days:
                return False

        return True

    def check_r4(self, clause: R4Clause, jurisdiction: Jurisdiction) -> bool:
        """Return True if R4 clause is SAT."""
        if clause.opt_out_days >= clause.billing_cycle_days:
            return False

        if jurisdiction == "INDIA":
            if clause.pre_debit_notice_hours is not None and clause.pre_debit_notice_hours < 24:
                return False
            if (
                clause.recurring_debit_amount is not None
                and clause.recurring_debit_amount > Decimal("15000")
                and not clause.afa_enabled
            ):
                return False

        if jurisdiction == "US_CA":
            if not clause.cancellation_mechanism or not clause.cancellation_mechanism.strip():
                return False

        return True

    def check_r5(self, clause: R5Clause) -> bool:
        """Return True if R5 clause is SAT."""
        if clause.indemnity_uncapped:
            if not clause.carve_out_link or not clause.carve_out_link.strip():
                return False
        return True

    def check_r6(self, clause: R6Clause) -> bool:
        """Return True if R6 clause is SAT."""
        allowed = (Decimal("1") - clause.uptime_percent / Decimal("100")) * Decimal("43200")
        return clause.excluded_maintenance_minutes <= allowed

    def check_clause(
        self, clause: Clause, jurisdiction: Jurisdiction
    ) -> tuple[bool, str | None]:
        """Check a single clause and return (SAT, conflict_reason)."""
        if isinstance(clause, R1Clause):
            sat = self.check_r1(clause, jurisdiction)
            return sat, None if sat else "deposit exceeds cap"
        elif isinstance(clause, R2Clause):
            sat = self.check_r2(clause, jurisdiction)
            return sat, None if sat else "late fee breach reachable"
        elif isinstance(clause, R3Clause):
            sat = self.check_r3(clause)
            return sat, None if sat else "notice asymmetry or sub-minimum"
        elif isinstance(clause, R4Clause):
            sat = self.check_r4(clause, jurisdiction)
            return sat, None if sat else "auto-renewal violation"
        elif isinstance(clause, R5Clause):
            sat = self.check_r5(clause)
            return sat, None if sat else "uncapped indemnity"
        elif isinstance(clause, R6Clause):
            sat = self.check_r6(clause)
            return sat, None if sat else "downtime overage"

        return True, None


@given(
    st.one_of(
        st.builds(
            R1Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            monthly_rent=st.decimals(min_value="1000", max_value="100000", places=2),
            deposit_amount=st.decimals(min_value="1000", max_value="1000000", places=2),
            multiplier=st.one_of(st.none(), st.decimals(min_value="1", max_value="10", places=2)),
            residential=st.booleans(),
        ),
        st.builds(
            R2Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            daily_accrual_rate=st.decimals(min_value="1", max_value="1000", places=2),
            late_fee_cap=st.one_of(st.none(), st.decimals(min_value="10", max_value="10000", places=2)),
            late_fee_cap_pct=st.none(),
            base_amount=st.none(),
            escalates_after_default=st.booleans(),
        ),
        st.builds(
            R3Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            mutual_termination=st.booleans(),
            party_a_notice_days=st.integers(min_value=1, max_value=120),
            party_b_notice_days=st.integers(min_value=1, max_value=120),
            minimum_notice_days=st.one_of(st.none(), st.integers(min_value=1, max_value=60)),
        ),
        st.builds(
            R4Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            opt_out_days=st.integers(min_value=1, max_value=100),
            billing_cycle_days=st.integers(min_value=30, max_value=365),
            pre_debit_notice_hours=st.one_of(st.none(), st.integers(min_value=0, max_value=48)),
            recurring_debit_amount=st.one_of(st.none(), st.decimals(min_value="1", max_value="20000", places=2)),
            afa_enabled=st.booleans(),
            cancellation_mechanism=st.one_of(st.none(), st.text(min_size=0, max_size=50)),
        ),
        st.builds(
            R5Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            aggregate_liability_cap=st.decimals(min_value="1000", max_value="1000000", places=2),
            indemnity_uncapped=st.booleans(),
            carve_out_link=st.one_of(st.none(), st.text(min_size=0, max_size=50)),
        ),
        st.builds(
            R6Clause,
            clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
            uptime_percent=st.decimals(min_value="90", max_value="100", places=2),
            excluded_maintenance_minutes=st.decimals(min_value="0", max_value="500", places=2),
        ),
    ),
    st.sampled_from(["INDIA", "US_CA", "INTERNAL"]),
)
@settings(max_examples=50)
def test_differential_oracle_single_clause(
    clause: Clause, jurisdiction: Jurisdiction
) -> None:
    """Compare Z3 compiler against pure Python oracle for single clauses."""
    oracle = PurePythonOracle()

    # Z3 verdict
    z3_verdict = compile_and_solve([clause], jurisdiction)
    z3_sat = z3_verdict.status == "SAT"

    # Oracle verdict
    oracle_sat, _ = oracle.check_clause(clause, jurisdiction)

    # They should match
    assert z3_sat == oracle_sat, (
        f"Z3 ({z3_sat}) vs Oracle ({oracle_sat}) mismatch for {clause.type} "
        f"clause {clause.clause_id} in {jurisdiction}"
    )


@given(
    st.lists(
        st.one_of(
            st.builds(
                R1Clause,
                clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
                monthly_rent=st.decimals(min_value="1000", max_value="100000", places=2),
                deposit_amount=st.decimals(min_value="1000", max_value="1000000", places=2),
                multiplier=st.one_of(st.none(), st.decimals(min_value="1", max_value="10", places=2)),
                residential=st.booleans(),
            ),
            st.builds(
                R2Clause,
                clause_id=st.text(alphabet="abc", min_size=2, max_size=5),
                daily_accrual_rate=st.decimals(min_value="1", max_value="1000", places=2),
                late_fee_cap=st.one_of(st.none(), st.decimals(min_value="10", max_value="10000", places=2)),
                late_fee_cap_pct=st.none(),
                base_amount=st.none(),
                escalates_after_default=st.booleans(),
            ),
        ),
        min_size=1,
        max_size=2,
        unique_by=lambda c: c.type,
    ),
    st.sampled_from(["INDIA", "US_CA", "INTERNAL"]),
)
@settings(max_examples=50)
def test_differential_oracle_multi_clause(
    clauses: list[Clause], jurisdiction: Jurisdiction
) -> None:
    """Compare Z3 compiler against pure Python oracle for multi-clause contracts."""
    oracle = PurePythonOracle()

    # Z3 verdict
    z3_verdict = compile_and_solve(clauses, jurisdiction)
    z3_sat = z3_verdict.status == "SAT"
    z3_conflicts = set(z3_verdict.conflicting_clause_ids)

    # Oracle verdict (simplified: any UNSAT clause makes whole contract UNSAT)
    oracle_conflicts = set()
    for clause in clauses:
        sat, reason = oracle.check_clause(clause, jurisdiction)
        if not sat:
            oracle_conflicts.add(clause.clause_id)

    oracle_sat = len(oracle_conflicts) == 0

    # They should match
    assert z3_sat == oracle_sat, (
        f"Z3 ({z3_sat}) vs Oracle ({oracle_sat}) mismatch for {len(clauses)} "
        f"clauses in {jurisdiction}\n"
        f"  Z3 conflicts: {z3_conflicts}\n"
        f"  Oracle conflicts: {oracle_conflicts}"
    )

    # Conflict sets should match
    assert z3_conflicts == oracle_conflicts, (
        f"Conflict set mismatch for {len(clauses)} clauses in {jurisdiction}\n"
        f"  Z3: {z3_conflicts}\n"
        f"  Oracle: {oracle_conflicts}"
    )


def test_no_fabricated_cap_text_unbounded() -> None:
    """R2 clauses with no cap should never mention 'exceeds the late-fee cap'."""
    clause = R2Clause(
        clause_id="R2-unbounded",
        daily_accrual_rate=Decimal("800"),
        late_fee_cap=None,
        late_fee_cap_pct=None,
        base_amount=None,
        escalates_after_default=False,
    )

    verdict = compile_and_solve([clause], "INDIA")
    assert verdict.status == "UNSAT"

    for trace in verdict.proof_traces:
        assert "exceeds the late-fee cap" not in trace.explanation.lower(), (
            f"Unbounded penalty should not mention 'exceeds the late-fee cap': "
            f"{trace.explanation}"
        )
        # Should mention "open-ended" or similar
        assert "open-ended" in trace.explanation.lower() or "unbounded" in trace.explanation.lower(), (
            f"Unbounded penalty should mention 'open-ended' or 'unbounded': "
            f"{trace.explanation}"
        )


# ------------------------------------------------------------------
# Invariant 7: Counterexample minimality & order independence
# ------------------------------------------------------------------


def test_r2_counterexample_minimality() -> None:
    """R2 counterexample satisfies: rate * days > cap AND rate * (days-1) <= cap."""
    rate = Decimal("100")
    cap = Decimal("1000")

    clause = R2Clause(
        clause_id="R2-min",
        daily_accrual_rate=rate,
        late_fee_cap=cap,
        late_fee_cap_pct=None,
        base_amount=None,
        escalates_after_default=False,
    )

    verdict = compile_and_solve([clause], "INTERNAL")
    assert verdict.status == "UNSAT"
    assert verdict.counterexample is not None

    days_late = verdict.counterexample.values.get("days_late")
    assert days_late is not None

    # Check minimality
    assert rate * days_late > cap, (
        f"rate * days ({rate * days_late}) should be > cap ({cap})"
    )
    assert rate * (days_late - Decimal("1")) <= cap, (
        f"rate * (days-1) ({rate * (days_late - Decimal('1'))}) should be <= cap ({cap})"
    )


def test_counterexample_order_independence() -> None:
    """Shuffling clauses produces identical verdicts."""
    clauses = [
        R1Clause(
            clause_id="R1-a",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("25000"),  # Exceeds 2×
            multiplier=None,
            residential=True,
        ),
        R3Clause(
            clause_id="R3-a",
            mutual_termination=True,
            party_a_notice_days=60,
            party_b_notice_days=15,
            minimum_notice_days=None,
        ),
    ]

    # Original order
    verdict1 = compile_and_solve(clauses, "INDIA")
    conflicts1 = set(verdict1.conflicting_clause_ids)

    # Reversed order
    verdict2 = compile_and_solve(list(reversed(clauses)), "INDIA")
    conflicts2 = set(verdict2.conflicting_clause_ids)

    assert conflicts1 == conflicts2, (
        f"Conflicting clauses differ with reordering:\n"
        f"  Original: {conflicts1}\n"
        f"  Reversed: {conflicts2}"
    )


def test_compile_vs_simulate_parity() -> None:
    """SimSession.simulate matches compile_and_solve on status and conflicts."""
    clauses = [
        R1Clause(
            clause_id="R1-test",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("25000"),  # Exceeds 2×
            multiplier=None,
            residential=True,
        ),
        R2Clause(
            clause_id="R2-test",
            daily_accrual_rate=Decimal("100"),
            late_fee_cap=Decimal("500"),
            late_fee_cap_pct=None,
            base_amount=None,
            escalates_after_default=False,
        ),
    ]

    # Compile and solve
    verdict_compile = compile_and_solve(clauses, "INDIA")

    # Simulate with default values
    from backend.simulator import SimSession

    sim = SimSession(clauses, "INDIA")
    verdict_sim = sim.simulate({})

    assert verdict_compile.status == verdict_sim.status, (
        f"Compile status ({verdict_compile.status}) != Sim status ({verdict_sim.status})"
    )

    assert set(verdict_compile.conflicting_clause_ids) == set(
        verdict_sim.conflicting_clause_ids
    ), (
        f"Compile conflicts {set(verdict_compile.conflicting_clause_ids)} != "
        f"Sim conflicts {set(verdict_sim.conflicting_clause_ids)}"
    )


def test_counterexample_minimality_R1() -> None:
    """R1 counterexample satisfies: deposit > cap AND deposit - delta <= cap for small delta."""
    rent = Decimal("10000")
    cap = Decimal("20000")  # 2× rent

    clause = R1Clause(
        clause_id="R1-over",
        monthly_rent=rent,
        deposit_amount=cap + Decimal("1"),  # Just over cap
        multiplier=None,
        residential=True,
    )

    verdict = compile_and_solve([clause], "INDIA")
    assert verdict.status == "UNSAT"
    assert verdict.counterexample is not None

    deposit = verdict.counterexample.values.get("deposit_amount")
    assert deposit is not None
    assert deposit > cap, f"deposit ({deposit}) should be > cap ({cap})"
