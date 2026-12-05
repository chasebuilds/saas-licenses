"""No seat is counted twice, and reclaimed seats offset over-assignment before saving money."""

from datetime import date
from decimal import Decimal

import pytest
from helpers import act, app, build, by_rule, contract, mixed_dataset, person, run, seat, tier

from saas_licenses.analysis import classify, reclaim_rows

D = Decimal
T = date(2026, 6, 1)


def test_precedence_terminated_beats_everything():
    u = "x@example.com"
    ds = build(contracts=[contract(seats=10), contract(tier_name="pro", seats=10, price="25.00")],
               seats=[seat(u, tier_name="pro")], people=[person(u, "terminated", T)],
               acts=[act(u, days_ago=300, features=("login",))])
    assert classify(ds, date(2026, 12, 1)) == {("alpha", u): "LIC001"}


@pytest.mark.parametrize(
    "setup,expected",
    [
        ({"people": [person("x@example.com", "terminated", T)]}, "LIC001"),
        ({"no_hr": {"x@example.com"}}, "LIC009"),
        ({"acts": [act("x@example.com", days_ago=100)]}, "LIC002"),
        ({"acts": [act("x@example.com", features=("login",))]}, "LIC005"),
        ({}, "kept"),
    ],
)
def test_each_seat_lands_in_exactly_one_bucket(setup, expected):
    ds = build(contracts=[contract(seats=10), contract(tier_name="pro", seats=10, price="25.00")],
               seats=[seat("x@example.com", tier_name="pro")], **setup)
    an = run(ds)
    seat_rules = [f.rule for f in an.findings if f.user == "x@example.com"]
    assert seat_rules == ([] if expected == "kept" else [expected])


def test_overage_absorbs_reclaims_first():
    # 3 purchased, 5 assigned; 3 of them terminated -> 2 offset the overage, 1 saves money
    us = [f"o{i}@example.com" for i in range(5)]
    ds = build(contracts=[contract(seats=3)], seats=[seat(u) for u in us],
               people=[person(u, "terminated", T) for u in us[:3]])
    an = run(ds)
    term = by_rule(an, "LIC001")
    assert len(term) == 3
    assert sorted(f.monthly_savings for f in term) == [D("0.00"), D("0.00"), D("10.00")]
    assert sum(1 for f in term if f.data.get("offsets_overage")) == 2
    [over] = by_rule(an, "LIC004")
    assert over.data["offset_by_reclaim"] == 2
    assert an.totals["monthly_savings"] == D("10.00")


def test_overage_order_terminated_then_orphan_then_inactive():
    t, o, i = "t@example.com", "o@example.com", "i@example.com"
    ok = ["k1@example.com", "k2@example.com"]
    ds = build(contracts=[contract(seats=3)],
               seats=[seat(u) for u in [t, o, i] + ok],
               people=[person(t, "terminated", T)], no_hr={o},
               acts=[act(i, days_ago=200)])
    an = run(ds)  # overage 2: t and o offset, i saves
    saved = {f.user: f.monthly_savings for f in an.findings if f.user}
    assert saved == {t: D("0.00"), o: D("0.00"), i: D("10.00")}


def test_duplicate_drops_offset_overage_after_reclaims():
    a = app("alpha", category="chat")
    b = app("beta", category="chat", tiers=(tier("std", "8.00", "login", "message"),))
    dup = "d@example.com"
    term = "t@example.com"
    ds = build(apps=[a, b],
               contracts=[contract(seats=1), contract("beta", "std", 5, "8.00")],
               seats=[seat(dup), seat(term), seat(dup, "beta", "std")],
               people=[person(term, "terminated", T)])
    an = run(ds)  # alpha: 2 assigned, 1 purchased -> overage 1, absorbed by the terminated seat
    [t] = by_rule(an, "LIC001")
    assert t.monthly_savings == D("0.00")
    [d] = by_rule(an, "LIC006")
    assert d.monthly_savings == D("10.00")


def test_total_equals_sum_of_findings():
    ds = mixed_dataset()
    an = run(ds)
    assert an.totals["monthly_savings"] == sum(f.monthly_savings for f in an.findings)
    assert an.totals["annual_savings"] == sum(f.annual_savings for f in an.findings)
    for rule, b in an.totals["by_rule"].items():
        assert b["count"] == len(by_rule(an, rule))


def test_no_user_seat_in_two_saving_findings():
    an = run(mixed_dataset())
    seen = []
    for f in an.findings:
        if f.rule in ("LIC001", "LIC002", "LIC005", "LIC009") and f.monthly_savings:
            seen.append((f.app, f.user))
        if f.rule == "LIC006":
            seen += [(s["app"], s["user"]) for s in f.data["seats"] if s["monthly"]]
    assert len(seen) == len(set(seen))


def test_reclaim_rows_match_findings():
    an = run(mixed_dataset())
    rows = reclaim_rows(an)
    reclaim_total = sum(r["monthly_savings"] for r in rows)
    expected = sum(f.monthly_savings for f in an.findings
                   if f.rule in ("LIC001", "LIC002", "LIC009", "LIC006"))
    assert reclaim_total == expected
    keys = [(r["app"], r["user"]) for r in rows]
    assert len(keys) == len(set(keys))


def test_annual_is_twelve_times_monthly_everywhere():
    an = run(mixed_dataset())
    for f in an.findings:
        assert f.annual_savings == f.monthly_savings * 12, f.id
