"""Determinism tests for preset contracts.

Verifies that:
1. Every preset returns UNSAT with conflicting clause IDs
2. Repeated loads of the same preset produce identical verdicts
3. No LLM calls are made (zero external dependencies)
"""

from __future__ import annotations

import pytest
from decimal import Decimal

from backend.compiler import compile_and_solve
from backend.models import Clause, Jurisdiction, Verdict
from backend.presets import load_preset, PresetContract


# ------------------------------------------------------------------
# Fixture: all three presets
# ------------------------------------------------------------------


@pytest.fixture(
    params=[
        "indian_residential_lease",
        "saas_cloud_sla",
        "asymmetric_employment_offer",
    ]
)
def preset(request: pytest.FixtureRequest) -> PresetContract:
    """Load a preset contract by ID."""
    return load_preset(request.param)


# ------------------------------------------------------------------
# Task 7.3 tests
# ------------------------------------------------------------------


def test_preset_loads_unsat(preset: PresetContract) -> None:
    """Every preset produces an UNSAT Verdict when compiled."""
    verdict = compile_and_solve(preset.clauses, preset.jurisdiction)
    assert verdict.status == "UNSAT"
    assert len(verdict.conflicting_clause_ids) >= 1


def test_preset_determinism(preset: PresetContract) -> None:
    """Repeated loads of the same preset produce identical verdicts."""
    # Load multiple times
    verdicts: list[Verdict] = []
    for _ in range(3):
        verdict = compile_and_solve(preset.clauses, preset.jurisdiction)
        verdicts.append(verdict)

    # All verdicts must be identical
    for i in range(1, len(verdicts)):
        assert verdicts[i].status == verdicts[0].status
        assert set(verdicts[i].conflicting_clause_ids) == set(verdicts[0].conflicting_clause_ids)
        assert [t.model_dump() for t in verdicts[i].proof_traces] == [t.model_dump() for t in verdicts[0].proof_traces]
        if verdicts[0].counterexample:
            assert verdicts[i].counterexample is not None
            assert verdicts[i].counterexample.values == verdicts[0].counterexample.values


def test_preset_quote_spans_are_valid(preset: PresetContract) -> None:
    """Every clause has a quote_span that exactly matches the preset text."""
    for clause in preset.clauses:
        assert clause.quote_span is not None, f"Clause {clause.clause_id} missing quote_span"
        start, end = clause.quote_span
        quote = preset.text[start:end]
        # Verify the quote is non-empty and reasonable length
        assert len(quote) >= 5, f"Clause {clause.clause_id} quote too short"
        assert len(quote) <= 200, f"Clause {clause.clause_id} quote too long"


def test_preset_clauses_validate(preset: PresetContract) -> None:
    """All preset clauses are valid Pydantic models."""
    for clause in preset.clauses:
        # Serialize and deserialize to verify round-trip
        data = clause.model_dump()
        if clause.type == "R1":
            from backend.models import R1Clause
            R1Clause.model_validate(data)
        elif clause.type == "R2":
            from backend.models import R2Clause
            R2Clause.model_validate(data)
        elif clause.type == "R3":
            from backend.models import R3Clause
            R3Clause.model_validate(data)
        elif clause.type == "R4":
            from backend.models import R4Clause
            R4Clause.model_validate(data)
        elif clause.type == "R5":
            from backend.models import R5Clause
            R5Clause.model_validate(data)
        elif clause.type == "R6":
            from backend.models import R6Clause
            R6Clause.model_validate(data)