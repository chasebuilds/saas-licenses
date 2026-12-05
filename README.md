# saas-licenses

A SaaS seat and license optimizer for small IT and finance teams. Feed it your apps
catalog, contracts, seat assignments, activity export and HR roster. It tells you which
seats to reclaim, which users sit on a bigger tier than they use, where two tools do the
same job, and which renewals are about to lock you in for another year. Every saving comes
with the formula that produced it.

Why: in a small company nobody owns SaaS spend full time. People leave and keep their
seats, trials turn into annual plans, and the notice deadline for an auto-renewal passes
quietly two months before the renewal date. This tool turns the exports you already have
into a short, checkable list, plus a calendar file so the deadlines land in someone's
calendar.

- Stdlib only at runtime (Python 3.11+). Money is `Decimal` end to end, rounded half-up to cents.
- Outputs: text, CSV, JSON, a self-contained HTML report (no CDN, no external assets) and an
  iCalendar (`.ics`) file of notice deadlines and renewals.
- Synthetic demo: Example Co (fictional), 250 users, 12 invented apps.

![Overview, light theme](docs/overview-light.png)

![Findings, dark theme](docs/findings-dark.png)

## Quickstart

```sh
git clone https://github.com/chasebuilds/saas-licenses
cd saas-licenses
python -m pip install .

saas-licenses demo demo-data                 # writes the fictional dataset + every report
saas-licenses report demo-data               # text report to stdout
saas-licenses report demo-data --format html -o report.html
saas-licenses report demo-data --format json -o report.json
saas-licenses renewals demo-data --ics renewals.ics
saas-licenses reclaim demo-data -o reclaim.csv
```

`--as-of YYYY-MM-DD` fixes the analysis date (default: `as_of` in the policy file, else
today). `--policy PATH` points at another policy file. Exit code 2 means bad input, and the
message names the file and line.

The committed demo lives in [examples/demo](examples/demo) (inputs) and
[examples/demo/out](examples/demo/out) (every report). The HTML report is
[docs/example-report.html](docs/example-report.html).

## Input schema

One folder per dataset. The schema is generic on purpose: map your vendor or SSO exports
into it (that adapter step is yours). Emails are trimmed and lower-cased before matching.

| File | Columns / keys | Notes |
|---|---|---|
| `apps.toml` | `[[app]]`: `id`, `name`, `vendor`, `category`, `billing_cycle` (`monthly`/`annual`), `renewal_date`, `notice_days`, optional `true_down`; `[[app.tiers]]`: `name`, `price`, `features` | `price` is the list price per seat per month. Apps with the same `category` are checked for overlap. |
| `contracts.csv` | `app,tier,seats,unit_price,start,end,auto_renew` | One row per app and tier. `unit_price` is the negotiated price per seat per month; it wins over the list price. `end` is the last day of the current term. |
| `assignments.csv` | `app,user,tier,assigned` | A seat export. One row per user per app. |
| `activity.csv` | `app,user,last_active` plus optional `actions`, `features` | `features` is `;`-separated. Several rows for one user merge (latest date, summed actions, union of features). |
| `roster.csv` | `user,department,status,termination_date,manager` | `status` is `active` or `terminated`; terminated needs a date. |
| `policy.toml` | see below | Optional; defaults shown below. |

Money may be written as `"12.50"`, `12.50` or `"$1,250.00"`. TOML numbers are parsed as
`Decimal`, never `float`. A seat whose tier has no contract counts as 0 purchased (so it shows
up as over-assigned) and is priced at the list price, with a warning.

## Policy file

```toml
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
ignore_features = ["login", "view"]   # never justify a higher tier on their own

[downgrade.ignore_by_app]
"kazzoo-crm" = ["export"]
```

An app's own `true_down = true/false` in `apps.toml` overrides `annual_true_down`.

## Findings

| ID | Finding | Severity | Saving per month |
|---|---|---|---|
| LIC001 | Seat assigned to terminated user (termination date on or before as-of) | high | seat unit price; detail shows days since termination and cost since |
| LIC002 | Inactive seat: last activity `inactive_days` ago or more; never-used seats once assigned that long | medium | seat unit price |
| LIC003 | Purchased seats not assigned, beyond the buffer | medium | (purchased - assigned - ceil(purchased x buffer%)) x unit price |
| LIC004 | More seats assigned than purchased | high | none; reports true-up exposure = overage x unit price |
| LIC005 | Tier higher than feature use needs | low | current tier price - cheapest tier whose features cover the used features |
| LIC006 | Duplicate tools in one category (same user, two or more apps) | medium | sum of the dropped seats; each user keeps the cheapest seat |
| LIC007 | Renewal inside notice period: notice deadline passed, renewal not yet | high | none |
| LIC008 | Auto-renewal coming up: notice deadline within `lookahead_days` | medium, high within `urgent_days` | none |
| LIC009 | Account with no HR record (orphan or service account) | high | seat unit price |

Each finding has an id like `LIC001-007`, a `formula` string and a `detail` string.

### Savings rules

- **Run rate:** `monthly = seats x unit price`, `annual = monthly x 12`. Rounded half-up to
  cents.
- **Never double counted.** Each seat lands in one bucket, checked in this order:
  terminated, no HR record, inactive, downgrade. Only seats left over are checked for
  duplicate tools. A terminated seat is never also an inactive seat.
