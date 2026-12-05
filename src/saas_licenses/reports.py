"""Text, CSV and JSON renderings of an Analysis."""

from __future__ import annotations

import csv
import io
import json
from datetime import date
from decimal import Decimal

from saas_licenses import __version__
from saas_licenses.analysis import RULES, Analysis, Finding, Renewal, reclaim_rows
from saas_licenses.model import Policy
from saas_licenses.money import fmt

FINDING_COLUMNS = (
    "id", "rule", "title", "severity", "app", "tier", "user", "seats",
    "monthly_savings", "annual_savings", "term_savings", "realizable_from",
    "exposure_monthly", "formula", "detail",
)
RECLAIM_COLUMNS = (
    "app", "tier", "user", "rule", "finding_id", "monthly_savings", "realizable_from", "note",
)
RENEWAL_COLUMNS = (
    "app", "name", "vendor", "billing", "renewal_date", "notice_days", "notice_deadline",
    "days_to_deadline", "auto_renew", "annual_value", "status",
)


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def _csv(columns: tuple[str, ...], rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in columns])
    return buf.getvalue()


def finding_dict(f: Finding) -> dict:
    return {
        "id": f.id, "rule": f.rule, "title": f.title, "severity": f.severity,
        "app": f.app, "tier": f.tier, "user": f.user, "seats": f.seats,
        "monthly_savings": f.monthly_savings, "annual_savings": f.annual_savings,
        "term_savings": f.term_savings, "realizable_from": f.realizable_from,
        "exposure_monthly": f.exposure_monthly, "formula": f.formula, "detail": f.detail,
    }


def renewal_dict(r: Renewal) -> dict:
    return {
        "app": r.app, "name": r.name, "vendor": r.vendor, "billing": r.billing,
        "renewal_date": r.renewal_date, "notice_days": r.notice_days,
        "notice_deadline": r.deadline, "days_to_deadline": r.days_to_deadline,
        "auto_renew": r.auto_renew, "annual_value": r.annual_value, "status": r.status,
    }


def findings_csv(an: Analysis) -> str:
    return _csv(FINDING_COLUMNS, [finding_dict(f) for f in an.findings])


def reclaim_csv(an: Analysis) -> str:
    return _csv(RECLAIM_COLUMNS, reclaim_rows(an))


def renewals_csv(renewals: list[Renewal]) -> str:
    return _csv(RENEWAL_COLUMNS, [renewal_dict(r) for r in renewals])


def _jsonable(v: object) -> object:
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def to_json(an: Analysis, policy: Policy) -> str:
    doc = {
        "tool": "saas-licenses",
        "version": __version__,
        "org": an.org,
        "as_of": an.as_of,
        "money": "decimal strings, USD-style, per seat per month unless named annual",
        "policy": {
            "inactive_days": policy.inactive_days,
            "buffer_pct": str(policy.buffer_pct),
            "annual_true_down": policy.annual_true_down,
            "lookahead_days": policy.lookahead_days,
            "urgent_days": policy.urgent_days,
            "horizon_days": policy.horizon_days,
        },
        "totals": an.totals,
        "findings": [finding_dict(f) for f in an.findings],
        "utilization": [vars(u) for u in an.usage],
        "renewals": [renewal_dict(r) for r in an.renewals],
        "warnings": an.warnings,
    }
    return json.dumps(_jsonable(doc), indent=2) + "\n"


def summary_lines(an: Analysis, policy: Policy) -> list[str]:
    t = an.totals
    td = "yes" if policy.annual_true_down else "no"
    rows = [
        ("Monthly spend (contracts)", fmt(t["monthly_spend"])),
        ("Seats purchased / assigned", f"{t['seats_purchased']:,} / {t['seats_assigned']:,}"),
        ("Seats in use", f"{t['seats_in_use']:,}"),
        ("Findings", f"{t['findings']:,}"),
        ("Savings per month", fmt(t["monthly_savings"])),
        ("Savings per year", fmt(t["annual_savings"])),
        ("Realizable before term end", fmt(t["term_savings"])),
        ("Over-assignment exposure / mo", fmt(t["exposure_monthly"])),
    ]
    out = [
        f"saas-licenses report: {an.org}",
        f"As of {an.as_of}. Policy: inactive after {policy.inactive_days} days, "
        f"seat buffer {policy.buffer_pct.normalize():f}%, annual true-down: {td}.",
        "",
        "Summary",
    ]
    out += [f"  {k:<32}{v:>14}" for k, v in rows]
    out += ["", "By rule"]
    for rule, (title, _sev) in RULES.items():
        b = t["by_rule"][rule]
        out.append(f"  {rule}  {title:<38}{b['count']:>5}  {fmt(b['monthly_savings']):>12}/mo")
    return out


def to_text(an: Analysis, policy: Policy, *, limit: int | None = None) -> str:
    out = summary_lines(an, policy)
    out += ["", f"Renewals (next {policy.horizon_days} days)"]
    if not an.renewals:
        out.append("  none")
    for r in an.renewals:
        auto = "auto-renew" if r.auto_renew else "manual"
        state = f"({r.status}, {r.days_to_deadline:+d}d)"
        out.append(
            f"  {r.renewal_date}  {r.name:<18} notice by {r.deadline} {state:<24}"
            f"{auto:<11}{fmt(r.annual_value):>12}/yr"
        )
    out += ["", "Findings"]
    shown = an.findings if limit is None else an.findings[:limit]
    for f in shown:
        where = f.app + (f"/{f.tier}" if f.tier else "")
        who = f" {f.user}" if f.user else ""
        money = f"{fmt(f.monthly_savings)}/mo" if f.monthly_savings else (
            f"exposure {fmt(f.exposure_monthly)}/mo" if f.exposure_monthly else "-")
        out.append(f"  {f.id}  {f.severity:<6} {where}{who}  {money}  {f.detail}")
    if limit is not None and len(an.findings) > limit:
        out.append(f"  ... {len(an.findings) - limit} more (use --format csv or json)")
    if an.warnings:
        out += ["", "Warnings"] + [f"  {w}" for w in an.warnings]
    out += ["", "Savings are estimates. Contract terms decide what can be reduced and when."]
    return "\n".join(out) + "\n"
