"""Local Python MCP server for ProofClause.

Exposes two tools that delegate directly to backend/compiler.py:

  - verify_contract_clauses   — compile + solve a list of clauses
  - check_statutory_compliance — per-clause statute compliance check

Zero duplicated Z3 logic, zero network dependencies.

Run standalone:
    python -m mcp_server.server          # or
    python mcp_server/server.py
"""

from __future__ import annotations

import sys
import os

# ---------------------------------------------------------------------------
# Path bootstrap — allow running as `python mcp_server/server.py` from the
# project root without installing the package.
# ---------------------------------------------------------------------------
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
from typing import Any

from pydantic import TypeAdapter

from backend.compiler import compile_and_solve, check_clause as _check_clause
from backend.models import (
    Clause,
    Jurisdiction,
    R1Clause,
    R2Clause,
    R3Clause,
    R4Clause,
    R5Clause,
    R6Clause,
)
from backend.statutes import get_rules

from mcp.server.mcpserver import MCPServer

# ---------------------------------------------------------------------------
# Server instance
# ---------------------------------------------------------------------------

mcp = MCPServer("ProofClause")

# TypeAdapters built once at module load — reused across tool calls.
_clause_list_adapter: TypeAdapter[list[Clause]] = TypeAdapter(list[Clause])
_clause_adapter: TypeAdapter[Clause] = TypeAdapter(Clause)


# ---------------------------------------------------------------------------
# Tool: verify_contract_clauses
# ---------------------------------------------------------------------------

@mcp.tool()
def verify_contract_clauses(
    clauses: list[dict],
    jurisdiction: Jurisdiction,
) -> dict:
    """Validate and compile a list of contract clauses, then return an UNSAT/SAT verdict.

    Parameters
    ----------
    clauses:
        List of clause dicts. Each dict must include a ``type`` discriminator
        (``"R1"``–``"R6"``) and all required fields for that clause type.
    jurisdiction:
        Active statutory overlay: ``"INDIA"``, ``"US_CA"``, or ``"INTERNAL"``.

    Returns
    -------
    dict
        Verdict serialised via ``model_dump(mode="json")``:
        ``{status, conflicting_clause_ids, proof_traces, counterexample, disclaimers}``.

    Raises
    ------
    pydantic.ValidationError
        When any clause dict fails schema validation — the compiler is never
        invoked for malformed input.
    """
    validated_clauses: list[Clause] = _clause_list_adapter.validate_python(clauses)
    verdict = compile_and_solve(validated_clauses, jurisdiction)
    return verdict.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Tool: check_statutory_compliance
# ---------------------------------------------------------------------------

@mcp.tool()
def check_statutory_compliance(
    clause: dict,
    jurisdiction: Jurisdiction,
) -> list[dict]:
    """Check a single contract clause against all applicable statutory rules.

    Parameters
    ----------
    clause:
        A single clause dict with a ``type`` discriminator and required fields.
    jurisdiction:
        Active statutory overlay: ``"INDIA"``, ``"US_CA"``, or ``"INTERNAL"``.

    Returns
    -------
    list[dict]
        One entry per applicable rule:
        ``{rule_id, violated, field_value, threshold, citation}``.

    Raises
    ------
    pydantic.ValidationError
        When the clause dict fails schema validation.
    """
    validated_clause: Clause = _clause_adapter.validate_python(clause)
    return _evaluate_statutory_compliance(validated_clause, jurisdiction)


# ---------------------------------------------------------------------------
# Internal: statutory compliance evaluation
# ---------------------------------------------------------------------------

