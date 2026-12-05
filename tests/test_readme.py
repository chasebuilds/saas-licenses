"""README claims are backed by real output: hand-worked numbers, sample block, links."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from saas_licenses.analysis import analyze, build_renewals, notice_deadline
from saas_licenses.loader import load_dataset
from saas_licenses.reports import to_text

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
D = Decimal

ALLOWED_URLS = {"https://www.rfc-editor.org/rfc/rfc5545"}
ALLOWED_PREFIXES = ("https://github.com/chasebuilds/",)


@pytest.fixture(scope="module")
def demo():
    ds = load_dataset(ROOT / "examples" / "demo")
    return ds, analyze(ds, ds.policy.as_of)


def find(an, fid):
    [f] = [f for f in an.findings if f.id == fid]
    return f


def test_first_line():
    assert README.splitlines()[0] == "# saas-licenses"


@pytest.mark.parametrize("heading", ["## Quickstart", "## Input schema", "## Policy file",
                                     "## Findings", "## Hand-worked examples",
                                     "## Sample output", "## Honest limits", "## License"])
def test_sections_present(heading):
    assert f"\n{heading}\n" in README


def test_hand_check_terminated_seat(demo):
    _ds, an = demo
    f = find(an, "LIC001-001")
    assert (f.app, f.tier, f.user) == ("flumox-docs", "admin", "ari.sage@example.com")
    assert f.monthly_savings == D("19.00")
    assert f.annual_savings == D("228.00")
    assert f.data["termination_date"] == date(2026, 5, 14)
    assert f.data["days_since_termination"] == 201
    assert f.data["cost_since"] == D("125.56")
    assert D("228.00") * 201 / 365 > D("125.555")  # the half-up step shown in the README
    assert f.realizable_from == date(2027, 2, 28)
    for s in ("$19.00/mo", "$228.00/yr", "201 days", "$125.56", "LIC001-001"):
        assert s in README


def test_hand_check_downgrade(demo):
    _ds, an = demo
    f = find(an, "LIC005-001")
    assert (f.app, f.tier, f.user) == ("flumox-docs", "admin", "alex.fern@example.com")
    assert f.data["target_tier"] == "reader"
    assert f.data["target_price"] == D("4.00")
    assert f.monthly_savings == D("15.00") == D("19.00") - D("4.00")
    assert f.annual_savings == D("180.00")
    for s in ("LIC005-001", "$15.00/mo", "$180.00/yr", "alex.fern@example.com"):
        assert s in README


def test_hand_check_notice_deadline(demo):
    ds, an = demo
    app = ds.apps["kazzoo-crm"]
    assert (app.renewal_date, app.notice_days) == (date(2027, 3, 15), 90)
    assert notice_deadline(app.renewal_date, app.notice_days) == date(2026, 12, 15)
    assert 16 + 31 + 28 + 15 == 90
    [r] = [r for r in build_renewals(ds, an.as_of) if r.app == "kazzoo-crm"]
    assert r.days_to_deadline == 14
    [f] = [f for f in an.findings if f.rule == "LIC008" and f.app == "kazzoo-crm"]
    assert f.severity == "high"
    assert "2026-12-15" in README and "**14 days**" in README


def test_hand_check_true_down_proration(demo):
    _ds, an = demo
    f = find(an, "LIC001-056")
    assert (f.app, f.tier) == ("yabbit-expenses", "approver")
    assert f.annual_savings == D("174.00")
    assert 31 + 31 + 28 + 31 + 30 + 30 == 181
    assert f.term_savings == D("86.28")
    assert "$86.28" in README and "LIC001-056" in README


def test_sample_output_matches_real_report(demo):
    ds, an = demo
    m = re.search(r"<!-- sample-start -->\n```text\n(.*?)```\n<!-- sample-end -->", README, re.S)
    assert m, "sample block missing"
    assert to_text(an, ds.policy).startswith(m.group(1))


def test_policy_block_matches_demo_policy():
    text = (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8")
    for line in ("inactive_days = 90", "buffer_pct = 10", "annual_true_down = false",
                 "lookahead_days = 90", "urgent_days = 14", "horizon_days = 365"):
        assert line in text and line in README


def test_urls_are_allowlisted():
    urls = re.findall(r"https?://[^\s)\]>\"'`]+", README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIXES), url


def test_honest_limits_content():
    limits = README.split("## Honest limits")[1].split("## License")[0]
    for phrase in ("Synthetic data", "Generic input schema", "Savings are estimates",
                   "contract terms decide", "Not affiliated", "Not financial or legal advice",
                   "SSO last-login date is not usage"):
        assert phrase.lower() in limits.lower(), phrase


def test_screenshots_exist_and_are_png():
    for name in ("overview-light.png", "findings-dark.png"):
        assert f"docs/{name}" in README
        raw = (ROOT / "docs" / name).read_bytes()
        assert raw[:8] == bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])


def test_relative_links_resolve():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (ROOT / target).exists(), target
