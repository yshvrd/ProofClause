"""SimSession — <50 ms incremental re-solve via Z3 push/pop.

Design
------
SimSession holds the *base* Z3 Solver containing only relational and
statutory constraints.  Slider-overridable variables (``deposit_amount``,
``days_late``, ``party_a_notice_days``, ``party_b_notice_days``) are
intentionally **not** bound in the base solver — they remain free variables.

Each ``simulate(overrides)`` call:
1. Pushes a Z3 scope.
2. Asserts all merged slider values as ``assert_and_track`` inside that scope.
3. Calls ``solver.check()``.
4. Pops the scope (regardless of result), restoring the base solver state.

This guarantees that the base solver is never mutated by slider changes, so
moving a slider back below the contradiction threshold cleanly restores SAT.

UNSAT core strategy
~~~~~~~~~~~~~~~~~~~
Z3's ``unsat_core()`` returns ONE minimal unsatisfiable subset — not all
conflicting clauses.  To report ALL conflicting clauses, ``simulate()`` re-checks
each clause individually under its own push/pop after the combined check, and
unions the results.

Counterexample strategy
~~~~~~~~~~~~~~~~~~~~~~~
The counterexample in a simulate response reflects the *actual slider values*
sent in this call, with derived fields (R2 overcharge, R1 excess, R6 overage)
recomputed from those values.  This means sliding a conflicting value past
its threshold immediately clears that clause from both
``conflicting_clause_ids`` and the counterexample.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Sequence

import z3

from .compiler import (
    _compile_clause,
    compile_contract_base,
    CompileContext,
    _r1_statutory_multiplier,
)
from .models import (
    Clause,
    Counterexample,
    Jurisdiction,
    ProofTrace,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
    Verdict,
)


class SimSession:
    """Incremental re-solve session built on Z3 push/pop."""

    def __init__(self, clauses: Sequence[Clause], jurisdiction: Jurisdiction) -> None:
        self._clauses = list(clauses)
        self._jurisdiction = jurisdiction
        self.session_id: str | None = None          # populated by analyzer
        self._ctx = compile_contract_base(clauses, jurisdiction)
        self._slider_defaults = _slider_defaults(self._clauses)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def simulate(self, overrides: dict[str, Decimal]) -> Verdict:
        """Re-solve with concrete slider values and return an updated Verdict.

        Parameters
        ----------
        overrides:
            Slider variable name → concrete value.  Supported keys:
            ``deposit_amount``, ``days_late``, ``party_a_notice_days``,
            ``party_b_notice_days``.  Missing keys fall back to defaults
            derived from the original clause fields.
        """
        # Merge: clause defaults first, then user overrides on top
        merged: dict[str, Decimal] = {**self._slider_defaults, **overrides}

        solver = self._ctx.solver
        solver.push()
        try:
            # Assert all merged slider values into the current scope
            for field, value in merged.items():
                var = self._ctx.var.get(field)
                if var is not None:
                    solver.assert_and_track(
                        var == _coerce(var, value), f"sim({field})"
                    )

            combined_result = solver.check()

            if combined_result == z3.sat:
                return Verdict(
                    status="SAT",
                    conflicting_clause_ids=[],
                    proof_traces=[],
                    counterexample=None,
                    disclaimers=_disclaimers(self._clauses, self._jurisdiction),
                )

            if combined_result == z3.unsat:
                # Identify ALL individually conflicting clauses.
                # Z3's minimal core may omit some; we re-check each clause.
                conflicting_ids = _find_all_conflicting(
                    self._ctx, self._clauses, self._jurisdiction, merged
                )

                proof_traces = _build_sim_proof_traces(
                    conflicting_ids, self._clauses, self._jurisdiction, merged
                )
                counterexample = _build_sim_counterexample(
                    conflicting_ids, self._clauses, self._jurisdiction, merged
                )

                return Verdict(
                    status="UNSAT",
                    conflicting_clause_ids=sorted(conflicting_ids),
                    proof_traces=proof_traces,
                    counterexample=counterexample,
                    disclaimers=_disclaimers(self._clauses, self._jurisdiction),
                )

            raise RuntimeError(f"Z3 returned unknown: {solver.reason_unknown()}")

        finally:
            solver.pop()


# ---------------------------------------------------------------------------
# Conflict detection
# ---------------------------------------------------------------------------

def _find_all_conflicting(
    ctx: CompileContext,
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
    merged: dict[str, Decimal],
) -> list[str]:
    """Return every clause ID that is individually UNSAT under the merged values.

    Strategy: for each clause, build a fresh one-clause solver, assert the merged
    slider values, and check.  Clauses that are UNSAT in isolation are conflicting.
    """
    conflicting: list[str] = []
    for clause in clauses:
        if _clause_is_conflicting(clause, jurisdiction, merged):
            conflicting.append(clause.clause_id)
    return conflicting


def _clause_is_conflicting(
    clause: Clause,
    jurisdiction: Jurisdiction,
    merged: dict[str, Decimal],
) -> bool:
    """Check if a single clause is UNSAT under the merged slider values.

    Uses bind_sliders=False (relational constraints only), then asserts the
    merged slider values via push/pop.  This mirrors the SimSession base-solver
    pattern and avoids the double-binding conflict that arises when
    bind_sliders=True asserts the clause's own field value AND the override
    simultaneously asserts a different value for the same variable.
    """
    from .compiler import compile_contract_base as _ccb
    temp_ctx = _ccb([clause], jurisdiction)

    temp_ctx.solver.push()
    try:
        for field, value in merged.items():
            var = temp_ctx.var.get(field)
            if var is not None:
                temp_ctx.solver.assert_and_track(
                    var == _coerce(var, value), f"sim({field})"
                )
        return temp_ctx.solver.check() == z3.unsat
    finally:
        temp_ctx.solver.pop()


# ---------------------------------------------------------------------------
# Counterexample construction from slider values
# ---------------------------------------------------------------------------

def _build_sim_counterexample(
    conflict_ids: list[str],
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
    merged: dict[str, Decimal],
) -> Counterexample | None:
    """Build a counterexample that reflects the ACTUAL slider positions.

    For each conflicting clause, computes derived fields (overcharge, excess
    deposit, overage minutes) from the merged slider values rather than the
    original clause fields.
    """
    values: dict[str, Decimal] = {}
    id_set = set(conflict_ids)

    for clause in clauses:
        if clause.clause_id not in id_set:
            continue

        if isinstance(clause, R1Clause):
            dep = merged.get("deposit_amount", clause.deposit_amount)
            rent = clause.monthly_rent
            values["deposit_amount"] = dep
            values["monthly_rent"] = rent
            multiplier = _r1_statutory_multiplier(clause, jurisdiction)
            if multiplier is not None:
                cap = multiplier * rent
                values["statutory_cap"] = cap
                excess = dep - cap
                if excess > Decimal("0"):
                    values["excess_deposit"] = excess

        elif isinstance(clause, R2Clause):
            rate = clause.daily_accrual_rate
            # Resolve flat cap
            if clause.late_fee_cap is not None:
                cap = clause.late_fee_cap
                days = merged.get("days_late", Decimal("30"))
                values["days_late"] = days
                values["late_fee_cap"] = cap
                values["daily_accrual_rate"] = rate
                overcharge = rate * days - cap
                if overcharge > Decimal("0"):
                    values["overcharge"] = overcharge
            elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
                days = merged.get("days_late", Decimal("30"))
                values["days_late"] = days
                values["late_fee_cap"] = cap
                values["daily_accrual_rate"] = rate
                overcharge = rate * days - cap
                if overcharge > Decimal("0"):
                    values["overcharge"] = overcharge
            else:
                # Unbounded penalty: no cap specified
                # Add a default days_late value for display purposes
                days = merged.get("days_late", Decimal("30"))
                values["days_late"] = days
                values["daily_accrual_rate"] = rate
                # late_fee_cap is None to indicate unbounded

        elif isinstance(clause, R3Clause):
            pa = merged.get("party_a_notice_days", Decimal(str(clause.party_a_notice_days)))
            pb = merged.get("party_b_notice_days", Decimal(str(clause.party_b_notice_days)))
            values["party_a_notice_days"] = pa
            values["party_b_notice_days"] = pb
            if clause.minimum_notice_days is not None:
                values["minimum_notice_days"] = Decimal(str(clause.minimum_notice_days))

        elif isinstance(clause, R4Clause):
            values["opt_out_days"] = Decimal(str(clause.opt_out_days))
            values["billing_cycle_days"] = Decimal(str(clause.billing_cycle_days))

        elif isinstance(clause, R5Clause):
            values["aggregate_liability_cap"] = clause.aggregate_liability_cap
            values["indemnity_uncapped"] = Decimal("1") if clause.indemnity_uncapped else Decimal("0")

        elif isinstance(clause, R6Clause):
            uptime = clause.uptime_percent
            excluded = clause.excluded_maintenance_minutes
            allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")
            values["excluded_maintenance_minutes"] = excluded
            values["allowed_downtime_minutes"] = allowed
            overage = excluded - allowed
            if overage > Decimal("0"):
                values["overage_minutes"] = overage

    return Counterexample(values=values) if values else None


# ---------------------------------------------------------------------------
# Proof trace construction for simulate
# ---------------------------------------------------------------------------

def _build_sim_proof_traces(
    conflict_ids: list[str],
    clauses: list[Clause],
    jurisdiction: Jurisdiction,
    merged: dict[str, Decimal],
) -> list[ProofTrace]:
    """Build a proof trace for each conflicting clause, reflecting current slider values."""
    from .compiler import _r1_statutory_multiplier
    traces: list[ProofTrace] = []
    clause_map = {c.clause_id: c for c in clauses}

    for cid in sorted(conflict_ids):
        clause = clause_map.get(cid)
        if clause is None:
            traces.append(ProofTrace(clause_ids=[cid], statute_id=None,
                                     explanation=f"Clause {cid}: contradiction detected."))
            continue

        # Derive statute_id from clause type and jurisdiction
        statute_id = _statute_id_for(clause, jurisdiction)
        explanation = _explain_sim(clause, jurisdiction, merged)
        traces.append(ProofTrace(clause_ids=[cid], statute_id=statute_id,
                                 explanation=explanation))

    return traces


def _statute_id_for(clause: Clause, jurisdiction: Jurisdiction) -> str | None:
    if isinstance(clause, R1Clause) and jurisdiction == "INDIA":
        return "IND_MTA_RES_DEPOSIT" if clause.residential else "IND_MTA_NONRES_DEPOSIT"
    if isinstance(clause, R1Clause) and jurisdiction == "US_CA":
        return "US_CA_CIV_RES_DEPOSIT" if clause.residential else None
    if isinstance(clause, R2Clause) and jurisdiction == "INDIA":
        if (
            clause.escalates_after_default
            and clause.escalated_rate is not None
            and clause.escalated_rate > Decimal("2") * clause.daily_accrual_rate
        ):
            return "IND_ICA_S74"
        if clause.late_fee_cap is None and not (
            clause.late_fee_cap_pct is not None and clause.base_amount is not None
        ):
            return "IND_ICA_S74"
        return None
    if isinstance(clause, R4Clause) and jurisdiction == "INDIA":
        if (
            clause.recurring_debit_amount is not None
            and clause.recurring_debit_amount > Decimal("15000")
            and not clause.afa_enabled
        ):
            return "IND_RBI_AFA_15K"
        if clause.pre_debit_notice_hours is not None and clause.pre_debit_notice_hours < 24:
            return "IND_RBI_PREDEBIT_24H"
        return None
    if isinstance(clause, R4Clause) and jurisdiction == "US_CA":
        if not (clause.cancellation_mechanism and clause.cancellation_mechanism.strip()):
            return "US_FTC_NEGOPT"
        return None
    return None


def _explain_sim(
    clause: Clause, jurisdiction: Jurisdiction, merged: dict[str, Decimal]
) -> str:
    cid = clause.clause_id
    sym = "$" if jurisdiction == "US_CA" else "₹"
    if isinstance(clause, R1Clause):
        dep = merged.get("deposit_amount", clause.deposit_amount)
        multiplier = _r1_statutory_multiplier(clause, jurisdiction)
        if multiplier is not None:
            cap = multiplier * clause.monthly_rent
            excess = dep - cap
            stat = (
                ("IND_MTA_RES_DEPOSIT" if clause.residential else "IND_MTA_NONRES_DEPOSIT")
                if jurisdiction == "INDIA"
                else "US_CA_CIV_RES_DEPOSIT"
            )
            return (
                f"Clause {cid}: security deposit {sym}{dep:,.0f} exceeds the "
                f"statutory cap {sym}{cap:,.0f} ({stat}) by {sym}{excess:,.0f}."
            )
        if clause.multiplier is not None:
            cap = clause.multiplier * clause.monthly_rent
            excess = dep - cap
            return (
                f"Clause {cid}: security deposit {sym}{dep:,.0f} exceeds the "
                f"contractual {clause.multiplier:g}× cap {sym}{cap:,.0f} by {sym}{excess:,.0f}."
            )
        return f"Clause {cid}: security deposit exceeds the contractual multiplier cap."

    if isinstance(clause, R2Clause):
        rate = clause.daily_accrual_rate
        if clause.late_fee_cap is not None:
            cap: Decimal | None = clause.late_fee_cap
        elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
            cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
        else:
            cap = None

        if cap is None:
            return (
                f"Clause {cid}: open-ended daily penalty of {sym}{rate:,.2f}/day has no upper cap — "
                f"violates Indian Contract Act §74 reasonableness limits (IND_ICA_S74)."
            )

        days = merged.get("days_late", Decimal("30"))
        overcharge = rate * days - cap
        if overcharge > Decimal("0"):
            return (
                f"Clause {cid}: daily accrual {sym}{rate:,.2f}/day × {days:,.0f} days = "
                f"{sym}{rate * days:,.2f} exceeds the late-fee cap {sym}{cap:,.2f} "
                f"(overcharge: {sym}{overcharge:,.2f})."
            )
        if (
            jurisdiction == "INDIA"
            and clause.escalates_after_default
            and clause.escalated_rate is not None
            and clause.escalated_rate > Decimal("2") * rate
        ):
            return (
                f"Clause {cid}: escalated rate {sym}{clause.escalated_rate:,.2f}/day after default is "
                f"more than 2× the base rate {sym}{rate:,.2f}/day — potentially punitive "
                f"under Indian Contract Act 1872 §74 (IND_ICA_S74)."
            )
        return f"Clause {cid}: late-fee constraint violated."

    if isinstance(clause, R3Clause):
        pa = merged.get("party_a_notice_days", Decimal(str(clause.party_a_notice_days)))
        pb = merged.get("party_b_notice_days", Decimal(str(clause.party_b_notice_days)))
        if clause.mutual_termination and pa != pb:
            return (
                f"Clause {cid}: mutual termination claimed but notice periods are "
                f"asymmetric — Party A: {int(pa)} days, Party B: {int(pb)} days."
            )
        return (
            f"Clause {cid}: notice period(s) violate the minimum threshold "
            f"of {clause.minimum_notice_days} days."
        )

    if isinstance(clause, R4Clause):
        if (
            jurisdiction == "INDIA"
            and clause.recurring_debit_amount is not None
            and clause.recurring_debit_amount > Decimal("15000")
            and not clause.afa_enabled
        ):
            return (
                f"Clause {cid}: recurring debit ₹{clause.recurring_debit_amount:,.0f} exceeds ₹15,000 "
                f"without Additional Factor of Authentication (IND_RBI_AFA_15K)."
            )
        if (
            jurisdiction == "INDIA"
            and clause.pre_debit_notice_hours is not None
            and clause.pre_debit_notice_hours < 24
        ):
            return (
                f"Clause {cid}: pre-debit notice {clause.pre_debit_notice_hours}h < 24h minimum — "
                f"violates RBI E-mandate Framework 2026 (IND_RBI_PREDEBIT_24H)."
            )
        if jurisdiction == "US_CA" and not (
            clause.cancellation_mechanism and clause.cancellation_mechanism.strip()
        ):
            return (
                f"Clause {cid}: auto-renewal lacks a cancellation mechanism "
                f"(FTC negative-option rule)."
            )
        return f"Clause {cid}: opt-out window ({clause.opt_out_days}d) ≥ billing cycle ({clause.billing_cycle_days}d)."

    if isinstance(clause, R5Clause):
        return (
            f"Clause {cid}: uncapped indemnity obligation contradicts the "
            f"aggregate liability cap of {sym}{clause.aggregate_liability_cap:,.0f}."
        )

    if isinstance(clause, R6Clause):
        allowed = (Decimal("1") - clause.uptime_percent / Decimal("100")) * Decimal("43200")
        overage = clause.excluded_maintenance_minutes - allowed
        return (
            f"Clause {cid}: excluded maintenance {clause.excluded_maintenance_minutes:.0f} min "
            f"exceeds the {clause.uptime_percent}% SLA downtime budget of {allowed:.1f} min "
            f"(overage: {overage:.1f} min)."
        )

    return f"Clause {cid}: contradiction detected."

# ---------------------------------------------------------------------------
# Disclaimers
# ---------------------------------------------------------------------------

def _disclaimers(clauses: list[Clause], jurisdiction: Jurisdiction) -> list[str]:
    if jurisdiction == "INDIA" and any(isinstance(c, R1Clause) for c in clauses):
        return [
            "Note: Tenancy is a state subject in India. The Model Tenancy Act 2021 "
            "applies only where enacted by the respective state legislature."
        ]
    return []


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _coerce(var: z3.ExprRef, value: Decimal) -> z3.ExprRef:
    """Convert a Decimal to the matching Z3 sort (Int or Real)."""
    if z3.is_int(var):
        return z3.IntVal(int(value))
    return z3.RealVal(str(value))


def _slider_defaults(clauses: Sequence[Clause]) -> dict[str, Decimal]:
    """Extract the default slider values from the original clause fields."""
    defaults: dict[str, Decimal] = {}
    for clause in clauses:
        if isinstance(clause, R1Clause):
            defaults["deposit_amount"] = clause.deposit_amount
        elif isinstance(clause, R2Clause):
            rate = clause.daily_accrual_rate
            if rate <= Decimal("0"):
                continue
            if clause.late_fee_cap is not None:
                cap = clause.late_fee_cap
            elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
            else:
                continue
            min_day = Decimal("1") if cap <= Decimal("0") else Decimal(str(int(cap / rate) + 1))
            defaults["days_late"] = min_day
        elif isinstance(clause, R3Clause):
            defaults["party_a_notice_days"] = Decimal(str(clause.party_a_notice_days))
            defaults["party_b_notice_days"] = Decimal(str(clause.party_b_notice_days))
    return defaults