def _evaluate_statutory_compliance(
    clause: Clause,
    jurisdiction: Jurisdiction,
) -> list[dict[str, Any]]:
    """Evaluate each applicable StatuteRule against *clause* and return results.

    For each rule in ``get_rules(jurisdiction)`` that applies to the clause
    type, we produce:

        {
            "rule_id":     str,
            "violated":    bool,
            "field_value": str | None,   # the actual field value (as string)
            "threshold":   str | None,   # the statutory threshold (as string)
            "citation":    str,
        }

    Violation logic mirrors the Z3 encoding in compiler.py but runs in pure
    Python so it is fast and synchronous with no solver overhead.
    """
    results: list[dict[str, Any]] = []

    for rule in get_rules(jurisdiction):
        entry = _check_rule(rule, clause, jurisdiction)
        if entry is not None:
            results.append(entry)

    return results


def _check_rule(rule, clause: Clause, jurisdiction: Jurisdiction) -> dict[str, Any] | None:
    """Return a compliance entry for *rule* against *clause*, or None if inapplicable."""
    rid = rule.rule_id

    # ---- IND_MTA_RES_DEPOSIT -----------------------------------------------
    if rid == "IND_MTA_RES_DEPOSIT":
        if not isinstance(clause, R1Clause):
            return None
        if not clause.residential:
            return None
        threshold = 2 * clause.monthly_rent
        violated = clause.deposit_amount > threshold
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.deposit_amount),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- IND_MTA_NONRES_DEPOSIT --------------------------------------------
    if rid == "IND_MTA_NONRES_DEPOSIT":
        if not isinstance(clause, R1Clause):
            return None
        if clause.residential:
            return None
        threshold = 6 * clause.monthly_rent
        violated = clause.deposit_amount > threshold
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.deposit_amount),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- IND_ICA_S74 -------------------------------------------------------
    if rid == "IND_ICA_S74":
        if not isinstance(clause, R2Clause):
            return None
        if not clause.escalates_after_default or clause.escalated_rate is None:
            return None
        # Punitive if escalated_rate > 2 × daily_accrual_rate
        threshold = 2 * clause.daily_accrual_rate
        violated = clause.escalated_rate > threshold
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.escalated_rate),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- IND_RBI_PREDEBIT_24H ----------------------------------------------
    if rid == "IND_RBI_PREDEBIT_24H":
        if not isinstance(clause, R4Clause):
            return None
        if clause.pre_debit_notice_hours is None:
            return None
        threshold = 24
        violated = clause.pre_debit_notice_hours < threshold
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.pre_debit_notice_hours),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- IND_RBI_AFA_15K ---------------------------------------------------
    if rid == "IND_RBI_AFA_15K":
        if not isinstance(clause, R4Clause):
            return None
        if clause.recurring_debit_amount is None:
            return None
        from decimal import Decimal
        threshold = Decimal("15000")
        violated = clause.recurring_debit_amount > threshold and not clause.afa_enabled
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.recurring_debit_amount),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- US_CA_CIV_RES_DEPOSIT --------------------------------------------
    if rid == "US_CA_CIV_RES_DEPOSIT":
        if not isinstance(clause, R1Clause):
            return None
        if not clause.residential:
            return None
        threshold = 1 * clause.monthly_rent
        violated = clause.deposit_amount > threshold
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": str(clause.deposit_amount),
            "threshold": str(threshold),
            "citation": rule.citation,
        }

    # ---- US_FTC_NEGOPT -----------------------------------------------------
    if rid == "US_FTC_NEGOPT":
        if not isinstance(clause, R4Clause):
            return None
        mech = clause.cancellation_mechanism
        violated = not mech or not mech.strip()
        return {
            "rule_id": rid,
            "violated": violated,
            "field_value": mech if mech else "",
            "threshold": "non-empty cancellation mechanism required",
            "citation": rule.citation,
        }

    # ---- Holdover rules (advisory only, no hard threshold to check) --------
    if rid in ("IND_MTA_HOLDOVER_2X", "IND_MTA_HOLDOVER_4X"):
        return None

    return None


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default="stdio",
        help="Transport protocol. Use 'sse' for Docker/network deployments.",
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    if args.transport == "sse":
        mcp.run("sse", host=args.host, port=args.port)
    else:
        mcp.run("stdio")
