"""Notice deadline math, LIC007 inside notice period, LIC008 auto-renew coming up, calendar."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from helpers import AS_OF, app, build, by_rule, contract, run

from saas_licenses.analysis import build_renewals, notice_deadline
from saas_licenses.model import Policy

D = Decimal


@pytest.mark.parametrize(
    "renewal,notice,deadline",
    [
        (date(2027, 3, 15), 90, date(2026, 12, 15)),
        (date(2027, 1, 15), 60, date(2026, 11, 16)),
        (date(2027, 3, 1), 30, date(2027, 1, 30)),  # across February
        (date(2028, 3, 1), 30, date(2028, 1, 31)),  # leap year February has 29 days
        (date(2027, 1, 1), 0, date(2027, 1, 1)),
        (date(2027, 1, 1), 1, date(2026, 12, 31)),
        (date(2027, 12, 31), 365, date(2026, 12, 31)),
    ],
)
def test_notice_deadline(renewal, notice, deadline):
    assert notice_deadline(renewal, notice) == deadline


def ren_ds(renewal, notice, auto=True, policy=None, contracts=None):
    return build(apps=[app(renewal=renewal, notice=notice)],
                 contracts=contracts if contracts is not None else [contract(auto=auto)],
                 policy=policy or Policy(buffer_pct=D("0")))


# deadline = renewal - notice; as_of = 2026-12-01

@pytest.mark.parametrize(
    "deadline_offset,expected",
    [
        (-1, True),  # deadline yesterday: inside notice period
        (-30, True),
        (0, False),  # deadline today: notice can still be given
        (5, False),
    ],
)
def test_lic007_inside_notice_period(deadline_offset, expected):
    deadline = AS_OF + timedelta(days=deadline_offset)
    ds = ren_ds(deadline + timedelta(days=60), 60)
    assert bool(by_rule(run(ds), "LIC007")) is expected


def test_lic007_not_on_or_after_renewal_day():
    ds = ren_ds(AS_OF, 30)  # renews today
    assert by_rule(run(ds), "LIC007") == []
    past = ren_ds(AS_OF - timedelta(days=1), 30)
    assert by_rule(run(past), "LIC007") == []


def test_lic007_detail():
    ds = ren_ds(date(2027, 1, 15), 60)
    [f] = by_rule(run(ds), "LIC007")
    assert f.formula == "2027-01-15 - 60 days = notice deadline 2026-11-16"
    assert "passed 15 day(s) ago" in f.detail
    assert "automatically" in f.detail
    assert f.severity == "high"


def test_lic007_also_for_manual_renewals():
    ds = ren_ds(date(2027, 1, 15), 60, auto=False)
    [f] = by_rule(run(ds), "LIC007")
    assert "automatically" not in f.detail


@pytest.mark.parametrize(
    "days_to_deadline,expected,severity",
    [
        (0, True, "high"),
        (14, True, "high"),  # urgent boundary inclusive
        (15, True, "medium"),
        (90, True, "medium"),  # lookahead boundary inclusive
        (91, False, None),
    ],
)
def test_lic008_window(days_to_deadline, expected, severity):
    deadline = AS_OF + timedelta(days=days_to_deadline)
    ds = ren_ds(deadline + timedelta(days=30), 30)
    found = by_rule(run(ds), "LIC008")
    assert bool(found) is expected
    if expected:
        assert found[0].severity == severity
        assert f"{days_to_deadline} day(s) left" in found[0].detail


def test_lic008_needs_auto_renew():
    ds = ren_ds(AS_OF + timedelta(days=40), 30, auto=False)
    assert by_rule(run(ds), "LIC008") == []


def test_lic008_any_contract_auto_renew_counts():
    cs = [contract(auto=False), contract(tier_name="pro", seats=1, price="25.00", auto=True)]
    ds = ren_ds(AS_OF + timedelta(days=40), 30, contracts=cs)
    assert len(by_rule(run(ds), "LIC008")) == 1


def test_lic007_and_lic008_exclusive():
    ds = ren_ds(date(2027, 1, 15), 60)
    an = run(ds)
    assert len(by_rule(an, "LIC007")) == 1
    assert by_rule(an, "LIC008") == []


def test_lookahead_and_urgent_from_policy():
    pol = Policy(lookahead_days=10, urgent_days=3, buffer_pct=D("0"))
    near = ren_ds(AS_OF + timedelta(days=33), 30, policy=pol)  # deadline in 3 days
    far = ren_ds(AS_OF + timedelta(days=41), 30, policy=pol)  # deadline in 11 days
    [f] = by_rule(run(near), "LIC008")
    assert f.severity == "high"
    assert by_rule(run(far), "LIC008") == []


def test_annual_value():
    cs = [contract(seats=10, price="9.50"), contract(tier_name="pro", seats=2, price="20.00")]
    ds = ren_ds(date(2027, 4, 1), 30, contracts=cs)
    [r] = build_renewals(ds, AS_OF)
    assert r.annual_value == D("1620.00")  # (95 + 40) x 12


@pytest.mark.parametrize(
    "offset,included",
    [(-1, False), (0, True), (365, True), (366, False)],
)
def test_calendar_horizon_inclusive(offset, included):
    ds = ren_ds(AS_OF + timedelta(days=offset), 0)
    assert bool(build_renewals(ds, AS_OF)) is included


def test_horizon_override():
    ds = ren_ds(AS_OF + timedelta(days=200), 0)
    assert build_renewals(ds, AS_OF, horizon=100) == []
    assert len(build_renewals(ds, AS_OF, horizon=200)) == 1


@pytest.mark.parametrize(
    "offset,status",
    [(-1, "notice passed"), (0, "act now"), (14, "act now"), (15, "upcoming")],
)
def test_renewal_status(offset, status):
    ds = ren_ds(AS_OF + timedelta(days=offset + 30), 30)
    [r] = build_renewals(ds, AS_OF)
    assert r.status == status
    assert r.days_to_deadline == offset


def test_renewals_sorted_by_deadline():
    apps = [app("aaa", renewal=date(2027, 6, 1), notice=10),
            app("bbb", renewal=date(2027, 3, 1), notice=10),
            app("ccc", renewal=date(2027, 6, 1), notice=100)]
    ds = build(apps=apps, contracts=[])
    assert [r.app for r in build_renewals(ds, AS_OF)] == ["bbb", "ccc", "aaa"]


def test_lic007_found_even_beyond_calendar_horizon():
    pol = Policy(horizon_days=30, buffer_pct=D("0"))
    ds = ren_ds(date(2027, 6, 1), 200, policy=pol)  # deadline 2026-11-13, renewal in 182 days
    assert len(by_rule(run(ds), "LIC007")) == 1
