"""Property-based tests for backend/compiler.py and backend/simulator.py.

Feature: proof-clause
Tests: Properties 1, 10, 12 (Tasks 4.7, 4.8, 6.3)

Property 1  — Clause permutation invariance        (Req 13.1)
Property 10 — SimSession.simulate consistency       (Req 8.1, 8.3, 8.4)
Property 12 — Compiler determinism                  (Req 14.4)

All tests run with zero network or LLM calls.
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from backend.compiler import compile_and_solve, compile_contract
from backend.models import (
    Clause,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
)
from backend.simulator import SimSession

# ---------------------------------------------------------------------------
# Bounded Hypothesis strategies  (st_r1 … st_r6, st_clauses, st_jurisdiction)
# ---------------------------------------------------------------------------

# Small positive Decimals for monetary amounts (avoid Z3 performance issues
# with very large rationals while ensuring a diverse range of SAT/UNSAT inputs)
_pos_money = st.decimals(min_value="1", max_value="100000", places=2, allow_nan=False, allow_infinity=False)
_pos_rate = st.decimals(min_value="0", max_value="1000", places=2, allow_nan=False, allow_infinity=False)
_pos_int = st.integers(min_value=1, max_value=365)
_pct = st.decimals(min_value="0", max_value="100", places=2, allow_nan=False, allow_infinity=False)
_uptime_pct = st.decimals(min_value="90", max_value="100", places=2, allow_nan=False, allow_infinity=False)
# Generate clause IDs deterministically to avoid empty-string edge cases
_clause_id = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=2, max_size=12)


def st_jurisdiction() -> st.SearchStrategy[Jurisdiction]:
    return st.sampled_from(["INDIA", "US_CA", "INTERNAL"])


def st_r1() -> st.SearchStrategy[R1Clause]:
    return st.builds(
        R1Clause,
        clause_id=_clause_id.map(lambda s: f"R1-{s}"),
        monthly_rent=_pos_money,
        deposit_amount=_pos_money,
        multiplier=st.one_of(st.none(), _pos_money),
        residential=st.booleans(),
        quote_span=st.none(),
    )


def st_r2() -> st.SearchStrategy[R2Clause]:
    # Build only clauses with a flat late_fee_cap so the encoding is fully determined
    return st.builds(
        R2Clause,
        clause_id=_clause_id.map(lambda s: f"R2-{s}"),
        late_fee_cap=_pos_money,
        late_fee_cap_pct=st.none(),
        base_amount=st.none(),
        daily_accrual_rate=_pos_rate,
        escalates_after_default=st.booleans(),
        escalated_rate=st.one_of(st.none(), _pos_rate),
        quote_span=st.none(),
    )


def st_r3() -> st.SearchStrategy[R3Clause]:
    return st.builds(
        R3Clause,
        clause_id=_clause_id.map(lambda s: f"R3-{s}"),
        mutual_termination=st.booleans(),
        party_a_notice_days=_pos_int,
        party_b_notice_days=_pos_int,
        minimum_notice_days=st.one_of(st.none(), _pos_int),
        quote_span=st.none(),
    )


def st_r4() -> st.SearchStrategy[R4Clause]:
    return st.builds(
        R4Clause,
        clause_id=_clause_id.map(lambda s: f"R4-{s}"),
        opt_out_days=_pos_int,
        billing_cycle_days=_pos_int,
        pre_debit_notice_hours=st.one_of(st.none(), st.integers(min_value=0, max_value=48)),
        recurring_debit_amount=st.one_of(st.none(), _pos_money),
        afa_enabled=st.booleans(),
        cancellation_mechanism=st.one_of(st.none(), st.text(min_size=0, max_size=50)),
        quote_span=st.none(),
    )


def st_r5() -> st.SearchStrategy[R5Clause]:
    return st.builds(
        R5Clause,
        clause_id=_clause_id.map(lambda s: f"R5-{s}"),
        aggregate_liability_cap=_pos_money,
        indemnity_uncapped=st.booleans(),
        carve_out_link=st.one_of(st.none(), st.text(min_size=0, max_size=50)),
        quote_span=st.none(),
    )


def st_r6() -> st.SearchStrategy[R6Clause]:
    return st.builds(
        R6Clause,
        clause_id=_clause_id.map(lambda s: f"R6-{s}"),
        uptime_percent=_uptime_pct,
        excluded_maintenance_minutes=st.decimals(
            min_value="0", max_value="500", places=2, allow_nan=False, allow_infinity=False
        ),
        quote_span=st.none(),
    )


def st_clauses() -> st.SearchStrategy[list[Clause]]:
    """Generate a list of 1–6 clauses, at most one per clause type.

    Duplicate-type clauses share Z3 variables in the encoding, which makes
    minimal UNSAT cores order-dependent; the design (and the presets) use at
    most one clause of each type.  Generating a permutation of a type subset
    also guarantees coverage of all six types across runs.
    """
    return st.sets(
        st.sampled_from(["R1", "R2", "R3", "R4", "R5", "R6"]),
        min_size=1,
        max_size=6,
    ).flatmap(lambda types: _clauses_from_types(tuple(types)))


def _clauses_from_types(types: tuple[str, ...]) -> st.SearchStrategy[list[Clause]]:
    by_type = {
        "R1": st_r1(),
        "R2": st_r2(),
        "R3": st_r3(),
        "R4": st_r4(),
        "R5": st_r5(),
        "R6": st_r6(),
    }
    strategies = [by_type[t] for t in types]
    # st.tuples keeps a fixed order matching `types`
    return st.tuples(*strategies).map(list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _unique_ids(clauses: list[Clause]) -> list[Clause]:
    """Assign unique clause IDs to avoid conflicts when clauses share an ID."""
    seen: set[str] = set()
    out: list[Clause] = []
    for i, c in enumerate(clauses):
        if c.clause_id in seen:
            # Re-create with a unique suffix
            new_id = f"{c.clause_id}-{i}"
            c = c.model_copy(update={"clause_id": new_id})
        seen.add(c.clause_id)
        out.append(c)
    return out


def _verdict_eq_ignoring_session(v1, v2) -> bool:
    """Compare two verdicts ignoring session_id."""
    return (
        v1.status == v2.status
        and set(v1.conflicting_clause_ids) == set(v2.conflicting_clause_ids)
    )


# ---------------------------------------------------------------------------
# Property 1 — Clause permutation invariance
# Feature: proof-clause, Property 1: permutation invariance
# Validates: Requirement 13.1
# ---------------------------------------------------------------------------

@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p1_clause_permutation_invariance(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """The set of conflicting clause IDs must be order-independent.

    For any valid clause list, compiling+solving in the original order and in
    a permuted order must yield identical *sets* of conflicting clause IDs.
    This property holds UNCONDITIONALLY - no assume() restrictions.
    """
    clauses = _unique_ids(clauses)
    if len(clauses) < 2:
        return  # trivially invariant with one clause

    # Precondition: at most one clause per type
    # (duplicate-type clauses share Z3 variables and may produce different cores)
    type_counts: dict[str, int] = {}
    for c in clauses:
        t = c.type
        type_counts[t] = type_counts.get(t, 0) + 1
    if not all(v == 1 for v in type_counts.values()):
        return

    verdict_original = compile_and_solve(clauses, jurisdiction)

    # Create a permuted copy (reverse is a simple, deterministic permutation)
    permuted = list(reversed(clauses))
    verdict_permuted = compile_and_solve(permuted, jurisdiction)

    assert verdict_original.status == verdict_permuted.status, (
        f"Status differs after permutation: "
        f"{verdict_original.status} vs {verdict_permuted.status}"
    )
    assert set(verdict_original.conflicting_clause_ids) == set(
        verdict_permuted.conflicting_clause_ids
    ), (
        f"Conflicting IDs differ after permutation:\n"
        f"  original  = {sorted(verdict_original.conflicting_clause_ids)}\n"
        f"  permuted  = {sorted(verdict_permuted.conflicting_clause_ids)}\n"
        f"  clauses   = {[(c.clause_id, c.type) for c in clauses]}\n"
        f"  jurisdiction = {jurisdiction}"
    )


# ---------------------------------------------------------------------------
# Property 12 — Compiler determinism
# Feature: proof-clause, Property 12: compiler determinism
# Validates: Requirement 14.4
# ---------------------------------------------------------------------------

@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p12_compiler_determinism(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """Compiling the same inputs twice must produce identical Z3 s-expressions.

    Calls ``compile_contract`` twice and asserts that the set of solver
    assertion s-expressions (obtained via ``solver.assertions()``) is
    textually identical.  This confirms zero randomness or external state.
    """
    clauses = _unique_ids(clauses)

    ctx1 = compile_contract(clauses, jurisdiction)
    ctx2 = compile_contract(clauses, jurisdiction)

    # Z3's Solver.assertions() returns an AstVector; convert to sorted string set
    sexprs1 = sorted(str(a) for a in ctx1.solver.assertions())
    sexprs2 = sorted(str(a) for a in ctx2.solver.assertions())

    assert sexprs1 == sexprs2, (
        f"Compiler produced different assertion sets on two calls:\n"
        f"  diff (in first only):  {set(sexprs1) - set(sexprs2)}\n"
        f"  diff (in second only): {set(sexprs2) - set(sexprs1)}"
    )


# ---------------------------------------------------------------------------
# Property 10 — SimSession.simulate consistency with fresh compile+solve
# Feature: proof-clause, Property 10: simulate consistency
# Validates: Requirements 8.1, 8.3, 8.4
# ---------------------------------------------------------------------------

@given(
    clauses=st_clauses(),
    jurisdiction=st_jurisdiction(),
    deposit_override=st.one_of(st.none(), _pos_money),
    party_a_override=st.one_of(st.none(), _pos_int.map(Decimal)),
    party_b_override=st.one_of(st.none(), _pos_int.map(Decimal)),
)
@settings(max_examples=100)
def test_p10_simulate_consistency(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
    deposit_override: Decimal | None,
    party_a_override: Decimal | None,
    party_b_override: Decimal | None,
) -> None:
    """SimSession.simulate(overrides) verdict status must match fresh compile+solve.

    For clause-field overrides (deposit_amount, party_a_notice_days,
    party_b_notice_days), assert that the Verdict status returned by
    ``SimSession.simulate`` equals the status of a fresh ``compile_and_solve``
    with those override values substituted into the corresponding clause fields.

    When no overrides are supplied, simulate({}) must match the fresh compile
    result exactly (SimSession fills defaults from the original clause fields).
    """
    clauses = _unique_ids(clauses)

    # Build overrides dict (only the three user-adjustable slider fields)
    overrides: dict[str, Decimal] = {}
    if deposit_override is not None:
        overrides["deposit_amount"] = deposit_override
    if party_a_override is not None:
        overrides["party_a_notice_days"] = party_a_override
    if party_b_override is not None:
        overrides["party_b_notice_days"] = party_b_override

    # SimSession verdict (defaults from clause fields, overrides on top)
    session = SimSession(clauses, jurisdiction)
    sim_verdict = session.simulate(overrides)

    # Build fresh substituted clause list and solve
    sub_clauses = _substitute_overrides(clauses, overrides)
    fresh_verdict = compile_and_solve(sub_clauses, jurisdiction)

    assert sim_verdict.status == fresh_verdict.status, (
        f"simulate vs fresh solve status mismatch:\n"
        f"  simulate status = {sim_verdict.status}\n"
        f"  fresh status    = {fresh_verdict.status}\n"
        f"  overrides       = {overrides}\n"
        f"  jurisdiction    = {jurisdiction}\n"
        f"  clauses         = {[(c.clause_id, c.type) for c in clauses]}"
    )


def _substitute_overrides(
    clauses: list[Clause],
    overrides: dict[str, Decimal],
) -> list[Clause]:
    """Return a new clause list with override values substituted into fields."""
    result: list[Clause] = []
    for clause in clauses:
        updates: dict = {}
        if isinstance(clause, R1Clause) and "deposit_amount" in overrides:
            updates["deposit_amount"] = overrides["deposit_amount"]
        if isinstance(clause, R3Clause):
            if "party_a_notice_days" in overrides:
                updates["party_a_notice_days"] = int(overrides["party_a_notice_days"])
            if "party_b_notice_days" in overrides:
                updates["party_b_notice_days"] = int(overrides["party_b_notice_days"])
        result.append(clause.model_copy(update=updates) if updates else clause)
    return result


# ---------------------------------------------------------------------------
# Property 10 (R2 special) — days_late slider flips SAT/UNSAT at exact threshold
# ---------------------------------------------------------------------------

class TestR2DaysLateThreshold:
    """Verify that the days_late slider flips exactly at the first contradiction day."""

    def test_r2_days_late_flip_at_min_day(self) -> None:
        """days_late = min_day → UNSAT; days_late = min_day - 1 → SAT."""
        # rate=100, cap=500 → min_day = floor(500/100)+1 = 6
        clause = R2Clause(
            clause_id="R2-flip",
            daily_accrual_rate=Decimal("100"),
            late_fee_cap=Decimal("500"),
            escalates_after_default=False,
        )
        session = SimSession([clause], "INTERNAL")

        # Exactly at threshold: UNSAT
        v_unsat = session.simulate({"days_late": Decimal("6")})
        assert v_unsat.status == "UNSAT", (
            f"Expected UNSAT at days_late=6 (min_day), got {v_unsat.status}"
        )

        # One below threshold: SAT
        v_sat = session.simulate({"days_late": Decimal("5")})
        assert v_sat.status == "SAT", (
            f"Expected SAT at days_late=5 (min_day-1), got {v_sat.status}"
        )

    def test_r2_days_late_above_threshold_unsat(self) -> None:
        """days_late > min_day must also be UNSAT."""
        clause = R2Clause(
            clause_id="R2-above",
            daily_accrual_rate=Decimal("50"),
            late_fee_cap=Decimal("200"),
            escalates_after_default=False,
        )
        # min_day = floor(200/50)+1 = 5
        session = SimSession([clause], "INTERNAL")
        for d in [5, 6, 10, 20]:
            v = session.simulate({"days_late": Decimal(str(d))})
            assert v.status == "UNSAT", (
                f"Expected UNSAT at days_late={d} (>= min_day=5), got {v.status}"
            )

    def test_r2_days_late_below_threshold_sat(self) -> None:
        """days_late < min_day must be SAT."""
        clause = R2Clause(
            clause_id="R2-below",
            daily_accrual_rate=Decimal("50"),
            late_fee_cap=Decimal("200"),
            escalates_after_default=False,
        )
        # min_day = 5
        session = SimSession([clause], "INTERNAL")
        for d in [1, 2, 3, 4]:
            v = session.simulate({"days_late": Decimal(str(d))})
            assert v.status == "SAT", (
                f"Expected SAT at days_late={d} (< min_day=5), got {v.status}"
            )

    @given(
        cap=st.decimals(min_value="10", max_value="10000", places=2, allow_nan=False, allow_infinity=False),
        rate=st.decimals(min_value="1", max_value="1000", places=2, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_r2_days_late_flip_property(self, cap: Decimal, rate: Decimal) -> None:
        """For any rate>0, min_day = floor(cap/rate)+1 is the exact flip point."""
        assume(rate > Decimal("0"))

        clause = R2Clause(
            clause_id="R2-prop",
            daily_accrual_rate=rate,
            late_fee_cap=cap,
            escalates_after_default=False,
        )
        min_day = int(cap / rate) + 1
        session = SimSession([clause], "INTERNAL")

        # At min_day: UNSAT
        v_at = session.simulate({"days_late": Decimal(str(min_day))})
        assert v_at.status == "UNSAT", (
            f"Expected UNSAT at min_day={min_day} (rate={rate}, cap={cap}), "
            f"got {v_at.status}"
        )

        # One below: SAT (only if min_day > 1)
        if min_day > 1:
            v_below = session.simulate({"days_late": Decimal(str(min_day - 1))})
            assert v_below.status == "SAT", (
                f"Expected SAT at min_day-1={min_day - 1} (rate={rate}, cap={cap}), "
                f"got {v_below.status}"
            )


# ---------------------------------------------------------------------------
# Multi-conflict test - R1 + R2 + R3 contradictions under INDIA
# Feature: proof-clause, Multi-conflict reporting (Req 7.2)
# ---------------------------------------------------------------------------

class TestMultiConflictReporting:
    """Verify that ALL conflicting clause IDs are collected for multi-conflict contracts."""

    def test_three_simultaneous_contradictions_india(self) -> None:
        """A contract with 3 simultaneous contradictions (R1 + R2 + R3) under INDIA.
        
        This test verifies that compile_and_solve returns ALL 3 conflicting clause IDs,
        3 proof traces, and counterexample values in a single Verdict.
        It also verifies that SimSession.simulate({}) matches exactly.
        """
        from backend.models import R1Clause, R2Clause, R3Clause, Verdict
        
        # R1: deposit 3× rent (violates India 2× cap)
        r1_clause = R1Clause(
            clause_id="R1-violation",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("30000"),  # 3× rent, violates 2× cap
            multiplier=Decimal("3"),
            residential=True,
        )
        
        # R2: daily accrual 100/day, cap 500 → breach at day 6
        r2_clause = R2Clause(
            clause_id="R2-violation",
            daily_accrual_rate=Decimal("100"),
            late_fee_cap=Decimal("500"),
            escalates_after_default=False,
        )
        
        # R3: asymmetric notice (60 vs 15 days) with mutual_termination=True
        r3_clause = R3Clause(
            clause_id="R3-violation",
            mutual_termination=True,
            party_a_notice_days=60,
            party_b_notice_days=15,
        )
        
        clauses = [r1_clause, r2_clause, r3_clause]
        
        # Compile and solve
        verdict = compile_and_solve(clauses, "INDIA")
        
        # Assert UNSAT status
        assert verdict.status == "UNSAT", (
            f"Expected UNSAT for 3 simultaneous contradictions, got {verdict.status}"
        )
        
        # Assert ALL 3 conflicting clause IDs are collected
        conflicting_ids = verdict.conflicting_clause_ids
        assert len(conflicting_ids) == 3, (
            f"Expected 3 conflicting clause IDs, got {len(conflicting_ids)}: {conflicting_ids}"
        )
        assert set(conflicting_ids) == {"R1-violation", "R2-violation", "R3-violation"}, (
            f"Unexpected conflicting IDs: {conflicting_ids}"
        )
        
        # Assert 3 proof traces
        assert len(verdict.proof_traces) == 3, (
            f"Expected 3 proof traces, got {len(verdict.proof_traces)}"
        )
        
        # Assert counterexample has values from all conflicting clauses
        assert verdict.counterexample is not None, "Expected counterexample for UNSAT verdict"
        ce_values = verdict.counterexample.values
        assert "deposit_amount" in ce_values, "Expected deposit_amount in counterexample"
        assert "days_late" in ce_values, "Expected days_late in counterexample"
        assert "party_a_notice_days" in ce_values, "Expected party_a_notice_days in counterexample"
        assert "party_b_notice_days" in ce_values, "Expected party_b_notice_days in counterexample"
        
        # Verify SimSession.simulate({}) matches exactly
        session = SimSession(clauses, "INDIA")
        sim_verdict = session.simulate({})
        
        assert sim_verdict.status == verdict.status, (
            f"SimSession status mismatch: {sim_verdict.status} vs {verdict.status}"
        )
        assert set(sim_verdict.conflicting_clause_ids) == set(verdict.conflicting_clause_ids), (
            f"SimSession conflicting IDs mismatch:\n"
            f"  compile_and_solve = {sorted(verdict.conflicting_clause_ids)}\n"
            f"  SimSession        = {sorted(sim_verdict.conflicting_clause_ids)}"
        )
        assert len(sim_verdict.proof_traces) == len(verdict.proof_traces), (
            f"SimSession proof traces count mismatch: {len(sim_verdict.proof_traces)} vs {len(verdict.proof_traces)}"
        )
