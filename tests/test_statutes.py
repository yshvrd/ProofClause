"""Tests for jurisdiction statutory overlays in statutes.py."""

import pytest
from decimal import Decimal

from backend.models import R1Clause, R2Clause, R3Clause, R4Clause, R5Clause, R6Clause, Jurisdiction
from backend.statutes import get_rules, StatuteRule


class TestGetRules:
    """Test get_rules function for each jurisdiction."""

    def test_india_rules(self):
        """India jurisdiction should return 7 rules."""
        rules = get_rules("INDIA")
        assert len(rules) == 7
        rule_ids = {r.rule_id for r in rules}
        assert rule_ids == {
            "IND_MTA_RES_DEPOSIT",
            "IND_MTA_NONRES_DEPOSIT",
            "IND_MTA_HOLDOVER_2X",
            "IND_MTA_HOLDOVER_4X",
            "IND_ICA_S74",
            "IND_RBI_PREDEBIT_24H",
            "IND_RBI_AFA_15K",
        }

    def test_us_ca_rules(self):
        """US_CA jurisdiction should return 2 rules."""
        rules = get_rules("US_CA")
        assert len(rules) == 2
        rule_ids = {r.rule_id for r in rules}
        assert rule_ids == {
            "US_CA_CIV_RES_DEPOSIT",
            "US_FTC_NEGOPT",
        }

    def test_internal_rules(self):
        """INTERNAL jurisdiction should return no rules."""
        rules = get_rules("INTERNAL")
        assert len(rules) == 0


class TestStatuteRuleCitations:
    """Test that each rule has a valid citation."""

    @pytest.mark.parametrize("rule", get_rules("INDIA"))
    def test_india_rule_citation(self, rule: StatuteRule):
        """India rules should have non-empty citations."""
        assert len(rule.citation) > 0
        assert "Model Tenancy Act" in rule.citation or "Indian Contract Act" in rule.citation or "RBI" in rule.citation

    @pytest.mark.parametrize("rule", get_rules("US_CA"))
    def test_us_ca_rule_citation(self, rule: StatuteRule):
        """US_CA rules should have non-empty citations."""
        assert len(rule.citation) > 0
        assert "Cal. Civ. Code" in rule.citation or "FTC" in rule.citation


class TestStatuteRuleJurisdiction:
    """Test that each rule has the correct jurisdiction."""

    @pytest.mark.parametrize("rule", get_rules("INDIA"))
    def test_india_rule_jurisdiction(self, rule: StatuteRule):
        """India rules should have INDIA jurisdiction."""
        assert rule.jurisdiction == "INDIA"

    @pytest.mark.parametrize("rule", get_rules("US_CA"))
    def test_us_ca_rule_jurisdiction(self, rule: StatuteRule):
        """US_CA rules should have US_CA jurisdiction."""
        assert rule.jurisdiction == "US_CA"


