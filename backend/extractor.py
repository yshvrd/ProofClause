"""LLM adapter with Pydantic validation firewall.

Async extract_clauses() calls an OpenAI-compatible chat completions endpoint
and validates every extracted item strictly through the Clause Pydantic
discriminated union. Never invokes the compiler.

Key guarantees:
- LLM output is quarantined behind strict Pydantic v2 validation
- Returns ExtractionError on validation failure; compiler never invoked
- Short-circuits directly to presets.load_preset for preset requests
- No network calls on preset loads (zero LLM dependency guarantee)
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from pydantic import ValidationError

from .models import (
    Clause,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
    ClauseIdError,
)
from .presets import load_preset, list_presets


class ExtractionError(Exception):
    """Raised when LLM response fails schema validation.

    Attributes
    ----------
    field:
        The field name that failed validation.
    expected:
        The expected type/pattern description.
    received:
        The actual value received (or stringified exception).
    """

    def __init__(self, field: str, expected: str, received: Any):
        self.field = field
        self.expected = expected
        self.received = received
        super().__init__(f"ExtractionError[field={field}, expected={expected}, received={received}]")


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


async def extract_clauses(
    text: str | None = None,
    jurisdiction: Jurisdiction | None = None,
    preset_id: str | None = None,
) -> list[Clause]:
    """Extract and validate clause objects from raw text.

    Parameters
    ----------
    text:
        Plain-English contract text to parse. Exactly one of ``text`` or
        ``preset_id`` must be provided.
    jurisdiction:
        Active statutory overlay. Required when text is provided.
    preset_id:
        Load from cached preset instead of calling LLM. Exactly one of
        ``text`` or ``preset_id`` must be provided.

    Returns
    -------
    list[Clause]
        Validated Pydantic clause objects matching R1–R6 schemas.

    Raises
    ------
    ExtractionError
        If LLM response fails schema validation. Never invokes compiler.
    ValueError
        If neither ``text`` nor ``preset_id`` is provided, or if both are.
    """
    # Short-circuit for preset requests: zero LLM calls
    if preset_id is not None:
        preset = load_preset(preset_id)
        return preset.clauses

    if text is None:
        raise ValueError("Either text or preset_id must be provided")

    if jurisdiction is None:
        raise ValueError("jurisdiction is required when text is provided")

    # Build schema-constrained prompt
    prompt = _build_extraction_prompt(text, jurisdiction)

    # Call LLM via OpenAI-compatible endpoint
    llm_api_key = os.getenv("LLM_API_KEY", "")
    llm_base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_model = os.getenv("LLM_MODEL", "gpt-4.1")

    # Build full endpoint URL (support both /chat/completions and base paths)
    if llm_base_url.endswith("/chat/completions"):
        endpoint = llm_base_url
    elif llm_base_url.endswith("/"):
        endpoint = llm_base_url + "chat/completions"
    else:
        endpoint = llm_base_url + "/chat/completions"

    headers = {
        "Authorization": f"Bearer {llm_api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": llm_model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }

    async with httpx.AsyncClient(headers=headers, timeout=60.0) as client:
        response = await client.post(endpoint, json=payload)
        response.raise_for_status()
        data = response.json()

    # Extract content from LLM response
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise ExtractionError("response.choices", "array with at least one item", str(e))

    # Parse JSON and validate via Clause discriminated union
    try:
        raw = json.loads(content)
    except json.JSONDecodeError as e:
        raise ExtractionError("response.content", "valid JSON", content[:200])

    # Handle both list and single-object responses
    if isinstance(raw, dict):
        if "clauses" in raw:
            raw_list = raw["clauses"]
        else:
            raw_list = [raw]
    elif isinstance(raw, list):
        raw_list = raw
    else:
        raise ExtractionError("response.content", "list or object with 'clauses'", str(raw)[:200])

    # Validate each clause through Pydantic discriminated union
    clauses: list[Clause] = []
    for idx, item in enumerate(raw_list):
        try:
            clause = _validate_clause(item)
            clauses.append(clause)
        except ValidationError as e:
            # Extract first error for structured report
            err = e.errors()[0]
            field = err.get("loc", ("unknown",))
            expected = err.get("type", "valid clause")
            received = str(item)[:100]
            raise ExtractionError(str(field), str(expected), received)

    # Verify we have at least one clause
    if not clauses:
        raise ExtractionError("clauses", "at least one clause", "empty list")

    return clauses


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------


_SYSTEM_PROMPT = """You are an expert legal contract parser. Extract clause objects
from the provided contract text and return them as a JSON array.

Each extracted clause MUST include:
1. The exact ``type`` field: "R1", "R2", "R3", "R4", "R5", or "R6"
2. A unique ``clause_id`` string (e.g., "R1-security-deposit")
3. The ``quote_span`` array with exact character offsets [start, end] of the
   verbatim quoted text in the original contract

Return ONLY a JSON array of clause objects. Do not include any explanatory
text, markdown formatting, or outside commentary."""


def _build_extraction_prompt(text: str, jurisdiction: Jurisdiction) -> str:
    """Build a schema-constrained prompt for clause extraction."""
    jurisdiction_note = _jurisdiction_note(jurisdiction)

    return f"""Extract clause objects from the following contract text.

{jurisdiction_note}

Contract text:
---
{text}
---

Requirements:
1. Identify all clause statements that match R1–R6 predicates
2. For each clause, extract the quoted text verbatim
3. Return exact character offsets for quote_span: [start, end]
4. Each clause MUST include: type (R1–R6), clause_id, quote_span
5. Return ONLY a JSON array of clause objects

Return format:
[
  {{
    "type": "R1",
    "clause_id": "R1-security-deposit",
    "quote_span": [123, 234],
    "monthly_rent": 200000,
    "deposit_amount": 600000,
    "multiplier": 3,
    "residential": true
  }},
  ...
]

Do NOT include any markdown formatting, explanation, or text outside JSON."""


def _jurisdiction_note(jurisdiction: Jurisdiction) -> str:
    """Add jurisdiction-specific guidance to extraction prompt."""
    notes = {
        "INDIA": "For Indian jurisdiction: security deposits are capped at 2× monthly rent for residential leases per Model Tenancy Act 2021 §11.",
        "US_CA": "For US/California jurisdiction: security deposits are capped at 1× monthly rent for residential leases per Cal. Civ. Code §1950.5.",
        "INTERNAL": "Apply internal logic only; no jurisdiction-specific statutory caps.",
    }
    return notes.get(jurisdiction, "")


def _validate_clause(item: dict[str, Any]) -> Clause:
    """Validate a raw dict through the Clause discriminated union.

    Uses pydantic.TypeAdapter for efficient validation without re-parsing
    the schema each time.

    Returns
    -------
    Clause
        Validated Pydantic clause object.

    Raises
    ------
    ValidationError
        If validation fails (not caught here; propagated to ExtractionError).
    """
    # Build type adapter once per function call for efficiency
    from pydantic import TypeAdapter

    adapter = TypeAdapter(Clause)
    return adapter.validate_python(item)