- **Over-assignment first.** If a contract has more seats assigned than purchased,
  reclaimed seats first cancel the overage (terminated, then no HR record, then inactive,
  then duplicate drops) and save $0.00, because the purchased count does not go down.
- **Timing.** Annual contracts save nothing before the term ends unless the vendor allows a
  true-down (`annual_true_down` or the app's `true_down`); savings are realized from the
  renewal date. With true-down, or with monthly billing, the saving to the end of the term is
  `annual x days left / 365`, counting as-of and the term end day both, rounded once.
- **Notice deadline** = renewal date minus `notice_days`. On the deadline day you can still
  give notice (LIC008); from the next day until renewal you are inside the notice period
  (LIC007).

## Hand-worked examples

These come from the demo data and are asserted by `tests/test_readme.py`.

**Terminated seat (LIC001-001).** ari.sage@example.com left on 2026-05-14 and still holds a
Flumox Docs `admin` seat at the contract price of $19.00 per seat per month.

- Saving: 1 x $19.00 = **$19.00/mo**, x 12 = **$228.00/yr**.
- Days since termination: 2026-05-14 to 2026-12-01 = 17 + 30 + 31 + 31 + 30 + 31 + 30 + 1 =
  **201 days**.
- Cost since termination: $228.00 x 201 / 365 = $125.556 = **$125.56**.
- Flumox Docs is annual with no true-down, so the saving starts at the 2027-02-28 renewal.

**Downgrade (LIC005-001).** alex.fern@example.com has a Flumox Docs `admin` seat ($19.00) but
only used `comment` (plus `login`/`view`, which the policy ignores). The cheapest tier that
covers that is `reader` at $4.00: $19.00 - $4.00 = **$15.00/mo**, **$180.00/yr**.

**Notice deadline (LIC008, Kazzoo CRM).** Renewal 2027-03-15, notice period 90 days.
2027-03-15 - 90 days = **2026-12-15** (16 days left in December after the 15th, then 31 + 28 + 15).
As of 2026-12-01 that is **14 days** away, which is inside `urgent_days = 14`, so severity is
high.

**True-down proration (LIC001-056).** Yabbit Expenses allows true-down. A terminated
`approver` seat at $14.50 is $174.00/yr; the term ends 2027-05-30, which is 181 days from
2026-12-01 counting both ends (31 + 31 + 28 + 31 + 30 + 30). $174.00 x 181 / 365 = $86.2849 =
**$86.28** before the term ends.

## Sample output

`saas-licenses report examples/demo` (first lines):

<!-- sample-start -->
```text
saas-licenses report: Example Co (fictional)
As of 2026-12-01. Policy: inactive after 90 days, seat buffer 10%, annual true-down: no.

Summary
  Monthly spend (contracts)           $13,923.79
  Seats purchased / assigned       1,379 / 1,281
  Seats in use                             1,109
  Findings                                   282
  Savings per month                    $4,407.05
  Savings per year                    $52,884.60
  Realizable before term end           $1,323.34
  Over-assignment exposure / mo           $64.00

By rule
  LIC001  Seat assigned to terminated user         79       $802.45/mo
  LIC002  Inactive seat                            84       $760.41/mo
  LIC003  Purchased seats not assigned              5       $334.44/mo
  LIC004  More seats assigned than purchased        1         $0.00/mo
  LIC005  Tier higher than feature use needs       94     $1,222.10/mo
  LIC006  Duplicate tools in one category           4     $1,239.50/mo
  LIC007  Renewal inside notice period              1         $0.00/mo
  LIC008  Auto-renewal coming up                    5         $0.00/mo
  LIC009  Account with no HR record                 9        $48.15/mo
```
<!-- sample-end -->

`saas-licenses reclaim` writes one row per seat to remove:
`app,tier,user,rule,finding_id,monthly_savings,realizable_from,note`.

The `.ics` file follows [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545): CRLF line
endings, lines folded at 75 octets (never inside a UTF-8 character), commas, semicolons,
backslashes and newlines escaped in text, a unique `UID` per event and a `DTSTAMP` fixed to
the as-of date so the file is reproducible. It has one all-day event per notice deadline
still ahead and one per renewal date.

## Development

```sh
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

The demo is deterministic (`random.Random(20261201)`); a test regenerates it and compares
it byte for byte with `examples/` and `docs/example-report.html`.

## Honest limits

- **Synthetic data only.** Example Co, every app, vendor, price and person in this repo is
  made up. No real vendor names, prices or license terms are used or implied.
- **Generic input schema.** Exports from real vendors and identity providers look different;
  writing the adapter that maps them into these files is your job.
- **Savings are estimates.** Your contract terms decide what can actually be reduced and when
  (minimum seat counts, true-down rights, notice clauses, price changes at renewal). Check
  the contract before acting on a number here.
- **Activity data quality limits the findings.** An SSO last-login date is not usage: a user
  can log in daily and use nothing, or use a tool through an integration that never logs in.
  Downgrade findings are only as good as the `features` column.
- Not affiliated with any SaaS vendor or SaaS management platform.
- Not financial or legal advice.

## License

MIT. See [LICENSE](LICENSE).
