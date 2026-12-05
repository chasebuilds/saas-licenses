"""Read the generic input schema: apps.toml, policy.toml and four CSV exports."""

from __future__ import annotations

import csv
import io
import tomllib
from datetime import date
from decimal import Decimal
from pathlib import Path

from saas_licenses.model import (
    BILLING_CYCLES,
    STATUSES,
    Activity,
    App,
    Assignment,
    Contract,
    Dataset,
    Person,
    Policy,
    Tier,
)
from saas_licenses.money import parse_money

FILES = {
    "apps": "apps.toml",
    "contracts": "contracts.csv",
    "assignments": "assignments.csv",
    "activity": "activity.csv",
    "roster": "roster.csv",
    "policy": "policy.toml",
}

COLUMNS = {
    "contracts": ("app", "tier", "seats", "unit_price", "start", "end", "auto_renew"),
    "assignments": ("app", "user", "tier", "assigned"),
    "activity": ("app", "user", "last_active"),
    "roster": ("user", "department", "status", "termination_date", "manager"),
}

TRUE_WORDS = {"true", "yes", "y", "1"}
FALSE_WORDS = {"false", "no", "n", "0"}


class InputError(ValueError):
    """Bad or inconsistent input; the message names the file and row."""


def norm_user(raw: str) -> str:
    return raw.strip().lower()


def parse_date(raw: object, where: str) -> date:
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise InputError(f"{where}: not an ISO date (YYYY-MM-DD): {text!r}") from exc


def parse_bool(raw: object, where: str) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in TRUE_WORDS:
        return True
    if text in FALSE_WORDS:
        return False
    raise InputError(f"{where}: expected true/false, got {raw!r}")


def parse_int(raw: object, where: str, *, minimum: int = 0) -> int:
    if isinstance(raw, bool):
        raise InputError(f"{where}: expected a whole number, got {raw!r}")
    try:
        value = int(str(raw).strip())
    except ValueError as exc:
        raise InputError(f"{where}: expected a whole number, got {raw!r}") from exc
    if value < minimum:
        raise InputError(f"{where}: must be >= {minimum}, got {value}")
    return value


def _money(raw: object, where: str) -> Decimal:
    try:
        return parse_money(raw)
    except (TypeError, ValueError) as exc:
        raise InputError(f"{where}: {exc}") from exc


def _rows(text: str, name: str) -> list[tuple[str, dict[str, str]]]:
    text = text.lstrip(chr(0xFEFF))
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in COLUMNS[name] if c not in header]
    if missing:
        raise InputError(f"{FILES[name]}: missing column(s): {', '.join(missing)}")
    reader.fieldnames = header
    out = []
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        clean = {k: (v or "").strip() for k, v in row.items() if k is not None}
        out.append((f"{FILES[name]} line {i}", clean))
    return out


def _toml(text: str, fname: str) -> dict:
    try:
        return tomllib.loads(text, parse_float=Decimal)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{fname}: {exc}") from exc


def parse_apps(text: str) -> dict[str, App]:
    data = _toml(text, FILES["apps"])
    apps: dict[str, App] = {}
    for n, raw in enumerate(data.get("app", []), start=1):
        where = f"apps.toml app #{n}"
        try:
            app_id = str(raw["id"]).strip()
            billing = str(raw["billing_cycle"]).strip().lower()
            if billing not in BILLING_CYCLES:
                raise InputError(f"{where}: billing_cycle must be monthly or annual")
            tiers = []
            for t in raw.get("tiers", []):
                tname = str(t["name"]).strip()
                if any(x.name == tname for x in tiers):
                    raise InputError(f"{where}: duplicate tier {tname!r}")
                tiers.append(
                    Tier(
                        tname,
                        _money(t["price"], f"{where} tier {tname}"),
                        frozenset(str(f).strip() for f in t.get("features", [])),
                    )
                )
            if not tiers:
                raise InputError(f"{where}: at least one [[app.tiers]] entry is required")
            true_down = raw.get("true_down")
            app = App(
                id=app_id,
                name=str(raw.get("name", app_id)),
                vendor=str(raw["vendor"]),
                category=str(raw["category"]).strip().lower(),
                billing=billing,
                renewal_date=parse_date(raw["renewal_date"], where),
                notice_days=parse_int(raw.get("notice_days", 0), f"{where} notice_days"),
                tiers=tuple(tiers),
                true_down=None if true_down is None else parse_bool(true_down, where),
            )
        except KeyError as exc:
            raise InputError(f"{where}: missing key {exc.args[0]!r}") from exc
        if not app_id:
            raise InputError(f"{where}: empty id")
        if app_id in apps:
            raise InputError(f"{where}: duplicate app id {app_id!r}")
        apps[app_id] = app
    if not apps:
        raise InputError("apps.toml: no [[app]] entries")
    return apps


def parse_policy(text: str) -> Policy:
    data = _toml(text, FILES["policy"])
    seats = data.get("seats", {})
    savings = data.get("savings", {})
    renewals = data.get("renewals", {})
    downgrade = data.get("downgrade", {})
    w = "policy.toml"
    as_of = data.get("as_of")
    buffer_pct = seats.get("buffer_pct", Decimal("10"))
    if isinstance(buffer_pct, bool) or not isinstance(buffer_pct, (int, Decimal)):
        raise InputError(f"{w}: seats.buffer_pct must be a number")
    buffer_pct = Decimal(buffer_pct)
    if buffer_pct < 0 or buffer_pct > 100:
        raise InputError(f"{w}: seats.buffer_pct must be between 0 and 100")
    return Policy(
        org_name=str(data.get("org_name", "Your organization")),
        as_of=None if as_of is None else parse_date(as_of, f"{w} as_of"),
        inactive_days=parse_int(seats.get("inactive_days", 90), f"{w} inactive_days", minimum=1),
        buffer_pct=buffer_pct,
        annual_true_down=parse_bool(savings.get("annual_true_down", False), w),
        lookahead_days=parse_int(renewals.get("lookahead_days", 90), f"{w} lookahead_days"),
        urgent_days=parse_int(renewals.get("urgent_days", 14), f"{w} urgent_days"),
        horizon_days=parse_int(renewals.get("horizon_days", 365), f"{w} horizon_days"),
        ignore_features=frozenset(str(f) for f in downgrade.get("ignore_features", [])),
        ignore_by_app={
            str(k): frozenset(str(f) for f in v)
            for k, v in downgrade.get("ignore_by_app", {}).items()
        },
    )


