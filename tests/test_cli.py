"""End-to-end CLI runs against a demo folder written to tmp_path."""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from saas_licenses.cli import main
from saas_licenses.ics import unfold

SRC = str(Path(__file__).resolve().parents[1] / "src")


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cli") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


def test_demo_writes_inputs_and_outputs(demo_dir):
    for name in ("apps.toml", "contracts.csv", "assignments.csv", "activity.csv",
                 "roster.csv", "policy.toml"):
        assert (demo_dir / name).is_file()
    for name in ("report.txt", "report.json", "findings.csv", "reclaim.csv", "renewals.csv",
                 "renewals.ics", "report.html"):
        assert (demo_dir / "out" / name).is_file()


def test_demo_refuses_non_empty_dir(demo_dir, capsys):
    assert main(["demo", str(demo_dir)]) == 2
    assert "not empty" in capsys.readouterr().err


def test_demo_force(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    assert main(["demo", str(tmp_path), "--force"]) == 0
    assert (tmp_path / "apps.toml").exists()


def test_report_text_stdout(demo_dir, capsys):
    assert main(["report", str(demo_dir)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("saas-licenses report: Example Co (fictional)")


@pytest.mark.parametrize("fmt", ["text", "json", "csv", "html"])
def test_report_formats_to_file(demo_dir, tmp_path, fmt):
    out = tmp_path / f"r.{fmt}"
    assert main(["report", str(demo_dir), "--format", fmt, "-o", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    if fmt == "json":
        assert json.loads(text)["org"] == "Example Co (fictional)"
    elif fmt == "csv":
        assert text.startswith("id,rule,title")
    elif fmt == "html":
        assert text.startswith("<!doctype html>")
    else:
        assert "By rule" in text


def test_report_output_matches_committed_text(demo_dir, tmp_path):
    out = tmp_path / "r.txt"
    main(["report", str(demo_dir), "-o", str(out)])
    assert out.read_bytes() == (demo_dir / "out" / "report.txt").read_bytes()


def test_report_limit(demo_dir, capsys):
    main(["report", str(demo_dir), "--limit", "3"])
    assert "more (use --format csv or json)" in capsys.readouterr().out


def test_as_of_override_changes_result(demo_dir, capsys):
    main(["report", str(demo_dir), "--format", "json", "--as-of", "2027-06-01"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["as_of"] == "2027-06-01"


def test_bad_as_of_exit_2(demo_dir, capsys):
    assert main(["report", str(demo_dir), "--as-of", "June"]) == 2
    assert "ISO date" in capsys.readouterr().err


def test_missing_dir_exit_2(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "error:" in capsys.readouterr().err


def test_bad_input_names_file_and_line(demo_dir, tmp_path, capsys):
    d = tmp_path / "bad"
    shutil.copytree(demo_dir, d)
    with open(d / "contracts.csv", "a", encoding="utf-8") as fh:
        fh.write("nosuch-app,basic,1,1.00,2026-01-01,2026-12-31,true\n")
    assert main(["report", str(d)]) == 2
    err = capsys.readouterr().err
    assert "contracts.csv line" in err and "unknown app" in err


def test_renewals_text_and_ics(demo_dir, tmp_path, capsys):
    ics = tmp_path / "r.ics"
    assert main(["renewals", str(demo_dir), "--ics", str(ics)]) == 0
    out = capsys.readouterr().out
    assert "Kazzoo CRM" in out and "notice by 2026-12-15" in out
    assert "r.ics" in out
    raw = ics.read_bytes()
    assert raw.startswith(b"BEGIN:VCALENDAR\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert ics.read_bytes() == (demo_dir / "out" / "renewals.ics").read_bytes()


def test_renewals_days_window(demo_dir, capsys):
    main(["renewals", str(demo_dir), "--days", "31"])
    out = capsys.readouterr().out
    assert "Quindle Talk" in out
    assert "Zorblax Chat" not in out
    assert "Trundlo Draw" not in out


def test_renewals_csv(demo_dir, capsys):
    main(["renewals", str(demo_dir), "--format", "csv"])
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows and rows[0]["notice_deadline"]


def test_renewals_ics_event_count(demo_dir, tmp_path):
    ics = tmp_path / "r.ics"
    main(["renewals", str(demo_dir), "--ics", str(ics), "--days", "60"])
    lines = unfold(ics.read_bytes().decode("utf-8"))
    assert lines.count("BEGIN:VEVENT") >= 2


def test_reclaim_csv_stdout(demo_dir, capsys):
    assert main(["reclaim", str(demo_dir)]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows[0].keys() >= {"app", "user", "rule", "monthly_savings"}
    assert {r["rule"] for r in rows} == {"LIC001", "LIC002", "LIC006", "LIC009"}


def test_policy_flag(demo_dir, tmp_path, capsys):
    pol = tmp_path / "p.toml"
    pol.write_text('org_name = "Other Co (fictional)"\nas_of = 2026-12-01\n'
                   "[seats]\ninactive_days = 30\n", encoding="utf-8")
    main(["report", str(demo_dir), "--policy", str(pol), "--format", "json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["org"] == "Other Co (fictional)"
    assert doc["policy"]["inactive_days"] == 30


def test_no_subcommand_is_usage_error():
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_version_flag(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "saas-licenses 0.1.0" in capsys.readouterr().out


def test_module_entry_point(demo_dir):
    env = {"PYTHONPATH": SRC, "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    r = subprocess.run([sys.executable, "-m", "saas_licenses", "report", str(demo_dir),
                        "--limit", "1"], capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0, r.stderr
    assert "By rule" in r.stdout


def test_outputs_contain_no_local_paths(demo_dir, capsys):
    main(["renewals", str(demo_dir), "--ics", str(demo_dir / "x.ics")])
    out = capsys.readouterr().out
    assert not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]", out)
