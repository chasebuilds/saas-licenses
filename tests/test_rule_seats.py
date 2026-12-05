"""LIC001 terminated, LIC009 no HR record, LIC002 inactive: positives, negatives, boundaries."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from helpers import AS_OF, act, build, by_rule, contract, person, run, seat

from saas_licenses.analysis import is_inactive
from saas_licenses.model import Policy

D = Decimal
U = "pat.one@example.com"


# ---------- LIC001 terminated ----------

def test_terminated_seat_found():
    ds = build(seats=[seat(U)], people=[person(U, "terminated", date(2026, 9, 1))])
    [f] = by_rule(run(ds), "LIC001")
    assert f.user == U
    assert f.monthly_savings == D("10.00")
    assert f.annual_savings == D("120.00")
    assert f.severity == "high"


def test_terminated_days_and_cost_since():
    # 2026-09-01 to 2026-12-01 = 91 days; 120.00 x 91 / 365 = 29.917... -> 29.92
    ds = build(seats=[seat(U)], people=[person(U, "terminated", date(2026, 9, 1))])
    [f] = by_rule(run(ds), "LIC001")
    assert f.data["days_since_termination"] == 91
    assert f.data["cost_since"] == D("29.92")
    assert "91 days ago" in f.detail


def test_cost_since_starts_at_assignment_if_later():
    # assigned after termination (bad offboarding): count from the assignment date
    ds = build(seats=[seat(U, assigned=date(2026, 11, 1))],
               people=[person(U, "terminated", date(2026, 9, 1))])
    [f] = by_rule(run(ds), "LIC001")
    assert f.data["days_since_termination"] == 30
    assert f.data["cost_since"] == D("9.86")  # 120 x 30 / 365 = 9.863


def test_terminated_on_as_of_counts_with_zero_days():
    ds = build(seats=[seat(U)], people=[person(U, "terminated", AS_OF)])
    [f] = by_rule(run(ds), "LIC001")
    assert f.data["days_since_termination"] == 0
    assert f.data["cost_since"] == D("0.00")


def test_future_termination_not_flagged():
    ds = build(seats=[seat(U)], people=[person(U, "terminated", AS_OF + timedelta(days=1))])
    an = run(ds)
    assert by_rule(an, "LIC001") == []


def test_active_user_not_terminated_finding():
    ds = build(seats=[seat(U)])
    assert by_rule(run(ds), "LIC001") == []


def test_terminated_uses_contract_price_not_list():
    ds = build(contracts=[contract(price="7.77")], seats=[seat(U)],
               people=[person(U, "terminated", date(2026, 1, 1))])
    [f] = by_rule(run(ds), "LIC001")
    assert f.monthly_savings == D("7.77")
    assert f.annual_savings == D("93.24")


def test_terminated_without_contract_only_offsets_overage():
    ds = build(contracts=[], seats=[seat(U, tier_name="pro")],
               people=[person(U, "terminated", date(2026, 1, 1))])
    [f] = by_rule(run(ds), "LIC001")
    # no contract means 0 purchased: the seat only offsets over-assignment
    assert f.monthly_savings == D("0.00")
    assert f.data["offsets_overage"] is True


def test_terminated_inactive_user_is_only_terminated():
    ds = build(seats=[seat(U)], people=[person(U, "terminated", date(2026, 1, 1))],
               acts=[act(U, days_ago=400)])
    an = run(ds)
    assert len(by_rule(an, "LIC001")) == 1
    assert by_rule(an, "LIC002") == []


@pytest.mark.parametrize("n", [1, 2, 5])
def test_each_terminated_seat_is_one_finding(n):
    users = [f"t{i}@example.com" for i in range(n)]
    ds = build(seats=[seat(u) for u in users],
               people=[person(u, "terminated", date(2026, 5, 1)) for u in users])
    an = run(ds)
    assert len(by_rule(an, "LIC001")) == n
    assert sum(f.monthly_savings for f in by_rule(an, "LIC001")) == D("10.00") * n


# ---------- LIC009 no HR record ----------

def test_orphan_found():
    ds = build(seats=[seat("svc-x@example.com")], no_hr={"svc-x@example.com"})
    [f] = by_rule(run(ds), "LIC009")
    assert f.user == "svc-x@example.com"
    assert f.monthly_savings == D("10.00")
    assert "no HR record" in f.detail


def test_user_in_roster_not_orphan():
    assert by_rule(run(build(seats=[seat(U)])), "LIC009") == []


def test_orphan_wins_over_inactive():
    ds = build(seats=[seat("svc-x@example.com")], no_hr={"svc-x@example.com"},
               silent={"svc-x@example.com"})
    an = run(ds)
    assert len(by_rule(an, "LIC009")) == 1
    assert by_rule(an, "LIC002") == []


def test_email_case_does_not_create_orphan(tmp_path):
    from helpers import app

    from saas_licenses.loader import parse_assignments, parse_roster

    apps = {"alpha": app()}
    seats = parse_assignments(
        "app,user,tier,assigned\nalpha,Pat.One@Example.COM,basic,2026-01-01\n", apps)
    roster = parse_roster("user,department,status,termination_date,manager\n"
                          "pat.one@example.com,Ops,active,,\n")
    assert seats[0].user in roster


# ---------- LIC002 inactive ----------

@pytest.mark.parametrize(
    "days_ago,flagged",
    [(0, False), (30, False), (89, False), (90, True), (91, True), (365, True)],
)
def test_inactive_threshold_inclusive(days_ago, flagged):
    ds = build(seats=[seat(U)], acts=[act(U, days_ago=days_ago)])
    assert bool(by_rule(run(ds), "LIC002")) is flagged


@pytest.mark.parametrize("threshold", [30, 60, 120])
def test_inactive_threshold_from_policy(threshold):
    pol = Policy(inactive_days=threshold, buffer_pct=D("0"))
    at = build(seats=[seat(U)], acts=[act(U, days_ago=threshold)], policy=pol)
    before = build(seats=[seat(U)], acts=[act(U, days_ago=threshold - 1)], policy=pol)
    assert len(by_rule(run(at), "LIC002")) == 1
    assert by_rule(run(before), "LIC002") == []


@pytest.mark.parametrize(
    "assigned_days_ago,flagged",
    [(10, False), (89, False), (90, True), (400, True)],
)
def test_never_active_grace_period(assigned_days_ago, flagged):
    ds = build(seats=[seat(U, assigned=AS_OF - timedelta(days=assigned_days_ago))],
               silent={U})
    found = by_rule(run(ds), "LIC002")
    assert bool(found) is flagged
    if flagged:
        assert "no activity since assigned" in found[0].detail
        assert found[0].data["days_inactive"] is None


def test_inactive_detail_and_savings():
    ds = build(seats=[seat(U)], acts=[act(U, days_ago=120)])
    [f] = by_rule(run(ds), "LIC002")
    assert f.data["days_inactive"] == 120
    assert "last active 2026-08-03 (120 days ago)" in f.detail
    assert f.monthly_savings == D("10.00")
    assert f.severity == "medium"


def test_future_activity_counts_as_active():
    ds = build(seats=[seat(U)], acts=[act(U, days_ago=-3)])
    assert by_rule(run(ds), "LIC002") == []


def test_is_inactive_direct():
    ds = build(seats=[seat(U)], acts=[act(U, days_ago=90)])
    assert is_inactive(ds, ds.assignments[0], AS_OF) is True
    assert is_inactive(ds, ds.assignments[0], AS_OF - timedelta(days=1)) is False


def test_activity_in_other_app_does_not_count():
    ds = build(seats=[seat(U)], acts=[act(U, "beta", days_ago=1)], silent={U})
    assert len(by_rule(run(ds), "LIC002")) == 1
