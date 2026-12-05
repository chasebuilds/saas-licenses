from datetime import date
from decimal import Decimal

import pytest

from saas_licenses.money import (
    annualize,
    cents,
    days_inclusive,
    fmt,
    parse_money,
    prorate_annual,
)

D = Decimal


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0.005", "0.01"),
        ("0.004", "0.00"),
        ("1.005", "1.01"),
        ("2.675", "2.68"),
        ("-0.005", "-0.01"),
        ("-1.115", "-1.12"),
        ("10", "10.00"),
        ("12.344999", "12.34"),
        ("99.995", "100.00"),
    ],
)
def test_cents_rounds_half_up(raw, expected):
    assert cents(D(raw)) == D(expected)
    assert str(cents(D(raw))) == expected


def test_cents_accepts_int():
    assert cents(3) == D("3.00")


@pytest.mark.parametrize("bad", [1.5, 0.1, True, "1.00", None])
def test_cents_rejects_non_decimal(bad):
    with pytest.raises(TypeError):
        cents(bad)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("12.50", "12.50"),
        ("$1,234.56", "1234.56"),
        (" 7 ", "7"),
        (5, "5"),
        (D("3.25"), "3.25"),
        ("0", "0"),
    ],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == D(expected)


@pytest.mark.parametrize("bad", [1.25, 0.0, True])
def test_parse_money_rejects_float_and_bool(bad):
    with pytest.raises(TypeError):
        parse_money(bad)


@pytest.mark.parametrize("bad", ["", "abc", "1.2.3", "NaN", "Infinity", "-1.00"])
def test_parse_money_rejects_bad_text(bad):
    with pytest.raises(ValueError):
        parse_money(bad)


def test_parse_money_negative_allowed_when_asked():
    assert parse_money("-2.50", allow_negative=True) == D("-2.50")


@pytest.mark.parametrize(
    "value,text",
    [("1234.5", "$1,234.50"), ("0", "$0.00"), ("-3.456", "-$3.46"), ("1000000", "$1,000,000.00")],
)
def test_fmt(value, text):
    assert fmt(D(value)) == text


def test_annualize_is_twelve_months():
    assert annualize(D("12.34")) == D("148.08")


@pytest.mark.parametrize(
    "start,end,days",
    [
        (date(2026, 12, 1), date(2026, 12, 1), 1),
        (date(2026, 12, 1), date(2026, 12, 31), 31),
        (date(2026, 12, 1), date(2026, 11, 30), 0),
        (date(2026, 12, 1), date(2025, 1, 1), 0),
        (date(2027, 2, 1), date(2027, 2, 28), 28),
        (date(2028, 2, 1), date(2028, 2, 29), 29),
    ],
)
def test_days_inclusive(start, end, days):
    assert days_inclusive(start, end) == days


@pytest.mark.parametrize(
    "annual,days,expected",
    [
        ("365.00", 1, "1.00"),
        ("120.00", 365, "120.00"),
        ("120.00", 0, "0.00"),
        ("100.00", 73, "20.00"),
        ("174.00", 181, "86.28"),  # 86.2849... rounds down
        ("51.00", 181, "25.29"),  # 25.2904...
        ("1.00", 182, "0.50"),  # 0.49863 rounds up to 0.50
    ],
)
def test_prorate_annual(annual, days, expected):
    assert prorate_annual(D(annual), days) == D(expected)


def test_prorate_rounds_once_at_end():
    # 0.5 cent per day for 3 days: rounding per day would give 0.03, once gives 0.02
    annual = D("1.825")  # 0.005 per day
    assert prorate_annual(annual, 3) == D("0.02")
