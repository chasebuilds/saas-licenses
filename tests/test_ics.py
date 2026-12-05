"""RFC 5545 output: CRLF, 75-octet folding, TEXT escaping, unique UIDs, DTSTAMP."""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from helpers import AS_OF, app, build, contract

from saas_licenses.analysis import Renewal, build_renewals
from saas_licenses.ics import MAX_OCTETS, build_calendar, escape_text, fold, unfold


def renewal(app_id="alpha", name="Alpha, Inc; Tools", deadline=date(2027, 1, 1),
            renewal_date=date(2027, 2, 1), vendor="Alpha Labs (fictional)"):
    return Renewal(app_id, name, vendor, "annual", renewal_date,
                   (renewal_date - deadline).days, deadline, (deadline - AS_OF).days,
                   (renewal_date - AS_OF).days, True, Decimal("1200.00"), "upcoming")


@pytest.fixture
def cal():
    return build_calendar([renewal(), renewal("beta", "Beta Notes")], AS_OF,
                          "Test Co (fictional)")


@pytest.mark.parametrize(
    "raw,escaped",
    [
        ("a,b", "a\\,b"),
        ("a;b", "a\\;b"),
        ("a\\b", "a\\\\b"),
        ("a\nb", "a\\nb"),
        ("a\r\nb", "a\\nb"),
        ("plain", "plain"),
        ("x:y", "x:y"),  # colon is not escaped in TEXT
        ("\\,", "\\\\\\,"),  # backslash escaped before comma
    ],
)
def test_escape_text(raw, escaped):
    assert escape_text(raw) == escaped


def test_every_line_ends_crlf(cal):
    assert cal.endswith("\r\n")
    assert "\n" not in cal.replace("\r\n", "")
    assert "\r" not in cal.replace("\r\n", "")


def test_lines_at_most_75_octets(cal):
    for line in cal.split("\r\n"):
        assert len(line.encode("utf-8")) <= MAX_OCTETS


def test_long_lines_are_folded_and_unfold_back(cal):
    physical = cal.split("\r\n")
    assert any(p.startswith(" ") for p in physical)
    logical = unfold(cal)
    desc = [line for line in logical if line.startswith("DESCRIPTION:")]
    assert desc and all("Notice period" in d for d in desc)


@pytest.mark.parametrize("n", [0, 1, 74, 75, 76, 150, 151, 400])
def test_fold_ascii_lengths(n):
    line = "X" * n
    parts = fold(line)
    assert all(len(p.encode()) <= 75 for p in parts)
    assert parts[0] == line[:75]
    assert all(p.startswith(" ") for p in parts[1:])
    assert "".join([parts[0]] + [p[1:] for p in parts[1:]]) == line


@pytest.mark.parametrize("ch", [chr(0xE9), chr(0x20AC), chr(0x1F600)])
def test_fold_never_splits_multibyte(ch):
    line = "SUMMARY:" + ch * 60
    parts = fold(line)
    for p in parts:
        b = p.encode("utf-8")
        assert len(b) <= 75
        b.decode("utf-8")  # would raise on a split sequence
    assert "".join([parts[0]] + [p[1:] for p in parts[1:]]) == line


def test_structure(cal):
    lines = unfold(cal)
    assert lines[0] == "BEGIN:VCALENDAR"
    assert lines[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines
    assert any(line.startswith("PRODID:") for line in lines)
    assert lines.count("BEGIN:VEVENT") == lines.count("END:VEVENT") == 4


def test_each_event_has_required_properties(cal):
    lines = unfold(cal)
    events, cur = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            cur = []
        elif line == "END:VEVENT":
            events.append(cur)
            cur = None
        elif cur is not None:
            cur.append(line)
    for ev in events:
        names = {line.split(":")[0].split(";")[0] for line in ev}
        assert {"UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"} <= names


def test_uids_unique(cal):
    uids = [line for line in unfold(cal) if line.startswith("UID:")]
    assert len(uids) == 4
    assert len(set(uids)) == 4
    assert all(u.endswith("@saas-licenses.example") for u in uids)


def test_dtstamp_utc_format_and_deterministic(cal):
    stamps = [line for line in unfold(cal) if line.startswith("DTSTAMP:")]
    assert stamps
    assert all(re.fullmatch(r"DTSTAMP:\d{8}T\d{6}Z", s) for s in stamps)
    assert set(stamps) == {"DTSTAMP:20261201T000000Z"}
    again = build_calendar([renewal(), renewal("beta", "Beta Notes")], AS_OF,
                           "Test Co (fictional)")
    assert again == cal


def test_all_day_dates(cal):
    lines = unfold(cal)
    assert "DTSTART;VALUE=DATE:20270101" in lines
    assert "DTEND;VALUE=DATE:20270102" in lines
    assert "DTSTART;VALUE=DATE:20270201" in lines


def test_summary_escaped(cal):
    assert "SUMMARY:Notice deadline: Alpha\\, Inc\\; Tools" in unfold(cal)


def test_passed_deadline_has_no_notice_event():
    r = renewal(deadline=AS_OF - timedelta(days=3))
    lines = unfold(build_calendar([r], AS_OF, "T"))
    assert lines.count("BEGIN:VEVENT") == 1
    assert any(line.startswith("SUMMARY:Renewal: ") for line in lines)


def test_deadline_today_still_gets_event():
    r = renewal(deadline=AS_OF)
    assert unfold(build_calendar([r], AS_OF, "T")).count("BEGIN:VEVENT") == 2


def test_empty_calendar_is_valid():
    lines = unfold(build_calendar([], AS_OF, "T"))
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    assert "BEGIN:VEVENT" not in lines


def test_same_day_events_for_two_apps_have_distinct_uids():
    apps = [app("aaa", renewal=date(2027, 1, 1), notice=0),
            app("bbb", renewal=date(2027, 1, 1), notice=0)]
    ds = build(apps=apps, contracts=[contract("aaa"), contract("bbb")])
    cal = build_calendar(build_renewals(ds, AS_OF), AS_OF, "T")
    uids = [line for line in unfold(cal) if line.startswith("UID:")]
    assert len(uids) == len(set(uids)) == 4


def test_unfold_handles_tab_continuation():
    assert unfold("A:1\r\n\tb\r\nC:2\r\n") == ["A:1b", "C:2"]
