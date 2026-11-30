"""FastAPI application for ProofClause.

Endpoints:
- GET /api/presets    → list[PresetSummary]
- POST /api/analyze   → Verdict | 422
- POST /api/simulate  → Verdict | 404 | 422

CORS middleware enabled with configurable origins via CORS_ORIGINS env var.
"""

from __future__ import annotations

import os
import time
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .analyzer import analyze, simulate, list_presets_api, AnalyzeRequest, SimulateRequest
from .models import Verdict, Clause


# ------------------------------------------------------------------
# FastAPI app
# ------------------------------------------------------------------

app = FastAPI(
    title="ProofClause",
    description="Neuro-symbolic contract and policy contradiction prover",
)

# CORS configuration
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------
# Request/Response models for FastAPI
# ------------------------------------------------------------------


class PresetSummary(BaseModel):
    """Summary metadata for a preset contract."""
    id: str
    name: str
    jurisdiction: str
    currency: str


class AnalyzeRequestPydantic(BaseModel):
    """FastAPI request model for POST /api/analyze."""
    clauses: list[Clause] | None = None
    text: str | None = None
    preset_id: str | None = None
    jurisdiction: str


class SimulateRequestPydantic(BaseModel):
    """FastAPI request model for POST /api/simulate."""
    session_id: str
    overrides: dict[str, float | int]


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------


@app.get("/api/presets", response_model=list[PresetSummary])
async def get_presets() -> list[dict[str, Any]]:
    """Return summary metadata for all presets (one-click loading)."""
    return list_presets_api()


@app.post("/api/analyze", response_model=Verdict)
async def post_analyze(request: AnalyzeRequestPydantic) -> Verdict:
    """Analyze a contract and return verdict with session_id.

    Accepts exactly one of clauses, text, or preset_id.

    - 422 on unknown clause type (FastAPI discriminated union validation)
    - 422 on missing/invalid jurisdiction
    - 422 on missing required field
    """
    # Validate jurisdiction
    if request.jurisdiction not in ("INDIA", "US_CA", "INTERNAL"):
        raise HTTPException(
            status_code=422,
            detail="Invalid jurisdiction. Must be INDIA, US_CA, or INTERNAL.",
        )

    try:
        # Convert overrides from float/int to Decimal
        analyze_req = AnalyzeRequest(
            clauses=request.clauses,
            text=request.text,
            preset_id=request.preset_id,
            jurisdiction=request.jurisdiction,  # type: ignore[arg-type]
        )
        return await analyze(analyze_req)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/simulate", response_model=Verdict)
async def post_simulate(request: SimulateRequestPydantic) -> Verdict:
    """Re-solve with slider overrides and return updated Verdict.

    - 404 if session_id not found (session expired)
    - 422 on invalid overrides format
    """
    try:
        # Convert overrides from float/int to Decimal
        overrides = {}
        for k, v in request.overrides.items():
            if isinstance(v, float):
                overrides[k] = Decimal(str(v))
            else:
                overrides[k] = Decimal(int(v))

        simulate_req = SimulateRequest(
            session_id=request.session_id,
            overrides=overrides,
        )
        return simulate(simulate_req)
    except ValueError as e:
        if "session_expired" in str(e):
            raise HTTPException(status_code=404, detail="session_expired")
        raise HTTPException(status_code=422, detail=str(e))


# ------------------------------------------------------------------
# Latency guard middleware for /api/simulate
# ------------------------------------------------------------------

@app.middleware("http")
async def add_latency_guard(request: Request, call_next):
    """Add server-side latency warning for simulate calls."""
    if request.url.path == "/api/simulate":
        start_time = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        if elapsed_ms > 50:
            print(f"WARNING: /api/simulate took {elapsed_ms:.2f} ms (>50ms threshold)")
        return response
    return await call_next(request)