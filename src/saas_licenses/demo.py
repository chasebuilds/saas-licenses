"""Deterministic synthetic demo: Example Co (fictional), 250 users, 12 made-up apps.

Every app and vendor name here is invented. Prices are invented. Nothing describes a
real product or contract.
"""

from __future__ import annotations

import csv
import io
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ORG = "Example Co (fictional)"
AS_OF = date(2026, 12, 1)
SEED = 20261201
USER_COUNT = 250

FIRST = (
    "alex ari bea cal dana eli fay gus hana ian jo kai lee max nia oz pat quinn "
    "rae sam tess uma val wes xan yara zed bo cy"
).split()
LAST = (
    "ash birch cedar dale elm fern glen heath iris juniper kestrel larch moss north oak "
    "pine quarry reed sage thorn vale willow yew brook cliff dune field grove marsh ridge"
).split()
DEPARTMENTS = (
    "Engineering", "Sales", "Support", "Marketing", "Finance", "Operations", "People", "Design",
)
DEPT_WEIGHTS = (70, 45, 35, 25, 20, 25, 12, 18)

# id, name, category, billing, renewal, notice days, auto renew, true_down, tiers
# tiers: (name, monthly price, features); features are cumulative.
APPS = (
    ("zorblax-chat", "Zorblax Chat", "chat", "annual", date(2027, 1, 15), 60, True, None,
     (("basic", "6.00", ("login", "message", "channels")),
      ("pro", "11.50", ("login", "message", "channels", "huddles", "guests")))),
    ("quindle-talk", "Quindle Talk", "chat", "monthly", date(2027, 1, 1), 30, True, None,
     (("standard", "8.25", ("login", "message", "channels", "huddles")),)),
    ("flumox-docs", "Flumox Docs", "docs", "annual", date(2027, 2, 28), 45, True, None,
     (("reader", "4.00", ("login", "view", "comment")),
      ("editor", "12.00", ("login", "view", "comment", "edit", "share")),
      ("admin", "19.00", ("login", "view", "comment", "edit", "share", "audit")))),
    ("snorvik-notes", "Snorvik Notes", "docs", "annual", date(2027, 6, 30), 30, False, None,
     (("team", "7.50", ("login", "view", "comment", "edit")),)),
    ("plimbo-tasks", "Plimbo Tasks", "tasks", "annual", date(2027, 1, 31), 30, True, None,
     (("member", "9.00", ("login", "view", "tasks")),
      ("planner", "16.00", ("login", "view", "tasks", "timelines", "reports")))),
    ("wexabble-boards", "Wexabble Boards", "tasks", "monthly", date(2027, 1, 1), 0, False, None,
     (("board", "5.50", ("login", "view", "tasks")),)),
    ("trundlo-draw", "Trundlo Draw", "design", "annual", date(2027, 9, 30), 60, True, None,
     (("viewer", "0.00", ("login", "view", "comment")),
      ("designer", "24.00", ("login", "view", "comment", "draw", "prototype")))),
    ("kazzoo-crm", "Kazzoo CRM", "crm", "annual", date(2027, 3, 15), 90, True, None,
     (("seller", "35.00", ("login", "view", "deals", "contacts")),
      ("manager", "62.00", ("login", "view", "deals", "contacts", "forecasts", "export")))),
    ("mibblet-meet", "Mibblet Meet", "video", "annual", date(2027, 4, 30), 30, True, None,
     (("host", "10.00", ("login", "meet", "record")),)),
    ("vorpix-video", "Vorpix Video", "video", "monthly", date(2027, 1, 1), 0, True, None,
     (("host", "13.75", ("login", "meet", "record", "webinar")),)),
    ("glunko-people", "Glunko People", "hr", "annual", date(2027, 8, 31), 60, False, None,
     (("employee", "3.00", ("login", "view", "requests")),
      ("hr-admin", "21.00", ("login", "view", "requests", "payroll", "reports")))),
    ("yabbit-expenses", "Yabbit Expenses", "finance", "annual", date(2027, 5, 31), 30, True,
     True,
     (("submitter", "5.00", ("login", "submit")),
      ("approver", "14.50", ("login", "submit", "approve", "reports")))),
)

