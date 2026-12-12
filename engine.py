"""ClaimKavach rules engine: every rupee figure in the app comes from here.

Pure functions only: no Gemini, no files, no network. Gemini reads documents into
the Pydantic models in models.py; this module does all the arithmetic.

Rules, applied in order:
1. Eligible room rate from the policy (percent of sum insured, optional daily cap,
   or a fixed amount).
2. Room loss = days x (actual rate - eligible rate), if the room costs more.
3. Proportionate deduction: if the room costs more than allowed, "linked" charges
   (doctor, nursing, OT, other, and any medicine/consumable/implant/test category
   the policy does NOT exempt) are paid only in the ratio eligible / actual.
4. Non-payable items (admission kit, registration, ...) are lost in full.
5. Co-pay is taken last, on whatever is still admissible.
"""

from config import format_inr
from models import (
    BillCheck, BillExtract, Finding, LineItem, PolicyExtract,
    RoomCheck, TariffExtract,
)

# Categories that are always cut by proportionate deduction.
ALWAYS_LINKED: set[str] = {"doctor_fees", "nursing", "ot_charges", "other"}
# Categories that are cut unless the policy lists them as exceptions.
EXEMPTABLE: set[str] = {"pharmacy", "consumables", "implants", "diagnostics"}
# Words that mark a non-payable item as a consumable (rescued by a consumables cover).
CONSUMABLE_WORDS = ("glove", "mask", "syringe", "cotton", "gauze", "ppe", "consumable", "sanitizer")


# ---------------------------------------------------------------------------
# Step 1: eligible room rate
# ---------------------------------------------------------------------------
def eligible_rate(policy: PolicyExtract) -> float | None:
    """Rupees per day the policy pays for the room. None means no rupee cap.

    A limit of type "category" (e.g. "single private room") has no rupee value,
    so it is treated as no cap here.
    """
    limit = policy.room_rent_limit
    if limit.type == "percent_of_si" and limit.value is not None and policy.sum_insured:
        rate = policy.sum_insured * limit.value / 100
        if limit.max_per_day:
            rate = min(rate, limit.max_per_day)
        return rate
    if limit.type == "fixed_amount" and limit.value is not None:
        return limit.value
    return None


def linked_categories(policy: PolicyExtract) -> set[str]:
    """Categories that suffer proportionate deduction under this policy."""
    exempt = set(policy.proportionate_deduction_exceptions)
    return ALWAYS_LINKED | (EXEMPTABLE - exempt)


def _is_consumable(item: LineItem) -> bool:
    text = item.description.lower()
    return item.category == "consumables" or any(w in text for w in CONSUMABLE_WORDS)


# ---------------------------------------------------------------------------
# Core calculation shared by check_bill and admission_guard
# ---------------------------------------------------------------------------
def _calculate(
    policy: PolicyExtract,
    room_name: str,
    room_rate: float,
    days: int,
    items: list[LineItem],
) -> tuple[list[Finding], float, dict[str, float]]:
    """Apply rules 1-5. Returns (findings, total_bill, losses by step)."""
    findings: list[Finding] = []
    eligible = eligible_rate(policy)
    room_charge = room_rate * days
    # Room rent comes from the room field; ignore any "room" line items to avoid double counting.
    other_items = [i for i in items if i.category != "room"]
    total_bill = room_charge + sum(i.amount for i in other_items)
    losses = {"room": 0.0, "linked": 0.0, "non_payable": 0.0, "copay": 0.0}
    room_clause = policy.room_rent_limit.clause_text

    # Step 2: room loss
    over_limit = eligible is not None and room_rate > eligible
    if over_limit:
        losses["room"] = days * (room_rate - eligible)
        findings.append(Finding(
            item=f"Room rent ({room_name})",
            amount=room_charge,
            risk_amount=losses["room"],
            reason=(f"Your policy pays up to {format_inr(eligible)} per day for the room; "
                    f"this room costs {format_inr(room_rate)}. The extra "
                    f"{format_inr(room_rate - eligible)} x {days} days is not paid."),
            clause_text=room_clause,
            fix=f"Ask to shift to a room at or below {format_inr(eligible)} per day (e.g. twin sharing).",
        ))

    # Step 3: proportionate deduction on linked charges
    if over_limit:
        ratio = eligible / room_rate
        linked = linked_categories(policy)
        for item in other_items:
            if item.category not in linked:
                continue
            cut = item.amount * (1 - ratio)
            losses["linked"] += cut
            findings.append(Finding(
                item=item.description,
                amount=item.amount,
                risk_amount=cut,
                reason=(f"Proportionate deduction: because the room is above the limit, the insurer "
                        f"pays only {ratio:.0%} of this charge ({format_inr(eligible)} / {format_inr(room_rate)})."),
                clause_text=policy.proportionate_deduction_clause or room_clause,
                fix=f"Choosing a room within {format_inr(eligible)} per day removes this cut.",
            ))

    # Step 4: non-payable items
    for item in other_items:
        if item.category != "non_payable":
            continue
        if policy.consumables_covered and _is_consumable(item):
            continue
        losses["non_payable"] += item.amount
        findings.append(Finding(
            item=item.description,
            amount=item.amount,
            risk_amount=item.amount,
            reason="Not payable: insurers do not pay for this item (IRDAI list of non-payable items).",
            clause_text=None,
            fix="Ask the billing desk to remove or waive it, or budget to pay it yourself.",
        ))

    # Step 5: co-pay on whatever is still admissible
    admissible = total_bill - losses["room"] - losses["linked"] - losses["non_payable"]
    if policy.copay_percent:
        losses["copay"] = admissible * policy.copay_percent / 100
        findings.append(Finding(
            item=f"Co-pay ({policy.copay_percent:g}%)",
            amount=admissible,
            risk_amount=losses["copay"],
            reason=(f"Your policy makes you pay {policy.copay_percent:g}% of the admissible amount "
                    f"({format_inr(admissible)}) yourself."),
            clause_text=policy.copay_clause,
            fix="Co-pay cannot be avoided; keep this amount ready.",
        ))

    return findings, total_bill, losses


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------
def check_bill(policy: PolicyExtract, bill: BillExtract) -> BillCheck:
    """Check a hospital bill: findings, total bill, total at risk and payable amount."""
    findings, total_bill, losses = _calculate(
        policy, bill.room.category, bill.room.rate_per_day, bill.days_billed, bill.line_items,
    )
    total_at_risk = sum(losses.values())
    return BillCheck(
        findings=findings,
        total_bill=round(total_bill, 2),
        total_at_risk=round(total_at_risk, 2),
        payable=round(total_bill - total_at_risk, 2),
    )


