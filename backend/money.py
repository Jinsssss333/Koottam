"""Shared financial validation for voice drafts and committed ledger batches.

No optional imports: the keyless parser remains usable with the standard library.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

TRANSACTION_TYPES = {"thrift_deposit", "internal_loan", "loan_repayment", "attendance_fine", "late_fine", "trip_fund"}
DEFAULTS = {
    "thrift_deposit": ("weekly_thrift_default", 200),
    "attendance_fine": ("attendance_fine", 10),
    "late_fine": ("late_repayment_fine", 20),
}


def money_sum(values) -> float:
    return float(sum((Decimal(str(v)) for v in values), Decimal(0)).quantize(Decimal("0.01")))


def _decimal(value: Any, *, allow_zero: bool = False) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("A number is required")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid number") from exc
    if not number.is_finite() or number < 0 or (not allow_zero and number == 0):
        raise ValueError("A positive finite number is required")
    return number


def normalize_items(items: list[dict], rules: dict) -> list[dict]:
    """Validate an entire batch, apply omitted defaults, and recompute loan math.

    Reject the whole draft if any item is invalid; never silently drop money.
    """
    if not isinstance(items, list) or not items:
        raise ValueError("No items")
    normalized = []
    for raw in items:
        if not isinstance(raw, dict) or raw.get("type") not in TRANSACTION_TYPES:
            raise ValueError("Unknown transaction type")
        kind = raw["type"]
        amount = raw.get("amount")
        if amount is None and kind in DEFAULTS:
            key, default = DEFAULTS[kind]
            amount = rules.get(key, default)
        amount = _decimal(amount)
        try:
            rounded = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if rounded != amount:
                raise ValueError("Amounts must have at most two decimal places")
            amount = rounded
            if amount <= 0:
                raise ValueError("Amount rounds to zero")
            item = {"type": kind, "amount": float(amount), "tenure_months": None,
                    "monthly_interest": None, "monthly_installment": None,
                    "confidence": "high" if raw.get("confidence", "high") == "high" else "low"}
            if kind == "internal_loan":
                tenure = _decimal(raw.get("tenure_months") if raw.get("tenure_months") is not None else 10)
                if tenure != tenure.to_integral_value():
                    raise ValueError("Tenure must be whole months")
                rate = _decimal(rules.get("loan_interest_monthly_pct", 1), allow_zero=True)
                interest = (amount * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                installment = (amount / tenure + interest).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                item.update(tenure_months=int(tenure), monthly_interest=float(interest), monthly_installment=float(installment))
        except (InvalidOperation, OverflowError) as exc:
            raise ValueError("Invalid financial value") from exc
        normalized.append(item)
    return normalized


