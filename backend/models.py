"""Pydantic v2 schemas for ProofClause contract clause types."""

from typing import Annotated, Literal, Union
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


ClauseType = Literal["R1", "R2", "R3", "R4", "R5", "R6"]
Jurisdiction = Literal["INDIA", "US_CA", "INTERNAL"]


class BaseClause(BaseModel):
    """Base clause model with common fields."""
    clause_id: str = Field(..., min_length=1)
    quote_span: tuple[int, int] | None = None

    @field_validator("clause_id")
    @classmethod
    def clause_id_must_be_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("clause_id must be non-empty")
        return v


class R1Clause(BaseClause):
    """Security deposit cap clause (R1)."""
    type: Literal["R1"] = "R1"
    monthly_rent: Decimal
    deposit_amount: Decimal
    multiplier: Decimal | None = None
    residential: bool = True

    @field_validator("deposit_amount")
    @classmethod
    def deposit_amount_must_be_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("deposit_amount must be positive")
        return v

    @field_validator("monthly_rent")
    @classmethod
    def monthly_rent_must_be_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("monthly_rent must be positive")
        return v


class R2Clause(BaseClause):
    """Late fee cap vs daily accrual clause (R2)."""
    type: Literal["R2"] = "R2"
    late_fee_cap: Decimal | None = None
    late_fee_cap_pct: Decimal | None = None
    base_amount: Decimal | None = None
    daily_accrual_rate: Decimal
    escalates_after_default: bool = False
    escalated_rate: Decimal | None = None

    @field_validator("daily_accrual_rate")
    @classmethod
    def daily_accrual_rate_must_be_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("daily_accrual_rate must be non-negative")
        return v

    @field_validator("base_amount")
    @classmethod
    def base_amount_must_be_positive(cls, v: Decimal) -> Decimal:
        if v is not None and v <= 0:
            raise ValueError("base_amount must be positive")
        return v

    @field_validator("escalated_rate")
    @classmethod
    def escalated_rate_must_be_non_negative(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v < 0:
            raise ValueError("escalated_rate must be non-negative")
        return v

    @field_validator("late_fee_cap_pct")
    @classmethod
    def late_fee_cap_pct_must_be_in_range(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v < 0 or v > 100):
            raise ValueError("late_fee_cap_pct must be between 0 and 100")
        return v

    @field_validator("late_fee_cap")
    @classmethod
    def late_fee_cap_must_be_non_negative(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v < 0:
            raise ValueError("late_fee_cap must be non-negative")
        return v

    @field_validator("base_amount")
    @classmethod
    def base_amount_required_when_pct_set(cls, v: Decimal | None, info) -> Decimal | None:
        values = info.data
        if values.get("late_fee_cap_pct") is not None and v is None:
            raise ValueError("base_amount is required when late_fee_cap_pct is set")
        return v


class R3Clause(BaseClause):
    """Termination notice asymmetry clause (R3)."""
    type: Literal["R3"] = "R3"
    mutual_termination: bool = False
    party_a_notice_days: int
    party_b_notice_days: int
    minimum_notice_days: int | None = None

    @field_validator("party_a_notice_days")
    @classmethod
    def party_a_notice_days_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("party_a_notice_days must be positive")
        return v

    @field_validator("party_b_notice_days")
    @classmethod
    def party_b_notice_days_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("party_b_notice_days must be positive")
        return v

    @field_validator("minimum_notice_days")
    @classmethod
    def minimum_notice_days_must_be_positive(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("minimum_notice_days must be positive")
        return v


class R4Clause(BaseClause):
    """Auto-renewal and pre-debit rules clause (R4)."""
    type: Literal["R4"] = "R4"
    opt_out_days: int
    billing_cycle_days: int
    pre_debit_notice_hours: int | None = None
    recurring_debit_amount: Decimal | None = None
    afa_enabled: bool = False
    cancellation_mechanism: str | None = None

    @field_validator("opt_out_days")
    @classmethod
    def opt_out_days_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("opt_out_days must be positive")
        return v

    @field_validator("billing_cycle_days")
    @classmethod
    def billing_cycle_days_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("billing_cycle_days must be positive")
        return v

    @field_validator("pre_debit_notice_hours")
    @classmethod
    def pre_debit_notice_hours_must_be_non_negative(cls, v: int | None) -> int | None:
        if v is not None and v < 0:
            raise ValueError("pre_debit_notice_hours must be non-negative")
        return v

    @field_validator("recurring_debit_amount")
    @classmethod
    def recurring_debit_amount_must_be_positive(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= 0:
            raise ValueError("recurring_debit_amount must be positive")
        return v


class R5Clause(BaseClause):
    """Liability cap vs uncapped indemnity clause (R5)."""
    type: Literal["R5"] = "R5"
    aggregate_liability_cap: Decimal
    indemnity_uncapped: bool = False
    carve_out_link: str | None = None

    @field_validator("aggregate_liability_cap")
    @classmethod
    def aggregate_liability_cap_must_be_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("aggregate_liability_cap must be non-negative")
        return v


class R6Clause(BaseClause):
    """SLA uptime vs excluded maintenance clause (R6)."""
    type: Literal["R6"] = "R6"
    uptime_percent: Decimal
    excluded_maintenance_minutes: Decimal

    @field_validator("uptime_percent")
    @classmethod
    def uptime_percent_must_be_in_range(cls, v: Decimal) -> Decimal:
        if v < 0 or v > 100:
            raise ValueError("uptime_percent must be between 0 and 100")
        return v

    @field_validator("excluded_maintenance_minutes")
    @classmethod
    def excluded_maintenance_minutes_must_be_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("excluded_maintenance_minutes must be non-negative")
        return v


Clause = Annotated[
    R1Clause | R2Clause | R3Clause | R4Clause | R5Clause | R6Clause,
    Field(discriminator="type")
]


class Counterexample(BaseModel):
    """Concrete numeric witness values demonstrating a contradiction."""
    values: dict[str, Decimal]


class ProofTrace(BaseModel):
    """Plain-English explanation of a contradiction."""
    clause_ids: list[str]
    statute_id: str | None = None
    explanation: str


class Verdict(BaseModel):
    """Z3 solver verdict with proof and counterexample.

    ``conflicting_clause_ids`` must be non-empty on UNSAT paths; this is
    enforced at construction time by the compiler (not via a Pydantic
    ``min_length`` that would break SAT verdicts).
    """
    status: Literal["SAT", "UNSAT"]
    conflicting_clause_ids: list[str] = Field(default_factory=list)
    proof_traces: list[ProofTrace]
    counterexample: Counterexample | None = None
    disclaimers: list[str] = Field(default_factory=list)
    session_id: str | None = None
    clauses: list[Clause] = Field(default_factory=list)


# Custom error for clause ID issues
class ClauseIdError(ValueError):
    """Raised when a clause ID is missing or malformed at Verdict construction time."""
    def __init__(self, field: str, expected: str, received: str | None = None):
        self.field = field
        self.expected = expected
        self.received = received
        msg = f"Clause ID error: field='{field}', expected='{expected}'"
        if received is not None:
            msg += f", received='{received}'"
        super().__init__(msg)