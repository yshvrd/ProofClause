"""Jurisdiction statutory overlays for ProofClause."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import z3

from .models import Jurisdiction

if TYPE_CHECKING:
    from .compiler import CompileContext


@dataclass(frozen=True)
class StatuteRule:
    """A statutory rule with jurisdiction and Z3 encoding."""
    rule_id: str
    jurisdiction: Jurisdiction
    citation: str
    unbounded_penalty_check: bool = False  # True for rules that flag open-ended penalties

    def to_z3(self, ctx: "CompileContext") -> None:
        """Add the Z3 assertion for this rule to the context."""
        rule_id = self.rule_id

        # India - Model Tenancy Act 2021
        if rule_id == "IND_MTA_RES_DEPOSIT":
            # residential: deposit_amount <= 2 * monthly_rent
            deposit_var = ctx.var.get("deposit_amount")
            rent_var = ctx.var.get("monthly_rent")
            if deposit_var is not None and rent_var is not None:
                ctx.solver.assert_and_track(deposit_var <= 2 * rent_var, f"s({rule_id})")
        elif rule_id == "IND_MTA_NONRES_DEPOSIT":
            # non-residential: deposit_amount <= 6 * monthly_rent
            deposit_var = ctx.var.get("deposit_amount")
            rent_var = ctx.var.get("monthly_rent")
            if deposit_var is not None and rent_var is not None:
                ctx.solver.assert_and_track(deposit_var <= 6 * rent_var, f"s({rule_id})")
        elif rule_id == "IND_MTA_HOLDOVER_2X":
            # holdover deposit 2× cap (state-variable disclaimer)
            # This is a warning, not a hard constraint
            pass
        elif rule_id == "IND_MTA_HOLDOVER_4X":
            # holdover deposit 4× cap (state-variable disclaimer)
            # This is a warning, not a hard constraint
            pass
        elif rule_id == "IND_ICA_S74":
            # Indian Contract Act 1872 §74 - punitive escalation check
            # If escalated_rate is punitive (excessive), flag the clause
            # This is checked via the clause's escalated_rate field
            pass
        elif rule_id == "IND_RBI_PREDEBIT_24H":
            # RBI E-mandate Framework 2026: pre_debit_notice_hours >= 24
            pre_debit_var = ctx.var.get("pre_debit_notice_hours")
            if pre_debit_var is not None:
                ctx.solver.assert_and_track(pre_debit_var >= 24, f"s({rule_id})")
        elif rule_id == "IND_RBI_AFA_15K":
            # RBI E-mandate Framework 2026: recurring_debit_amount > 15000 requires AFA
            # This is a flag, not a hard constraint
            pass
        elif rule_id == "US_CA_CIV_RES_DEPOSIT":
            # California Civil Code §1950.5: deposit_amount <= 1 * monthly_rent (residential)
            deposit_var = ctx.var.get("deposit_amount")
            rent_var = ctx.var.get("monthly_rent")
            if deposit_var is not None and rent_var is not None:
                ctx.solver.assert_and_track(deposit_var <= 1 * rent_var, f"s({rule_id})")
        elif rule_id == "US_FTC_NEGOPT":
            # FTC negative-option rule: cancellation_mechanism must be present and non-empty
            # This is checked via the clause's cancellation_mechanism field
            pass


def get_rules(jurisdiction: Jurisdiction) -> list[StatuteRule]:
    """Get the statutory rules for a given jurisdiction."""
    rules = []

    if jurisdiction == "INDIA":
        rules = [
            StatuteRule("IND_MTA_RES_DEPOSIT", "INDIA", "Model Tenancy Act 2021 §11 (residential)"),
            StatuteRule("IND_MTA_NONRES_DEPOSIT", "INDIA", "Model Tenancy Act 2021 §11 (non-residential)"),
            StatuteRule("IND_MTA_HOLDOVER_2X", "INDIA", "Model Tenancy Act 2021 (holdover 2×)"),
            StatuteRule("IND_MTA_HOLDOVER_4X", "INDIA", "Model Tenancy Act 2021 (holdover 4×)"),
            StatuteRule("IND_ICA_S74", "INDIA", "Indian Contract Act 1872 §74"),
            StatuteRule("IND_RBI_PREDEBIT_24H", "INDIA", "RBI E-mandate Framework 2026"),
            StatuteRule("IND_RBI_AFA_15K", "INDIA", "RBI E-mandate Framework 2026"),
        ]
    elif jurisdiction == "US_CA":
        rules = [
            StatuteRule("US_CA_CIV_RES_DEPOSIT", "US_CA", "Cal. Civ. Code §1950.5"),
            StatuteRule("US_FTC_NEGOPT", "US_CA", "FTC negative-option rule"),
        ]
    elif jurisdiction == "INTERNAL":
        # No statutory assertions for INTERNAL jurisdiction
        rules = []

    return rules
