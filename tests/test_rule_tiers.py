"""LIC005 tier downgrade and LIC006 duplicate tools."""

from datetime import date
from decimal import Decimal

import pytest
from helpers import BASIC, PRO, act, app, build, by_rule, contract, person, run, seat, tier

from saas_licenses.analysis import downgrade_target
from saas_licenses.model import Policy

D = Decimal
U = "lee.two@example.com"
PRO_CONTRACTS = [contract(seats=10), contract(tier_name="pro", seats=10, price="25.00")]


def pro_seat(features, **kw):
    return build(contracts=PRO_CONTRACTS, seats=[seat(U, tier_name="pro")],
                 acts=[act(U, features=tuple(features))], **kw)


# ---------- LIC005 ----------

def test_downgrade_when_only_basic_features_used():
    [f] = by_rule(run(pro_seat(["login", "message"])), "LIC005")
    assert f.data["target_tier"] == "basic"
    assert f.monthly_savings == D("15.00")  # 25.00 - 10.00
    assert f.annual_savings == D("180.00")
    assert f.detail == "pro -> basic; features used: login, message"
    assert f.formula.startswith(
        "($25.00 - $10.00)/seat/mo x 1 seat = $15.00/mo; x 12 = $180.00/yr")
    assert f.severity == "low"


def test_no_downgrade_when_pro_feature_used():
    assert by_rule(run(pro_seat(["login", "huddles"])), "LIC005") == []


def test_no_downgrade_without_feature_data():
    assert by_rule(run(pro_seat([])), "LIC005") == []


def test_no_downgrade_when_feature_unknown_to_every_tier():
    assert by_rule(run(pro_seat(["teleport"])), "LIC005") == []


def test_no_downgrade_from_lowest_tier():
    ds = build(seats=[seat(U)], acts=[act(U, features=("login",))])
    assert by_rule(run(ds), "LIC005") == []


def test_ignored_feature_does_not_justify_tier():
    pol = Policy(ignore_features=frozenset({"huddles"}), buffer_pct=D("0"))
    [f] = by_rule(run(pro_seat(["login", "huddles"], policy=pol)), "LIC005")
    assert f.data["features_used"] == ["login"]


def test_ignore_by_app_scoped_to_that_app():
    pol_other = Policy(ignore_by_app={"beta": frozenset({"huddles"})})
    pol_here = Policy(ignore_by_app={"alpha": frozenset({"huddles"})})
    assert by_rule(run(pro_seat(["huddles"], policy=pol_other)), "LIC005") == []
    assert len(by_rule(run(pro_seat(["huddles"], policy=pol_here)), "LIC005")) == 1


def test_all_features_ignored_targets_cheapest():
    pol = Policy(ignore_features=frozenset({"login", "message", "huddles"}))
    [f] = by_rule(run(pro_seat(["huddles"], policy=pol)), "LIC005")
    assert f.detail.endswith("features used: none counted")


def test_downgrade_uses_contract_prices():
    contracts = [contract(seats=10, price="8.50"),
                 contract(tier_name="pro", seats=10, price="21.25")]
    ds = build(contracts=contracts, seats=[seat(U, tier_name="pro")],
               acts=[act(U, features=("message",))])
    [f] = by_rule(run(ds), "LIC005")
    assert f.monthly_savings == D("12.75")
    assert f.annual_savings == D("153.00")


def test_downgrade_skipped_when_target_not_cheaper():
    # negotiated basic price above the pro price: no saving, no finding
    contracts = [contract(seats=10, price="30.00"),
                 contract(tier_name="pro", seats=10, price="25.00")]
    ds = build(contracts=contracts, seats=[seat(U, tier_name="pro")],
               acts=[act(U, features=("message",))])
    assert by_rule(run(ds), "LIC005") == []


def test_three_tiers_picks_cheapest_that_fits():
    tiers = (tier("s", "5.00", "a"), tier("m", "12.00", "a", "b"),
             tier("l", "30.00", "a", "b", "c"))
    apps = [app(tiers=tiers)]
    cs = [contract(tier_name=t.name, seats=10, price=f"{t.price}") for t in tiers]
    ds = build(apps=apps, contracts=cs, seats=[seat(U, tier_name="l")],
               acts=[act(U, features=("a", "b"))])
    [f] = by_rule(run(ds), "LIC005")
    assert f.data["target_tier"] == "m"
    assert f.monthly_savings == D("18.00")
    assert downgrade_target(ds, ds.assignments[0]) == "m"


def test_inactive_user_not_also_downgraded():
    ds = build(contracts=PRO_CONTRACTS, seats=[seat(U, tier_name="pro")],
               acts=[act(U, days_ago=200, features=("login",))])
    an = run(ds)
    assert len(by_rule(an, "LIC002")) == 1
    assert by_rule(an, "LIC005") == []
    assert sum(f.monthly_savings for f in an.findings if f.user == U) == D("25.00")