# Probability a user in a department gets each app, and the share placed on the top tier.
ALL_DEPTS = {d: 1.0 for d in DEPARTMENTS}
REACH = {
    "zorblax-chat": ALL_DEPTS,
    "quindle-talk": {"Sales": 0.5, "Support": 0.6, "Marketing": 0.4, "Engineering": 0.15},
    "flumox-docs": ALL_DEPTS,
    "snorvik-notes": {"Engineering": 0.45, "Design": 0.5, "Marketing": 0.35},
    "plimbo-tasks": {"Engineering": 0.8, "Design": 0.7, "Marketing": 0.6, "Operations": 0.5},
    "wexabble-boards": {"Engineering": 0.3, "Marketing": 0.4, "Operations": 0.4, "Support": 0.3},
    "trundlo-draw": {"Design": 1.0, "Marketing": 0.5, "Engineering": 0.2},
    "kazzoo-crm": {"Sales": 1.0, "Support": 0.3, "Finance": 0.2},
    "mibblet-meet": {"Sales": 0.6, "Support": 0.4, "People": 0.5, "Marketing": 0.3},
    "vorpix-video": {"Marketing": 0.5, "Sales": 0.3, "People": 0.3},
    "glunko-people": ALL_DEPTS,
    "yabbit-expenses": {"Sales": 0.8, "Finance": 1.0, "Operations": 0.6, "Engineering": 0.3},
}
TOP_SHARE = {"zorblax-chat": 0.45, "flumox-docs": 0.55, "plimbo-tasks": 0.5,
             "trundlo-draw": 0.6, "kazzoo-crm": 0.3, "glunko-people": 0.05,
             "yabbit-expenses": 0.3}
ORPHANS = ("svc-build@example.com", "contractor.09@example.com", "temp.events@example.com",
           "svc-reports@example.com", "intern.2025@example.com")


