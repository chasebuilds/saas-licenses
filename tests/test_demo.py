"""The synthetic demo is deterministic, fictional, and the committed examples match it."""

import csv
import io
import tomllib
from pathlib import Path

import pytest

from saas_licenses.analysis import RULES, analyze
from saas_licenses.cli import write_outputs
from saas_licenses.demo import APPS, AS_OF, ORG, SEED, USER_COUNT, generate, write_demo
from saas_licenses.loader import load_dataset

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "demo"
INPUTS = ("apps.toml", "policy.toml", "contracts.csv", "assignments.csv", "activity.csv",
          "roster.csv")
OUTPUTS = ("report.txt", "report.json", "findings.csv", "reclaim.csv", "renewals.csv",
           "renewals.ics", "report.html")


@pytest.fixture(scope="module")
def files():
    return generate()


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory):
    d = tmp_path_factory.mktemp("regen") / "demo"
    write_demo(d)
    write_outputs(d, d / "out")
    return d


@pytest.fixture(scope="module")
def demo_analysis():
    ds = load_dataset(EXAMPLES)
    return ds, analyze(ds, ds.policy.as_of)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_same_seed_same_output(files):
    assert generate(SEED) == files


def test_different_seed_different_output(files):
    assert generate(SEED + 1) != files


@pytest.mark.parametrize("name", INPUTS)
def test_committed_inputs_equal_generator(files, name):
    assert (EXAMPLES / name).read_bytes() == files[name].encode("utf-8")


@pytest.mark.parametrize("name", OUTPUTS)
def test_committed_outputs_equal_regenerated(regenerated, name):
    assert (EXAMPLES / "out" / name).read_bytes() == (regenerated / "out" / name).read_bytes()


def test_docs_report_equals_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EXAMPLES / "out" / "report.html").read_bytes()


def test_committed_ics_is_crlf_bytes():
    raw = (EXAMPLES / "out" / "renewals.ics").read_bytes()
    assert raw.endswith(b"\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert all(len(line) <= 75 for line in raw.split(b"\r\n"))


def test_gitattributes_keeps_ics_bytes():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.ics -text" in text
    assert "* text=auto eol=lf" in text
    assert "*.png binary" in text


def test_user_count_and_domain(files):
    roster = rows(files["roster.csv"])
    assert len(roster) == USER_COUNT == 250
    assert all(r["user"].endswith("@example.com") for r in roster)
    assert len({r["user"] for r in roster}) == 250


def test_twelve_fictional_apps(files):
    apps = tomllib.loads(files["apps.toml"])["app"]
    assert len(apps) == 12 == len(APPS)
    assert all(a["vendor"].endswith("(fictional)") for a in apps)


def test_every_assignment_email_is_example_dot_com(files):
    assert all(r["user"].endswith("@example.com") for r in rows(files["assignments.csv"]))


def test_terminated_users_have_dates(files):
    term = [r for r in rows(files["roster.csv"]) if r["status"] == "terminated"]
    assert 5 <= len(term) <= 20
    assert all(r["termination_date"] for r in term)


def test_policy_names_fictional_org(files):
    pol = tomllib.loads(files["policy.toml"])
    assert pol["org_name"] == ORG == "Example Co (fictional)"
    assert pol["as_of"] == AS_OF


@pytest.mark.parametrize("rule", sorted(RULES))
def test_demo_exercises_every_rule(demo_analysis, rule):
    _ds, an = demo_analysis
    assert any(f.rule == rule for f in an.findings)


def test_demo_has_no_warnings(demo_analysis):
    assert demo_analysis[1].warnings == []


def test_demo_total_is_positive_and_consistent(demo_analysis):
    _ds, an = demo_analysis
    assert an.totals["monthly_savings"] > 0
    assert an.totals["annual_savings"] == an.totals["monthly_savings"] * 12


def test_generator_uses_seeded_random_instance():
    src = (ROOT / "src" / "saas_licenses" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in src
    assert "random.seed(" not in src


def test_write_demo_returns_six_paths(tmp_path):
    paths = write_demo(tmp_path / "d")
    assert sorted(p.name for p in paths) == sorted(INPUTS)
