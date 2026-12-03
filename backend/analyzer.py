"""Orchestration layer for contract analysis.

Handles routing between text extraction, preset loading, and compiler
invocation. Builds Verdict objects with session_id population and
ClauseIdError integrity checking.

Key responsibilities:
- Route to extractor (text path), presets (preset path), or use provided clauses
- Validate every clause ID against input clause set before Verdict construction
- Assign Verdict.session_id from LRU session cache
- Call compiler.compile_contract → compiler.solve
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from decimal import Decimal
from typing import Any

from .compiler import compile_and_solve, ClauseIdError as CompilerClauseIdError
from .extractor import extract_clauses, ExtractionError
from .models import (
    Clause,
    Jurisdiction,
    Verdict,
)
from .presets import load_preset, list_presets
from .simulator import SimSession


# ------------------------------------------------------------------
# Request/Response models
# ------------------------------------------------------------------


class AnalyzeRequest:
    """Request body for /api/analyze."""

    def __init__(
        self,
        clauses: list[Clause] | None = None,
        text: str | None = None,
        preset_id: str | None = None,
        jurisdiction: Jurisdiction | None = None,
    ):
        # Exactly one of clauses/text/preset must be provided
        provided = sum(x is not None for x in [clauses, text, preset_id])
        if provided != 1:
            raise ValueError("Exactly one of clauses, text, or preset_id must be provided")

        # jurisdiction required when text or preset_id is provided
        if (text is not None or preset_id is not None) and jurisdiction is None:
            raise ValueError("jurisdiction is required when text or preset_id is provided")

        self.clauses = clauses
        self.text = text
        self.preset_id = preset_id
        self.jurisdiction = jurisdiction


class SimulateRequest:
    """Request body for /api/simulate."""

    def __init__(self, session_id: str, overrides: dict[str, Decimal]):
        self.session_id = session_id
        self.overrides = overrides


# ------------------------------------------------------------------
# Session cache (LRU, cap 32)
# ------------------------------------------------------------------


class SessionCache:
    """In-memory LRU cache for SimSession objects.

    Keys are clause_set_hash + jurisdiction. Cap of 32 sessions.
    """

    def __init__(self, capacity: int = 32):
        self._cache: OrderedDict[str, SimSession] = OrderedDict()
        self._capacity = capacity

    def get(self, key: str) -> SimSession | None:
        """Get a session by key, moving it to the end (most recently used)."""
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        return None

    def put(self, key: str, session: SimSession) -> None:
        """Add or update a session, evicting oldest if at capacity."""
        if key in self._cache:
            self._cache.move_to_end(key)
        self._cache[key] = session
        if len(self._cache) > self._capacity:
            self._cache.popitem(last=False)

    def delete(self, key: str) -> None:
        """Remove a session from the cache."""
        self._cache.pop(key, None)


# Global session cache instance
_session_cache: SessionCache = SessionCache(capacity=32)


def _make_session_key(clauses: list[Clause], jurisdiction: Jurisdiction) -> str:
    """Create a cache key from clause set and jurisdiction."""
    # Create a stable hash from clause IDs and jurisdiction
    clause_ids = sorted(c.clause_id for c in clauses)
    key_data = f"{'|'.join(clause_ids)}|{jurisdiction}"
    return str(hash(key_data))


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


async def analyze(request: AnalyzeRequest) -> Verdict:
    """Analyze a contract and return a Verdict with session_id.

    Parameters
    ----------
    request:
        AnalyzeRequest with exactly one of clauses/text/preset_id + jurisdiction.

    Returns
    -------
    Verdict
        SAT/UNSAT verdict with session_id populated for subsequent simulate calls.

    Raises
    ------
    ExtractionError
        If text extraction fails (LLM validation error).
    CompilerClauseIdError
        If clause ID integrity check fails.
    """
    # Route to appropriate clause source
    if request.text is not None:
        clauses = await extract_clauses(text=request.text, jurisdiction=request.jurisdiction)
    elif request.preset_id is not None:
        preset = load_preset(request.preset_id)
        clauses = preset.clauses
    else:
        clauses = request.clauses or []

    # Validate clause IDs are present and non-empty
    for clause in clauses:
        if not clause.clause_id or not clause.clause_id.strip():
            raise CompilerClauseIdError(
                field="clause_id",
                expected="non-empty string",
                received=clause.clause_id if clause.clause_id else "empty",
            )

    # Compile and solve
    try:
        verdict = compile_and_solve(clauses, request.jurisdiction)
    except CompilerClauseIdError as e:
        raise e

    # Create SimSession and cache it
    session = SimSession(clauses, request.jurisdiction)
    session_key = _make_session_key(clauses, request.jurisdiction)
    session_id = _generate_session_id()
    session.session_id = session_id  # type: ignore[assignment]
    _session_cache.put(session_key, session)

    # Populate Verdict.session_id
    verdict.session_id = session_id
    verdict.clauses = list(clauses)

    return verdict


def simulate(request: SimulateRequest) -> Verdict:
    """Re-solve with slider overrides and return updated Verdict.

    Parameters
    ----------
    request:
        SimulateRequest with session_id and overrides dict.

    Returns
    -------
    Verdict
        Updated verdict with new counterexample values if UNSAT.

    Raises
    ------
    ValueError
        If session_id not found (session expired).
    """
    # Convert float overrides to Decimal for SimulateRequest
    decimal_overrides = {}
    for k, v in request.overrides.items():
        if isinstance(v, float):
            decimal_overrides[k] = Decimal(str(v))
        else:
            decimal_overrides[k] = Decimal(v)
    
    # Create SimulateRequest with Decimal overrides
    decimal_request = SimulateRequest(
        session_id=request.session_id,
        overrides=decimal_overrides,
    )
    
    # Find session by session_id
    session = _find_session_by_id(request.session_id)
    if session is None:
        raise ValueError("session_expired")

    # Simulate with overrides
    verdict = session.simulate(decimal_request.overrides)
    verdict.session_id = request.session_id

    return verdict


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------


def _generate_session_id() -> str:
    """Generate a unique session ID."""
    return f"sess_{secrets.token_hex(8)}"


def _find_session_by_id(session_id: str) -> SimSession | None:
    """Find a session by its session_id field."""
    for session in _session_cache._cache.values():
        if hasattr(session, "session_id") and session.session_id == session_id:
            return session
    return None


def list_presets_api() -> list[dict[str, Any]]:
    """Return summary metadata for all presets (GET /api/presets response).

    Returns
    -------
    list[dict]
        Each dict contains id, name, jurisdiction, currency.
    """
    return list_presets()