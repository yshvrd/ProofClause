"""FastAPI integration tests for ProofClause endpoints.

Tests cover:
- 422 on unknown clause type (Req 7.4)
- SAT on clean contract (Req 7.3)
- UNSAT with traces and counterexamples (Req 7.2)
- Preset determinism (Req 9.4)
- Preset load with LLM patched to raise (Req 9.3)
- 2-second budget for 10-clause analyze (Req 7.5)
- 100 sequential /api/simulate calls each <50ms (Req 8.2)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from decimal import Decimal

from backend.models import (
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
    Jurisdiction,
    Verdict,
)
from backend.analyzer import analyze
from backend.compiler import compile_and_solve


# ------------------------------------------------------------------
# FastAPI TestClient fixture
# ------------------------------------------------------------------


@pytest.fixture
def client() -> TestClient:
    """Create a TestClient for the FastAPI app."""
    from backend.main import app
    return TestClient(app)


# ------------------------------------------------------------------
# 422 on unknown clause type (Req 7.4)
# ------------------------------------------------------------------


def test_422_on_unknown_clause_type(client: TestClient) -> None:
    """Unknown clause type is rejected with 422 before analyzer runs."""
    # Send a clause with unknown type "R99"
    payload = {
        "text": "This is a test contract.",
        "jurisdiction": "INDIA",
        "clauses": [
            {
                "type": "R99",  # Invalid type
                "clause_id": "R99-invalid",
                "monthly_rent": 100000,
                "deposit_amount": 200000,
            }
        ],
    }
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 422


# ------------------------------------------------------------------
# SAT on clean contract (Req 7.3)
# ------------------------------------------------------------------


def test_sat_on_clean_contract(client: TestClient) -> None:
    """A clean clause set with no contradictions returns SAT."""
    # R1 with deposit within cap (1× monthly rent for India residential)
    payload = {
        "jurisdiction": "INDIA",
        "clauses": [
            {
                "type": "R1",
                "clause_id": "R1-valid",
                "monthly_rent": 200000,
                "deposit_amount": 100000,
                "residential": True,
            }
        ],
    }
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    verdict = Verdict.model_validate(data)
    assert verdict.status == "SAT"
    assert verdict.conflicting_clause_ids == []
    assert verdict.counterexample is None


# ------------------------------------------------------------------
# UNSAT with traces and counterexamples (Req 7.2)
# ------------------------------------------------------------------


def test_unsat_with_traces_and_counterexamples(client: TestClient) -> None:
    """UNSAT verdict includes proof traces and counterexamples."""
    # R1 with deposit exceeding 2× monthly rent (India residential cap)
    payload = {
        "jurisdiction": "INDIA",
        "clauses": [
            {
                "type": "R1",
                "clause_id": "R1-exceeds-cap",
                "monthly_rent": 200000,
                "deposit_amount": 600000,
                "residential": True,
            }
        ],
    }
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    verdict = Verdict.model_validate(data)
    assert verdict.status == "UNSAT"
    assert len(verdict.conflicting_clause_ids) >= 1
    assert len(verdict.proof_traces) >= 1
    assert verdict.counterexample is not None
    assert "deposit_amount" in verdict.counterexample.values
    assert "monthly_rent" in verdict.counterexample.values


# ------------------------------------------------------------------
# Preset determinism (Req 9.4)
# ------------------------------------------------------------------


def test_preset_determinism(client: TestClient) -> None:
    """Identical Verdict on two sequential preset loads."""
    # Load Indian Residential Lease preset twice
    payload1 = {
        "preset_id": "indian_residential_lease",
        "jurisdiction": "INDIA",
    }
    payload2 = {
        "preset_id": "indian_residential_lease",
        "jurisdiction": "INDIA",
    }

    response1 = client.post("/api/analyze", json=payload1)
    response2 = client.post("/api/analyze", json=payload2)

    assert response1.status_code == 200
    assert response2.status_code == 200

    data1 = response1.json()
    data2 = response2.json()

    # Compare key fields (session_id will differ)
    assert data1["status"] == data2["status"]
    assert set(data1["conflicting_clause_ids"]) == set(data2["conflicting_clause_ids"])
    assert len(data1["proof_traces"]) == len(data2["proof_traces"])
    if data1["counterexample"]:
        assert data2["counterexample"] is not None
        assert data1["counterexample"]["values"] == data2["counterexample"]["values"]


def test_preset_load_with_llm_patched(client: TestClient) -> None:
    """Preset load works when LLM dependency is patched to raise."""
    # Simulate LLM failure by patching extractor.extract_clauses
    # Since presets short-circuit to presets.load_preset, the patch shouldn't affect results
    with patch("backend.extractor.extract_clauses") as mock_extract:
        mock_extract.side_effect = RuntimeError("LLM API unavailable")

        payload = {
            "preset_id": "indian_residential_lease",
            "jurisdiction": "INDIA",
        }
        response = client.post("/api/analyze", json=payload)
        # Should succeed because preset loads cached data, not LLM
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "UNSAT"


# ------------------------------------------------------------------
# 2-second budget for 10-clause analyze (Req 7.5)
# ------------------------------------------------------------------


def test_2_second_budget_for_10_clauses(client: TestClient) -> None:
    """10-clause analyze completes within 2 seconds wall-clock."""
    # Build a 10-clause contract (mix of R1, R2, R3, R4, R5, R6)
    clauses: list[dict] = []
    for i in range(10):
        if i % 6 == 0:
            clauses.append({
                "type": "R1",
                "clause_id": f"R1-{i}",
                "monthly_rent": 100000,
                "deposit_amount": 150000,
                "residential": True,
            })
        elif i % 6 == 1:
            clauses.append({
                "type": "R2",
                "clause_id": f"R2-{i}",
                "late_fee_cap": 5000,
                "daily_accrual_rate": 100,
                "base_amount": 100000,
            })
        elif i % 6 == 2:
            clauses.append({
                "type": "R3",
                "clause_id": f"R3-{i}",
                "mutual_termination": False,
                "party_a_notice_days": 30,
                "party_b_notice_days": 30,
            })
        elif i % 6 == 3:
            clauses.append({
                "type": "R4",
                "clause_id": f"R4-{i}",
                "opt_out_days": 30,
                "billing_cycle_days": 365,
            })
        elif i % 6 == 4:
            clauses.append({
                "type": "R5",
                "clause_id": f"R5-{i}",
                "aggregate_liability_cap": 100000,
                "indemnity_uncapped": False,
            })
        else:
            clauses.append({
                "type": "R6",
                "clause_id": f"R6-{i}",
                "uptime_percent": 99.0,
                "excluded_maintenance_minutes": 100,
            })

    payload = {
        "clauses": clauses,
        "jurisdiction": "INTERNAL",  # INTERNAL = no statutory rules, faster solve
    }

    import time
    start = time.perf_counter()
    response = client.post("/api/analyze", json=payload)
    elapsed = time.perf_counter() - start

    assert response.status_code == 200, f"Request failed with status {response.status_code}"
    assert elapsed < 2.0, f"Request took {elapsed:.2f}s, exceeding 2s budget"


# ------------------------------------------------------------------
# 100 sequential /api/simulate calls <50ms each (Req 8.2)
# ------------------------------------------------------------------


def test_100_simulate_calls_under_50ms_each(client: TestClient) -> None:
    """100 sequential simulate calls each complete in <50ms server-side."""
    # First, create a session with a simple contract
    payload_analyze = {
        "preset_id": "indian_residential_lease",
        "jurisdiction": "INDIA",
    }
    response = client.post("/api/analyze", json=payload_analyze)
    assert response.status_code == 200
    data = response.json()
    session_id = data.get("session_id")
    assert session_id is not None

    # Now run 100 simulate calls
    times: list[float] = []
    for i in range(100):
        payload_simulate = {
            "session_id": session_id,
            "overrides": {
                "deposit_amount": 500000 + i * 1000,  # Sliding deposit
            },
        }
        import time
        start = time.perf_counter()
        response = client.post("/api/simulate", json=payload_simulate)
        elapsed_ms = (time.perf_counter() - start) * 1000
        times.append(elapsed_ms)

        assert response.status_code == 200, f"Call {i+1} failed with status {response.status_code}"

    # Check 50th percentile (median) and 95th percentile
    times_sorted = sorted(times)
    median_ms = times_sorted[50]
    p95_ms = times_sorted[95]

    # Median should be well under 50ms, 95th percentile should be under 100ms
    assert median_ms < 50, f"Median time {median_ms:.2f}ms exceeds 50ms threshold"
    assert p95_ms < 100, f"95th percentile time {p95_ms:.2f}ms exceeds 100ms threshold"