def test_terminated_user_not_also_downgraded():
    ds = build(contracts=PRO_CONTRACTS, seats=[seat(U, tier_name="pro")],
               acts=[act(U, features=("login",))],
               people=[person(U, "terminated", date(2026, 10, 1))])
    an = run(ds)
    assert [f.rule for f in an.findings if f.user == U] == ["LIC001"]


# ---------- LIC006 ----------

CHAT_A = app("alpha", category="chat")
CHAT_B = app("beta", category="chat", tiers=(tier("std", "8.00", "login", "message"),))
TWO_CHAT = [contract(seats=10), contract("beta", "std", 10, "8.00")]


def dup_ds(users_, **kw):
    seats = [seat(u) for u in users_] + [seat(u, "beta", "std") for u in users_]
    return build(apps=[CHAT_A, CHAT_B], contracts=TWO_CHAT, seats=seats, **kw)


def test_duplicate_tools_found():
    [f] = by_rule(run(dup_ds(["a@example.com", "b@example.com"])), "LIC006")
    assert f.app == "alpha+beta"
    assert f.seats == 2
    # keep beta (8.00), drop alpha (10.00)
    assert f.monthly_savings == D("20.00")
    assert f.formula.startswith("2 x $10.00 (alpha/basic) = $20.00/mo")
    assert {s["keep"] for s in f.data["seats"]} == {"beta"}
    assert {s["app"] for s in f.data["seats"]} == {"alpha"}


def test_no_duplicate_across_categories():
    other = app("beta", category="video", tiers=(tier("std", "8.00", "login"),))
    seats = [seat("a@example.com"), seat("a@example.com", "beta", "std")]
    ds = build(apps=[CHAT_A, other], contracts=TWO_CHAT, seats=seats)
    assert by_rule(run(ds), "LIC006") == []


def test_no_duplicate_when_users_differ():
    seats = [seat("a@example.com"), seat("b@example.com", "beta", "std")]
    ds = build(apps=[CHAT_A, CHAT_B], contracts=TWO_CHAT, seats=seats)
    assert by_rule(run(ds), "LIC006") == []


def test_single_app_category_never_duplicate():
    assert by_rule(run(build(seats=[seat("a@example.com")])), "LIC006") == []


def test_duplicate_tie_keeps_alphabetical_first():
    b10 = app("beta", category="chat", tiers=(tier("std", "10.00", "login"),))
    seats = [seat("a@example.com"), seat("a@example.com", "beta", "std")]
    ds = build(apps=[CHAT_A, b10], contracts=[contract(seats=10),
                                              contract("beta", "std", 10, "10.00")], seats=seats)
    [f] = by_rule(run(ds), "LIC006")
    assert f.data["seats"][0]["app"] == "beta"
    assert f.data["seats"][0]["keep"] == "alpha"


def test_three_apps_one_category_drop_two_seats_once():
    c = app("gamma", category="chat", tiers=(tier("std", "3.00", "login"),))
    u = "a@example.com"
    seats = [seat(u), seat(u, "beta", "std"), seat(u, "gamma", "std")]
    ds = build(apps=[CHAT_A, CHAT_B, c],
               contracts=TWO_CHAT + [contract("gamma", "std", 10, "3.00")], seats=seats)
    [f] = by_rule(run(ds), "LIC006")
    assert f.seats == 2
    assert f.monthly_savings == D("18.00")  # drop alpha 10 + beta 8, keep gamma 3


def test_inactive_seat_excluded_from_overlap():
    u = "a@example.com"
    seats = [seat(u), seat(u, "beta", "std")]
    ds = build(apps=[CHAT_A, CHAT_B], contracts=TWO_CHAT, seats=seats,
               acts=[act(u, days_ago=200), act(u, "beta", days_ago=1)])
    an = run(ds)
    assert len(by_rule(an, "LIC002")) == 1
    assert by_rule(an, "LIC006") == []
    assert sum(f.monthly_savings for f in an.findings if f.user == u) == D("10.00")


def test_downgraded_seat_excluded_from_overlap():
    u = "a@example.com"
    seats = [seat(u, tier_name="pro"), seat(u, "beta", "std")]
    ds = build(apps=[CHAT_A, CHAT_B], contracts=TWO_CHAT + [contract(tier_name="pro", seats=5,
                                                                     price="25.00")],
               seats=seats, acts=[act(u, features=("login",))])
    an = run(ds)
    assert len(by_rule(an, "LIC005")) == 1
    assert by_rule(an, "LIC006") == []


@pytest.mark.parametrize("n", [1, 3, 7])
def test_duplicate_scales_with_users(n):
    us = [f"d{i}@example.com" for i in range(n)]
    [f] = by_rule(run(dup_ds(us)), "LIC006")
    assert f.seats == n
    assert f.monthly_savings == D("10.00") * n
    assert f.annual_savings == D("120.00") * n


def test_basic_and_pro_constants_cover_features():
    assert BASIC.features < PRO.features