def parse_contracts(text: str, apps: dict[str, App]) -> dict[tuple[str, str], Contract]:
    out: dict[tuple[str, str], Contract] = {}
    for where, r in _rows(text, "contracts"):
        app, tier = r["app"], r["tier"]
        _check_app_tier(apps, app, tier, where)
        c = Contract(
            app=app,
            tier=tier,
            seats=parse_int(r["seats"], f"{where} seats"),
            unit_price=_money(r["unit_price"], f"{where} unit_price"),
            start=parse_date(r["start"], f"{where} start"),
            end=parse_date(r["end"], f"{where} end"),
            auto_renew=parse_bool(r["auto_renew"], f"{where} auto_renew"),
        )
        if c.end < c.start:
            raise InputError(f"{where}: end is before start")
        if (app, tier) in out:
            raise InputError(f"{where}: duplicate contract for {app}/{tier}")
        out[(app, tier)] = c
    return out


def parse_assignments(text: str, apps: dict[str, App]) -> list[Assignment]:
    out: list[Assignment] = []
    seen: set[tuple[str, str]] = set()
    for where, r in _rows(text, "assignments"):
        app, tier, user = r["app"], r["tier"], norm_user(r["user"])
        _check_app_tier(apps, app, tier, where)
        if not user:
            raise InputError(f"{where}: empty user")
        if (app, user) in seen:
            raise InputError(f"{where}: {user} is assigned to {app} more than once")
        seen.add((app, user))
        out.append(Assignment(app, user, tier, parse_date(r["assigned"], f"{where} assigned")))
    return out


def parse_activity(text: str, apps: dict[str, App]) -> dict[tuple[str, str], Activity]:
    """Several rows for one (app, user) merge: latest date, summed actions, union of features."""
    out: dict[tuple[str, str], Activity] = {}
    for where, r in _rows(text, "activity"):
        app, user = r["app"], norm_user(r["user"])
        if app not in apps:
            raise InputError(f"{where}: unknown app {app!r}")
        last = parse_date(r["last_active"], f"{where} last_active")
        raw_actions = r.get("actions", "")
        actions = parse_int(raw_actions, f"{where} actions") if raw_actions else None
        feats = frozenset(f.strip() for f in r.get("features", "").split(";") if f.strip())
        prev = out.get((app, user))
        if prev:
            if prev.actions is None and actions is None:
                total = None
            else:
                total = (prev.actions or 0) + (actions or 0)
            last = max(last, prev.last_active)
            feats = feats | prev.features
            actions = total
        out[(app, user)] = Activity(app, user, last, actions, feats)
    return out


def parse_roster(text: str) -> dict[str, Person]:
    out: dict[str, Person] = {}
    for where, r in _rows(text, "roster"):
        user = norm_user(r["user"])
        status = r["status"].lower()
        if status not in STATUSES:
            raise InputError(f"{where}: status must be active or terminated, got {r['status']!r}")
        term = r["termination_date"]
        term_date = parse_date(term, f"{where} termination_date") if term else None
        if status == "terminated" and term_date is None:
            raise InputError(f"{where}: terminated user needs a termination_date")
        if user in out:
            raise InputError(f"{where}: duplicate roster entry for {user}")
        out[user] = Person(user, r["department"], status, term_date, norm_user(r["manager"]))
    return out


def _check_app_tier(apps: dict[str, App], app: str, tier: str, where: str) -> None:
    if app not in apps:
        raise InputError(f"{where}: unknown app {app!r}")
    if not apps[app].has_tier(tier):
        raise InputError(f"{where}: app {app!r} has no tier {tier!r}")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise InputError(f"missing input file: {path.name}") from exc


def load_dataset(data_dir: str | Path, policy_path: str | Path | None = None) -> Dataset:
    d = Path(data_dir)
    if not d.is_dir():
        raise InputError(f"not a directory: {d.name}")
    apps = parse_apps(_read(d / FILES["apps"]))
    ppath = Path(policy_path) if policy_path else d / FILES["policy"]
    policy = parse_policy(_read(ppath)) if ppath.exists() or policy_path else Policy()
    ds = Dataset(
        apps=apps,
        contracts=parse_contracts(_read(d / FILES["contracts"]), apps),
        assignments=parse_assignments(_read(d / FILES["assignments"]), apps),
        activity=parse_activity(_read(d / FILES["activity"]), apps),
        roster=parse_roster(_read(d / FILES["roster"])),
        policy=policy,
    )
    assigned = {(a.app, a.user) for a in ds.assignments}
    stray = sorted(k for k in ds.activity if k not in assigned)
    if stray:
        ds.warnings.append(f"{len(stray)} activity row(s) have no matching seat assignment")
    keys = {(a.app, a.tier) for a in ds.assignments}
    for app, tier in sorted(keys - set(ds.contracts)):
        ds.warnings.append(f"{app}/{tier}: seats assigned but no contract; list price used")
    return ds
