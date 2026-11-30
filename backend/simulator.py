"""SimSession — <50 ms incremental re-solve via Z3 push/pop.

Design
------
SimSession holds the *base* Z3 Solver containing only relational and
statutory constraints.  Slider-overridable variables (``deposit_amount``,
``days_late``, ``party_a_notice_days``, ``party_b_notice_days``) are
intentionally **not** bound in the base solver — they remain free
variables.

Each ``simulate(overrides)`` call:
1. Pushes a Z3 scope.
2. Asserts the override values as ``assert_and_track`` inside that scope.
3. Calls ``solver.check()``.
4. Pops the scope (regardless of result).

This guarantees that the base solver is never mutated by slider changes,
so moving a slider back below the contradiction threshold cleanly restores
SAT.

R2 special handling (Req 8.1 / design.md)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
The base solver contains the cap promise
``daily_accrual_rate * days_late <= late_fee_cap``.  When
``simulate({'days_late': d})`` is called:
  - ``days_late == d`` is pushed, together with the promise.
  - If ``rate * d > cap`` then the promise is UNSAT → returns UNSAT.
  - If ``rate * d <= cap`` → returns SAT.
This is precisely the "exact threshold flip" behaviour specified in the
task constraints.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Sequence

import z3

from .compiler import (
    _build_unsat_verdict,
    _extract_ce_from_clauses,
    _compile_clause,
    compile_contract_base,
    CompileContext,
)
from .models import (
    Clause,
    Counterexample,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    Verdict,
)


class SimSession:
    """Incremental re-solve session built on Z3 push/pop.

    Parameters
    ----------
    clauses:
        The validated clause list for this session.
    jurisdiction:
        Active statutory overlay.
    """

    def __init__(
        self,
        clauses: Sequence[Clause],
        jurisdiction: Jurisdiction,
    ) -> None:
        self._clauses = list(clauses)
        self._jurisdiction = jurisdiction
        self.session_id: str | None = None  # Populated by analyzer
        # Build the base context — no concrete slider values asserted.
        self._ctx = compile_contract_base(clauses, jurisdiction)
        # Slider defaults derived from the original clause fields, so that
        # simulate({}) reproduces the static compile verdict and overrides
        # replace these defaults.
        self._slider_defaults = _slider_defaults(self._clauses)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def simulate(self, overrides: dict[str, Decimal]) -> Verdict:
        """Re-solve with concrete slider values and return an updated Verdict.

        Parameters
        ----------
        overrides:
            Mapping of slider variable name → concrete value.  Supported
            keys: ``deposit_amount``, ``days_late``, ``party_a_notice_days``,
            ``party_b_notice_days``.  Keys not provided fall back to the
            defaults derived from the original clause fields (e.g. the R1
            deposit amount, the R3 notice periods, and the R2 minimum
            contradiction day).

        Returns
        -------
        Verdict
            SAT when all values satisfy the base constraints, UNSAT with
            an updated counterexample when they violate any constraint.
        """
        # Merge: original clause values first, then user overrides on top
        merged: dict[str, Decimal] = dict(self._slider_defaults)
        for field, value in overrides.items():
            merged[field] = value

        solver = self._ctx.solver

        solver.push()
        try:
            for field_name, value in merged.items():
                var = self._ctx.var.get(field_name)
                if var is None:
                    continue  # unknown override key
                solver.assert_and_track(
                    var == _coerce(var, value), f"sim({field_name})"
                )

            result = solver.check()

            if result == z3.sat:
                return Verdict(
                    status="SAT",
                    conflicting_clause_ids=[],
                    proof_traces=[],
                    counterexample=None,
                    disclaimers=[],
                )

            if result == z3.unsat:
                # Substitute the merged slider values into the clause list so
                # the counterexample reflects the current slider positions.
                sub_clauses = _substitute_sliders(self._clauses, merged)
                
                # Collect all conflicting clause IDs by checking each clause
                # under the active jurisdiction with the merged slider values
                all_conflicting_ids = set()
                
                # First, get the core from the combined check
                core_labels = [str(c) for c in solver.unsat_core()]
                for label in core_labels:
                    if label.startswith("s("):
                        continue
                    cid = self._ctx.name_of.get(label)
                    if cid and not label.startswith("sim("):
                        all_conflicting_ids.add(cid)
                
                # Second, check each clause individually to catch ALL conflicts
                for clause in sub_clauses:
                    if clause.clause_id in all_conflicting_ids:
                        continue
                    
                    # Create a temporary solver with only this clause's constraints
                    temp_solver = z3.Solver()
                    temp_solver.set(unsat_core=True)
                    temp_ctx = CompileContext()
                    temp_ctx.var = dict(self._ctx.var)
                    temp_ctx.solver = temp_solver
                    
                    # Compile this single clause
                    _compile_clause(temp_ctx, clause, self._jurisdiction, bind_sliders=True)
                    
                    # Check if this single clause is UNSAT
                    if temp_solver.check() == z3.unsat:
                        all_conflicting_ids.add(clause.clause_id)
                
                # Sort deterministically
                clause_ids = sorted(all_conflicting_ids)
                
                # Build verdict with ALL conflicting clauses
                verdict = _build_unsat_verdict(
                    self._ctx,
                    clauses=sub_clauses,
                    jurisdiction=self._jurisdiction,
                )
                
                # Overlay the concrete slider values and recompute derived fields
                if verdict.counterexample is not None:
                    values = dict(verdict.counterexample.values)
                    values.update(merged)
                    # Recompute R2 overcharge at the current days_late
                    _refresh_derived(values, sub_clauses)
                    verdict = verdict.model_copy(
                        update={"counterexample": Counterexample(values=values)}
                    )
                else:
                    verdict = verdict.model_copy(
                        update={"counterexample": Counterexample(values=dict(merged))}
                    )
                return verdict

            raise RuntimeError(f"Z3 returned unknown: {solver.reason_unknown()}")

        finally:
            solver.pop()


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------


def _coerce(var: z3.ExprRef, value: Decimal) -> z3.ExprRef:
    """Convert a Decimal to the matching Z3 sort (Int or Real)."""
    if z3.is_int(var):
        return z3.IntVal(int(value))
    return z3.RealVal(str(value))


def _slider_defaults(clauses: Sequence[Clause]) -> dict[str, Decimal]:
    """Extract the default slider values from the original clause fields.

    These become the baseline passed to the solver in simulate().  When no
    override is provided for a field, its clause-field value is used so that
    simulate({}) reproduces the same verdict as a fresh compile_and_solve.
    """
    defaults: dict[str, Decimal] = {}
    for clause in clauses:
        if isinstance(clause, R1Clause):
            defaults["deposit_amount"] = clause.deposit_amount
        elif isinstance(clause, R2Clause):
            # min_day for R2: the exact first contradiction day
            rate = clause.daily_accrual_rate
            if rate <= Decimal("0"):
                continue
            if clause.late_fee_cap is not None:
                cap = clause.late_fee_cap
            elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
            else:
                continue
            min_day = 1 if cap <= Decimal("0") else int(cap / rate) + 1
            defaults["days_late"] = Decimal(str(min_day))
        elif isinstance(clause, R3Clause):
            defaults["party_a_notice_days"] = Decimal(str(clause.party_a_notice_days))
            defaults["party_b_notice_days"] = Decimal(str(clause.party_b_notice_days))
    return defaults


def _substitute_sliders(
    clauses: Sequence[Clause],
    merged: dict[str, Decimal],
) -> list[Clause]:
    """Return a clause list with merged slider values applied to clause fields."""
    result: list[Clause] = []
    for clause in clauses:
        updates: dict = {}
        if isinstance(clause, R1Clause) and "deposit_amount" in merged:
            # Ensure we pass Decimal, not float
            updates["deposit_amount"] = Decimal(str(merged["deposit_amount"]))
        elif isinstance(clause, R3Clause):
            if "party_a_notice_days" in merged:
                # Convert Decimal to int safely
                dec_val = merged["party_a_notice_days"]
                updates["party_a_notice_days"] = int(dec_val)
            if "party_b_notice_days" in merged:
                dec_val = merged["party_b_notice_days"]
                updates["party_b_notice_days"] = int(dec_val)
        result.append(clause.model_copy(update=updates) if updates else clause)
    return result


def _refresh_derived(values: dict[str, Decimal], clauses: Sequence[Clause]) -> None:
    """Recompute derived fields (R2 overcharge) in the values dict in-place."""
    for clause in clauses:
        if isinstance(clause, R2Clause):
            rate = clause.daily_accrual_rate
            if "days_late" in values and rate > Decimal("0"):
                if clause.late_fee_cap is not None:
                    cap = clause.late_fee_cap
                elif clause.late_fee_cap_pct is not None and clause.base_amount is not None:
                    cap = clause.late_fee_cap_pct / Decimal("100") * clause.base_amount
                else:
                    continue
                d = values["days_late"]
                overcharge = rate * d - cap
                if overcharge > 0:
                    values["overcharge"] = overcharge
