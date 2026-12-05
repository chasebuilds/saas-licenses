from datetime import date
from decimal import Decimal

import pytest

from saas_licenses.loader import (
    InputError,
    load_dataset,
    parse_activity,
    parse_apps,
    parse_assignments,
    parse_contracts,
    parse_policy,
    parse_roster,
)

APPS = """
[[app]]
id = "alpha"
name = "Alpha Chat"
vendor = "Alpha Labs (fictional)"
category = "Chat"
billing_cycle = "annual"
renewal_date = 2027-04-01
notice_days = 30

[[app.tiers]]
name = "basic"
price = "10.00"
features = ["login", "message"]

[[app.tiers]]
name = "pro"
price = 25.50
features = ["login", "message", "huddles"]
"""

CONTRACTS = (
    "app,tier,seats,unit_price,start,end,auto_renew\n"
    "alpha,basic,10,9.50,2026-04-01,2027-03-31,yes\n"
)
SEATS = "app,user,tier,assigned\nalpha,A.Person@Example.com ,basic,2026-01-01\n"
ACTIVITY = (
    "app,user,last_active,actions,features\n"
    "alpha,a.person@example.com,2026-11-20,4,login;message\n"
)
ROSTER = (
    "user,department,status,termination_date,manager\n"
    "a.person@example.com,Ops,active,,\n"
    "b.person@example.com,Ops,terminated,2026-06-01,a.person@example.com\n"
)
POLICY = """
org_name = "Test Co (fictional)"
as_of = 2026-12-01
[seats]
inactive_days = 60
buffer_pct = 12.5
[savings]
annual_true_down = true
[renewals]
lookahead_days = 45
urgent_days = 7
horizon_days = 180
[downgrade]
ignore_features = ["login"]
[downgrade.ignore_by_app]
alpha = ["message"]
"""


@pytest.fixture
def apps():
    return parse_apps(APPS)


