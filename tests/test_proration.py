"""Savings timing: annual saves at renewal unless true-down; monthly prorates to term end."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from helpers import AS_OF, app, build, by_rule, contract, person, run, seat

from saas_licenses.analysis import savings_for, term_end
from saas_licenses.model import Policy

D = Decimal
T = date(2026, 6, 1)
U = "kai.three@example.com"


def term_ds(*, billing="annual", true_down=None, policy_td=False, end=date(2027, 3, 31),
            renewal=date(2027, 4, 1)):
    return build(apps=[app(billing=billing, true_down=true_down, renewal=renewal)],
                 contracts=[contract(end=end)], seats=[seat(U)],
                 people=[person(U, "terminated", T)],
                 policy=Policy(annual_true_down=policy_td, buffer_pct=D("0")))


def test_annual_no_true_down_saves_nothing_before_renewal():
    [f] = by_rule(run(term_ds()), "LIC001")
    assert f.term_savings == D("0.00")
    assert f.realizable_from == date(2027, 4, 1)
    assert "no true-down: realized at renewal 2027-04-01" in f.formula
    assert f.monthly_savings == D("10.00")  # run-rate is still reported


def test_annual_with_policy_true_down_prorates_inclusive():
    # 2026-12-01..2027-03-31 inclusive = 121 days; 120.00 x 121 / 365 = 39.78
    [f] = by_rule(run(term_ds(policy_td=True)), "LIC001")
    assert f.term_savings == D("39.78")
    assert f.realizable_from == AS_OF
    assert "true-down allowed: $120.00/yr x 121/365 days to 2027-03-31 = $39.78" in f.formula


def test_app_true_down_overrides_policy_on():
    [f] = by_rule(run(term_ds(true_down=True, policy_td=False)), "LIC001")
    assert f.term_savings == D("39.78")


def test_app_true_down_false_overrides_policy():
    [f] = by_rule(run(term_ds(true_down=False, policy_td=True)), "LIC001")
    assert f.term_savings == D("0.00")


def test_monthly_billing_always_prorates():
    ds = term_ds(billing="monthly", end=date(2026, 12, 31), renewal=date(2027, 1, 1))
    [f] = by_rule(run(ds), "LIC001")
    # 31 days inclusive; 120 x 31 / 365 = 10.19
    assert f.term_savings == D("10.19")
    assert "monthly billing" in f.formula


@pytest.mark.parametrize(
    "end,days",
    [
        (AS_OF, 1),  # term ends today: one day left, inclusive
        (AS_OF + timedelta(days=1), 2),
        (AS_OF - timedelta(days=1), 0),  # already ended
        (date(2027, 11, 30), 365),
    ],
)
def test_term_days_boundaries(end, days):
    ds = term_ds(policy_td=True, end=end)
    s = savings_for(ds, ds.apps["alpha"], "basic", D("10.00"), AS_OF)
    assert s.term == (D("120.00") * days / 365).quantize(D("0.01"), rounding="ROUND_HALF_UP")


def test_term_end_without_contract_is_day_before_renewal():
    ds = build(contracts=[])
    assert term_end(ds, ds.apps["alpha"], "basic") == date(2027, 3, 31)


def test_savings_for_rounds_monthly_first():
    ds = term_ds()
    s = savings_for(ds, ds.apps["alpha"], "basic", D("3.333"), AS_OF)
    assert s.monthly == D("3.33")
    assert s.annual == D("39.96")


def test_totals_term_savings_sum():
    ds = build(apps=[app(true_down=True)], contracts=[contract(seats=2)],
               seats=[seat(U), seat("b@example.com")],
               people=[person(U, "terminated", T), person("b@example.com", "terminated", T)])
    an = run(ds)
    assert an.totals["term_savings"] == D("39.78") * 2


def test_all_money_is_decimal():
    from helpers import mixed_dataset

    an = run(mixed_dataset())
    for f in an.findings:
        for v in (f.monthly_savings, f.annual_savings, f.term_savings, f.exposure_monthly):
            assert isinstance(v, Decimal)
            assert v == v.quantize(D("0.01"))
    for k in ("monthly_savings", "annual_savings", "term_savings", "monthly_spend"):
        assert isinstance(an.totals[k], Decimal)
