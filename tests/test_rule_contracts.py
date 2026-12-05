"""LIC003 unassigned seats and LIC004 over-assignment, including the seat buffer."""

from datetime import date
from decimal import Decimal

import pytest
from helpers import build, by_rule, contract, person, run, seat, users

from saas_licenses.model import Policy

D = Decimal


def pol(buffer: str) -> Policy:
    return Policy(buffer_pct=D(buffer))


# ---------- LIC003 ----------

@pytest.mark.parametrize(
    "purchased,assigned,buffer,expected",
    [
        (10, 7, "0", 3),
        (10, 10, "0", 0),
        (10, 7, "10", 2),  # ceil(10 x 10%) = 1 buffer
        (10, 7, "25", 0),  # ceil(2.5) = 3 buffer, 3 - 3 = 0
        (10, 7, "21", 0),  # ceil(2.1) = 3
        (10, 7, "20", 1),  # ceil(2.0) = 2
        (100, 50, "10", 40),
        (3, 0, "0", 3),
        (1, 0, "100", 0),
    ],
)
def test_unassigned_with_buffer(purchased, assigned, buffer, expected):
    ds = build(contracts=[contract(seats=purchased)], seats=[seat(u) for u in users(assigned)],
               policy=pol(buffer))
    found = by_rule(run(ds), "LIC003")
    if expected == 0:
        assert found == []
    else:
        [f] = found
        assert f.seats == expected
        assert f.monthly_savings == D("10.00") * expected


def test_unassigned_formula_and_detail():
    ds = build(contracts=[contract(seats=20, price="8.00")],
               seats=[seat(u) for u in users(15)], policy=pol("10"))
    [f] = by_rule(run(ds), "LIC003")
    assert f.formula.startswith(
        "(20 purchased - 15 assigned - 2 buffer) = 3 seats x $8.00/seat/mo = $24.00/mo; "
        "x 12 = $288.00/yr")
    assert "5 unassigned, keeping 2 as a 10% buffer" == f.detail
    assert f.data == {"purchased": 20, "assigned": 15, "buffer": 2, "unit_price": D("8.00")}


def test_unassigned_counts_every_assignment_even_reclaimable():
    # 10 purchased, 8 assigned (2 terminated): LIC003 sees 2 unassigned, LIC001 the other 2
    people = users(8)
    ds = build(contracts=[contract(seats=10)], seats=[seat(u) for u in people],
               people=[person(u, "terminated", date(2026, 6, 1))
                       for u in people[:2]], policy=pol("0"))
    an = run(ds)
    assert by_rule(an, "LIC003")[0].seats == 2
    assert len(by_rule(an, "LIC001")) == 2
    assert an.totals["monthly_savings"] == D("40.00")


def test_contract_with_zero_assignments():
    ds = build(contracts=[contract(seats=4), contract(tier_name="pro", seats=2, price="20.00")],
               seats=[seat(u) for u in users(4)], policy=pol("0"))
    [f] = by_rule(run(ds), "LIC003")
    assert (f.tier, f.seats, f.monthly_savings) == ("pro", 2, D("40.00"))


# ---------- LIC004 ----------

def test_over_assigned_found():
    ds = build(contracts=[contract(seats=3, price="12.00")], seats=[seat(u) for u in users(5)])
    [f] = by_rule(run(ds), "LIC004")
    assert f.seats == 2
    assert f.exposure_monthly == D("24.00")
    assert f.monthly_savings == D("0.00")
    assert f.formula == "(5 assigned - 3 purchased) = 2 x $12.00 = $24.00/mo true-up exposure"
    assert f.severity == "high"


@pytest.mark.parametrize("assigned", [0, 1, 3])
def test_not_over_assigned_at_or_below(assigned):
    ds = build(contracts=[contract(seats=3)], seats=[seat(u) for u in users(assigned)])
    assert by_rule(run(ds), "LIC004") == []


def test_over_and_unassigned_are_exclusive():
    ds = build(contracts=[contract(seats=3)], seats=[seat(u) for u in users(5)], policy=pol("0"))
    an = run(ds)
    assert by_rule(an, "LIC003") == []
    assert len(by_rule(an, "LIC004")) == 1


def test_assignment_without_contract_is_over_assigned():
    ds = build(contracts=[], seats=[seat("a@example.com", tier_name="pro")])
    [f] = by_rule(run(ds), "LIC004")
    assert (f.tier, f.seats) == ("pro", 1)
    assert f.exposure_monthly == D("25.00")  # catalog list price


def test_exposure_in_totals():
    ds = build(contracts=[contract(seats=1, price="9.99")], seats=[seat(u) for u in users(4)])
    assert run(ds).totals["exposure_monthly"] == D("29.97")
