"""Command line: saas-licenses report | renewals | reclaim | demo."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

from saas_licenses import __version__
from saas_licenses.analysis import Analysis, analyze, build_renewals
from saas_licenses.demo import SEED, write_demo
from saas_licenses.html_report import to_html
from saas_licenses.ics import build_calendar
from saas_licenses.loader import InputError, load_dataset, parse_date
from saas_licenses.model import Dataset
from saas_licenses.reports import findings_csv, reclaim_csv, renewals_csv, to_json, to_text


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_bytes(text.encode("utf-8"))
    else:
        sys.stdout.write(text)


def _load(args: argparse.Namespace) -> tuple[Dataset, date]:
    ds = load_dataset(args.data_dir, args.policy)
    if args.as_of:
        as_of = parse_date(args.as_of, "--as-of")
    else:
        as_of = ds.policy.as_of or date.today()
    if getattr(args, "days", None) is not None:
        ds.policy = replace(ds.policy, horizon_days=args.days)
    return ds, as_of


def render(an: Analysis, ds: Dataset, fmt: str, limit: int | None = None) -> str:
    if fmt == "json":
        return to_json(an, ds.policy)
    if fmt == "csv":
        return findings_csv(an)
    if fmt == "html":
        return to_html(an, ds.policy)
    return to_text(an, ds.policy, limit=limit)


def cmd_report(args: argparse.Namespace) -> int:
    ds, as_of = _load(args)
    _write(render(analyze(ds, as_of), ds, args.format, args.limit), args.out)
    return 0


def cmd_renewals(args: argparse.Namespace) -> int:
    ds, as_of = _load(args)
    renewals = build_renewals(ds, as_of)
    if args.ics:
        Path(args.ics).write_bytes(
            build_calendar(renewals, as_of, ds.policy.org_name).encode("utf-8"))
    if args.format == "csv":
        _write(renewals_csv(renewals), args.out)
        return 0
    lines = [f"Renewals for {ds.policy.org_name}, {as_of} + {ds.policy.horizon_days} days"]
    if not renewals:
        lines.append("  none")
    for r in renewals:
        auto = "auto-renew" if r.auto_renew else "manual"
        state = f"({r.status}, {r.days_to_deadline:+d}d)"
        lines.append(f"  {r.renewal_date}  {r.name:<18} notice by {r.deadline} {state:<24}{auto}")
    if args.ics:
        lines.append(f"Wrote {len(renewals)} renewal(s) to {Path(args.ics).name}")
    _write("\n".join(lines) + "\n", args.out)
    return 0


def cmd_reclaim(args: argparse.Namespace) -> int:
    ds, as_of = _load(args)
    _write(reclaim_csv(analyze(ds, as_of)), args.out)
    return 0


def write_outputs(data_dir: Path, out_dir: Path) -> list[Path]:
    """Analyze data_dir and write every report format into out_dir."""
    ds = load_dataset(data_dir)
    as_of = ds.policy.as_of or date.today()
    an = analyze(ds, as_of)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.txt": to_text(an, ds.policy),
        "report.json": to_json(an, ds.policy),
        "findings.csv": findings_csv(an),
        "reclaim.csv": reclaim_csv(an),
        "renewals.csv": renewals_csv(an.renewals),
        "renewals.ics": build_calendar(an.renewals, as_of, ds.policy.org_name),
        "report.html": to_html(an, ds.policy),
    }
    paths = []
    for name, text in files.items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths


def cmd_demo(args: argparse.Namespace) -> int:
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out.name} is not empty (use --force to overwrite)", file=sys.stderr)
        return 2
    inputs = write_demo(out, args.seed)
    outputs = write_outputs(out, out / "out")
    print(f"Wrote {len(inputs)} input files and {len(outputs)} reports for Example Co "
          f"(fictional). Try: saas-licenses report {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="saas-licenses",
        description="SaaS seat and license optimizer: findings, savings, renewal calendar.",
    )
    p.add_argument("--version", action="version", version=f"saas-licenses {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def data_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("data_dir", help="folder with apps.toml, policy.toml and the CSV exports")
        sp.add_argument("--policy", help="policy TOML (default: DATA_DIR/policy.toml)")
        sp.add_argument("--as-of", help="analysis date YYYY-MM-DD (default: policy as_of, "
                        "else today)")
        sp.add_argument("-o", "--out", help="write to this file instead of stdout")

    r = sub.add_parser("report", help="all findings with savings")
    data_args(r)
    r.add_argument("--format", choices=("text", "json", "csv", "html"), default="text")
    r.add_argument("--limit", type=int, help="text format: show at most N findings")
    r.set_defaults(func=cmd_report)

    n = sub.add_parser("renewals", help="upcoming renewals and notice deadlines")
    data_args(n)
    n.add_argument("--days", type=int, help="horizon in days (default: policy horizon_days)")
    n.add_argument("--ics", help="also write an iCalendar file")
    n.add_argument("--format", choices=("text", "csv"), default="text")
    n.set_defaults(func=cmd_renewals)

    c = sub.add_parser("reclaim", help="seats to reclaim, as CSV")
    data_args(c)
    c.set_defaults(func=cmd_reclaim)

    d = sub.add_parser("demo", help="write the synthetic Example Co (fictional) dataset")
    d.add_argument("out_dir")
    d.add_argument("--seed", type=int, default=SEED)
    d.add_argument("--force", action="store_true", help="write into a non-empty folder")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
