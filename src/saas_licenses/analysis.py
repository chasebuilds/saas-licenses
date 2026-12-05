"""Findings and savings math.

Each seat assignment lands in at most one seat-level bucket, checked in this order:
terminated (LIC001) > no HR record (LIC009) > inactive (LIC002) > tier downgrade (LIC005).
Seats left over ("kept") are the only ones considered for duplicate-tool overlap (LIC006).
So no seat is counted twice. When a contract is over-assigned, reclaimed seats first
offset the overage and save nothing, because the purchased seat count does not drop.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from saas_licenses.model import App, Assignment, Dataset
from saas_licenses.money import (
    ZERO,
    annualize,
    cents,
    days_inclusive,
    fmt,
    prorate_annual,
)

RULES: dict[str, tuple[str, str]] = {
    "LIC001": ("Seat assigned to terminated user", "high"),
    "LIC002": ("Inactive seat", "medium"),
    "LIC003": ("Purchased seats not assigned", "medium"),
    "LIC004": ("More seats assigned than purchased", "high"),
    "LIC005": ("Tier higher than feature use needs", "low"),
    "LIC006": ("Duplicate tools in one category", "medium"),
    "LIC007": ("Renewal inside notice period", "high"),
    "LIC008": ("Auto-renewal coming up", "medium"),
    "LIC009": ("Account with no HR record", "high"),
}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
RECLAIM_ORDER = ("LIC001", "LIC009", "LIC002", "LIC006")


@dataclass
class Finding:
    rule: str
    app: str
    tier: str | None
    user: str | None
    seats: int
    monthly_savings: Decimal
    annual_savings: Decimal
    term_savings: Decimal
    realizable_from: date | None
    exposure_monthly: Decimal
    formula: str
    detail: str
    severity: str = ""
    id: str = ""
    data: dict = field(default_factory=dict)

    @property
    def title(self) -> str:
        return RULES[self.rule][0]


@dataclass
class Savings:
    monthly: Decimal
    annual: Decimal
    term: Decimal
    realizable_from: date
    note: str


@dataclass
class Renewal:
    app: str
    name: str
    vendor: str
    billing: str
    renewal_date: date
    notice_days: int
    deadline: date
    days_to_deadline: int
    days_to_renewal: int
    auto_renew: bool
    annual_value: Decimal
    status: str  # "notice passed", "act now", "upcoming"


@dataclass
class AppUsage:
    app: str
    name: str
    category: str
    purchased: int
    assigned: int
    in_use: int
    reclaim: int
    monthly_spend: Decimal


@dataclass
class Analysis:
    as_of: date
    org: str
    findings: list[Finding]
    usage: list[AppUsage]
    renewals: list[Renewal]
    warnings: list[str]
    totals: dict


def notice_deadline(renewal_date: date, notice_days: int) -> date:
    """Last day to give notice: renewal date minus the notice period in days."""
    return renewal_date - timedelta(days=notice_days)


def term_end(ds: Dataset, app: App, tier: str) -> date:
    c = ds.contract(app.id, tier)
    return c.end if c else app.renewal_date - timedelta(days=1)


def savings_for(ds: Dataset, app: App, tier: str, monthly: Decimal, as_of: date) -> Savings:
    """Monthly and annualized savings plus what is realizable before the term ends.

    Monthly billing or a vendor that allows true-down: annual x days left in term / 365,
    days counted inclusively from as_of to the term end. Annual billing without
    true-down: 0 before the term ends; savings start at the renewal date.
    """
    monthly = cents(monthly)
    annual = annualize(monthly)
    end = term_end(ds, app, tier)
    if app.billing == "monthly" or ds.policy.true_down(app):
        days = days_inclusive(as_of, end)
        term = prorate_annual(annual, days)
        why = "monthly billing" if app.billing == "monthly" else "true-down allowed"
        note = f"{why}: {fmt(annual)}/yr x {days}/365 days to {end} = {fmt(term)}"
        return Savings(monthly, annual, term, as_of, note)
    note = f"annual contract, no true-down: realized at renewal {app.renewal_date}"
    return Savings(monthly, annual, ZERO, app.renewal_date, note)


def _days_since_active(ds: Dataset, a: Assignment, as_of: date) -> int | None:
    act = ds.activity.get((a.app, a.user))
    return None if act is None else (as_of - act.last_active).days


def is_inactive(ds: Dataset, a: Assignment, as_of: date) -> bool:
    """Inactive when the last activity is threshold days ago or more (boundary counts).

    No activity at all counts only once the seat has been assigned for the threshold,
    so brand-new seats get a grace period.
    """
    limit = ds.policy.inactive_days
    days = _days_since_active(ds, a, as_of)
    if days is None:
        return (as_of - a.assigned).days >= limit
    return days >= limit


def downgrade_target(ds: Dataset, a: Assignment) -> str | None:
    """Cheapest tier whose features cover the features this user actually used."""
    act = ds.activity.get((a.app, a.user))
    if act is None or not act.features:
        return None
    app = ds.apps[a.app]
    used = act.features - ds.policy.ignored(a.app)
    current = ds.unit_price(a.app, a.tier)
    fits = [t for t in app.tiers if used <= t.features]
    if not fits:
        return None
    order = {t.name: i for i, t in enumerate(app.tiers)}
    best = min(fits, key=lambda t: (ds.unit_price(a.app, t.name), order[t.name]))
    if best.name == a.tier or ds.unit_price(a.app, best.name) >= current:
        return None
    return best.name


def classify(ds: Dataset, as_of: date) -> dict[tuple[str, str], str]:
    """Map (app, user) to LIC001 / LIC009 / LIC002 / LIC005 / 'kept'."""
    out: dict[tuple[str, str], str] = {}
    for a in ds.assignments:
        person = ds.roster.get(a.user)
        if person and person.status == "terminated" and person.termination_date <= as_of:
            out[(a.app, a.user)] = "LIC001"
        elif person is None:
            out[(a.app, a.user)] = "LIC009"
        elif is_inactive(ds, a, as_of):
            out[(a.app, a.user)] = "LIC002"
        elif downgrade_target(ds, a):
            out[(a.app, a.user)] = "LIC005"
        else:
            out[(a.app, a.user)] = "kept"
    return out


def _overlap_drops(ds: Dataset, status: dict) -> dict[str, list[tuple[Assignment, str]]]:
    """Per category: for users with kept seats in 2+ apps, keep the cheapest, drop the rest.

    Returns category -> list of (dropped assignment, kept app id).
    """
    by_app: dict[str, list[Assignment]] = defaultdict(list)
    for a in ds.assignments:
        if status[(a.app, a.user)] == "kept":
            by_app[a.app].append(a)
    cats: dict[str, list[str]] = defaultdict(list)
    for app in sorted(ds.apps.values(), key=lambda x: x.id):
        cats[app.category].append(app.id)
    drops: dict[str, list[tuple[Assignment, str]]] = {}
    for cat, app_ids in sorted(cats.items()):
        if len(app_ids) < 2:
            continue
        per_user: dict[str, list[Assignment]] = defaultdict(list)
        for app_id in app_ids:
            for a in by_app.get(app_id, []):
                per_user[a.user].append(a)
        dropped = []
        for user in sorted(per_user):
            seats = per_user[user]
            if len(seats) < 2:
                continue
            seats.sort(key=lambda s: (ds.unit_price(s.app, s.tier), s.app))
            dropped += [(s, seats[0].app) for s in seats[1:]]
        if dropped:
            drops[cat] = dropped
    return drops


def analyze(ds: Dataset, as_of: date) -> Analysis:
    pol = ds.policy
    status = classify(ds, as_of)
    drops = _overlap_drops(ds, status)
    assigned_count: dict[tuple[str, str], int] = defaultdict(int)
    for a in ds.assignments:
        assigned_count[(a.app, a.tier)] += 1

    # Reclaim pool per contract: terminated, orphan, inactive, then duplicate drops.
    pool: dict[tuple[str, str], list[tuple[str, Assignment]]] = defaultdict(list)
    for a in sorted(ds.assignments, key=lambda x: (x.app, x.tier, x.user)):
        rule = status[(a.app, a.user)]
        if rule in ("LIC001", "LIC009", "LIC002"):
            pool[(a.app, a.tier)].append((rule, a))
    for cat in drops:
        for a, _kept in drops[cat]:
            pool[(a.app, a.tier)].append(("LIC006", a))
    offsets: set[tuple[str, str]] = set()  # (app, user) seats that only offset overage
    over_by_key: dict[tuple[str, str], int] = {}
    for key, items in pool.items():
        c = ds.contract(*key)
        over = max(0, assigned_count[key] - (c.seats if c else 0))
        over_by_key[key] = over
        items.sort(key=lambda it: (RECLAIM_ORDER.index(it[0]), it[1].user))
        for _rule, a in items[:over]:
            offsets.add((a.app, a.user))

    findings: list[Finding] = []

    def seat_saving(a: Assignment) -> tuple[Savings, str]:
        app = ds.apps[a.app]
        price = ds.unit_price(a.app, a.tier)
        if (a.app, a.user) in offsets:
            s = Savings(ZERO, ZERO, ZERO, as_of, "")
            return s, f"offsets 1 over-assigned seat in {a.app}/{a.tier}: $0.00 saved"
        s = savings_for(ds, app, a.tier, price, as_of)
        f = f"1 seat x {fmt(price)}/seat/mo = {fmt(s.monthly)}/mo; x 12 = {fmt(s.annual)}/yr"
        return s, f"{f}; {s.note}"

    for a in sorted(ds.assignments, key=lambda x: (x.app, x.tier, x.user)):
        rule = status[(a.app, a.user)]
        if rule == "kept":
            continue
        app = ds.apps[a.app]
        price = ds.unit_price(a.app, a.tier)
        data: dict = {"unit_price": price}
        if rule == "LIC005":
            target = downgrade_target(ds, a)
            new_price = ds.unit_price(a.app, target)
            diff = price - new_price
            s = savings_for(ds, app, a.tier, diff, as_of)
            used = sorted(ds.activity[(a.app, a.user)].features - pol.ignored(a.app))
            formula = (
                f"({fmt(price)} - {fmt(new_price)})/seat/mo x 1 seat = {fmt(s.monthly)}/mo; "
                f"x 12 = {fmt(s.annual)}/yr; {s.note}"
            )
            detail = (
                f"{a.tier} -> {target}; features used: {', '.join(used) or 'none counted'}"
            )
            data.update(target_tier=target, target_price=new_price, features_used=used)
            findings.append(
                Finding(rule, a.app, a.tier, a.user, 1, s.monthly, s.annual, s.term,
                        s.realizable_from, ZERO, formula, detail, data=data)
            )
            continue
        s, formula = seat_saving(a)
        if rule == "LIC001":
            person = ds.roster[a.user]
            start = max(person.termination_date, a.assigned)
            days = (as_of - start).days
            cost = prorate_annual(price * 12, days)
            detail = (
                f"terminated {person.termination_date} ({days} days ago); "
                f"cost since: {fmt(price * 12)}/yr x {days}/365 = {fmt(cost)}"
            )
            data.update(termination_date=person.termination_date,
                        days_since_termination=days, cost_since=cost)
        elif rule == "LIC009":
            detail = "no HR record for this account; confirm owner before removing"
        else:
            d = _days_since_active(ds, a, as_of)
            if d is None:
                age = (as_of - a.assigned).days
                detail = f"no activity since assigned {a.assigned} ({age} days)"
            else:
                detail = f"last active {as_of - timedelta(days=d)} ({d} days ago)"
            data.update(days_inactive=d)
        if (a.app, a.user) in offsets:
            data["offsets_overage"] = True
        findings.append(
            Finding(rule, a.app, a.tier, a.user, 1, s.monthly, s.annual, s.term,
                    s.realizable_from, ZERO, formula, detail, data=data)
        )

    # LIC006: one finding per category with duplicate tools.
    for cat, dropped in drops.items():
        monthly = annual = term = ZERO
        parts: dict[tuple[str, str], list] = defaultdict(lambda: [0, ZERO])
        seats = []
        latest = as_of
        for a, kept in dropped:
            s, _ = seat_saving(a)
            monthly += s.monthly
            annual += s.annual
            term += s.term
            if s.monthly:
                latest = max(latest, s.realizable_from)
                parts[(a.app, a.tier)][0] += 1
                parts[(a.app, a.tier)][1] = ds.unit_price(a.app, a.tier)
            seats.append({"app": a.app, "tier": a.tier, "user": a.user, "keep": kept,
                          "monthly": s.monthly, "realizable_from": s.realizable_from,
                          "offsets_overage": (a.app, a.user) in offsets})
        apps_in_cat = sorted({a.app for a, _ in dropped} | {k for _, k in dropped})
        expr = " + ".join(
            f"{n} x {fmt(p)} ({app}/{tier})" for (app, tier), (n, p) in sorted(parts.items())
        )
        formula = f"{expr or '0 seats'} = {fmt(monthly)}/mo; x 12 = {fmt(annual)}/yr"
        offset_n = sum(1 for s in seats if s["offsets_overage"])
        detail = (
            f"{len(seats)} user(s) hold seats in more than one {cat} tool "
            f"({', '.join(apps_in_cat)}); keep the cheaper seat"
            + (f"; {offset_n} drop(s) only offset over-assignment" if offset_n else "")
        )
        findings.append(
            Finding("LIC006", "+".join(apps_in_cat), None, None, len(seats), monthly, annual,
                    term, latest, ZERO, formula, detail,
                    data={"category": cat, "seats": seats})
        )

    # LIC003 and LIC004 per contract.
    for key in sorted(set(ds.contracts) | set(assigned_count)):
        app = ds.apps[key[0]]
        c = ds.contract(*key)
        purchased = c.seats if c else 0
        n = assigned_count.get(key, 0)
        price = ds.unit_price(*key)
        if n > purchased:
            over = n - purchased
            covered = min(over, len(pool.get(key, [])))
            exposure = cents(price * over)
            findings.append(
                Finding("LIC004", key[0], key[1], None, over, ZERO, ZERO, ZERO, None, exposure,
                        f"({n} assigned - {purchased} purchased) = {over} x {fmt(price)} "
                        f"= {fmt(exposure)}/mo true-up exposure",
                        f"{over} seat(s) over; {covered} offset by reclaim findings",
                        data={"assigned": n, "purchased": purchased, "offset_by_reclaim": covered})
            )
        elif purchased > n:
            unassigned = purchased - n
            buffer = math.ceil(Decimal(purchased) * pol.buffer_pct / 100)
            reducible = unassigned - buffer
            if reducible <= 0:
                continue
            s = savings_for(ds, app, key[1], price * reducible, as_of)
            formula = (
                f"({purchased} purchased - {n} assigned - {buffer} buffer) = {reducible} seats "
                f"x {fmt(price)}/seat/mo = {fmt(s.monthly)}/mo; x 12 = {fmt(s.annual)}/yr; "
                f"{s.note}"
            )
            findings.append(
                Finding("LIC003", key[0], key[1], None, reducible, s.monthly, s.annual, s.term,
                        s.realizable_from, ZERO, formula,
                        f"{unassigned} unassigned, keeping {buffer} as a "
                        f"{pol.buffer_pct.normalize():f}% buffer",
                        data={"purchased": purchased, "assigned": n, "buffer": buffer,
                              "unit_price": price})
            )

    renewals = build_renewals(ds, as_of)
    for r in build_renewals(ds, as_of, horizon=max(pol.horizon_days, 3660)):
        if r.deadline < as_of < r.renewal_date:
            findings.append(
                Finding("LIC007", r.app, None, None, 0, ZERO, ZERO, ZERO, None, ZERO,
                        f"{r.renewal_date} - {r.notice_days} days = notice deadline {r.deadline}",
                        f"notice deadline {r.deadline} passed {-r.days_to_deadline} day(s) ago; "
                        f"renews {r.renewal_date}"
                        + (" automatically" if r.auto_renew else "")
                        + f" ({fmt(r.annual_value)}/yr)",
                        data={"deadline": r.deadline, "renewal_date": r.renewal_date,
                              "annual_value": r.annual_value})
            )
        elif r.auto_renew and 0 <= r.days_to_deadline <= pol.lookahead_days:
            sev = "high" if r.days_to_deadline <= pol.urgent_days else "medium"
            findings.append(
                Finding("LIC008", r.app, None, None, 0, ZERO, ZERO, ZERO, None, ZERO,
                        f"{r.renewal_date} - {r.notice_days} days = notice deadline {r.deadline}",
                        f"auto-renews {r.renewal_date}; give notice by {r.deadline} "
                        f"({r.days_to_deadline} day(s) left, {fmt(r.annual_value)}/yr)",
                        severity=sev,
                        data={"deadline": r.deadline, "renewal_date": r.renewal_date,
                              "annual_value": r.annual_value})
            )

    for f in findings:
        f.severity = f.severity or RULES[f.rule][1]
    findings.sort(key=lambda f: (f.rule, f.app, f.tier or "", f.user or ""))
    counters: dict[str, int] = defaultdict(int)
    for f in findings:
        counters[f.rule] += 1
        f.id = f"{f.rule}-{counters[f.rule]:03d}"

    usage = build_usage(ds, status, offsets)
    totals = {
        "monthly_savings": sum((f.monthly_savings for f in findings), ZERO),
        "annual_savings": sum((f.annual_savings for f in findings), ZERO),
        "term_savings": sum((f.term_savings for f in findings), ZERO),
        "exposure_monthly": sum((f.exposure_monthly for f in findings), ZERO),
        "monthly_spend": sum((u.monthly_spend for u in usage), ZERO),
        "seats_purchased": sum(u.purchased for u in usage),
        "seats_assigned": sum(u.assigned for u in usage),
        "seats_in_use": sum(u.in_use for u in usage),
        "findings": len(findings),
        "by_rule": {
            rule: {
                "count": sum(1 for f in findings if f.rule == rule),
                "monthly_savings": sum(
                    (f.monthly_savings for f in findings if f.rule == rule), ZERO),
                "annual_savings": sum(
                    (f.annual_savings for f in findings if f.rule == rule), ZERO),
            }
            for rule in RULES
        },
    }
    return Analysis(as_of, pol.org_name, findings, usage, renewals, list(ds.warnings), totals)


def build_usage(ds: Dataset, status: dict, offsets: set) -> list[AppUsage]:
    out = []
    for app in sorted(ds.apps.values(), key=lambda x: x.id):
        contracts = [c for (a, _), c in ds.contracts.items() if a == app.id]
        seats = [a for a in ds.assignments if a.app == app.id]
        reclaim = sum(
            1 for a in seats
            if status[(a.app, a.user)] in ("LIC001", "LIC009", "LIC002")
            and (a.app, a.user) not in offsets
        )
        in_use = sum(1 for a in seats if status[(a.app, a.user)] in ("kept", "LIC005"))
        spend = cents(sum((c.unit_price * c.seats for c in contracts), ZERO))
        out.append(AppUsage(app.id, app.name, app.category,
                            sum(c.seats for c in contracts), len(seats), in_use, reclaim, spend))
    return out


def build_renewals(ds: Dataset, as_of: date, horizon: int | None = None) -> list[Renewal]:
    """Apps renewing between as_of (inclusive) and as_of + horizon days (inclusive)."""
    horizon = ds.policy.horizon_days if horizon is None else horizon
    last = as_of + timedelta(days=horizon)
    out = []
    for app in ds.apps.values():
        if not as_of <= app.renewal_date <= last:
            continue
        contracts = [c for (a, _), c in ds.contracts.items() if a == app.id]
        deadline = notice_deadline(app.renewal_date, app.notice_days)
        to_deadline = (deadline - as_of).days
        if to_deadline < 0:
            state = "notice passed"
        elif to_deadline <= ds.policy.urgent_days:
            state = "act now"
        else:
            state = "upcoming"
        out.append(Renewal(
            app.id, app.name, app.vendor, app.billing, app.renewal_date, app.notice_days,
            deadline, to_deadline, (app.renewal_date - as_of).days,
            any(c.auto_renew for c in contracts),
            cents(sum((c.unit_price * c.seats * 12 for c in contracts), ZERO)), state,
        ))
    out.sort(key=lambda r: (r.deadline, r.app))
    return out


def reclaim_rows(an: Analysis) -> list[dict]:
    """Seats to remove: terminated, no HR record, inactive, duplicate drops."""
    rows = []
    for f in an.findings:
        if f.rule in ("LIC001", "LIC009", "LIC002"):
            rows.append({"finding_id": f.id, "rule": f.rule, "app": f.app, "tier": f.tier,
                         "user": f.user, "monthly_savings": f.monthly_savings,
                         "realizable_from": f.realizable_from,
                         "note": "offsets over-assignment" if f.data.get("offsets_overage")
                         else ""})
        elif f.rule == "LIC006":
            for s in f.data["seats"]:
                rows.append({"finding_id": f.id, "rule": f.rule, "app": s["app"],
                             "tier": s["tier"], "user": s["user"], "monthly_savings": s["monthly"],
                             "realizable_from": s["realizable_from"],
                             "note": f"keep {s['keep']}"
                             + ("; offsets over-assignment" if s["offsets_overage"] else "")})
    rows.sort(key=lambda r: (r["app"], r["tier"], r["user"], r["rule"]))
    return rows