def admission_guard(
    policy: PolicyExtract,
    tariff: TariffExtract,
    days: int,
    est_items: list[LineItem],
) -> list[RoomCheck]:
    """Compare every room on the tariff for an expected stay.

    total_at_risk is the avoidable loss (room + proportionate + non-payable);
    co-pay is reported separately because it applies whichever room you pick.
    The recommended room is the highest-rate room among those with the lowest loss.
    """
    rows: list[RoomCheck] = []
    eligible = eligible_rate(policy)
    for option in tariff.room_options:
        _, _, losses = _calculate(policy, option.category, option.rate_per_day, days, est_items)
        rows.append(RoomCheck(
            category=option.category,
            rate_per_day=option.rate_per_day,
            eligible_rate=eligible,
            room_loss=round(losses["room"], 2),
            linked_loss=round(losses["linked"], 2),
            copay=round(losses["copay"], 2),
            total_at_risk=round(losses["room"] + losses["linked"] + losses["non_payable"], 2),
        ))

    if rows:
        lowest = min(r.total_at_risk for r in rows)
        best = max((r for r in rows if r.total_at_risk == lowest), key=lambda r: r.rate_per_day)
        best.recommended = True
    return rows


def next_room_cost(rows: list[RoomCheck]) -> tuple[RoomCheck, RoomCheck | None, float]:
    """For the headline card: (recommended room, next pricier room, extra rupees lost there)."""
    best = next(r for r in rows if r.recommended)
    pricier = sorted((r for r in rows if r.rate_per_day > best.rate_per_day), key=lambda r: r.rate_per_day)
    if not pricier:
        return best, None, 0.0
    nxt = pricier[0]
    return best, nxt, nxt.total_at_risk - best.total_at_risk


def admission_summary(rows: list[RoomCheck]) -> tuple[list[dict], dict[str, float]]:
    """Items and totals handed to Gemini's explain() for the Admission Guard."""
    best, nxt, extra = next_room_cost(rows)
    items = [{"room": r.category, "rate_per_day": r.rate_per_day, "total_at_risk": r.total_at_risk,
              "recommended": r.recommended} for r in rows]
    totals = {"recommended_room_at_risk": best.total_at_risk}
    if best.eligible_rate is not None:
        # Lets Gemini say "your policy pays up to ₹3,000 a day" with a number we calculated.
        totals["policy_pays_room_rent_per_day_up_to"] = best.eligible_rate
    if nxt is not None:
        totals["next_room_costs_more_by"] = extra
    return items, totals


def bill_summary(result: BillCheck) -> tuple[list[Finding], dict[str, float]]:
    """Items and totals handed to Gemini's explain() for Bill Watch."""
    totals = {"total_bill": result.total_bill, "total_at_risk": result.total_at_risk, "payable": result.payable}
    return result.findings, totals


def savings_if_shift(policy: PolicyExtract, bill: BillExtract) -> float:
    """Rupees saved if the same stay had been in a room at the policy's eligible rate:
    original total_at_risk minus the total_at_risk with the room rate set to the eligible rate."""
    rate = eligible_rate(policy)
    if rate is None or bill.room.rate_per_day <= rate:
        return 0.0
    shifted = bill.model_copy(update={"room": bill.room.model_copy(update={"rate_per_day": rate})})
    saved = check_bill(policy, bill).total_at_risk - check_bill(policy, shifted).total_at_risk
    return round(max(0.0, saved), 2)


if __name__ == "__main__":
    # Quick demo: python engine.py
    from models import Limit, RoomOption
    policy = PolicyExtract(
        sum_insured=300000,
        room_rent_limit=Limit(type="percent_of_si", value=1),
        proportionate_deduction_exceptions=["pharmacy", "consumables", "implants", "diagnostics"],
    )
    tariff = TariffExtract(room_options=[RoomOption(category=c, rate_per_day=r)
                                         for c, r in (("Twin", 3000), ("Single AC", 6000), ("Deluxe", 9000))])
    est = [LineItem(description="Doctor/OT/nursing", amount=76800, category="doctor_fees")]
    for row in admission_guard(policy, tariff, 4, est):
        print(f"{row.category:10} {format_inr(row.rate_per_day):>8}/day  at risk {format_inr(row.total_at_risk):>9}"
              f"{'  <- recommended' if row.recommended else ''}")
