"""Pure Z3 encoding for ProofClause contract clauses.

Every assertion that needs to appear in an UNSAT core is registered via
``solver.assert_and_track(expr, label)``.  Plain ``solver.add(expr)`` is
used only for domain bounds (e.g. ``days_late >= 1``) that do not need
to surface in UNSAT cores.

Naming convention
-----------------
Clause assertions:  ``p(<clause_id>).<suffix>``
Statute assertions: ``s(<rule_id>)``

Design note — R2 encoding
--------------------------
R2 uses a "promise-breach" encoding.  The main solver holds the
*cap promise* ``rate * days_late <= cap`` as a named tracked assertion.
For the *static solve* path, ``days_late`` is additionally fixed to the
minimum contradiction day (computed by pure Python arithmetic equivalent
to ``floor(cap / rate) + 1``), which makes the promise immediately UNSAT.
For the *SimSession* path, the base solver keeps ``days_late`` free (only
the relational constraints stay); the ``simulate(overrides)`` call asserts
``days_late == d`` inside a ``push()/pop()`` block so the promise flips to
SAT for ``d < min_day`` and to UNSAT for ``d >= min_day``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Sequence

import z3

from .models import (
    Clause,
    ClauseIdError,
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
from .statutes import get_rules

# ---------------------------------------------------------------------------
# CompileContext
# ---------------------------------------------------------------------------


@dataclass
class CompileContext:
    """Shared state for a single compile pass.

    Attributes
    ----------
    solver:
        Z3 Solver configured with ``unsat_core=True``.
    var:
        Shared numeric/bool variable pool keyed by logical name.
    name_of:
        Maps assertion-label strings → clause IDs (or statute label) for
        UNSAT core mapping.  Every entry added via ``track()`` or
        ``track_statute()`` is recorded here.
    """

    solver: z3.Solver
    var: dict[str, z3.ExprRef]
    name_of: dict[str, str]

    def __init__(self) -> None:
        self.solver = z3.Solver()
        self.solver.set(unsat_core=True)
        self.var = {}
        self.name_of = {}

        # --- shared numeric variables ----------------------------------------
        # Slider-overridable fields: declared as free variables here; concrete
        # values are only asserted via assert_and_track inside compile_clause
        # (static path) or push/pop (SimSession path).
        self.var["days_late"] = z3.Int("days_late")
        self.var["deposit_amount"] = z3.Real("deposit_amount")
        self.var["party_a_notice_days"] = z3.Int("party_a_notice_days")
        self.var["party_b_notice_days"] = z3.Int("party_b_notice_days")

        # Remaining shared variables
        self.var["monthly_rent"] = z3.Real("monthly_rent")
        self.var["notice_days"] = z3.Int("notice_days")
        self.var["pre_debit_notice_hours"] = z3.Int("pre_debit_notice_hours")
        self.var["recurring_debit_amount"] = z3.Real("recurring_debit_amount")
        self.var["downtime_minutes"] = z3.Real("downtime_minutes")
        self.var["opt_out_days"] = z3.Int("opt_out_days")
        self.var["billing_cycle_days"] = z3.Int("billing_cycle_days")
        self.var["aggregate_liability_cap"] = z3.Real("aggregate_liability_cap")
        self.var["uptime_percent"] = z3.Real("uptime_percent")
        self.var["excluded_maintenance_minutes"] = z3.Real("excluded_maintenance_minutes")
        self.var["minimum_notice_days"] = z3.Int("minimum_notice_days")
        self.var["late_fee_cap"] = z3.Real("late_fee_cap")
        self.var["daily_accrual_rate"] = z3.Real("daily_accrual_rate")
        self.var["escalated_rate"] = z3.Real("escalated_rate")

        # Non-negative domain bound on days_late (not tracked — not in core)
        self.solver.add(self.var["days_late"] >= 1)

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    def track(self, expr: z3.BoolRef, label: str, clause_id: str) -> None:
        """Assert *expr* via assert_and_track and record label → clause_id."""
        self.solver.assert_and_track(expr, label)
        self.name_of[label] = clause_id

    def track_statute(self, expr: z3.BoolRef, label: str) -> None:
        """Assert a statutory expression via assert_and_track."""
        self.solver.assert_and_track(expr, label)
        self.name_of[label] = label  # statute labels map to themselves


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compile_contract(
    clauses: Sequence[Clause],
    jurisdiction: Jurisdiction,
) -> CompileContext:
    """Translate a list of validated clauses into a Z3 assertion set.

    This is the *static* compile path: slider-overridable variables
    (``deposit_amount``, ``days_late``, ``party_a_notice_days``,
    ``party_b_notice_days``) receive their concrete values from the clause
    fields and are asserted into the solver via ``assert_and_track``.

    Parameters
    ----------
    clauses:
        Validated Pydantic clause objects (R1–R6).
    jurisdiction:
        Active statutory overlay.

    Returns
    -------
    CompileContext
        Solver populated with all clause + statutory assertions.
    """
    ctx = CompileContext()

    # Statutory overlay — asserted first so they appear in cores.
    # Only the deposit rule matching the R1 clause's residential flag is
    # applied (a residential clause must not be measured against the
    # non-residential 6× cap and vice versa).
    for rule in get_rules(jurisdiction):
        if _rule_applies(rule.rule_id, clauses):
            rule.to_z3(ctx)

    # Per-clause encodings
    for clause in clauses:
        _compile_clause(ctx, clause, jurisdiction, bind_sliders=True)

    return ctx


def compile_contract_base(
    clauses: Sequence[Clause],
    jurisdiction: Jurisdiction,
) -> CompileContext:
    """Build the *base* solver for SimSession — no concrete slider values.

    Slider-overridable variables (``deposit_amount``, ``days_late``,
    ``party_a_notice_days``, ``party_b_notice_days``) are left free; only
    relational constraints and statutory rules are asserted.  Concrete slider
    values are added by ``SimSession.simulate`` inside ``push()/pop()`` blocks.
    """
    ctx = CompileContext()

    for rule in get_rules(jurisdiction):
        if _rule_applies(rule.rule_id, clauses):
            rule.to_z3(ctx)

    for clause in clauses:
        _compile_clause(ctx, clause, jurisdiction, bind_sliders=False)

    return ctx


def _rule_applies(rule_id: str, clauses: Sequence[Clause]) -> bool:
    """Decide whether a statutory rule applies to this clause set.

    Deposit-cap rules are selected by the (first) R1 clause's residential
    flag; without an R1 clause no deposit rule is meaningful.
    """
    deposit_rules = {
        "IND_MTA_RES_DEPOSIT",
        "IND_MTA_NONRES_DEPOSIT",
        "US_CA_CIV_RES_DEPOSIT",
    }
    if rule_id not in deposit_rules:
        return True

    r1 = next((c for c in clauses if isinstance(c, R1Clause)), None)
    if r1 is None:
        return False
    if rule_id == "IND_MTA_RES_DEPOSIT":
        return r1.residential
    if rule_id == "IND_MTA_NONRES_DEPOSIT":
        return not r1.residential
    if rule_id == "US_CA_CIV_RES_DEPOSIT":
        return r1.residential
    return True


def solve(ctx: CompileContext) -> Verdict:
    """Run the solver and return a SAT or UNSAT Verdict (without clause context).

    Use ``compile_and_solve`` instead when you have the original clause list,
    as it produces richer counterexample values.
    """
    result = ctx.solver.check()

    if result == z3.sat:
        return Verdict(
            status="SAT",
            conflicting_clause_ids=[],
            proof_traces=[],
            counterexample=None,
            disclaimers=[],
        )
    if result == z3.unsat:
        return _build_unsat_verdict(ctx, clauses=None, jurisdiction=None)

    raise RuntimeError(f"Z3 returned unknown: {ctx.solver.reason_unknown()}")


def compile_and_solve(
    clauses: Sequence[Clause],
    jurisdiction: Jurisdiction,
) -> Verdict:
    """Compile and solve, returning a Verdict with full counterexample data.

    Primary entry point used by analyzer.py, the simulator, and the MCP server.
    """
    ctx = compile_contract(clauses, jurisdiction)
    result = ctx.solver.check()

    if result == z3.sat:
        return Verdict(
            status="SAT",
            conflicting_clause_ids=[],
            proof_traces=[],
            counterexample=None,
            disclaimers=[],
        )
    if result == z3.unsat:
        return _build_unsat_verdict(ctx, clauses=list(clauses), jurisdiction=jurisdiction)

    raise RuntimeError(f"Z3 returned unknown: {ctx.solver.reason_unknown()}")


def check_clause(clause: Clause, jurisdiction: Jurisdiction) -> dict:
    """Check a single clause for contradictions + statute compliance.

    Used by the MCP ``check_statutory_compliance`` tool.

    Returns a dict with keys:
        clause_id, status, proof_traces, counterexample, disclaimers
    """
    verdict = compile_and_solve([clause], jurisdiction)
    return {
        "clause_id": clause.clause_id,
        "status": verdict.status,
        "proof_traces": [t.model_dump() for t in verdict.proof_traces],
        "counterexample": verdict.counterexample.model_dump() if verdict.counterexample else None,
        "disclaimers": verdict.disclaimers,
    }


# ---------------------------------------------------------------------------
# Internal: per-clause compilation
# ---------------------------------------------------------------------------


def _compile_clause(
    ctx: CompileContext,
    clause: Clause,
    jurisdiction: Jurisdiction,
    bind_sliders: bool,
) -> None:
    """Dispatch to the appropriate R*-encoder.

    Parameters
    ----------
    bind_sliders:
        When ``True`` (static path) slider-overridable variables are
        bound to their clause-field values.  When ``False`` (SimSession
        base path) those bindings are skipped.
    """
    if isinstance(clause, R1Clause):
        _compile_r1(ctx, clause, jurisdiction, bind_sliders)
    elif isinstance(clause, R2Clause):
        _compile_r2(ctx, clause, jurisdiction, bind_sliders)
    elif isinstance(clause, R3Clause):
        _compile_r3(ctx, clause, bind_sliders)
    elif isinstance(clause, R4Clause):
        _compile_r4(ctx, clause, jurisdiction)
    elif isinstance(clause, R5Clause):
        _compile_r5(ctx, clause)
    elif isinstance(clause, R6Clause):
        _compile_r6(ctx, clause)
    else:
        raise ValueError(f"Unknown clause type: {type(clause)}")


# ------------------------------------------------------------------
# R1 — Security Deposit Cap
# ------------------------------------------------------------------


def _compile_r1(
    ctx: CompileContext,
    clause: R1Clause,
    jurisdiction: Jurisdiction,
    bind_sliders: bool,
) -> None:
    """Encode R1 (Security Deposit Cap).

    Assertions:
    - ``p(<id>).deposit``: deposit_amount == clause value  (slider-overridable)
    - ``p(<id>).rent``:    monthly_rent == clause value
    - ``p(<id>).contract_cap``: deposit <= multiplier * rent  (if multiplier set)

    Statutory cap is enforced by statutes.py rules already in the solver.
    """
    cid = clause.clause_id
    p = f"p({cid})"

    deposit_var = ctx.var["deposit_amount"]
    rent_var = ctx.var["monthly_rent"]

    if bind_sliders:
        ctx.track(deposit_var == _rv(clause.deposit_amount), f"{p}.deposit", cid)
    ctx.track(rent_var == _rv(clause.monthly_rent), f"{p}.rent", cid)

    # Contractual multiplier cap (if present)
    if clause.multiplier is not None:
        ctx.track(
            deposit_var <= _rv(clause.multiplier) * rent_var,
            f"{p}.contract_cap",
            cid,
        )


# ------------------------------------------------------------------
# R2 — Late Fee Cap vs. Daily Accrual
# ------------------------------------------------------------------


def _compile_r2(
    ctx: CompileContext,
    clause: R2Clause,
    jurisdiction: Jurisdiction,
    bind_sliders: bool,
) -> None:
    """Encode R2 using a promise-breach approach with genuine z3.Optimize.

    Base assertions (always added):
    - ``p(<id>).daily_accrual_rate``: rate == value
    - ``p(<id>).late_fee_cap``: cap == value
    - ``p(<id>).cap_promise``: rate * days_late <= cap
      (the contractual guarantee that the cap holds for the actual lateness)

    Static-only assertions (when bind_sliders=True):
    - ``p(<id>).days_late``: days_late == min_day
      (the minimum day at which the breach occurs, computed via z3.Optimize)
      Combined with cap_promise this yields UNSAT when rate > 0.

    SimSession base path (bind_sliders=False):
    ``days_late`` is left free; the promise is satisfiable for small d.
    ``simulate(overrides={days_late: d})`` pushes ``days_late == d``;
    the promise flips to UNSAT for d >= min_day.
    """
    cid = clause.clause_id
    p = f"p({cid})"

    # Resolve flat cap
    if clause.late_fee_cap is not None:
        cap_decimal = clause.late_fee_cap
    elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
        cap_decimal = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
    else:
        # Unbounded penalty case: no cap specified.
        # Under INDIA jurisdiction, positive open-ended daily penalties violate ICA §74.
        if jurisdiction == "INDIA" and clause.daily_accrual_rate > Decimal("0"):
            ctx.track(
                _rv(clause.daily_accrual_rate) <= z3.RealVal("0"),
                f"{p}.ica74_unbounded",
                cid,
            )
        return

    rate = clause.daily_accrual_rate

    # Always assert the concrete rate and cap values
    ctx.track(_rv(rate) == ctx.var["daily_accrual_rate"], f"{p}.daily_accrual_rate", cid)
    ctx.track(_rv(cap_decimal) == ctx.var["late_fee_cap"], f"{p}.late_fee_cap", cid)

    if rate <= Decimal("0"):
        # Zero/negative accrual: cap_promise is trivially satisfiable. SAT.
        return

    days_late_var = ctx.var["days_late"]

    # Cap promise: rate * days_late <= cap  (the contractual guarantee)
    ctx.track(
        ctx.var["daily_accrual_rate"] * days_late_var <= ctx.var["late_fee_cap"],
        f"{p}.cap_promise",
        cid,
    )

    if bind_sliders:
        # Minimum day at which breach first occurs:
        # Use genuine z3.Optimize to find the smallest d where rate * d > cap
        # Use concrete values (not shared variables) for the Optimize check
        opt = z3.Optimize()
        days_late_opt = z3.Int("days_late_opt")
        opt.add(days_late_opt >= 1)
        opt.add(z3.RealVal(str(rate)) * days_late_opt > z3.RealVal(str(cap_decimal)))
        opt.minimize(days_late_opt)
        
        if opt.check() == z3.sat:
            model = opt.model()
            days_late_val = model[days_late_opt]
            # Convert to integer (numerator/denominator for rationals)
            if days_late_val.is_int():
                min_day = int(days_late_val.as_long())
            else:
                # For non-integers, convert to int via floor
                min_day = int(days_late_val.numerator_as_long() / days_late_val.denominator_as_long())
        else:
            # If no breach possible, bind to 1 (SAT result)
            min_day = 1

        # Bind days_late to min_day — combined with cap_promise this yields UNSAT
        ctx.track(
            days_late_var == z3.IntVal(min_day),
            f"{p}.days_late",
            cid,
        )

    # India ICA §74 punitive escalation (Req 2.3)
    if jurisdiction == "INDIA" and clause.escalates_after_default:
        _compile_r2_ica74(ctx, clause, cid)


def _compile_r2_ica74(
    ctx: CompileContext,
    clause: R2Clause,
    cid: str,
) -> None:
    """Assert ICA §74 punitive escalation check.

    ICA §74 restricts liquidated damages to actual compensation.  We model
    "punitive" as ``escalated_rate > 2 * daily_accrual_rate``.
    """
    if clause.escalated_rate is None:
        return
    p = f"p({cid})"
    ctx.track(
        _rv(clause.escalated_rate) <= z3.RealVal("2") * _rv(clause.daily_accrual_rate),
        f"{p}.ica74_non_punitive",
        cid,
    )


# ------------------------------------------------------------------
# R3 — Termination Notice Asymmetry
# ------------------------------------------------------------------


def _compile_r3(
    ctx: CompileContext,
    clause: R3Clause,
    bind_sliders: bool,
) -> None:
    """Encode R3 (Termination Notice Asymmetry).

    Assertions:
    - ``p(<id>).party_a``: party_a_notice_days == value  (slider-overridable)
    - ``p(<id>).party_b``: party_b_notice_days == value  (slider-overridable)
    - ``p(<id>).symmetry``:  party_a_var == party_b_var   (iff mutual_termination=True)
      Uses the **shared variables** so SimSession slider overrides work.
    - ``p(<id>).party_a_min`` / ``party_b_min``: var >= minimum_notice_days
      (regardless of mutuality per Req 3.4)
    """
    cid = clause.clause_id
    p = f"p({cid})"
    pa_var = ctx.var["party_a_notice_days"]
    pb_var = ctx.var["party_b_notice_days"]

    if bind_sliders:
        ctx.track(pa_var == z3.IntVal(clause.party_a_notice_days), f"{p}.party_a", cid)
        ctx.track(pb_var == z3.IntVal(clause.party_b_notice_days), f"{p}.party_b", cid)

    # Symmetry constraint only when mutual_termination=True (Req 3.1 / 3.4)
    # Uses shared variables so slider overrides can toggle SAT/UNSAT.
    if clause.mutual_termination:
        ctx.track(pa_var == pb_var, f"{p}.symmetry", cid)

    # Minimum-notice threshold regardless of mutuality (Req 3.2 / 3.4)
    if clause.minimum_notice_days is not None:
        mn = z3.IntVal(clause.minimum_notice_days)
        ctx.track(pa_var >= mn, f"{p}.party_a_min", cid)
        ctx.track(pb_var >= mn, f"{p}.party_b_min", cid)


# ------------------------------------------------------------------
# R4 — Auto-Renewal and Pre-Debit
# ------------------------------------------------------------------


def _compile_r4(
    ctx: CompileContext,
    clause: R4Clause,
    jurisdiction: Jurisdiction,
) -> None:
    """Encode R4 (Auto-Renewal and Pre-Debit).

    Assertions:
    - Concrete opt_out_days and billing_cycle_days values.
    - ``p(<id>).opt_out_window``: opt_out < billing_cycle  (Req 4.1)
    - India: pre_debit_notice_hours concrete value (statutory rule adds >= 24)
    - India: AFA contradiction when debit > ₹15k and afa_enabled=False  (Req 4.3)
    - US/CA: cancellation_mechanism contradiction when absent/empty  (Req 4.4)

    Note: R4 slider-overridable variables are opt_out_days and billing_cycle_days;
    these are concrete contract fields (not user-adjustable sliders in the UI),
    so they are always bound.
    """
    cid = clause.clause_id
    p = f"p({cid})"
    opt = clause.opt_out_days
    billing = clause.billing_cycle_days

    ctx.track(ctx.var["opt_out_days"] == z3.IntVal(opt), f"{p}.opt_out", cid)
    ctx.track(ctx.var["billing_cycle_days"] == z3.IntVal(billing), f"{p}.billing_cycle", cid)

    # Impossible window: opt_out must be strictly < billing_cycle (Req 4.1)
    ctx.track(
        z3.IntVal(opt) < z3.IntVal(billing),
        f"{p}.opt_out_window",
        cid,
    )

    # India RBI pre-debit notice (Req 4.2) — statutory rule IND_RBI_PREDEBIT_24H
    # adds the >= 24 assertion; here we bind the concrete value from the clause.
    if jurisdiction == "INDIA" and clause.pre_debit_notice_hours is not None:
        ctx.track(
            ctx.var["pre_debit_notice_hours"] == z3.IntVal(clause.pre_debit_notice_hours),
            f"{p}.pre_debit_hours",
            cid,
        )

    # India RBI AFA ₹15,000 (Req 4.3)
    if jurisdiction == "INDIA" and clause.recurring_debit_amount is not None:
        ctx.track(
            ctx.var["recurring_debit_amount"] == _rv(clause.recurring_debit_amount),
            f"{p}.recurring_debit",
            cid,
        )
        if clause.recurring_debit_amount > Decimal("15000") and not clause.afa_enabled:
            ctx.track(z3.BoolVal(False), f"{p}.afa_required", cid)

    # US/CA FTC negative-option (Req 4.4)
    if jurisdiction == "US_CA":
        mech = clause.cancellation_mechanism
        if not mech or not mech.strip():
            ctx.track(z3.BoolVal(False), f"{p}.cancellation_required", cid)


# ------------------------------------------------------------------
# R5 — Liability Cap vs. Uncapped Indemnity
# ------------------------------------------------------------------


def _compile_r5(ctx: CompileContext, clause: R5Clause) -> None:
    """Encode R5 (Liability Cap vs. Uncapped Indemnity).

    Contradiction is asserted iff:
      - ``indemnity_uncapped == True``, AND
      - ``carve_out_link`` is absent or empty.

    When a valid carve-out link is present, the R5 constraint is SAT (Req 5.2).
    """
    cid = clause.clause_id
    p = f"p({cid})"

    if clause.indemnity_uncapped and not (
        clause.carve_out_link and clause.carve_out_link.strip()
    ):
        # Uncapped indemnity with an aggregate cap is a logical contradiction.
        # We model it by directly asserting False under a named label.
        ctx.track(z3.BoolVal(False), f"{p}.indemnity_vs_cap", cid)
    # else: carve-out present → no contradiction, R5 is SAT.


# ------------------------------------------------------------------
# R6 — SLA Uptime vs. Excluded Maintenance
# ------------------------------------------------------------------


def _compile_r6(ctx: CompileContext, clause: R6Clause) -> None:
    """Encode R6 (SLA Uptime vs. Excluded Maintenance).

    allowed_downtime_minutes = (1 - uptime_percent/100) * 43200  (Req 6.1)
    Contradiction: excluded_maintenance_minutes > allowed_downtime_minutes  (Req 6.3)
    """
    cid = clause.clause_id
    p = f"p({cid})"
    uptime = clause.uptime_percent
    excluded = clause.excluded_maintenance_minutes

    ctx.track(ctx.var["uptime_percent"] == _rv(uptime), f"{p}.uptime", cid)
    ctx.track(
        ctx.var["excluded_maintenance_minutes"] == _rv(excluded),
        f"{p}.excluded_maint",
        cid,
    )

    # Exact rational computation of allowed downtime (Req 6.1)
    allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")

    # Constraint: excluded <= allowed  (Req 6.2 / 6.3)
    ctx.track(
        _rv(excluded) <= _rv(allowed),
        f"{p}.downtime_budget",
        cid,
    )


# ---------------------------------------------------------------------------
# UNSAT Verdict construction
# ---------------------------------------------------------------------------


def _build_unsat_verdict(
    ctx: CompileContext,
    clauses: list[Clause] | None,
    jurisdiction: Jurisdiction | None,
) -> Verdict:
    """Extract ALL conflicting clause IDs and build a Verdict with traces + counterexample.
    
    This implementation collects the UNSAT core AND performs per-clause checks
    under the active jurisdiction (and active slider overrides) to identify
    ALL conflicting clauses, not just the first minimal core.
    """
    # First pass: get the minimal unsat core
    core_labels = [str(c) for c in ctx.solver.unsat_core()]
    
    # Collect clause IDs from the core (exclude slider overrides)
    clause_ids_from_core: list[str] = []
    statute_ids: list[str] = []
    seen_cids: set[str] = set()
    
    for label in core_labels:
        if label.startswith("s("):
            if label not in statute_ids:
                statute_ids.append(label)
        else:
            cid = ctx.name_of.get(label)
            if cid and cid not in seen_cids and not label.startswith("sim("):
                clause_ids_from_core.append(cid)
                seen_cids.add(cid)
    
    # If we have no clauses in the core, return with what we have
    if not clause_ids_from_core and not statute_ids:
        # This shouldn't happen for UNSAT, but handle it gracefully
        return Verdict(
            status="UNSAT",
            conflicting_clause_ids=[],
            proof_traces=[],
            counterexample=None,
            disclaimers=[],
        )
    
    # If we have no clauses provided, return with core results
    if clauses is None:
        proof_traces = _build_proof_traces(core_labels, ctx.name_of, statute_ids, jurisdiction=jurisdiction)
        return Verdict(
            status="UNSAT",
            conflicting_clause_ids=sorted(clause_ids_from_core),
            proof_traces=proof_traces,
            counterexample=None,
            disclaimers=[],
        )
    
    # Second pass: for each clause in the input, check if it's individually conflicting
    # under the same jurisdiction. This ensures we catch ALL conflicting clauses
    # in multi-conflict contracts.
    all_conflicting_ids: set[str] = set(clause_ids_from_core)
    
    # For each clause, create a temporary solver and check if it's individually UNSAT
    for clause in clauses:
        if clause.clause_id in all_conflicting_ids:
            # Already in core, skip
            continue
        
        # Create a temporary solver with only this clause's constraints
        temp_solver = z3.Solver()
        temp_solver.set(unsat_core=True)
        temp_ctx = CompileContext()
        
        # Copy shared variables from original context
        temp_ctx.var = dict(ctx.var)
        temp_ctx.solver = temp_solver
        
        # Add statutory rules to temp context
        for rule in get_rules(jurisdiction) if jurisdiction else []:
            if _rule_applies(rule.rule_id, [clause]):
                rule.to_z3(temp_ctx)
        
        # Compile this single clause
        _compile_clause(temp_ctx, clause, jurisdiction, bind_sliders=True)
        
        # Check if this single clause is UNSAT
        if temp_solver.check() == z3.unsat:
            all_conflicting_ids.add(clause.clause_id)
    
    # Sort deterministically for consistent output
    clause_ids = sorted(all_conflicting_ids)
    
    # Build plain-English proof traces for ALL conflicting clauses
    # Pass clauses so _build_proof_traces can extract detailed information
    proof_traces = _build_proof_traces(
        core_labels, ctx.name_of, statute_ids, all_conflicting_ids=clause_ids, clauses=clauses,
        jurisdiction=jurisdiction,
    )
    
    # Build counterexample with values from ALL conflicting clauses
    counterexample = _extract_ce_from_clauses(clauses, clause_ids, jurisdiction)
    
    # India R1 holdover disclaimer
    disclaimers: list[str] = []
    if jurisdiction == "INDIA":
        if any(isinstance(c, R1Clause) for c in clauses):
            disclaimers.append(_r1_holdover_disclaimer())

    return Verdict(
        status="UNSAT",
        conflicting_clause_ids=clause_ids,
        proof_traces=proof_traces,
        counterexample=counterexample,
        disclaimers=disclaimers,
    )


def _find_statute_id_for_clause(
    labels: list[str],
    name_of: dict[str, str],
    statute_ids: list[str],
    clauses: list[Clause] | None,
    clause_id: str,
    jurisdiction: "Jurisdiction | None" = None,
) -> str | None:
    """Return the most specific statute_id for a given clause.

    Strategy:
    1. Check labels for a direct ``s(...)`` statute assertion.
    2. Derive from clause type + jurisdiction.
    3. Fall back to the first entry in statute_ids.
    """
    # 1. Explicit AFA violation takes precedence (matches _explain_rich)
    if any(lbl.endswith(".afa_required") for lbl in labels):
        return "IND_RBI_AFA_15K"

    # 2. Direct statute label in provided labels
    for label in labels:
        if label.startswith("s("):
            # Strip surrounding s( and ) to get the rule_id
            return label[2:-1]

    # 2. Derive from clause type + active jurisdiction
    if clauses and clause_id:
        clause_map = {c.clause_id: c for c in clauses}
        clause = clause_map.get(clause_id)
        if clause is not None:
            # Try provided jurisdiction first; fall back to inferring from statute_ids
            jur = jurisdiction or _infer_jurisdiction(statute_ids)
            stat = _statute_id_for(clause, jur)
            if stat is not None:
                return stat

    # 3. First available statute from the main core
    if statute_ids:
        return statute_ids[0]

    return None


def _infer_jurisdiction(statute_ids: list[str]) -> "Jurisdiction | None":
    """Infer jurisdiction from the set of active statute rule IDs."""
    for sid in statute_ids:
        if sid.startswith("IND_"):
            return "INDIA"
        if sid.startswith("US_"):
            return "US_CA"
    return None


def _statute_id_for(clause: Clause, jurisdiction: Jurisdiction | None) -> str | None:
    """Derive statute_id from clause type and jurisdiction."""
    if isinstance(clause, R1Clause):
        if jurisdiction == "INDIA":
            return "IND_MTA_RES_DEPOSIT" if clause.residential else "IND_MTA_NONRES_DEPOSIT"
        if jurisdiction == "US_CA":
            return "US_CA_CIV_RES_DEPOSIT" if clause.residential else None
    if isinstance(clause, R2Clause):
        if jurisdiction == "INDIA":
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
    if isinstance(clause, R4Clause):
        if jurisdiction == "INDIA":
            if (
                clause.recurring_debit_amount is not None
                and clause.recurring_debit_amount > Decimal("15000")
                and not clause.afa_enabled
            ):
                return "IND_RBI_AFA_15K"
            if clause.pre_debit_notice_hours is not None and clause.pre_debit_notice_hours < 24:
                return "IND_RBI_PREDEBIT_24H"
            return None
        if jurisdiction == "US_CA":
            if not (clause.cancellation_mechanism and clause.cancellation_mechanism.strip()):
                return "US_FTC_NEGOPT"
            return None


# ---------------------------------------------------------------------------
# Proof trace generation
# ---------------------------------------------------------------------------


def _r1_holdover_disclaimer() -> str:
    return (
        "Note: Tenancy is a state subject in India. The Model Tenancy Act 2021 "
        "applies only where enacted by the respective state legislature."
    )


def _per_clause_core_labels(clause: "Clause", jurisdiction: "Jurisdiction") -> list[str]:
    """Return the UNSAT core assertion labels from a fresh single-clause solve.

    Used to get the specific label suffixes (e.g. 'cancellation_required',
    'indemnity_vs_cap') for clauses detected via the per-clause check pass
    but not present in the main UNSAT core.
    """
    temp_ctx = CompileContext()
    for rule in get_rules(jurisdiction):
        if _rule_applies(rule.rule_id, [clause]):
            rule.to_z3(temp_ctx)
    _compile_clause(temp_ctx, clause, jurisdiction, bind_sliders=True)
    if temp_ctx.solver.check() == z3.unsat:
        return [str(c) for c in temp_ctx.solver.unsat_core()]
    return []


def _build_proof_traces(
    core_labels: list[str],
    name_of: dict[str, str],
    statute_ids: list[str],
    all_conflicting_ids: list[str] | None = None,
    clauses: list[Clause] | None = None,
    merged: dict[str, Decimal] | None = None,
    jurisdiction: "Jurisdiction | None" = None,
) -> list[ProofTrace]:
    """Produce one ProofTrace per conflicting clause (grouped by clause ID).

    If all_conflicting_ids is provided, generate a proof trace for each ID
    even if it's not in the core (for multi-conflict reporting).

    Parameters
    ----------
    core_labels:
        Labels from the unsat core.
    name_of:
        Maps label strings to clause IDs.
    statute_ids:
        Statute rule IDs from the unsat core.
    all_conflicting_ids:
        All conflicting clause IDs (including those detected via per-clause check).
    clauses:
        Original clause list (required when all_conflicting_ids is provided).
    merged:
        Slider override values (required for simulate path).
    """
    from collections import defaultdict

    by_clause: dict[str, list[str]] = defaultdict(list)
    for label in core_labels:
        if label.startswith("s("):
            continue
        cid = name_of.get(label)
        if cid:
            by_clause[cid].append(label)

    # Ensure every conflicting ID has a trace entry, even if not in the UNSAT core
    if all_conflicting_ids and clauses:
        for cid in all_conflicting_ids:
            if cid not in by_clause:
                by_clause[cid] = []

    clause_map: dict[str, Clause] = {c.clause_id: c for c in clauses} if clauses else {}

    traces: list[ProofTrace] = []

    for cid, labels in by_clause.items():
        # For clauses detected via per-clause check (not in main UNSAT core),
        # their labels list is empty. Run a fresh per-clause solve to get the
        # actual assertion labels so _explain_rich can format a numbers-first message.
        effective_labels = labels
        if not labels and clauses and cid in clause_map and jurisdiction is not None:
            effective_labels = _per_clause_core_labels(clause_map[cid], jurisdiction)

        stat_id = _find_statute_id_for_clause(effective_labels, name_of, statute_ids, clauses, cid, jurisdiction)
        clause_obj = clause_map.get(cid)
        explanation = _explain_rich(cid, effective_labels, stat_id, clause_obj, merged, jurisdiction)
        traces.append(
            ProofTrace(
                clause_ids=[cid],
                statute_id=stat_id,
                explanation=explanation,
            )
        )

    # Statute-only violations (no clause labels in core)
    if not traces and statute_ids:
        for stat_id in statute_ids:
            traces.append(
                ProofTrace(
                    clause_ids=[],
                    statute_id=stat_id,
                    explanation=f"Statutory rule {stat_id} is violated.",
                )
            )

    return traces


def _explain_rich(
    cid: str,
    labels: list[str],
    statute_id: str | None,
    clause: "Clause | None",
    merged: "dict[str, Decimal] | None",
    jurisdiction: "Jurisdiction | None" = None,
) -> str:
    """Generate a numbers-first plain-English explanation.

    Uses concrete clause field values when available; falls back to
    label-suffix analysis for clauses not in the original list.
    """
    suffixes = {lbl.split(".", 1)[1] if "." in lbl else lbl for lbl in labels}

    sym = "$" if jurisdiction == "US_CA" else "₹"

    # --- R1: Security Deposit Cap ----------------------------------------
    if isinstance(clause, R1Clause):
        dep = merged.get("deposit_amount", clause.deposit_amount) if merged else clause.deposit_amount
        rent = clause.monthly_rent

        # Determine the binding cap and label
        if statute_id == "IND_MTA_RES_DEPOSIT":
            k = Decimal("2")
            stat_label = "Model Tenancy Act 2021 §11 (IND_MTA_RES_DEPOSIT)"
        elif statute_id == "IND_MTA_NONRES_DEPOSIT":
            k = Decimal("6")
            stat_label = "Model Tenancy Act 2021 (IND_MTA_NONRES_DEPOSIT)"
        elif statute_id == "US_CA_CIV_RES_DEPOSIT":
            k = Decimal("1")
            stat_label = "Cal. Civ. Code §1950.5 (US_CA_CIV_RES_DEPOSIT)"
        elif clause.multiplier is not None:
            k = clause.multiplier
            stat_label = "contractual multiplier cap"
        else:
            return f"Clause {cid}: security deposit {sym}{dep:,.0f} exceeds the allowed cap."

        cap = k * rent
        excess = dep - cap
        return (
            f"Clause {cid}: security deposit {sym}{dep:,.0f} exceeds the "
            f"{k:g}× monthly rent cap of {sym}{cap:,.0f} under {stat_label} "
            f"(excess: {sym}{excess:,.0f})."
        )

    # --- R2: Late Fee Cap vs Daily Accrual --------------------------------
    if isinstance(clause, R2Clause):
        rate = clause.daily_accrual_rate
        if clause.late_fee_cap is not None:
            cap = clause.late_fee_cap
        elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
            cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
        else:
            cap = None

        if "ica74_non_punitive" in suffixes:
            esc = clause.escalated_rate or Decimal("0")
            return (
                f"Clause {cid}: escalated rate {sym}{esc:,.2f}/day after default is "
                f"more than 2× the base rate {sym}{rate:,.2f}/day — potentially punitive "
                f"under Indian Contract Act 1872 §74 (IND_ICA_S74)."
            )

        if cap is None:
            # Unbounded penalty: no cap specified
            return (
                f"Clause {cid}: open-ended daily penalty of {sym}{rate:,.2f}/day has no upper cap — "
                f"violates Indian Contract Act §74 reasonableness limits (IND_ICA_S74)."
            )

        if rate > Decimal("0") and cap >= Decimal("0"):
            min_day = 1 if cap <= Decimal("0") else int(cap / rate) + 1
            overcharge = rate * Decimal(str(min_day)) - cap
            return (
                f"Clause {cid}: daily accrual {sym}{rate:,.2f}/day × {min_day} days = "
                f"{sym}{rate * Decimal(str(min_day)):,.2f} exceeds the late-fee cap "
                f"{sym}{cap:,.2f} — first breach on day {min_day}, overcharge {sym}{overcharge:,.2f}."
            )
        return f"Clause {cid}: late-fee accrual rate contradicts the cap."

    # --- R3: Termination Notice Asymmetry ---------------------------------
    if isinstance(clause, R3Clause):
        pa = int((merged or {}).get("party_a_notice_days", Decimal(str(clause.party_a_notice_days))))
        pb = int((merged or {}).get("party_b_notice_days", Decimal(str(clause.party_b_notice_days))))
        if "symmetry" in suffixes or (clause.mutual_termination and pa != pb):
            return (
                f"Clause {cid}: mutual termination is claimed but notice periods are "
                f"unequal (asymmetry) — Party A: {pa} days, Party B: {pb} days "
                f"(difference: {abs(pa - pb)} days)."
            )
        if "party_a_min" in suffixes or "party_b_min" in suffixes:
            mn = clause.minimum_notice_days or 0
            return (
                f"Clause {cid}: Party A notice {pa}d / Party B notice {pb}d — "
                f"one or both fall below the {mn}-day contractual minimum."
            )
        return f"Clause {cid}: termination notice clause has a logical contradiction."

    # --- R4: Auto-Renewal / Pre-Debit ------------------------------------
    if isinstance(clause, R4Clause):
        if "cancellation_required" in suffixes:
            return (
                f"Clause {cid}: auto-renewal clause has no cancellation mechanism — "
                f"violates FTC negative-option rules (US_FTC_NEGOPT)."
            )
        if "afa_required" in suffixes:
            amt = clause.recurring_debit_amount or Decimal("0")
            return (
                f"Clause {cid}: recurring debit ₹{amt:,.0f} exceeds ₹15,000 but "
                f"Additional Factor of Authentication (AFA) is not enabled — "
                f"violates RBI E-mandate Framework 2026 (IND_RBI_AFA_15K)."
            )
        if "opt_out_window" in suffixes:
            return (
                f"Clause {cid}: opt-out window {clause.opt_out_days}d ≥ billing "
                f"cycle {clause.billing_cycle_days}d — cancellation before "
                f"auto-renewal is impossible."
            )
        # India pre-debit notice (statute rule adds the >= 24 assertion)
        if clause.pre_debit_notice_hours is not None and clause.pre_debit_notice_hours < 24:
            return (
                f"Clause {cid}: pre-debit notice {clause.pre_debit_notice_hours}h < 24h "
                f"minimum — violates RBI E-mandate Framework 2026 (IND_RBI_PREDEBIT_24H)."
            )
        return f"Clause {cid}: auto-renewal clause has a constraint violation."

    # --- R5: Liability Cap vs Uncapped Indemnity -------------------------
    if isinstance(clause, R5Clause):
        cap = clause.aggregate_liability_cap
        return (
            f"Clause {cid}: uncapped indemnification obligation contradicts the "
            f"aggregate liability cap of {sym}{cap:,.0f} — no carve-out link present."
        )

    # --- R6: SLA Uptime vs Excluded Maintenance --------------------------
    if isinstance(clause, R6Clause):
        uptime = clause.uptime_percent
        excluded = clause.excluded_maintenance_minutes
        allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")
        overage = excluded - allowed
        return (
            f"Clause {cid}: {uptime}% SLA uptime allows only {allowed:.1f} min/month "
            f"downtime, but excluded maintenance is {excluded:.0f} min "
            f"(overage: {overage:.1f} min)."
        )

    # --- Fallback: label-suffix only (no clause object available) --------
    if "symmetry" in suffixes:
        return f"Clause {cid}: mutual termination claimed but notice periods are unequal (asymmetry)."
    if "party_a_min" in suffixes or "party_b_min" in suffixes:
        return f"Clause {cid}: one or both notice periods fall below the minimum threshold."
    if "cap_promise" in suffixes or "breach_predicate" in suffixes:
        return f"Clause {cid}: daily accrual rate exceeds the late-fee cap before the period ends."
    if "ica74_non_punitive" in suffixes:
        return f"Clause {cid}: escalated late-fee rate is potentially punitive (ICA §74)."
    if "opt_out_window" in suffixes:
        return f"Clause {cid}: opt-out window equals or exceeds the billing cycle."
    if "afa_required" in suffixes:
        return f"Clause {cid}: recurring debit > {sym}15,000 without AFA (RBI E-mandate 2026)."
    if "cancellation_required" in suffixes:
        return f"Clause {cid}: auto-renewal lacks a cancellation mechanism (FTC negative-option)."
    if "indemnity_vs_cap" in suffixes:
        return f"Clause {cid}: uncapped indemnity contradicts the aggregate liability cap."
    if "downtime_budget" in suffixes:
        return f"Clause {cid}: excluded maintenance exceeds the SLA downtime budget."
    if "deposit" in suffixes or "contract_cap" in suffixes:
        stat = f" ({statute_id})" if statute_id else ""
        return f"Clause {cid}: security deposit exceeds the statutory cap{stat}."
    if not labels:
        stat = f", statute: {statute_id}" if statute_id else ""
        return f"Clause {cid}: contradiction detected{stat}."
    return f"Clause {cid}: contradiction detected in constraints {sorted(suffixes)}."


# ---------------------------------------------------------------------------
# Counterexample extraction from clause fields
# ---------------------------------------------------------------------------


def _extract_ce_from_clauses(
    clauses: Sequence[Clause],
    conflict_ids: list[str],
    jurisdiction: Jurisdiction,
) -> Counterexample | None:
    """Build a concrete counterexample from the original clause field values."""
    values: dict[str, Decimal] = {}
    clause_map = {c.clause_id: c for c in clauses}

    for cid in conflict_ids:
        clause = clause_map.get(cid)
        if clause is None:
            continue

        if isinstance(clause, R1Clause):
            values["deposit_amount"] = clause.deposit_amount
            values["monthly_rent"] = clause.monthly_rent
            stat_cap = _r1_statutory_multiplier(clause, jurisdiction)
            if stat_cap is not None:
                cap_amount = stat_cap * clause.monthly_rent
                values["statutory_cap"] = cap_amount
                excess = clause.deposit_amount - cap_amount
                if excess > 0:
                    values["excess_deposit"] = excess

        elif isinstance(clause, R2Clause):
            rate = clause.daily_accrual_rate
            # Resolve cap
            if clause.late_fee_cap is not None:
                cap = clause.late_fee_cap
            elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
            else:
                if jurisdiction == "INDIA" and rate > Decimal("0"):
                    values["daily_accrual_rate"] = rate
                continue
            values["daily_accrual_rate"] = rate
            values["late_fee_cap"] = cap
            if rate > Decimal("0"):
                min_day = 1 if cap <= Decimal("0") else int(cap / rate) + 1
                values["days_late"] = Decimal(str(min_day))
                overcharge = rate * Decimal(str(min_day)) - cap
                values["overcharge"] = overcharge

        elif isinstance(clause, R3Clause):
            values["party_a_notice_days"] = Decimal(str(clause.party_a_notice_days))
            values["party_b_notice_days"] = Decimal(str(clause.party_b_notice_days))
            if clause.minimum_notice_days is not None:
                values["minimum_notice_days"] = Decimal(str(clause.minimum_notice_days))

        elif isinstance(clause, R4Clause):
            values["opt_out_days"] = Decimal(str(clause.opt_out_days))
            values["billing_cycle_days"] = Decimal(str(clause.billing_cycle_days))
            if clause.pre_debit_notice_hours is not None:
                values["pre_debit_notice_hours"] = Decimal(str(clause.pre_debit_notice_hours))
            if clause.recurring_debit_amount is not None:
                values["recurring_debit_amount"] = clause.recurring_debit_amount

        elif isinstance(clause, R5Clause):
            values["aggregate_liability_cap"] = clause.aggregate_liability_cap
            values["indemnity_uncapped"] = Decimal("1") if clause.indemnity_uncapped else Decimal("0")

        elif isinstance(clause, R6Clause):
            uptime = clause.uptime_percent
            excluded = clause.excluded_maintenance_minutes
            allowed = (Decimal("1") - uptime / Decimal("100")) * Decimal("43200")
            values["uptime_percent"] = uptime
            values["excluded_maintenance_minutes"] = excluded
            values["allowed_downtime_minutes"] = allowed
            overage = excluded - allowed
            if overage > 0:
                values["overage_minutes"] = overage

    return Counterexample(values=values) if values else None


def _r1_statutory_multiplier(clause: R1Clause, jurisdiction: Jurisdiction) -> Decimal | None:
    """Return the statutory multiplier k for the given R1 clause + jurisdiction."""
    if jurisdiction == "INDIA":
        return Decimal("2") if clause.residential else Decimal("6")
    if jurisdiction == "US_CA" and clause.residential:
        return Decimal("1")
    return None


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------


def _rv(value: Decimal | int | float) -> z3.RatNumRef:
    """Convert a Decimal (or numeric) to an exact Z3 rational constant."""
    return z3.RealVal(str(value))