def write_dir(tmp_path, **over):
    files = {
        "apps.toml": APPS, "contracts.csv": CONTRACTS, "assignments.csv": SEATS,
        "activity.csv": ACTIVITY, "roster.csv": ROSTER, "policy.toml": POLICY,
    }
    files.update(over)
    for name, text in files.items():
        if text is not None:
            (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_parse_apps_basic(apps):
    a = apps["alpha"]
    assert a.name == "Alpha Chat"
    assert a.category == "chat"  # lower-cased
    assert a.billing == "annual"
    assert a.renewal_date == date(2027, 4, 1)
    assert a.notice_days == 30
    assert [t.name for t in a.tiers] == ["basic", "pro"]
    assert a.tier("basic").features == {"login", "message"}


def test_toml_numbers_become_decimal_not_float(apps):
    price = apps["alpha"].tier("pro").price
    assert isinstance(price, Decimal)
    assert price == Decimal("25.50")


@pytest.mark.parametrize(
    "mutation,needle",
    [
        (lambda s: s.replace('billing_cycle = "annual"', 'billing_cycle = "weekly"'),
         "billing_cycle"),
        (lambda s: s.replace('vendor = "Alpha Labs (fictional)"\n', ""), "vendor"),
        (lambda s: s.replace("renewal_date = 2027-04-01", 'renewal_date = "soon"'), "ISO date"),
        (lambda s: s.replace('price = "10.00"', 'price = "-1"'), "negative"),
        (lambda s: s.replace('name = "pro"', 'name = "basic"'), "duplicate tier"),
        (lambda s: s + s, "duplicate app id"),
        (lambda s: s.split("[[app.tiers]]")[0], "at least one"),
        (lambda s: "", "no [[app]]"),
        (lambda s: s.replace("notice_days = 30", "notice_days = -3"), ">= 0"),
        (lambda s: s + "\n[[[", "apps.toml"),
    ],
)
def test_parse_apps_errors(mutation, needle):
    with pytest.raises(InputError, match=None) as exc:
        parse_apps(mutation(APPS))
    assert needle in str(exc.value)


def test_parse_contracts(apps):
    c = parse_contracts(CONTRACTS, apps)[("alpha", "basic")]
    assert c.seats == 10
    assert c.unit_price == Decimal("9.50")
    assert c.auto_renew is True
    assert c.end == date(2027, 3, 31)


@pytest.mark.parametrize(
    "row,needle",
    [
        ("beta,basic,10,9.50,2026-04-01,2027-03-31,yes", "unknown app"),
        ("alpha,gold,10,9.50,2026-04-01,2027-03-31,yes", "no tier"),
        ("alpha,basic,-1,9.50,2026-04-01,2027-03-31,yes", ">= 0"),
        ("alpha,basic,ten,9.50,2026-04-01,2027-03-31,yes", "whole number"),
        ("alpha,basic,10,abc,2026-04-01,2027-03-31,yes", "not a money value"),
        ("alpha,basic,10,9.50,2026-04-01,2026-03-31,yes", "end is before start"),
        ("alpha,basic,10,9.50,2026-04-01,2027-03-31,maybe", "true/false"),
        ("alpha,basic,10,9.50,04/01/2026,2027-03-31,yes", "ISO date"),
    ],
)
def test_parse_contracts_errors(apps, row, needle):
    text = "app,tier,seats,unit_price,start,end,auto_renew\n" + row + "\n"
    with pytest.raises(InputError) as exc:
        parse_contracts(text, apps)
    assert needle in str(exc.value)
    assert "contracts.csv line 2" in str(exc.value)


def test_duplicate_contract_rejected(apps):
    with pytest.raises(InputError, match="duplicate contract"):
        parse_contracts(CONTRACTS + CONTRACTS.splitlines()[1] + "\n", apps)


def test_missing_column_named(apps):
    with pytest.raises(InputError, match="missing column.*auto_renew"):
        parse_contracts("app,tier,seats,unit_price,start,end\n", apps)


def test_assignment_user_normalized(apps):
    [a] = parse_assignments(SEATS, apps)
    assert a.user == "a.person@example.com"


def test_assignment_twice_rejected(apps):
    text = SEATS + "alpha,a.person@example.com,pro,2026-02-01\n"
    with pytest.raises(InputError, match="more than once"):
        parse_assignments(text, apps)


def test_blank_rows_skipped(apps):
    assert len(parse_assignments(SEATS + ",,,\n\n", apps)) == 1


def test_bom_tolerated(apps):
    assert len(parse_assignments(chr(0xFEFF) + SEATS, apps)) == 1


def test_activity_optional_columns(apps):
    text = "app,user,last_active\nalpha,a.person@example.com,2026-11-20\n"
    act = parse_activity(text, apps)[("alpha", "a.person@example.com")]
    assert act.actions is None
    assert act.features == frozenset()


def test_activity_rows_merge(apps):
    text = (
        "app,user,last_active,actions,features\n"
        "alpha,a@example.com,2026-10-01,3,login\n"
        "alpha,a@example.com,2026-11-01,4,huddles\n"
        "alpha,a@example.com,2026-09-01,,message\n"
    )
    act = parse_activity(text, apps)[("alpha", "a@example.com")]
    assert act.last_active == date(2026, 11, 1)
    assert act.actions == 7
    assert act.features == {"login", "huddles", "message"}


def test_activity_unknown_app(apps):
    with pytest.raises(InputError, match="unknown app"):
        parse_activity("app,user,last_active\nzeta,a@example.com,2026-11-01\n", apps)


def test_roster():
    r = parse_roster(ROSTER)
    assert r["b.person@example.com"].status == "terminated"
    assert r["b.person@example.com"].termination_date == date(2026, 6, 1)
    assert r["a.person@example.com"].termination_date is None


@pytest.mark.parametrize(
    "row,needle",
    [
        ("c@example.com,Ops,gone,,", "status must be"),
        ("c@example.com,Ops,terminated,,", "needs a termination_date"),
        ("a.person@example.com,Ops,active,,", "duplicate roster"),
    ],
)
def test_roster_errors(row, needle):
    with pytest.raises(InputError, match=needle):
        parse_roster(ROSTER + row + "\n")


def test_parse_policy_all_keys():
    p = parse_policy(POLICY)
    assert p.org_name == "Test Co (fictional)"
    assert p.as_of == date(2026, 12, 1)
    assert p.inactive_days == 60
    assert p.buffer_pct == Decimal("12.5")
    assert isinstance(p.buffer_pct, Decimal)
    assert p.annual_true_down is True
    assert (p.lookahead_days, p.urgent_days, p.horizon_days) == (45, 7, 180)
    assert p.ignored("alpha") == {"login", "message"}
    assert p.ignored("other") == {"login"}


def test_policy_defaults():
    p = parse_policy("")
    assert p.inactive_days == 90
    assert p.buffer_pct == Decimal("10")
    assert p.annual_true_down is False
    assert p.as_of is None


@pytest.mark.parametrize(
    "text,needle",
    [
        ("[seats]\nbuffer_pct = 150", "between 0 and 100"),
        ("[seats]\nbuffer_pct = \"ten\"", "must be a number"),
        ("[seats]\ninactive_days = 0", ">= 1"),
        ("[savings]\nannual_true_down = \"perhaps\"", "true/false"),
    ],
)
def test_policy_errors(text, needle):
    with pytest.raises(InputError, match=needle):
        parse_policy(text)


def test_load_dataset(tmp_path):
    ds = load_dataset(write_dir(tmp_path))
    assert set(ds.apps) == {"alpha"}
    assert ds.policy.inactive_days == 60
    assert ds.warnings == []


def test_load_dataset_without_policy_uses_defaults(tmp_path):
    ds = load_dataset(write_dir(tmp_path, **{"policy.toml": None}))
    assert ds.policy.inactive_days == 90


def test_load_dataset_explicit_policy_missing(tmp_path):
    d = write_dir(tmp_path)
    with pytest.raises(InputError, match="missing input file"):
        load_dataset(d, d / "nope.toml")


def test_load_dataset_missing_file(tmp_path):
    with pytest.raises(InputError, match="roster.csv"):
        load_dataset(write_dir(tmp_path, **{"roster.csv": None}))


def test_load_dataset_not_a_dir(tmp_path):
    with pytest.raises(InputError, match="not a directory"):
        load_dataset(tmp_path / "missing")


def test_load_warns_on_stray_activity_and_missing_contract(tmp_path):
    seats = SEATS + "alpha,b.person@example.com,pro,2026-01-01\n"
    activity = ACTIVITY + "alpha,nobody@example.com,2026-11-01,,\n"
    ds = load_dataset(write_dir(tmp_path, **{"assignments.csv": seats, "activity.csv": activity}))
    assert any("no matching seat" in w for w in ds.warnings)
    assert any("alpha/pro" in w and "no contract" in w for w in ds.warnings)
