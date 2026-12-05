"""Self-contained HTML report: no CDN, no external assets, inline SVG charts."""

from __future__ import annotations

from datetime import timedelta
from html import escape

from saas_licenses import __version__
from saas_licenses.analysis import RULES, Analysis
from saas_licenses.model import Policy
from saas_licenses.money import fmt

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--track:rgba(80,40,20,.12);--pill:rgba(255,255,255,.55);
--pill-on:#2b1d16;--pill-on-ink:#fff7ef;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#ffb3a1 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#f7b7c8 0,transparent 55%),#fbe9da}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--track:rgba(255,230,210,.12);
--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.id{white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sev{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff}
.sev.high{background:var(--bad)}.sev.medium{background:var(--warn);color:#2b1d16}
.sev.low{background:var(--ok);color:#10200f}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px}
.detail{color:var(--muted);font-size:12px}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;
vertical-align:-1px}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=['overview','findings','apps','renewals'];
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
window.addEventListener('load',function(){window.scrollTo(0,0);});
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
document.querySelectorAll('.filters button').forEach(function(b){b.addEventListener('click',
function(){var r=b.getAttribute('data-rule');
document.querySelectorAll('.filters button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll('#ftable tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute('data-rule')===r);});});});
})();
"""


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tiles(an: Analysis) -> str:
    t = an.totals
    items = [
        ("Savings / year", fmt(t["annual_savings"]), True),
        ("Savings / month", fmt(t["monthly_savings"]), True),
        ("Before term end", fmt(t["term_savings"]), False),
        ("Monthly spend", fmt(t["monthly_spend"]), False),
        ("Seats bought", f"{t['seats_purchased']:,}", False),
        ("Seats assigned", f"{t['seats_assigned']:,}", False),
        ("Findings", f"{t['findings']:,}", False),
    ]
    return "".join(
        f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
        f'<div class="v">{_e(v)}</div></div>'
        for k, v, hi in items
    )


def _rule_table(an: Analysis) -> str:
    rows = []
    for rule, (title, sev) in RULES.items():
        b = an.totals["by_rule"][rule]
        rows.append(
            f'<tr><td class="mono">{rule}</td><td>{_e(title)}</td>'
            f'<td><span class="sev {sev}">{sev}</span></td><td class="n">{b["count"]}</td>'
            f'<td class="n">{_e(fmt(b["monthly_savings"]))}</td>'
            f'<td class="n">{_e(fmt(b["annual_savings"]))}</td></tr>'
        )
    return (
        '<div class="scroll"><table><thead><tr><th>Rule</th><th>What</th><th>Severity</th>'
        '<th class="n">Count</th><th class="n">Per month</th><th class="n">Per year</th></tr>'
        f'</thead><tbody>{"".join(rows)}</tbody></table></div>'
    )


def _findings_table(an: Analysis) -> str:
    rules = sorted({f.rule for f in an.findings})
    buttons = '<button class="on" data-rule="all">All</button>' + "".join(
        f'<button data-rule="{r}">{r}</button>' for r in rules
    )
    rows = []
    for f in an.findings:
        where = f.app + (f"/{f.tier}" if f.tier else "")
        rows.append(
            f'<tr data-rule="{f.rule}"><td class="mono id">{_e(f.id)}</td>'
            f'<td><span class="sev {f.severity}">{f.severity}</span></td>'
            f'<td>{_e(f.title)}</td><td class="mono">{_e(where)}</td>'
            f'<td class="mono">{_e(f.user or "")}</td>'
            f'<td class="n">{_e(fmt(f.monthly_savings))}</td>'
            f'<td class="n">{_e(fmt(f.annual_savings))}</td>'
            f'<td class="detail">{_e(f.detail)}<br><span class="mono">{_e(f.formula)}</span>'
            "</td></tr>"
        )
    return (
        f'<div class="filters">{buttons}</div><div class="scroll"><table id="ftable"><thead><tr>'
        '<th>ID</th><th>Severity</th><th>Finding</th><th>App</th><th>User</th>'
        '<th class="n">Per month</th><th class="n">Per year</th><th>Detail and formula</th>'
        f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    )


def _usage_svg(an: Analysis) -> str:
    """Horizontal bars: in use, reclaimable, other assigned, unassigned, over-assigned."""
    label_w, bar_w, row_h = 170, 560, 30
    width = label_w + bar_w + 130
    height = row_h * len(an.usage) + 10
    scale = max([max(u.purchased, u.assigned) for u in an.usage] + [1])
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="Seat utilization by app" xmlns="http://www.w3.org/2000/svg">'
    ]
    for i, u in enumerate(an.usage):
        y = i * row_h + 6
        x = label_w
        unit = bar_w / scale
        parts.append(f'<text x="0" y="{y + 15}">{_e(u.name)}</text>')
        parts.append(
            f'<rect x="{x}" y="{y + 3}" width="{bar_w}" height="16" rx="8" '
            'fill="var(--track)"/>'
        )
        other = max(0, u.assigned - u.in_use - u.reclaim)
        segs = [(u.in_use, "var(--ok)"), (u.reclaim, "var(--accent)"),
                (other, "var(--warn)")]
        cx = x
        for n, color in segs:
            if n:
                w = n * unit
                parts.append(
                    f'<rect x="{cx:.1f}" y="{y + 3}" width="{w:.1f}" height="16" fill="{color}"/>'
                )
                cx += w
        px = x + u.purchased * unit
        parts.append(
            f'<line x1="{px:.1f}" y1="{y}" x2="{px:.1f}" y2="{y + 22}" stroke="var(--ink)" '
            'stroke-width="2"/>'
        )
        pct = 0 if not u.purchased else round(100 * u.in_use / u.purchased)
        parts.append(
            f'<text x="{x + bar_w + 10}" y="{y + 15}" class="muted">{u.in_use}/{u.purchased} '
            f"in use ({pct}%)</text>"
        )
    parts.append("</svg>")
    legend = (
        '<div class="legend"><span><i class="sw" style="background:var(--ok)"></i>in use</span>'
        '<span><i class="sw" style="background:var(--accent)"></i>reclaimable</span>'
        '<span><i class="sw" style="background:var(--warn)"></i>assigned, offsets overage</span>'
        '<span><i class="sw" style="background:var(--track)"></i>unassigned</span>'
        '<span>| tick = seats purchased</span></div>'
    )
    return "".join(parts) + legend


def _timeline_svg(an: Analysis, policy: Policy) -> str:
    rs = an.renewals
    label_w, axis_w, row_h = 170, 600, 28
    width = label_w + axis_w + 30
    height = 40 + row_h * max(1, len(rs))
    span = max(1, policy.horizon_days)

    def xpos(d) -> float:
        days = min(max((d - an.as_of).days, 0), span)
        return label_w + axis_w * days / span

    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="Renewal timeline" xmlns="http://www.w3.org/2000/svg">'
    ]
    for m in range(0, span + 1, 30):
        x = label_w + axis_w * m / span
        parts.append(
            f'<line x1="{x:.1f}" y1="22" x2="{x:.1f}" y2="{height}" stroke="var(--track)"/>'
        )
        if m % 90 == 0:
            d = an.as_of + timedelta(days=m)
            parts.append(f'<text x="{x:.1f}" y="14" class="muted" text-anchor="middle">{d}</text>')
    for i, r in enumerate(rs):
        y = 34 + i * row_h
        parts.append(f'<text x="0" y="{y + 4}">{_e(r.name)}</text>')
        x1, x2 = xpos(r.deadline), xpos(r.renewal_date)
        color = {"notice passed": "var(--bad)", "act now": "var(--warn)"}.get(
            r.status, "var(--ok)")
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y}" x2="{x2:.1f}" y2="{y}" stroke="{color}" '
            'stroke-width="4" stroke-linecap="round"/>'
        )
        parts.append(
            f'<path d="M{x1:.1f} {y - 6} L{x1 + 6:.1f} {y} L{x1:.1f} {y + 6} '
            f'L{x1 - 6:.1f} {y} Z" fill="{color}"><title>notice by {r.deadline}</title></path>'
        )
        parts.append(
            f'<circle cx="{x2:.1f}" cy="{y}" r="6" fill="var(--ink)">'
            f"<title>renews {r.renewal_date}</title></circle>"
        )
    parts.append("</svg>")
    legend = (
        '<div class="legend"><span>diamond = notice deadline, dot = renewal</span>'
        '<span><i class="sw" style="background:var(--bad)"></i>notice passed</span>'
        '<span><i class="sw" style="background:var(--warn)"></i>act now</span>'
        '<span><i class="sw" style="background:var(--ok)"></i>upcoming</span></div>'
    )
    return "".join(parts) + legend


def _renewal_table(an: Analysis) -> str:
    rows = "".join(
        f"<tr><td>{_e(r.name)}</td><td>{_e(r.vendor)}</td><td>{r.renewal_date}</td>"
        f"<td>{r.deadline}</td><td class=\"n\">{r.days_to_deadline}</td>"
        f"<td>{'yes' if r.auto_renew else 'no'}</td><td>{_e(r.status)}</td>"
        f'<td class="n">{_e(fmt(r.annual_value))}</td></tr>'
        for r in an.renewals
    )
    return (
        '<div class="scroll"><table><thead><tr><th>App</th><th>Vendor</th><th>Renews</th>'
        '<th>Notice by</th><th class="n">Days left</th><th>Auto</th><th>Status</th>'
        f'<th class="n">Annual value</th></tr></thead><tbody>{rows}</tbody></table></div>'
    )


def to_html(an: Analysis, policy: Policy) -> str:
    td = "allowed" if policy.annual_true_down else "not allowed"
    sub = (
        f"As of {an.as_of} &middot; inactive after {policy.inactive_days} days &middot; "
        f"seat buffer {policy.buffer_pct.normalize():f}% &middot; annual true-down {td}"
    )
    title = f"SaaS licenses: {an.org}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<div><h1>{_e(title)}</h1><div class="sub">{sub}</div></div>
<nav aria-label="Sections"><a href="#overview" class="on">Overview</a>
<a href="#findings">Findings</a><a href="#apps">Apps</a><a href="#renewals">Renewals</a>
<button id="theme" type="button" aria-label="Toggle theme">Theme</button></nav>
</header>
<main>
<section id="overview">
<div class="panel"><div class="tiles">{_tiles(an)}</div></div>
<div class="panel"><h2>Findings by rule</h2>{_rule_table(an)}</div>
<div class="panel"><h2>Seat utilization</h2>{_usage_svg(an)}</div>
<div class="panel"><h2>Renewal timeline</h2>{_timeline_svg(an, policy)}</div>
</section>
<section id="findings"><div class="panel"><h2>Findings ({len(an.findings)})</h2>
{_findings_table(an)}</div></section>
<section id="apps"><div class="panel"><h2>Seat utilization by app</h2>
{_usage_svg(an)}</div></section>
<section id="renewals"><div class="panel"><h2>Renewals</h2>{_timeline_svg(an, policy)}
{_renewal_table(an)}</div></section>
</main>
<footer>saas-licenses {__version__}. Savings are estimates; contract terms decide what can be
reduced and when. Not financial or legal advice.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
