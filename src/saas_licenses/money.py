"""Money helpers. Every amount is a Decimal; floats are rejected on the way in."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
DAYS_PER_YEAR = Decimal(365)
MONTHS_PER_YEAR = 12


def cents(value: Decimal) -> Decimal:
    """Round to cents, half-up (0.005 -> 0.01, -0.005 -> -0.01)."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise TypeError(f"money must be Decimal or int, got {type(value).__name__}")
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def parse_money(raw: object, *, allow_negative: bool = False) -> Decimal:
    """Parse '1,234.50', '$12', 12 or Decimal('12') into Decimal. Floats raise TypeError."""
    if isinstance(raw, bool) or isinstance(raw, float):
        raise TypeError("money must not be a float; quote it or use a Decimal")
    if isinstance(raw, (Decimal, int)):
        value = Decimal(raw)
    elif isinstance(raw, str):
        text = raw.strip().replace(",", "").replace("$", "")
        if not text:
            raise ValueError("empty money value")
        try:
            value = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"not a money value: {raw!r}") from exc
    else:
        raise TypeError(f"unsupported money type {type(raw).__name__}")
    if not value.is_finite():
        raise ValueError(f"not a finite money value: {raw!r}")
    if value < 0 and not allow_negative:
        raise ValueError(f"negative money value: {raw!r}")
    return value


def fmt(value: Decimal) -> str:
    """$1,234.56 with a leading minus for negatives."""
    v = cents(value)
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.2f}"


def annualize(monthly: Decimal) -> Decimal:
    return cents(monthly * MONTHS_PER_YEAR)


def days_inclusive(start: date, end: date) -> int:
    """Days from start to end counting both ends; 0 when end is before start."""
    return max(0, (end - start).days + 1)


def prorate_annual(annual: Decimal, days: int) -> Decimal:
    """annual x days / 365, rounded half-up once at the end."""
    return cents(annual * Decimal(days) / DAYS_PER_YEAR)