class TestStatuteRuleToZ3:
    """Test StatuteRule.to_z3 method."""

    def test_r1_india_residential_deposit(self):
        """Test India residential deposit cap via IND_MTA_RES_DEPOSIT."""
        from backend.compiler import CompileContext
        import z3

        # Create a compiled R1 clause with deposit_amount > 2 * monthly_rent (violation)
        clause = R1Clause(
            clause_id="R1-violation",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("30000"),  # 3× rent, violates 2× cap
            multiplier=None,
            residential=True,
        )

        ctx = CompileContext()
        ctx.var["deposit_amount"] = z3.Real("deposit_amount")
        ctx.var["monthly_rent"] = z3.Real("monthly_rent")

        # Add clause constraint
        ctx.solver.add(ctx.var["deposit_amount"] == 30000)
        ctx.solver.add(ctx.var["monthly_rent"] == 10000)

        # Add India statutory rule
        rule = StatuteRule("IND_MTA_RES_DEPOSIT", "INDIA", "Model Tenancy Act 2021 §11 (residential)")
        rule.to_z3(ctx)

        # Should be UNSAT because 30000 > 2 * 10000
        assert ctx.solver.check() == z3.unsat

    def test_r1_india_residential_deposit_complying(self):
        """Test India residential deposit cap with compliant deposit."""
        from backend.compiler import CompileContext
        import z3

        # Create a compliant R1 clause with deposit_amount <= 2 * monthly_rent
        clause = R1Clause(
            clause_id="R1-compliant",
            monthly_rent=Decimal("10000"),
            deposit_amount=Decimal("15000"),  # 1.5× rent, complies with 2× cap
            multiplier=None,
            residential=True,
        )

        ctx = CompileContext()
        ctx.var["deposit_amount"] = z3.Real("deposit_amount")
        ctx.var["monthly_rent"] = z3.Real("monthly_rent")

        # Add clause constraint
        ctx.solver.add(ctx.var["deposit_amount"] == 15000)
        ctx.solver.add(ctx.var["monthly_rent"] == 10000)

        # Add India statutory rule
        rule = StatuteRule("IND_MTA_RES_DEPOSIT", "INDIA", "Model Tenancy Act 2021 §11 (residential)")
        rule.to_z3(ctx)

        # Should be SAT because 15000 <= 2 * 10000
        assert ctx.solver.check() == z3.sat

    def test_r1_india_nonresidential_deposit(self):
        """Test India non-residential deposit cap via IND_MTA_NONRES_DEPOSIT."""
        from backend.compiler import CompileContext
        import z3

        # Create a non-residential R1 clause
        clause = R1Clause(
            clause_id="R1-nonres-violation",
            monthly_rent=Decimal("50000"),
            deposit_amount=Decimal("400000"),  # 8× rent, violates 6× cap
            multiplier=None,
            residential=False,
        )

        ctx = CompileContext()
        ctx.var["deposit_amount"] = z3.Real("deposit_amount")
        ctx.var["monthly_rent"] = z3.Real("monthly_rent")

        # Add clause constraint
        ctx.solver.add(ctx.var["deposit_amount"] == 400000)
        ctx.solver.add(ctx.var["monthly_rent"] == 50000)

        # Add India statutory rule
        rule = StatuteRule("IND_MTA_NONRES_DEPOSIT", "INDIA", "Model Tenancy Act 2021 §11 (non-residential)")
        rule.to_z3(ctx)

        # Should be UNSAT because 400000 > 6 * 50000
        assert ctx.solver.check() == z3.unsat

    def test_r1_us_ca_residential_deposit(self):
        """Test US/CA residential deposit cap via US_CA_CIV_RES_DEPOSIT."""
        from backend.compiler import CompileContext
        import z3

        # Create a US/CA R1 clause with deposit_amount > 1 * monthly_rent
        clause = R1Clause(
            clause_id="R1-us-ca-violation",
            monthly_rent=Decimal("3000"),
            deposit_amount=Decimal("5000"),  # Violates 1× cap
            multiplier=None,
            residential=True,
        )

        ctx = CompileContext()
        ctx.var["deposit_amount"] = z3.Real("deposit_amount")
        ctx.var["monthly_rent"] = z3.Real("monthly_rent")

        # Add clause constraint
        ctx.solver.add(ctx.var["deposit_amount"] == 5000)
        ctx.solver.add(ctx.var["monthly_rent"] == 3000)

        # Add US/CA statutory rule
        rule = StatuteRule("US_CA_CIV_RES_DEPOSIT", "US_CA", "Cal. Civ. Code §1950.5")
        rule.to_z3(ctx)

        # Should be UNSAT because 5000 > 1 * 3000
        assert ctx.solver.check() == z3.unsat

    def test_r4_india_predebit_notice(self):
        """Test India pre-debit notice via IND_RBI_PREDEBIT_24H."""
        from backend.compiler import CompileContext
        import z3

        # Create an R4 clause with insufficient pre-debit notice
        clause = R4Clause(
            clause_id="R4-violation",
            opt_out_days=3,
            billing_cycle_days=30,
            pre_debit_notice_hours=12,  # Violates 24-hour requirement
            recurring_debit_amount=None,
            afa_enabled=False,
            cancellation_mechanism=None,
        )

        ctx = CompileContext()
        ctx.var["pre_debit_notice_hours"] = z3.Int("pre_debit_notice_hours")

        # Add clause constraint
        ctx.solver.add(ctx.var["pre_debit_notice_hours"] == 12)

        # Add India statutory rule
        rule = StatuteRule("IND_RBI_PREDEBIT_24H", "INDIA", "RBI E-mandate Framework 2026")
        rule.to_z3(ctx)

        # Should be UNSAT because 12 < 24
        assert ctx.solver.check() == z3.unsat

    def test_r4_india_predebit_notice_complying(self):
        """Test India pre-debit notice with compliant notice."""
        from backend.compiler import CompileContext
        import z3

        # Create a compliant R4 clause
        clause = R4Clause(
            clause_id="R4-compliant",
            opt_out_days=3,
            billing_cycle_days=30,
            pre_debit_notice_hours=24,  # Complies with 24-hour requirement
            recurring_debit_amount=None,
            afa_enabled=False,
            cancellation_mechanism=None,
        )

        ctx = CompileContext()
        ctx.var["pre_debit_notice_hours"] = z3.Int("pre_debit_notice_hours")

        # Add clause constraint
        ctx.solver.add(ctx.var["pre_debit_notice_hours"] == 24)

        # Add India statutory rule
        rule = StatuteRule("IND_RBI_PREDEBIT_24H", "INDIA", "RBI E-mandate Framework 2026")
        rule.to_z3(ctx)

        # Should be SAT because 24 >= 24
        assert ctx.solver.check() == z3.sat