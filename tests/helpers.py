"""Small hand-built datasets for tests. Names are synthetic (example.com)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from saas_licenses.analysis import analyze
from saas_licenses.model import (
    Activity,
    App,
    Assignment,
    Contract,
    Dataset,
    Person,
    Policy,
    Tier,
)

AS_OF = date(2026, 12, 1)
D = Decimal


def tier(name: str, price: str, *features: str) -> Tier:
    return Tier(name, D(price), frozenset(features))


BASIC = tier("basic", "10.00", "login", "message")
PRO = tier("pro", "25.00", "login", "message", "huddles")


def app(
    app_id: str = "alpha",
    *,
    category: str = "chat",
    billing: str = "annual",
    renewal: date = date(2027, 4, 1),
    notice: int = 30,
    tiers: tuple[Tier, ...] = (BASIC, PRO),
    true_down: bool | None = None,
) -> App:
    return App(app_id, app_id.title(), f"{app_id.title()} Labs (fictional)", category, billing,
               renewal, notice, tiers, true_down)


def contract(
    app_id: str = "alpha",
    tier_name: str = "basic",
    seats: int = 10,
    price: str = "10.00",
    *,
    start: date = date(2026, 4, 1),
    end: date = date(2027, 3, 31),
    auto: bool = True,
) -> Contract:
    return Contract(app_id, tier_name, seats, D(price), start, end, auto)


def seat(user: str, app_id: str = "alpha", tier_name: str = "basic",
         assigned: date = date(2026, 1, 1)) -> Assignment:
    return Assignment(app_id, user, tier_name, assigned)


def act(user: str, app_id: str = "alpha", *, days_ago: int = 5, features: tuple = (),
        actions: int | None = None) -> Activity:
    return Activity(app_id, user, AS_OF - timedelta(days=days_ago), actions, frozenset(features))


def person(user: str, status: str = "active", term: date | None = None) -> Person:
    return Person(user, "Ops", status, term, "")


def build(
    *,
    apps: list[App] | None = None,
    contracts: list[Contract] | None = None,
    seats: list[Assignment] = (),
    acts: list[Activity] = (),
    people: list[Person] = (),
    no_hr: set[str] = frozenset(),
    silent: set[str] = frozenset(),
    policy: Policy | None = None,
) -> Dataset:
    """Every seat user gets an active roster row and recent activity unless told otherwise."""
    apps = apps if apps is not None else [app()]
    contracts = contracts if contracts is not None else [contract()]
    roster = {p.user: p for p in people}
    activity = {(a.app, a.user): a for a in acts}
    for s in seats:
        if s.user not in roster and s.user not in no_hr:
            roster[s.user] = person(s.user)
        if (s.app, s.user) not in activity and s.user not in silent:
            activity[(s.app, s.user)] = act(s.user, s.app)
    return Dataset(
        apps={a.id: a for a in apps},
        contracts={(c.app, c.tier): c for c in contracts},
        assignments=list(seats),
        activity=activity,
        roster=roster,
        policy=policy or Policy(org_name="Test Co (fictional)", buffer_pct=D("0")),
    )


def run(ds: Dataset, as_of: date = AS_OF):
    return analyze(ds, as_of)


def by_rule(an, rule: str) -> list:
    return [f for f in an.findings if f.rule == rule]


def users(n: int, prefix: str = "u") -> list[str]:
    return [f"{prefix}{i:03d}@example.com" for i in range(n)]


def mixed_dataset() -> Dataset:
    """Two chat apps and one docs app with every kind of seat problem at once."""
    chat_b = app("beta", category="chat", billing="monthly", renewal=date(2027, 1, 1),
                 tiers=(tier("std", "8.00", "login", "message"),))
    docs = app("gamma", category="docs", renewal=date(2027, 6, 30), notice=60, true_down=True,
               tiers=(tier("read", "4.00", "view"), tier("edit", "12.00", "view", "edit")))
    us = users(30)
    seats = [seat(u) for u in us[:20]] + [seat(u, "beta", "std") for u in us[10:25]]
    seats += [seat(u, "gamma", "edit") for u in us[:12]] + [seat("svc@example.com", "gamma",
                                                                "edit")]
    seats += [seat(u, tier_name="pro") for u in us[25:30]]
    people = [person(u, "terminated", date(2026, 7, 1)) for u in us[:3]]
    acts = [act(u, days_ago=150) for u in us[3:6]]
    acts += [act(u, "gamma", features=("view",)) for u in us[6:10]]
    acts += [act(u, features=("login",)) for u in us[25:28]]
    contracts = [
        contract(seats=18), contract(tier_name="pro", seats=5, price="22.00"),
        contract("beta", "std", 20, "8.00", start=date(2026, 12, 1), end=date(2026, 12, 31)),
        contract("gamma", "read", 2, "4.00", start=date(2026, 7, 1), end=date(2027, 6, 29)),
        contract("gamma", "edit", 12, "11.00", start=date(2026, 7, 1), end=date(2027, 6, 29)),
    ]
    return build(apps=[app(), chat_b, docs], contracts=contracts, seats=seats, acts=acts,
                 people=people, no_hr={"svc@example.com"})
