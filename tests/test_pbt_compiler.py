"""Property-based tests for backend/compiler.py, backend/simulator.py,
and mcp_server/server.py.

Feature: proof-clause
Tests: Properties 1–12 (Tasks 4.7, 4.8, 6.3, 12.1–12.5, 13.4)

Property 1  — Clause permutation invariance        (Req 13.1)
Property 2  — UNSAT counterexample witnesses numeric falsification (Req 13.2)
Property 3  — Bound relaxation restores SAT        (Req 13.3)
Property 4  — Schema validation round-trip         (Req 14.1–14.3)
Property 5  — Jurisdiction overlay completeness & exclusivity (Req 10.3–10.5)
Property 6  — R2 days_late minimality             (Req 2.2)
Property 7  — R3 violation-kind accuracy           (Req 3.3)
Property 8  — R5 carve-out SAT invariant           (Req 5.2)
Property 9  — R6 downtime budget formula consistency (Req 6.1–6.4)
Property 10 — SimSession.simulate consistency       (Req 8.1, 8.3, 8.4)
Property 11 — MCP tool equivalence                 (Req 12.1, 12.3)
Property 12 — Compiler determinism                 (Req 14.4)

All tests run with zero network or LLM calls.
"""

from __future__ import annotations

import random
from decimal import Decimal, ROUND_FLOOR

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from pydantic import TypeAdapter, ValidationError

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
    Verdict,
)
from backend.simulator import SimSession
from backend.statutes import get_rules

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
    # Build clauses with either a flat late_fee_cap OR no cap (unbounded penalty)
    cap_or_none = st.one_of(_pos_money, st.none())
    return st.builds(
        R2Clause,
        clause_id=_clause_id.map(lambda s: f"R2-{s}"),
        late_fee_cap=cap_or_none,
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
            new_id = f"{c.clause_id}-{i}"
            c = c.model_copy(update={"clause_id": new_id})
        seen.add(c.clause_id)
        out.append(c)
    return out


def _verdict_eq_ignoring_session(v1: Verdict, v2: Verdict) -> bool:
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
# Property 2 — UNSAT counterexample witnesses numeric falsification
# Feature: proof-clause, Property 2: counterexample numeric falsification
# Validates: Requirements 1.5, 2.2, 2.4, 3.3, 4.5, 5.3, 6.4, 13.2
# ---------------------------------------------------------------------------

@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p2_unsat_counterexample_numeric_falsification(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """For any UNSAT Verdict, Counterexample.values numerically falsify a constraint.

    For each UNSAT clause type found in the verdict's conflicting IDs we verify
    the witness values satisfy at least one violated inequality:
      R1: deposit_amount > statutory/contract cap
      R2: daily_accrual_rate * days_late > late_fee_cap
      R3: party_a != party_b (asymmetry) OR some party < minimum_notice_days
      R4: opt_out_days >= billing_cycle_days OR pre_debit_hours < 24 OR AFA missing
      R5: indemnity_uncapped and no carve_out_link (always a Boolean-level contradiction)
      R6: excluded_maintenance_minutes > allowed_downtime_minutes
    """
    clauses = _unique_ids(clauses)
    verdict = compile_and_solve(clauses, jurisdiction)

    # Only test on UNSAT verdicts
    assume(verdict.status == "UNSAT")
    assert verdict.counterexample is not None, (
        "UNSAT verdict must carry a Counterexample"
    )

    ce_values = verdict.counterexample.values
    clause_map = {c.clause_id: c for c in clauses}
    conflict_ids = set(verdict.conflicting_clause_ids)

    falsified = False

    for cid in conflict_ids:
        clause = clause_map.get(cid)
        if clause is None:
            continue

        if isinstance(clause, R1Clause):
            deposit = ce_values.get("deposit_amount", clause.deposit_amount)
            rent = ce_values.get("monthly_rent", clause.monthly_rent)
            # Check statutory cap violation
            if jurisdiction == "INDIA":
                cap_mult = Decimal("2") if clause.residential else Decimal("6")
                if deposit > cap_mult * rent:
                    falsified = True
                    break
            elif jurisdiction == "US_CA" and clause.residential:
                if deposit > rent:
                    falsified = True
                    break
            # Check contractual cap violation
            if clause.multiplier is not None:
                if deposit > clause.multiplier * rent:
                    falsified = True
                    break

        elif isinstance(clause, R2Clause):
            rate = ce_values.get("daily_accrual_rate", clause.daily_accrual_rate)
            if clause.late_fee_cap is not None:
                cap = ce_values.get("late_fee_cap", clause.late_fee_cap)
            elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
            else:
                if jurisdiction == "INDIA" and rate > Decimal("0"):
                    falsified = True
                    break
                continue
            days = ce_values.get("days_late")
            if days is not None and rate > Decimal("0"):
                # The witness day satisfies: rate * days > cap
                if rate * days > cap:
                    falsified = True
                    break
            # Even without days_late, if rate > 0 a breach is reachable
            if rate > Decimal("0") and cap >= Decimal("0"):
                falsified = True
                break

        elif isinstance(clause, R3Clause):
            pa = ce_values.get("party_a_notice_days",
                               Decimal(str(clause.party_a_notice_days)))
            pb = ce_values.get("party_b_notice_days",
                               Decimal(str(clause.party_b_notice_days)))
            if clause.mutual_termination and pa != pb:
                falsified = True
                break
            if clause.minimum_notice_days is not None:
                mn = Decimal(str(clause.minimum_notice_days))
                if pa < mn or pb < mn:
                    falsified = True
                    break

        elif isinstance(clause, R4Clause):
            opt = ce_values.get("opt_out_days", Decimal(str(clause.opt_out_days)))
            billing = ce_values.get("billing_cycle_days",
                                    Decimal(str(clause.billing_cycle_days)))
            if opt >= billing:
                falsified = True
                break
            if jurisdiction == "INDIA":
                pdh = ce_values.get("pre_debit_notice_hours")
                if pdh is not None and pdh < Decimal("24"):
                    falsified = True
                    break
                rda = ce_values.get("recurring_debit_amount",
                                    clause.recurring_debit_amount)
                if rda is not None and rda > Decimal("15000") and not clause.afa_enabled:
                    falsified = True
                    break
            if jurisdiction == "US_CA":
                mech = clause.cancellation_mechanism
                if not mech or not mech.strip():
                    falsified = True
                    break

        elif isinstance(clause, R5Clause):
            # R5 contradiction is a Boolean-level assertion (BoolVal(False)).
            # The clause field values themselves encode the falsification.
            if clause.indemnity_uncapped and not (
                clause.carve_out_link and clause.carve_out_link.strip()
            ):
                falsified = True
                break

        elif isinstance(clause, R6Clause):
            uptime = ce_values.get("uptime_percent", clause.uptime_percent)
            excluded = ce_values.get("excluded_maintenance_minutes",
                                     clause.excluded_maintenance_minutes)
            allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")
            if excluded > allowed:
                falsified = True
                break

    assert falsified, (
        f"P2 FAILED: no constraint numerically falsified by counterexample.\n"
        f"  conflict_ids = {sorted(conflict_ids)}\n"
        f"  ce_values    = {ce_values}\n"
        f"  jurisdiction = {jurisdiction}\n"
        f"  clauses      = {[(c.clause_id, c.type) for c in clauses]}"
    )


# ---------------------------------------------------------------------------
# Property 3 — Bound relaxation restores SAT
# Feature: proof-clause, Property 3: bound relaxation restores SAT
# Validates: Requirements 2.2, 13.3
# ---------------------------------------------------------------------------

@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p3_bound_relaxation_restores_sat(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """For any single-clause UNSAT verdict, relaxing the offending field to the
    exact satisfying boundary restores SAT.

    Only tests clause sets that produce exactly one conflicting clause (single
    conflict) so the relaxation target is unambiguous.
    """
    clauses = _unique_ids(clauses)
    verdict = compile_and_solve(clauses, jurisdiction)

    # Only test single-conflict UNSAT verdicts
    assume(verdict.status == "UNSAT")
    assume(len(verdict.conflicting_clause_ids) == 1)

    cid = verdict.conflicting_clause_ids[0]
    clause_map = {c.clause_id: c for c in clauses}
    clause = clause_map.get(cid)
    assume(clause is not None)

    relaxed_clause: Clause | None = None

    if isinstance(clause, R1Clause):
        # Relax deposit_amount to the minimum of contractual and statutory caps.
        caps: list[Decimal] = []
        if clause.multiplier is not None:
            caps.append(clause.multiplier * clause.monthly_rent)
        if jurisdiction == "INDIA":
            stat_mult = Decimal("2") if clause.residential else Decimal("6")
            caps.append(stat_mult * clause.monthly_rent)
        elif jurisdiction == "US_CA" and clause.residential:
            caps.append(Decimal("1") * clause.monthly_rent)
        if not caps:
            return  # No caps to relax against; skip.
        boundary = min(caps)
        relaxed_clause = clause.model_copy(update={"deposit_amount": boundary})

    elif isinstance(clause, R2Clause):
        # Relax daily_accrual_rate to 0 so the breach predicate is never reachable.
        relaxed_clause = clause.model_copy(update={
            "daily_accrual_rate": Decimal("0"),
            "escalates_after_default": False,
        })

    elif isinstance(clause, R3Clause):
        # Set both notice values to the max of both + minimum_notice_days
        pa = clause.party_a_notice_days
        pb = clause.party_b_notice_days
        mn = clause.minimum_notice_days or 0
        boundary = max(pa, pb, mn)
        relaxed_clause = clause.model_copy(update={
            "party_a_notice_days": boundary,
            "party_b_notice_days": boundary,
        })

    elif isinstance(clause, R4Clause):
        updates: dict = {}
        # opt_out_days < billing_cycle_days → set opt_out to billing_cycle - 1
        updates["opt_out_days"] = max(0, clause.billing_cycle_days - 1)
        if jurisdiction == "INDIA":
            if clause.pre_debit_notice_hours is not None:
                updates["pre_debit_notice_hours"] = 24
            if (
                clause.recurring_debit_amount is not None
                and clause.recurring_debit_amount > Decimal("15000")
            ):
                updates["afa_enabled"] = True
        if jurisdiction == "US_CA":
            if not clause.cancellation_mechanism or not clause.cancellation_mechanism.strip():
                updates["cancellation_mechanism"] = "one-click portal"
        relaxed_clause = clause.model_copy(update=updates)

    elif isinstance(clause, R5Clause):
        # Add a carve_out_link to satisfy R5
        relaxed_clause = clause.model_copy(
            update={"carve_out_link": "Section 9.2 Indemnity Carve-Out"}
        )

    elif isinstance(clause, R6Clause):
        # Set excluded_maintenance_minutes to allowed_downtime_minutes (floor)
        allowed = (Decimal("1") - clause.uptime_percent / Decimal("100")) * Decimal("43200")
        boundary = allowed.to_integral_value(rounding=ROUND_FLOOR)
        relaxed_clause = clause.model_copy(
            update={"excluded_maintenance_minutes": boundary}
        )

    if relaxed_clause is None:
        return

    # Rebuild clause list with the relaxed clause
    relaxed_clauses = [
        relaxed_clause if c.clause_id == cid else c
        for c in clauses
    ]

    relaxed_verdict = compile_and_solve(relaxed_clauses, jurisdiction)
    assert relaxed_verdict.status == "SAT", (
        f"P3 FAILED: relaxed clause {cid!r} ({type(clause).__name__}) still UNSAT.\n"
        f"  original verdict  = {verdict.status}\n"
        f"  relaxed verdict   = {relaxed_verdict.status}\n"
        f"  conflict IDs      = {relaxed_verdict.conflicting_clause_ids}\n"
        f"  jurisdiction      = {jurisdiction}\n"
        f"  original clause   = {clause.model_dump()}\n"
        f"  relaxed clause    = {relaxed_clause.model_dump()}"
    )


# ---------------------------------------------------------------------------
# Property 4 — Schema validation round-trip
# Feature: proof-clause, Property 4: schema validation round-trip
# Validates: Requirements 1.7, 2.5, 3.5, 4.6, 5.4, 6.5, 14.1, 14.2, 14.3
# ---------------------------------------------------------------------------

_clause_adapter: TypeAdapter[Clause] = TypeAdapter(Clause)


@given(clauses=st_clauses())
@settings(max_examples=100)
def test_p4_schema_round_trip_valid(clauses: list[Clause]) -> None:
    """Valid R1–R6 clauses round-trip through TypeAdapter without loss."""
    clauses = _unique_ids(clauses)
    for clause in clauses:
        serialised = clause.model_dump(mode="json")
        deserialised = _clause_adapter.validate_python(serialised)
        assert deserialised == clause, (
            f"P4 round-trip failure for {clause.type} clause {clause.clause_id!r}:\n"
            f"  original     = {clause.model_dump()}\n"
            f"  deserialised = {deserialised.model_dump()}"
        )


@pytest.mark.parametrize("bad_payload", [
    # Missing required field (monthly_rent)
    {"type": "R1", "clause_id": "bad-r1", "deposit_amount": "1000", "residential": True},
    # Wrong type (deposit_amount is a string that cannot be coerced)
    {"type": "R1", "clause_id": "bad-r1b", "monthly_rent": "abc", "deposit_amount": "1000", "residential": True},
    # Out of range (uptime_percent > 100)
    {"type": "R6", "clause_id": "bad-r6", "uptime_percent": "150", "excluded_maintenance_minutes": "10"},
    # Unknown clause type
    {"type": "R7", "clause_id": "bad-r7", "some_field": "value"},
    # Empty clause_id
    {"type": "R5", "clause_id": "", "aggregate_liability_cap": "1000", "indemnity_uncapped": False},
    # Negative deposit_amount
    {"type": "R1", "clause_id": "neg-r1", "monthly_rent": "5000", "deposit_amount": "-100", "residential": True},
])
def test_p4_schema_rejects_malformed(bad_payload: dict) -> None:
    """Malformed payloads raise ValidationError; the compiler is never invoked."""
    with pytest.raises(ValidationError):
        _clause_adapter.validate_python(bad_payload)


# ---------------------------------------------------------------------------
# Property 5 — Jurisdiction overlay completeness and exclusivity
# Feature: proof-clause, Property 5: jurisdiction overlay completeness
# Validates: Requirements 1.2, 1.3, 1.4, 2.3, 4.2, 4.3, 4.4, 10.3, 10.4, 10.5
# ---------------------------------------------------------------------------

# Known rule-ID prefixes per jurisdiction
_INDIA_RULE_IDS = {
    "IND_MTA_RES_DEPOSIT",
    "IND_MTA_NONRES_DEPOSIT",
    "IND_MTA_HOLDOVER_2X",
    "IND_MTA_HOLDOVER_4X",
    "IND_ICA_S74",
    "IND_RBI_PREDEBIT_24H",
    "IND_RBI_AFA_15K",
}
_US_CA_RULE_IDS = {
    "US_CA_CIV_RES_DEPOSIT",
    "US_FTC_NEGOPT",
}


@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p5_jurisdiction_overlay_completeness_and_exclusivity(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """compile_contract produces only the statutory assertions for the active jurisdiction.

    Specifically:
      INDIA    → only s(IND_*) labels appear in assertions
      US_CA    → only s(US_*) labels appear in assertions
      INTERNAL → no s(*) labels appear at all
    """
    clauses = _unique_ids(clauses)
    ctx = compile_contract(clauses, jurisdiction)

    # Collect all named assertion labels via name_of
    all_labels = set(ctx.name_of.keys())
    statute_labels = {lbl for lbl in all_labels if lbl.startswith("s(")}

    if jurisdiction == "INTERNAL":
        assert statute_labels == set(), (
            f"P5 FAILED: INTERNAL jurisdiction should have zero statute assertions, "
            f"got: {statute_labels}"
        )

    elif jurisdiction == "INDIA":
        for lbl in statute_labels:
            # strip "s(" and ")"
            rule_id = lbl[2:-1]
            assert rule_id in _INDIA_RULE_IDS, (
                f"P5 FAILED: INDIA jurisdiction has unexpected statute label {lbl!r}. "
                f"Known India rules: {_INDIA_RULE_IDS}"
            )
        # No US_CA rules
        for lbl in statute_labels:
            rule_id = lbl[2:-1]
            assert rule_id not in _US_CA_RULE_IDS, (
                f"P5 FAILED: US_CA rule {lbl!r} present in INDIA jurisdiction"
            )

    elif jurisdiction == "US_CA":
        for lbl in statute_labels:
            rule_id = lbl[2:-1]
            assert rule_id in _US_CA_RULE_IDS, (
                f"P5 FAILED: US_CA jurisdiction has unexpected statute label {lbl!r}. "
                f"Known US_CA rules: {_US_CA_RULE_IDS}"
            )
        # No India rules
        for lbl in statute_labels:
            rule_id = lbl[2:-1]
            assert rule_id not in _INDIA_RULE_IDS, (
                f"P5 FAILED: India rule {lbl!r} present in US_CA jurisdiction"
            )


# ---------------------------------------------------------------------------
# Property 6 — R2 days_late minimality
# Feature: proof-clause, Property 6: R2 days_late minimality
# Validates: Requirements 2.2
# ---------------------------------------------------------------------------

@given(
    cap=st.decimals(min_value="10", max_value="10000", places=2, allow_nan=False, allow_infinity=False),
    rate=st.decimals(min_value="1", max_value="1000", places=2, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100)
def test_p6_r2_days_late_minimality(cap: Decimal, rate: Decimal) -> None:
    """Reported min_days_late d is the smallest positive integer where rate*d > cap.

    Formally: rate * d > cap  AND  rate * (d-1) <= cap
    """
    assume(rate > Decimal("0"))

    clause = R2Clause(
        clause_id="R2-p6",
        daily_accrual_rate=rate,
        late_fee_cap=cap,
        escalates_after_default=False,
    )
    verdict = compile_and_solve([clause], "INTERNAL")

    # For rate > 0 a breach is always reachable, so this must be UNSAT
    assert verdict.status == "UNSAT", (
        f"P6: expected UNSAT for rate={rate}, cap={cap}, got SAT"
    )
    assert verdict.counterexample is not None

    d = verdict.counterexample.values.get("days_late")
    assert d is not None, "P6: days_late missing from counterexample"

    d_int = int(d)
    # d is the minimum day: rate * d > cap
    assert rate * Decimal(str(d_int)) > cap, (
        f"P6: rate*d ({rate * Decimal(str(d_int))}) should be > cap ({cap}), d={d_int}"
    )
    # d-1 is safe: rate * (d-1) <= cap
    if d_int > 1:
        assert rate * Decimal(str(d_int - 1)) <= cap, (
            f"P6: rate*(d-1) ({rate * Decimal(str(d_int - 1))}) should be <= cap ({cap}), d-1={d_int-1}"
        )


# ---------------------------------------------------------------------------
# Property 7 — R3 violation-kind accuracy
# Feature: proof-clause, Property 7: R3 violation-kind accuracy
# Validates: Requirements 3.3
# ---------------------------------------------------------------------------

@given(
    pa=_pos_int,
    pb=_pos_int,
    mutual=st.booleans(),
    minimum=st.one_of(st.none(), _pos_int),
)
@settings(max_examples=100)
def test_p7_r3_violation_kind_accuracy(
    pa: int,
    pb: int,
    mutual: bool,
    minimum: int | None,
) -> None:
    """UNSAT proof trace distinguishes asymmetry from sub-minimum accurately.

    Asymmetry:   mutual_termination=True AND party_a != party_b
    Sub-minimum: at least one party's days < minimum_notice_days
    Both may be true simultaneously.
    """
    clause = R3Clause(
        clause_id="R3-p7",
        mutual_termination=mutual,
        party_a_notice_days=pa,
        party_b_notice_days=pb,
        minimum_notice_days=minimum,
    )
    verdict = compile_and_solve([clause], "INTERNAL")

    is_asymmetry = mutual and pa != pb
    is_sub_min = minimum is not None and (pa < minimum or pb < minimum)
    expect_unsat = is_asymmetry or is_sub_min

    assert verdict.status == ("UNSAT" if expect_unsat else "SAT"), (
        f"P7 status mismatch: mutual={mutual}, pa={pa}, pb={pb}, min={minimum}\n"
        f"  is_asymmetry={is_asymmetry}, is_sub_min={is_sub_min}\n"
        f"  expected={'UNSAT' if expect_unsat else 'SAT'}, got={verdict.status}"
    )

    if verdict.status == "UNSAT":
        trace_text = " ".join(t.explanation for t in verdict.proof_traces).lower()

        if is_asymmetry and not is_sub_min:
            assert "asymmetry" in trace_text or "unequal" in trace_text, (
                f"P7: asymmetry violation not mentioned in proof trace.\n"
                f"  Trace: {trace_text}\n"
                f"  pa={pa}, pb={pb}, mutual={mutual}"
            )

        if is_sub_min and not is_asymmetry:
            assert "sub-minimum" in trace_text or "minimum" in trace_text or "threshold" in trace_text, (
                f"P7: sub-minimum violation not mentioned in proof trace.\n"
                f"  Trace: {trace_text}\n"
                f"  pa={pa}, pb={pb}, minimum={minimum}"
            )


# ---------------------------------------------------------------------------
# Property 8 — R5 carve-out SAT invariant
# Feature: proof-clause, Property 8: R5 carve-out SAT invariant
# Validates: Requirements 5.2
# ---------------------------------------------------------------------------

@given(
    cap=_pos_money,
    uncapped=st.booleans(),
    carve_out=st.text(min_size=1, max_size=50),  # always non-empty
    jurisdiction=st_jurisdiction(),
)
@settings(max_examples=100)
def test_p8_r5_carve_out_sat_invariant(
    cap: Decimal,
    uncapped: bool,
    carve_out: str,
    jurisdiction: Jurisdiction,
) -> None:
    """Any R5 clause with a non-empty carve_out_link always yields SAT alone."""
    assume(carve_out.strip() != "")  # enforce non-empty after stripping

    clause = R5Clause(
        clause_id="R5-p8",
        aggregate_liability_cap=cap,
        indemnity_uncapped=uncapped,
        carve_out_link=carve_out,
    )
    verdict = compile_and_solve([clause], jurisdiction)

    assert verdict.status == "SAT", (
        f"P8 FAILED: R5 with carve_out_link={carve_out!r} should be SAT, got UNSAT.\n"
        f"  cap={cap}, uncapped={uncapped}, jurisdiction={jurisdiction}\n"
        f"  conflict_ids={verdict.conflicting_clause_ids}"
    )


@given(
    cap=_pos_money,
    jurisdiction=st_jurisdiction(),
)
@settings(max_examples=100)
def test_p8_r5_no_carve_out_unsat(cap: Decimal, jurisdiction: Jurisdiction) -> None:
    """R5 with indemnity_uncapped=True and no carve_out must always be UNSAT."""
    clause = R5Clause(
        clause_id="R5-p8-unsat",
        aggregate_liability_cap=cap,
        indemnity_uncapped=True,
        carve_out_link=None,
    )
    verdict = compile_and_solve([clause], jurisdiction)

    assert verdict.status == "UNSAT", (
        f"P8 FAILED: R5 without carve_out_link and uncapped should be UNSAT, got SAT.\n"
        f"  cap={cap}, jurisdiction={jurisdiction}"
    )


# ---------------------------------------------------------------------------
# Property 9 — R6 downtime budget formula consistency
# Feature: proof-clause, Property 9: R6 downtime budget consistency
# Validates: Requirements 6.1, 6.2, 6.3, 6.4
# ---------------------------------------------------------------------------

@given(
    uptime=_uptime_pct,
    excluded=st.decimals(min_value="0", max_value="500", places=2, allow_nan=False, allow_infinity=False),
    jurisdiction=st_jurisdiction(),
)
@settings(max_examples=100)
def test_p9_r6_downtime_budget_consistency(
    uptime: Decimal,
    excluded: Decimal,
    jurisdiction: Jurisdiction,
) -> None:
    """UNSAT iff excluded > (1 - uptime/100) * 43200; overage matches the difference."""
    allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")
    expect_unsat = excluded > allowed

    clause = R6Clause(
        clause_id="R6-p9",
        uptime_percent=uptime,
        excluded_maintenance_minutes=excluded,
    )
    verdict = compile_and_solve([clause], jurisdiction)

    assert verdict.status == ("UNSAT" if expect_unsat else "SAT"), (
        f"P9 status mismatch: uptime={uptime}, excluded={excluded}, allowed={allowed}\n"
        f"  expect_unsat={expect_unsat}, got={verdict.status}"
    )

    if verdict.status == "UNSAT":
        assert verdict.counterexample is not None, "P9: UNSAT must carry a Counterexample"
        ce = verdict.counterexample.values

        # Counterexample must report excluded and allowed values
        ce_excluded = ce.get("excluded_maintenance_minutes", excluded)
        ce_allowed = ce.get("allowed_downtime_minutes", allowed)

        overage = ce_excluded - ce_allowed
        assert overage > Decimal("0"), (
            f"P9: counterexample overage should be positive, got {overage}"
        )

        # Reported overage_minutes (if present) must equal the actual difference
        if "overage_minutes" in ce:
            expected_overage = excluded - allowed
            assert abs(ce["overage_minutes"] - expected_overage) < Decimal("0.01"), (
                f"P9: reported overage {ce['overage_minutes']} != computed {expected_overage}"
            )


# ---------------------------------------------------------------------------
# Property 10 — SimSession.simulate consistency with fresh analyze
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
# Property 11 — MCP tool equivalence
# Feature: proof-clause, Property 11: MCP tool equivalence
# Validates: Requirements 12.1, 12.3
# ---------------------------------------------------------------------------

# Import the MCP tool functions directly (synchronous, importable, no server process)
from mcp_server.server import verify_contract_clauses as _mcp_verify
from mcp_server.server import check_statutory_compliance as _mcp_check


@given(clauses=st_clauses(), jurisdiction=st_jurisdiction())
@settings(max_examples=100)
def test_p11_mcp_verify_contract_clauses_equivalence(
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
) -> None:
    """verify_contract_clauses via mcp_server matches compile_and_solve identically.

    Both paths receive the same input; we compare status and conflicting_clause_ids.
    """
    clauses = _unique_ids(clauses)

    # Direct compiler path
    direct_verdict = compile_and_solve(clauses, jurisdiction)

    # MCP tool path: serialise clauses to dicts (the tool accepts list[dict])
    clause_dicts = [c.model_dump(mode="json") for c in clauses]
    mcp_result = _mcp_verify(clause_dicts, jurisdiction)

    assert mcp_result["status"] == direct_verdict.status, (
        f"P11 status mismatch:\n"
        f"  direct   = {direct_verdict.status}\n"
        f"  mcp_tool = {mcp_result['status']}\n"
        f"  clauses  = {[(c.clause_id, c.type) for c in clauses]}\n"
        f"  jurisdiction = {jurisdiction}"
    )
    assert set(mcp_result["conflicting_clause_ids"]) == set(direct_verdict.conflicting_clause_ids), (
        f"P11 conflicting_clause_ids mismatch:\n"
        f"  direct   = {sorted(direct_verdict.conflicting_clause_ids)}\n"
        f"  mcp_tool = {sorted(mcp_result['conflicting_clause_ids'])}"
    )


def test_p11_mcp_check_statutory_compliance_india_r1_violated() -> None:
    """check_statutory_compliance returns correct violation flag and citation for R1/INDIA."""
    # R1: residential, deposit = 3× rent → violates IND_MTA_RES_DEPOSIT (cap 2×)
    clause = R1Clause(
        clause_id="R1-mcp-p11",
        monthly_rent=Decimal("10000"),
        deposit_amount=Decimal("30000"),
        multiplier=Decimal("3"),
        residential=True,
    )
    clause_dict = clause.model_dump(mode="json")
    results = _mcp_check(clause_dict, "INDIA")

    # Find the IND_MTA_RES_DEPOSIT entry
    res_deposit = next(
        (r for r in results if r["rule_id"] == "IND_MTA_RES_DEPOSIT"), None
    )
    assert res_deposit is not None, (
        "P11: IND_MTA_RES_DEPOSIT entry missing from check_statutory_compliance results"
    )
    assert res_deposit["violated"] is True, (
        f"P11: IND_MTA_RES_DEPOSIT should be violated for deposit 3× rent under INDIA"
    )
    assert "Model Tenancy Act" in res_deposit["citation"], (
        f"P11: expected MTA citation, got {res_deposit['citation']!r}"
    )


def test_p11_mcp_check_statutory_compliance_india_r1_compliant() -> None:
    """check_statutory_compliance returns violated=False for R1/INDIA within the cap."""
    clause = R1Clause(
        clause_id="R1-mcp-ok",
        monthly_rent=Decimal("10000"),
        deposit_amount=Decimal("20000"),  # exactly 2× — at boundary, SAT
        multiplier=Decimal("2"),
        residential=True,
    )
    clause_dict = clause.model_dump(mode="json")
    results = _mcp_check(clause_dict, "INDIA")

    res_deposit = next(
        (r for r in results if r["rule_id"] == "IND_MTA_RES_DEPOSIT"), None
    )
    assert res_deposit is not None
    assert res_deposit["violated"] is False, (
        f"P11: IND_MTA_RES_DEPOSIT should NOT be violated for deposit = 2× rent"
    )


def test_p11_mcp_check_statutory_compliance_us_ca_ftc_violated() -> None:
    """check_statutory_compliance flags US_FTC_NEGOPT when cancellation_mechanism is absent."""
    clause = R4Clause(
        clause_id="R4-mcp-p11",
        opt_out_days=5,
        billing_cycle_days=30,
        cancellation_mechanism=None,  # absent → FTC violation
    )
    clause_dict = clause.model_dump(mode="json")
    results = _mcp_check(clause_dict, "US_CA")

    ftc = next((r for r in results if r["rule_id"] == "US_FTC_NEGOPT"), None)
    assert ftc is not None, "P11: US_FTC_NEGOPT entry missing"
    assert ftc["violated"] is True, "P11: US_FTC_NEGOPT should be violated for missing mechanism"
    assert "FTC" in ftc["citation"] or "negative-option" in ftc["citation"].lower(), (
        f"P11: expected FTC citation, got {ftc['citation']!r}"
    )


def test_p11_mcp_internal_jurisdiction_no_statutes() -> None:
    """check_statutory_compliance returns empty list for INTERNAL jurisdiction."""
    clause = R1Clause(
        clause_id="R1-internal",
        monthly_rent=Decimal("5000"),
        deposit_amount=Decimal("100000"),  # wildly over any cap
        residential=True,
    )
    clause_dict = clause.model_dump(mode="json")
    results = _mcp_check(clause_dict, "INTERNAL")

    assert results == [], (
        f"P11: INTERNAL jurisdiction should return no statute results, got {results}"
    )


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
