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
import re
from typing import Any

import httpx
from pydantic import TypeAdapter, ValidationError

from .models import (
    Clause,
    ClauseIdError,
    Jurisdiction,
)
from .presets import list_presets, load_preset

_CLAUSE_ADAPTER: TypeAdapter[Clause] = TypeAdapter(Clause)


class ExtractionError(Exception):
    """Raised when LLM response fails schema validation."""

    def __init__(self, field: str, expected: str, received: Any):
        self.field = field
        self.expected = expected
        self.received = received
        super().__init__(
            f"ExtractionError[field={field}, expected={expected}, received={received}]"
        )


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


async def extract_clauses(
    text: str | None = None,
    jurisdiction: Jurisdiction | None = None,
    preset_id: str | None = None,
) -> list[Clause]:
    """Extract and validate clause objects from raw text."""
    # Short-circuit for preset requests: zero LLM calls
    if preset_id is not None:
        preset = load_preset(preset_id)
        return preset.clauses

    if text is None:
        raise ValueError("Either text or preset_id must be provided")

    if jurisdiction is None:
        raise ValueError("jurisdiction is required when text is provided")

    prompt = _build_extraction_prompt(text, jurisdiction)

    llm_api_key = os.getenv("LLM_API_KEY", "").strip()
    if not llm_api_key:
        raise ExtractionError(
            "LLM_API_KEY",
            "non-empty API key in .env",
            "missing",
        )
    llm_base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    llm_model = os.getenv("LLM_MODEL", "gpt-4.1").strip()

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

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise ExtractionError("response.choices", "array with at least one item", str(e))

    try:
        raw = json.loads(content)
    except json.JSONDecodeError:
        raise ExtractionError("response.content", "valid JSON", str(content)[:200])

    if isinstance(raw, dict):
        if "clauses" in raw and isinstance(raw["clauses"], list):
            raw_list = raw["clauses"]
        elif "type" in raw:
            raw_list = [raw]
        else:
            raise ExtractionError(
                "response.content", "object with 'clauses' array", str(raw)[:200]
            )
    elif isinstance(raw, list):
        raw_list = raw
    else:
        raise ExtractionError(
            "response.content", "list or object with 'clauses'", str(raw)[:200]
        )

    clauses: list[Clause] = []
    for item in raw_list:
        if isinstance(item, dict):
            item = _ground_quote_span(item, text)
        try:
            clause = _validate_clause(item)
            clauses.append(clause)
        except (ValidationError, ClauseIdError) as e:
            if isinstance(e, ValidationError):
                err = e.errors()[0]
                field = err.get("loc", ("unknown",))
                expected = err.get("type", "valid clause")
            else:
                field = "clause_id"
                expected = "valid clause_id"
            received = str(item)[:160]
            raise ExtractionError(str(field), str(expected), received)

    if not clauses:
        raise ExtractionError("clauses", "at least one clause", "empty list")

    return clauses


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------


_SYSTEM_PROMPT = """You are a strict legal contract parser for a formal Z3 verification engine.
Extract ONLY clauses that explicitly exist in the contract and match schemas R1–R6.

Return a single JSON object of the form:
{"clauses": [ ... ]}

STRICT ANTI-HALLUCINATION RULES:
1. NEVER emit placeholder, empty, or guessed clauses for types not present in the contract (e.g., if there is no security deposit, do NOT emit an R1 clause).
2. NEVER invent numbers, caps, or defaults. If an optional field is not explicitly stated in the text, set it to null.
3. Convert all monetary values and numbers to plain JSON numbers with no currency symbols or commas (e.g., "₹2,52,000" -> 252000, "sixty (60)" -> 60).
4. Pay exact attention to negations and cross-section carve-outs:
   - If late fees are explicitly waived / $0, set daily_accrual_rate to 0.
   - For R3, set mutual_termination to true ONLY if the contract claims mutual/reciprocal termination; set false if it disclaims mutuality or sets non-mutual/unilateral notice.
   - For R5, if the liability cap clause explicitly carves out or cross-references an uncapped indemnity section, put that section reference in carve_out_link; set carve_out_link to null ONLY when there is no explicit carve-out link.
   - For R6, compute total excluded maintenance minutes per 30-day month (e.g., "two windows of 15 minutes per month" -> 30).
5. Include "quote_text" with a short verbatim excerpt (1–2 exact sentences copied directly from the contract) for each clause. Do NOT guess character indices.
6. Return ONLY valid JSON. No markdown, no commentary."""


