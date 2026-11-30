"""Pure Z3 encoding for ProofClause contract clauses."""

from dataclasses import dataclass
from typing import Sequence

import z3

from .models import Clause, R1Clause, R2Clause, R3Clause, R4Clause, R5Clause, R6Clause, Jurisdiction, ClauseIdError
from .statutes import get_rules


@dataclass
class CompileContext:
    """Context for compiling clauses to Z3 assertions."""
    solver: z3.Solver
    var: dict[str, z3.ArithRef]
    name_of: dict[int, str]  # assertion name index → clause_id for UNSAT core mapping

    def __init__(self):
        # Configure solver with unsat_core enabled
        self.solver = z3.Solver()
        self.solver.set(unsat_core=True)
        self.var = {}
        self.name_of = {}

        # Declare shared variables
        self.var["days_late"] = z3.Int("days_late")
        self.var["deposit_amount"] = z3.Real("deposit_amount")
        self.var["monthly_rent"] = z3.Real("monthly_rent")
        self.var["notice_days"] = z3.Int("notice_days")
        self.var["pre_debit_notice_hours"] = z3.Int("pre_debit_notice_hours")
        self.var["recurring_debit_amount"] = z3.Real("recurring_debit_amount")
        self.var["downtime_minutes"] = z3.Real("downtime_minutes")
        self.var["opt_out_days"] = z3.Int("opt_out_days")
        self.var["billing_cycle_days"] = z3.Int("billing_cycle_days")
        self.var["cancellation_mechanism"] = z3.String("cancellation_mechanism")
        self.var["aggregate_liability_cap"] = z3.Real("aggregate_liability_cap")
        self.var["indemnity_uncapped"] = z3.Bool("indemnity_uncapped")
        self.var["carve_out_link"] = z3.String("carve_out_link")
        self.var["uptime_percent"] = z3.Real("uptime_percent")
        self.var["excluded_maintenance_minutes"] = z3.Real("excluded_maintenance_minutes")
        self.var["party_a_notice_days"] = z3.Int("party_a_notice_days")
        self.var["party_b_notice_days"] = z3.Int("party_b_notice_days")
        self.var["minimum_notice_days"] = z3.Int("minimum_notice_days")
        self.var["late_fee_cap"] = z3.Real("late_fee_cap")
        self.var["daily_accrual_rate"] = z3.Real("daily_accrual_rate")
        self.var["escalated_rate"] = z3.Real("escalated_rate")


def compile_contract(clauses: Sequence[Clause], jurisdiction: Jurisdiction) -> CompileContext:
    """Compile a list of clauses into Z3 assertions.

    Args:
        clauses: Sequence of validated clause objects
        jurisdiction: The active jurisdiction for statutory overlays

    Returns:
        CompileContext with solver populated with assertions
    """
    ctx = CompileContext()

    # Get statutory rules for jurisdiction
    statutory_rules = get_rules(jurisdiction)

    # First, add statutory rules
    for rule in statutory_rules:
        rule.to_z3(ctx)

    # Then, compile each clause
    for i, clause in enumerate(clauses):
        clause_idx = f"clause_{i}"
        compile_clause(ctx, clause, clause_idx)

    return ctx


def compile_clause(ctx: CompileContext, clause: Clause, clause_idx: str) -> None:
    """Compile a single clause into Z3 assertions.

    Args:
        ctx: The compilation context
        clause: The clause to compile
        clause_idx: Index identifier for this clause (used in assertion names)
    """
    clause_id = clause.clause_id
    name = f"p({clause_id})"

    # Store mapping from assertion index to clause_id
    assertion_idx = len(ctx.name_of)
    ctx.name_of[assertion_idx] = clause_id

    if isinstance(clause, R1Clause):
        compile_r1(ctx, clause, clause_idx, name)
    elif isinstance(clause, R2Clause):
        compile_r2(ctx, clause, clause_idx, name)
    elif isinstance(clause, R3Clause):
        compile_r3(ctx, clause, clause_idx, name)
    elif isinstance(clause, R4Clause):
        compile_r4(ctx, clause, clause_idx, name)
    elif isinstance(clause, R5Clause):
        compile_r5(ctx, clause, clause_idx, name)
    elif isinstance(clause, R6Clause):
        compile_r6(ctx, clause, clause_idx, name)
    else:
        raise ValueError(f"Unknown clause type: {type(clause)}")


def compile_r1(ctx: CompileContext, clause: R1Clause, clause_idx: str, name: str) -> None:
    """Compile R1 (Security Deposit Cap) clause."""
    # Map clause fields to variables
    deposit_var = ctx.var["deposit_amount"]
    rent_var = ctx.var["monthly_rent"]
    ctx.solver.add(deposit_var == float(clause.deposit_amount), f"{name}.deposit")
    ctx.solver.add(rent_var == float(clause.monthly_rent), f"{name}.rent")

    # Contract-claimed multiplier (if present)
    if clause.multiplier is not None:
        multiplier_var = ctx.var.get("multiplier")
        if multiplier_var is not None:
            ctx.solver.add(multiplier_var == float(clause.multiplier), f"{name}.multiplier")

    # Statutory cap is added via statutory rules in compile_contract


