"""Pydantic v2 schemas shared by every part of ClaimKavach.

The *Extract models are what Gemini must return (they are passed as response_schema).
Finding / BillCheck / RoomCheck are produced only by our own rules engine.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field

# Shared vocabulary for bill line items.
Category = Literal[
    "room", "icu", "doctor_fees", "nursing", "ot_charges", "pharmacy",
    "consumables", "implants", "diagnostics", "non_payable", "other",
]

LimitType = Literal["percent_of_si", "fixed_amount", "category", "none"]


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------
class Limit(BaseModel):
    """A room-rent or ICU limit, e.g. '1% of sum insured per day'."""
    type: LimitType = "none"
    value: Optional[float] = None          # percent (for percent_of_si) or rupees (fixed_amount)
    max_per_day: Optional[float] = None    # rupee cap on top of a percent limit, e.g. 5000
    category_name: Optional[str] = None    # e.g. "Single private AC room" (type=category)
    clause_text: Optional[str] = None      # exact wording from the policy


class SubLimit(BaseModel):
    treatment: str
    limit_amount: Optional[float] = None
    clause_text: Optional[str] = None


class WaitingPeriod(BaseModel):
    condition: str
    months: Optional[int] = None
    clause_text: Optional[str] = None


class PolicyExtract(BaseModel):
    insurer: Optional[str] = None
    product_name: Optional[str] = None
    sum_insured: Optional[float] = None
    room_rent_limit: Limit = Field(default_factory=Limit)
    icu_limit: Limit = Field(default_factory=Limit)
    copay_percent: float = 0.0
    copay_clause: Optional[str] = None
    # Categories that are NOT cut by proportionate deduction (e.g. ["pharmacy"]).
    proportionate_deduction_exceptions: list[Category] = Field(default_factory=list)
    proportionate_deduction_clause: Optional[str] = None
    consumables_covered: bool = False
    sub_limits: list[SubLimit] = Field(default_factory=list)
    waiting_periods: list[WaitingPeriod] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Hospital tariff (room price list)
# ---------------------------------------------------------------------------
class RoomOption(BaseModel):
    category: str          # e.g. "Twin sharing", "Single AC", "Deluxe"
    rate_per_day: float


class TariffExtract(BaseModel):
    hospital_name: Optional[str] = None
    room_options: list[RoomOption] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Hospital bill
# ---------------------------------------------------------------------------
class LineItem(BaseModel):
    description: str
    amount: float
    category: Category


class BillExtract(BaseModel):
    bill_type: Optional[str] = None        # "interim" or "final"
    days_billed: int = 1
    room: RoomOption                       # room rent is taken from here, not from line_items
    line_items: list[LineItem] = Field(default_factory=list)
    missing_documents: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Engine output
# ---------------------------------------------------------------------------
class Finding(BaseModel):
    item: str
    amount: float          # what the hospital charged for this item
    risk_amount: float     # rupees the insurer is likely to cut
    reason: str
    clause_text: Optional[str] = None
    fix: str


class BillCheck(BaseModel):
    findings: list[Finding]
    total_bill: float
    total_at_risk: float
    payable: float


class RoomCheck(BaseModel):
    """One row of the Admission Guard table."""
    category: str
    rate_per_day: float
    eligible_rate: Optional[float]   # None = policy has no rupee cap
    room_loss: float
    linked_loss: float               # proportionate deduction on doctor/OT/nursing etc.
    copay: float                     # unavoidable, shown for information only
    total_at_risk: float             # avoidable loss = room + linked + non-payable (no co-pay)
    recommended: bool = False


# ---------------------------------------------------------------------------
# Gemini explanation
# ---------------------------------------------------------------------------
class Explanation(BaseModel):
    headline: str
    explanation: str
    questions_to_ask_billing_desk: list[str] = Field(default_factory=list)
    language: str = "en"


if __name__ == "__main__":
    # Quick self-check: python models.py
    p = PolicyExtract(sum_insured=300000, room_rent_limit=Limit(type="percent_of_si", value=1))
    print(p.model_dump_json(indent=2)[:300], "...")
    print("models OK")