def _build_extraction_prompt(text: str, jurisdiction: Jurisdiction) -> str:
    """Build a schema-constrained prompt for clause extraction."""
    jurisdiction_note = _jurisdiction_note(jurisdiction)

    return f"""Extract all clauses matching schemas R1–R6 from the contract below.

{jurisdiction_note}

EXACT SCHEMAS (omit any type not present in the contract):

- R1 (Security Deposit):
  {{
    "type": "R1",
    "clause_id": "R1-security-deposit",
    "quote_text": "<verbatim excerpt>",
    "monthly_rent": <number, required>,
    "deposit_amount": <number, required>,
    "multiplier": <number or null — contractual multiplier ONLY if stated>,
    "residential": <boolean — true for residential lease, false for commercial>
  }}

- R2 (Late Fee / Daily Penalty):
  {{
    "type": "R2",
    "clause_id": "R2-late-fee",
    "quote_text": "<verbatim excerpt>",
    "daily_accrual_rate": <number, required — 0 if explicitly waived>,
    "late_fee_cap": <number or null — flat monetary cap if stated>,
    "late_fee_cap_pct": <number or null — percentage cap e.g. 2 for 2%>,
    "base_amount": <number or null — base amount the % cap applies to>,
    "escalates_after_default": <boolean>,
    "escalated_rate": <number or null — higher daily rate after default if stated>
  }}

- R3 (Termination Notice):
  {{
    "type": "R3",
    "clause_id": "R3-termination-notice",
    "quote_text": "<verbatim excerpt>",
    "mutual_termination": <boolean>,
    "party_a_notice_days": <integer, required>,
    "party_b_notice_days": <integer, required>,
    "minimum_notice_days": <integer or null>
  }}

- R4 (Auto-Renewal / Recurring Debit):
  {{
    "type": "R4",
    "clause_id": "R4-auto-renewal",
    "quote_text": "<verbatim excerpt>",
    "opt_out_days": <integer, required — 0 if not specified>,
    "billing_cycle_days": <integer, required — e.g. 30 monthly, 365 annual>,
    "pre_debit_notice_hours": <integer or null>,
    "recurring_debit_amount": <number or null>,
    "afa_enabled": <boolean — true only if OTP/AFA is enabled>,
    "cancellation_mechanism": <string or null — e.g. "Self-service portal", null if absent>
  }}

- R5 (Aggregate Liability Cap vs. Indemnity):
  {{
    "type": "R5",
    "clause_id": "R5-liability-cap",
    "quote_text": "<verbatim excerpt>",
    "aggregate_liability_cap": <number, required>,
    "indemnity_uncapped": <boolean>,
    "carve_out_link": <string or null — section ref if cap explicitly carves out indemnity>
  }}

- R6 (SLA Uptime vs. Excluded Maintenance):
  {{
    "type": "R6",
    "clause_id": "R6-sla-uptime",
    "quote_text": "<verbatim excerpt>",
    "uptime_percent": <number, required — e.g. 99.95>,
    "excluded_maintenance_minutes": <number, required — total minutes per month>
  }}

Contract text:
---
{text}
---

Return ONLY {{"clauses": [...]}}."""


def _jurisdiction_note(jurisdiction: Jurisdiction) -> str:
    """Add jurisdiction-specific guidance to extraction prompt."""
    notes = {
        "INDIA": "Jurisdiction: INDIA (Model Tenancy Act 2021 §11, Indian Contract Act §74, RBI e-mandate pre-debit 24h & ₹15,000 AFA rules).",
        "US_CA": "Jurisdiction: US_CA (Cal. Civ. Code §1950.5 1× residential deposit cap, US FTC negative-option cancellation rules).",
        "INTERNAL": "Jurisdiction: INTERNAL (contract-internal logic only; no statutory overlay).",
    }
    return notes.get(jurisdiction, "")


def _ground_quote_span(item: dict[str, Any], text: str) -> dict[str, Any]:
    """Resolve quote_text to exact [start, end] offsets in text."""
    cleaned = dict(item)
    quote_text = cleaned.pop("quote_text", None)

    if isinstance(quote_text, str) and quote_text.strip():
        span = _resolve_quote_span(text, quote_text)
        if span is not None:
            cleaned["quote_span"] = span
        elif cleaned.get("quote_span") == [0, 0]:
            cleaned["quote_span"] = None
    elif cleaned.get("quote_span") == [0, 0]:
        cleaned["quote_span"] = None

    return cleaned


def _resolve_quote_span(text: str, quote_text: str) -> list[int] | None:
    """Find verbatim or whitespace-normalized quote_text offsets in text."""
    q = quote_text.strip()
    if not q:
        return None

    idx = text.find(q)
    if idx != -1:
        return [idx, idx + len(q)]

    tokens = q.split()
    if not tokens:
        return None

    pattern = r"\s+".join(re.escape(tok) for tok in tokens)
    m = re.search(pattern, text, re.IGNORECASE)
    if m:
        return [m.start(), m.end()]

    if len(tokens) >= 8:
        head_pat = r"\s+".join(re.escape(tok) for tok in tokens[:5])
        tail_pat = r"\s+".join(re.escape(tok) for tok in tokens[-5:])
        mh = re.search(head_pat, text, re.IGNORECASE)
        if mh:
            mt = re.search(tail_pat, text[mh.start() :], re.IGNORECASE)
            if mt and mt.end() <= max(len(q) * 2, 1200):
                return [mh.start(), mh.start() + mt.end()]

    return None


def _validate_clause(item: dict[str, Any]) -> Clause:
    """Validate a raw dict through the Clause discriminated union."""
    return _CLAUSE_ADAPTER.validate_python(item)