def compile_r2(ctx: CompileContext, clause: R2Clause, clause_idx: str, name: str) -> None:
    """Compile R2 (Late Fee Cap vs. Daily Accrual) clause."""
    # Map clause fields to variables
    ctx.solver.add(ctx.var["daily_accrual_rate"] == float(clause.daily_accrual_rate), f"{name}.daily_accrual_rate")

    if clause.late_fee_cap is not None:
        ctx.solver.add(ctx.var["late_fee_cap"] == float(clause.late_fee_cap), f"{name}.late_fee_cap")
    elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
        # Derive flat cap from percentage
        cap_value = float(clause.late_fee_cap_pct / 100 * clause.base_amount)
        ctx.solver.add(ctx.var["late_fee_cap"] == cap_value, f"{name}.late_fee_cap_pct_derived")

    # Escalation check for India jurisdiction
    if clause.escalates_after_default and clause.escalated_rate is not None:
        ctx.solver.add(ctx.var["escalated_rate"] == float(clause.escalated_rate), f"{name}.escalated_rate")


def compile_r3(ctx: CompileContext, clause: R3Clause, clause_idx: str, name: str) -> None:
    """Compile R3 (Termination Notice Asymmetry) clause."""
    # Map clause fields to variables
    ctx.solver.add(ctx.var["party_a_notice_days"] == clause.party_a_notice_days, f"{name}.party_a")
    ctx.solver.add(ctx.var["party_b_notice_days"] == clause.party_b_notice_days, f"{name}.party_b")

    # Minimum notice days (if present)
    if clause.minimum_notice_days is not None:
        ctx.solver.add(ctx.var["minimum_notice_days"] == clause.minimum_notice_days, f"{name}.min_notice")

    # Symmetry constraint (if mutual_termination)
    if clause.mutual_termination:
        ctx.solver.add(
            ctx.var["party_a_notice_days"] == ctx.var["party_b_notice_days"],
            f"{name}.symmetry"
        )


def compile_r4(ctx: CompileContext, clause: R4Clause, clause_idx: str, name: str) -> None:
    """Compile R4 (Auto-Renewal and Pre-Debit) clause."""
    # Map clause fields to variables
    ctx.solver.add(ctx.var["opt_out_days"] == clause.opt_out_days, f"{name}.opt_out")
    ctx.solver.add(ctx.var["billing_cycle_days"] == clause.billing_cycle_days, f"{name}.billing_cycle")

    # Opt-out window must be less than billing cycle
    ctx.solver.add(
        ctx.var["opt_out_days"] < ctx.var["billing_cycle_days"],
        f"{name}.opt_out_window"
    )

    if clause.pre_debit_notice_hours is not None:
        ctx.solver.add(
            ctx.var["pre_debit_notice_hours"] == clause.pre_debit_notice_hours,
            f"{name}.pre_debit_hours"
        )

    if clause.recurring_debit_amount is not None:
        ctx.solver.add(
            ctx.var["recurring_debit_amount"] == float(clause.recurring_debit_amount),
            f"{name}.recurring_debit"
        )

    if clause.cancellation_mechanism is not None:
        ctx.solver.add(
            ctx.var["cancellation_mechanism"] == clause.cancellation_mechanism,
            f"{name}.cancellation"
        )


def compile_r5(ctx: CompileContext, clause: R5Clause, clause_idx: str, name: str) -> None:
    """Compile R5 (Liability Cap vs. Uncapped Indemnity) clause."""
    # Map clause fields to variables
    ctx.solver.add(ctx.var["aggregate_liability_cap"] == float(clause.aggregate_liability_cap), f"{name}.liability_cap")

    # Indemnity uncapped flag
    if clause.indemnity_uncapped:
        ctx.solver.add(z3.BoolVal(True), f"{name}.indemnity_uncapped")
    else:
        ctx.solver.add(z3.BoolVal(False), f"{name}.indemnity_uncapped")

    # Carve-out link (if present and non-empty, no contradiction is asserted)
    if clause.carve_out_link is not None and clause.carve_out_link.strip():
        # Carve-out present - SAT for R5 alone
        ctx.solver.add(z3.BoolVal(True), f"{name}.carve_out_present")


def compile_r6(ctx: CompileContext, clause: R6Clause, clause_idx: str, name: str) -> None:
    """Compile R6 (SLA Uptime vs. Excluded Maintenance) clause."""
    # Map clause fields to variables
    ctx.solver.add(ctx.var["uptime_percent"] == float(clause.uptime_percent), f"{name}.uptime")
    ctx.solver.add(ctx.var["excluded_maintenance_minutes"] == float(clause.excluded_maintenance_minutes), f"{name}.excluded_maint")

    # Compute allowed downtime: (1 - uptime/100) * 43200
    allowed_downtime = (1 - ctx.var["uptime_percent"] / 100) * 43200
    ctx.solver.add(
        ctx.var["excluded_maintenance_minutes"] <= allowed_downtime,
        f"{name}.downtime_budget"
    )