def _money(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _csv(header: tuple[str, ...], rows: list[tuple]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def _apps_toml() -> str:
    out = [
        "# Apps catalog for Example Co (fictional). Every name and price is invented.",
        "# price = list price per seat per month (annual plans are billed 12 x price).",
        "",
    ]
    for app_id, name, cat, billing, renewal, notice, _auto, true_down, tiers in APPS:
        vendor = f"{name.split()[0]} Labs (fictional)"
        out += [
            "[[app]]",
            f'id = "{app_id}"',
            f'name = "{name}"',
            f'vendor = "{vendor}"',
            f'category = "{cat}"',
            f'billing_cycle = "{billing}"',
            f"renewal_date = {renewal.isoformat()}",
            f"notice_days = {notice}",
        ]
        if true_down is not None:
            out.append(f"true_down = {'true' if true_down else 'false'}")
        out.append("")
        for tname, price, feats in tiers:
            flist = ", ".join(f'"{f}"' for f in feats)
            out += ["[[app.tiers]]", f'name = "{tname}"', f'price = "{price}"',
                    f"features = [{flist}]", ""]
    return "\n".join(out)


POLICY_TOML = """# Policy for the Example Co (fictional) demo.
org_name = "Example Co (fictional)"
as_of = 2026-12-01            # omit to use today's date

[seats]
inactive_days = 90            # last activity this many days ago or more = inactive
buffer_pct = 10               # keep ceil(purchased x 10%) spare seats per contract

[savings]
annual_true_down = false      # annual contracts: savings start at renewal unless true-down

[renewals]
lookahead_days = 90           # flag auto-renewals whose notice deadline is this close
urgent_days = 14              # deadline this close = high severity
horizon_days = 365            # renewal calendar window

[downgrade]
# Features that never justify a higher tier on their own.
ignore_features = ["login", "view"]

[downgrade.ignore_by_app]
"kazzoo-crm" = ["export"]
"""


def generate(seed: int = SEED) -> dict[str, str]:
    """Return {filename: text} for the six input files."""
    rng = random.Random(seed)
    names = [f"{f}.{last}" for f in FIRST for last in LAST]
    rng.shuffle(names)
    names = sorted(names[:USER_COUNT])
    people = []
    for n in names:
        dept = rng.choices(DEPARTMENTS, weights=DEPT_WEIGHTS)[0]
        people.append([f"{n}@example.com", dept, "active", "", ""])
    leads = {}
    for p in people:
        leads.setdefault(p[1], p[0])
    for p in people:
        p[4] = leads[p[1]] if leads[p[1]] != p[0] else ""
    terminated = rng.sample(range(USER_COUNT), 16)
    for i in sorted(terminated):
        if people[i][0] in leads.values():
            continue
        people[i][2] = "terminated"
        people[i][3] = (AS_OF - timedelta(days=rng.randint(5, 330))).isoformat()

    app_tiers = {a[0]: a[8] for a in APPS}
    assignments: list[tuple] = []
    activity: list[tuple] = []
    for email, dept, _status, term, _mgr in people:
        for app in APPS:
            app_id = app[0]
            if rng.random() >= REACH[app_id].get(dept, 0.0):
                continue
            tiers = app_tiers[app_id]
            tier = tiers[-1] if len(tiers) > 1 and rng.random() < TOP_SHARE.get(app_id, 0) \
                else tiers[0]
            end = date.fromisoformat(term) if term else AS_OF
            assigned = end - timedelta(days=rng.randint(30, 700))
            assignments.append((app_id, email, tier[0], assigned.isoformat()))
            roll = rng.random()
            if term:
                last = date.fromisoformat(term) - timedelta(days=rng.randint(0, 20))
            elif roll < 0.03:
                continue  # never used
            elif roll < 0.09:
                last = AS_OF - timedelta(days=rng.randint(90, 300))
            else:
                last = AS_OF - timedelta(days=rng.randint(0, 60))
            last = max(last, assigned)
            feats = list(tier[2])
            if len(tiers) > 1 and tier is tiers[-1] and rng.random() < 0.3:
                feats = list(tiers[0][2])  # top tier but only uses base features
            if rng.random() < 0.3:
                feats.remove(rng.choice([f for f in feats if f in tiers[0][2]]))
            used = sorted(feats)
            activity.append((app_id, email, last.isoformat(), rng.randint(1, 400),
                             ";".join(used)))
    for i, email in enumerate(ORPHANS):
        for app_id in ("zorblax-chat", "flumox-docs", "plimbo-tasks", "kazzoo-crm")[: 1 + i % 3]:
            tier = app_tiers[app_id][0][0]
            assignments.append((app_id, email, tier, "2026-03-02"))
            activity.append((app_id, email, (AS_OF - timedelta(days=10 + i)).isoformat(), 5,
                             "login"))

    counts: dict[tuple[str, str], int] = {}
    for a in assignments:
        counts[(a[0], a[2])] = counts.get((a[0], a[2]), 0) + 1
    contracts = []
    for app in APPS:
        app_id, _n, _c, billing, renewal, _notice, auto, _td, tiers = app
        if billing == "annual":
            start, end = renewal.replace(year=renewal.year - 1), renewal - timedelta(days=1)
        else:
            start, end = date(2026, 1, 1), renewal - timedelta(days=1)
        for tname, price, _f in tiers:
            n = counts.get((app_id, tname), 0)
            if app_id == "plimbo-tasks" and tname == "planner":
                seats = max(0, n - 4)  # over-assigned on purpose
            else:
                seats = n + rng.choice((0, 1, 2, 3, 5, 8, 12))
            discount = Decimal(rng.choice(("1.00", "0.95", "0.90", "0.85")))
            unit = _money(Decimal(price) * discount)
            contracts.append((app_id, tname, seats, f"{unit:.2f}", start.isoformat(),
                              end.isoformat(), "true" if auto else "false"))

    assignments.sort(key=lambda r: (r[0], r[1]))
    activity.sort(key=lambda r: (r[0], r[1]))
    return {
        "apps.toml": _apps_toml(),
        "policy.toml": POLICY_TOML,
        "contracts.csv": _csv(("app", "tier", "seats", "unit_price", "start", "end",
                               "auto_renew"), contracts),
        "assignments.csv": _csv(("app", "user", "tier", "assigned"), assignments),
        "activity.csv": _csv(("app", "user", "last_active", "actions", "features"), activity),
        "roster.csv": _csv(("user", "department", "status", "termination_date", "manager"),
                           [tuple(p) for p in people]),
    }


def write_demo(out_dir: Path, seed: int = SEED) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in generate(seed).items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        written.append(p)
    return written
