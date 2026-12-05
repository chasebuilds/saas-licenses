"""Text, CSV, JSON and HTML renderings."""

import csv
import io
import json
import re
from decimal import Decimal

import pytest
from helpers import mixed_dataset, run

from saas_licenses.analysis import RULES
from saas_licenses.html_report import to_html
from saas_licenses.reports import (
    FINDING_COLUMNS,
    RECLAIM_COLUMNS,
    RENEWAL_COLUMNS,
    findings_csv,
    reclaim_csv,
    renewals_csv,
    to_json,
    to_text,
)


@pytest.fixture(scope="module")
def ds():
    return mixed_dataset()


@pytest.fixture(scope="module")
def an(ds):
    return run(ds)


def test_findings_csv_header_and_rows(an):
    rows = list(csv.DictReader(io.StringIO(findings_csv(an))))
    assert tuple(rows[0].keys()) == FINDING_COLUMNS
    assert len(rows) == len(an.findings)
    assert [r["id"] for r in rows] == [f.id for f in an.findings]


def test_csv_money_two_decimals(an):
    for r in csv.DictReader(io.StringIO(findings_csv(an))):
        for col in ("monthly_savings", "annual_savings", "term_savings", "exposure_monthly"):
            assert re.fullmatch(r"\d+\.\d\d", r[col]), (col, r[col])


def test_csv_uses_lf(an):
    text = findings_csv(an)
    assert "\r" not in text
    assert text.endswith("\n")


def test_reclaim_csv(an):
    rows = list(csv.DictReader(io.StringIO(reclaim_csv(an))))
    assert tuple(rows[0].keys()) == RECLAIM_COLUMNS
    assert {r["rule"] for r in rows} <= {"LIC001", "LIC002", "LIC006", "LIC009"}
    assert any(r["note"].startswith("keep ") for r in rows)  # duplicate drops say what to keep


def test_renewals_csv(an):
    rows = list(csv.DictReader(io.StringIO(renewals_csv(an.renewals))))
    assert tuple(rows[0].keys()) == RENEWAL_COLUMNS
    assert all(r["auto_renew"] in ("true", "false") for r in rows)


def test_json_round_trip(an, ds):
    doc = json.loads(to_json(an, ds.policy))
    assert doc["tool"] == "saas-licenses"
    assert doc["as_of"] == "2026-12-01"
    assert len(doc["findings"]) == len(an.findings)
    assert doc["totals"]["monthly_savings"] == f"{an.totals['monthly_savings']:.2f}"
    assert set(doc["totals"]["by_rule"]) == set(RULES)


def test_json_money_is_string_not_float(an, ds):
    def walk(v):
        if isinstance(v, float):
            raise AssertionError(f"float in JSON: {v}")
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        if isinstance(v, list):
            for x in v:
                walk(x)

    doc = json.loads(to_json(an, ds.policy))
    walk(doc)
    total = sum(Decimal(f["monthly_savings"]) for f in doc["findings"])
    assert total == Decimal(doc["totals"]["monthly_savings"])


def test_text_report_sections(an, ds):
    text = to_text(an, ds.policy)
    for heading in ("Summary", "By rule", "Renewals (next 365 days)", "Findings"):
        assert f"\n{heading}\n" in text
    for rule in RULES:
        assert rule in text
    assert "Savings are estimates" in text


def test_text_warnings_section():
    from helpers import build, seat

    ds = build(contracts=[], seats=[seat("a@example.com")])
    ds.warnings.append("alpha/basic: seats assigned but no contract; list price used")
    text = to_text(run(ds), ds.policy)
    assert "Warnings" in text.splitlines()
    assert "  alpha/basic: seats assigned but no contract; list price used" in text.splitlines()


def test_text_limit(an, ds):
    text = to_text(an, ds.policy, limit=2)
    assert f"... {len(an.findings) - 2} more" in text


def test_text_no_limit_lists_every_finding(an, ds):
    text = to_text(an, ds.policy)
    for f in an.findings:
        assert f.id in text


@pytest.fixture(scope="module")
def html(an, ds):
    return to_html(an, ds.policy)


def test_html_self_contained(html):
    assert "<script src" not in html
    assert "<link" not in html
    assert "@import" not in html
    assert not re.search(r"""(src|href)=["']https?://""", html)
    assert "url(http" not in html


def test_html_has_sections_and_nav(html):
    for sec in ("overview", "findings", "apps", "renewals"):
        assert f'id="{sec}"' in html
        assert f'href="#{sec}"' in html


def test_html_glass_and_themes(html):
    assert "backdrop-filter" in html
    assert "prefers-color-scheme:dark" in html
    assert ":root[data-theme=dark]" in html
    assert "border-radius:999px" in html  # pill nav


def test_html_inline_svg_charts(html):
    assert 'aria-label="Seat utilization by app"' in html
    assert 'aria-label="Renewal timeline"' in html


def test_html_every_finding_row(an, html):
    for f in an.findings:
        assert f">{f.id}<" in html


def test_html_escapes_user_text(ds):
    from dataclasses import replace

    ds2 = mixed_dataset()
    ds2.policy = replace(ds.policy, org_name="<b>Evil & Co</b>")
    out = to_html(run(ds2), ds2.policy)
    assert "<b>Evil" not in out
    assert "&lt;b&gt;Evil &amp; Co&lt;/b&gt;" in out


def test_html_doctype_and_viewport(html):
    assert html.startswith("<!doctype html>")
    assert 'name="viewport"' in html
