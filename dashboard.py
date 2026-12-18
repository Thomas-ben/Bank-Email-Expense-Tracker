"""Build a self-contained HTML dashboard from tracker.db. No server and no internet needed.

    python dashboard.py                                  # tracker.db -> dashboard.html
    python dashboard.py --db demo.db --out demo.html     # build from the fake demo data

The output contains your real financial data: open it yourself, don't share or publish it.
"""
import html
import sqlite3
import sys
from collections import defaultdict
from datetime import date

import tracker

PALETTE = ["#2f6fed", "#e8590c", "#2b8a3e", "#ae3ec9", "#f08c00", "#0c8599", "#c2255c", "#5f3dc4", "#868e96", "#364fc7"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
esc = lambda s: html.escape("" if s is None else str(s))          # names come from emails: never trust them


def naira(x):
    return "\u20a6{:,.2f}".format(x)


def compact(x):
    if x >= 1_000_000:
        return f"\u20a6{x / 1_000_000:.1f}M"
    if x >= 1_000:
        return f"\u20a6{x / 1_000:.0f}k"
    return f"\u20a6{x:.0f}"


def month_label(m):                                               # "2026-11" -> "Nov 2026"
    y, mo = m.split("-")
    return f"{MONTHS[int(mo) - 1]} {y}"


def collect(conn):
    summary = {r["month"]: dict(r) for r in tracker.monthly_summary(conn)}
    by_cat, cat_total = defaultdict(dict), defaultdict(float)
    for r in tracker.spending_by_category(conn):
        by_cat[r["month"]][r["cat"]] = r["spent"]
        cat_total[r["cat"]] += r["spent"]
    cats = sorted(cat_total, key=lambda c: -cat_total[c])
    recent = conn.execute("""SELECT date, source, type, amount, fee, counterparty_name, counterparty_bank,
                                    category, is_internal FROM transactions ORDER BY date DESC LIMIT 15""").fetchall()
    count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    return sorted(summary), summary, by_cat, cats, cat_total, recent, count


def stacked_chart(months, by_cat, cats, colors):
    W, H, L, R, T, B = 720, 320, 64, 16, 22, 48
    totals = {m: sum(by_cat[m].values()) for m in months}
    top = max(totals.values(), default=0) or 1
    pw, ph = W - L - R, H - T - B
    slot = pw / max(len(months), 1)
    bar = min(slot * 0.6, 90)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Monthly spending by category" class="chart">']
    for i in range(5):
        y = T + ph * (1 - i / 4)
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{L - 8}" y="{y + 4:.1f}" text-anchor="end" class="axis">{compact(top * i / 4)}</text>')
    for i, m in enumerate(months):
        x = L + slot * i + (slot - bar) / 2
        y = T + ph
        for c in cats:
            v = by_cat[m].get(c, 0)
            if v <= 0:
                continue
            h = ph * v / top
            y -= h
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar:.1f}" height="{h:.1f}" fill="{colors[c]}">'
                       f'<title>{esc(c)}: {naira(v)}</title></rect>')
        cx = x + bar / 2
        out.append(f'<text x="{cx:.1f}" y="{y - 6:.1f}" text-anchor="middle" class="axis">{compact(totals[m])}</text>')
        out.append(f'<text x="{cx:.1f}" y="{H - B + 20}" text-anchor="middle" class="axis">{month_label(m)}</text>')
    out.append("</svg>")
    return "".join(out)


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Expense tracker dashboard</title>
<style>
:root{--bg:#fff;--card:#f6f7f9;--text:#1c2024;--muted:#5b6470;--line:#d9dde3}
@media (prefers-color-scheme:dark){:root{--bg:#14171a;--card:#1d2125;--text:#e8eaed;--muted:#9aa3ad;--line:#343a40}}
*{box-sizing:border-box}body{margin:0;padding:24px;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:980px;margin:0 auto}h1{margin:0 0 4px;font-size:24px}h2{font-size:17px;margin:28px 0 10px}
.sub,.note{color:var(--muted);font-size:13px}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:18px 0}
.kpi{background:var(--card);border-radius:10px;padding:14px 16px}.kpi b{display:block;font-size:22px}.kpi span{color:var(--muted);font-size:13px}
.card{background:var(--card);border-radius:10px;padding:14px 16px}.chart{width:100%;height:auto}.grid{stroke:var(--line);stroke-width:1}
.axis{fill:var(--muted);font-size:11px}.legend{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:8px;font-size:13px}
.dot{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
.row{display:grid;grid-template-columns:150px 1fr 120px;gap:10px;align-items:center;margin:6px 0;font-size:14px}
.track{background:var(--line);border-radius:4px;height:12px}.fill{height:12px;border-radius:4px}.num{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:600}td.num,th.num{text-align:right}.badge{font-size:11px;background:var(--line);padding:1px 6px;border-radius:9px}
.in{color:#2b8a3e}@media (max-width:560px){.row{grid-template-columns:100px 1fr 90px}}
</style></head><body><main>
<h1>Expense tracker</h1><div class="sub">Built from bank alert emails &middot; generated {{DATE}} &middot; {{COUNT}} transactions</div>
<div class="kpis">{{KPIS}}</div>
<h2>Monthly spending by category</h2><div class="card">{{CHART}}<div class="legend">{{LEGEND}}</div></div>
<h2>Spending by category (all months)</h2><div class="card">{{CATBARS}}</div>
<h2>Latest transactions</h2><div class="card scroll"><table><thead><tr><th>Date</th><th>Via</th><th>Recipient / sender</th><th>Category</th><th class="num">Amount</th><th class="num">Fee</th></tr></thead><tbody>{{ROWS}}</tbody></table></div>
<p class="note">Own-account moves (money you shift between your own accounts) are not counted as income or spending, apart from their fees.
This file contains personal financial data &mdash; don't share or publish it.</p>
</main></body></html>"""


def build_html(conn):
    months, summary, by_cat, cats, cat_total, recent, count = collect(conn)
    colors = {c: PALETTE[i % len(PALETTE)] for i, c in enumerate(cats)}
    spend = sum(s["spending"] for s in summary.values())
    income = sum(s["income"] for s in summary.values())
    moved = sum(s["own_out"] for s in summary.values())
    kpis = "".join(f'<div class="kpi"><b>{v}</b><span>{k}</span></div>' for k, v in [
        ("Total spending", naira(spend)), ("Income received", naira(income)),
        ("Moved between own accounts", naira(moved)), ("Months covered", str(len(months)))])
    legend = "".join(f'<span><span class="dot" style="background:{colors[c]}"></span>{esc(c)}</span>' for c in cats)
    top = max(cat_total.values(), default=0) or 1
    catbars = "".join(
        f'<div class="row"><span>{esc(c)}</span><div class="track"><div class="fill" style="width:{100 * cat_total[c] / top:.1f}%;'
        f'background:{colors[c]}"></div></div><span class="num">{naira(cat_total[c])}</span></div>' for c in cats) or "<span class='note'>No spending yet.</span>"
    rows = ""
    for r in recent:
        sign, cls = ("+", "in") if r["type"] == "credit" else ("-", "")
        who = esc(r["counterparty_name"] or "(no name)") + (' <span class="badge">own</span>' if r["is_internal"] else "")
        rows += (f'<tr><td>{esc((r["date"] or "")[:16].replace("T", " "))}</td><td>{esc(r["source"])}</td><td>{who}</td>'
                 f'<td>{esc(r["category"] or "")}</td><td class="num {cls}">{sign}{naira(r["amount"])}</td>'
                 f'<td class="num">{naira(r["fee"]) if r["fee"] else ""}</td></tr>')
    page = TEMPLATE
    for key, val in {"{{DATE}}": date.today().isoformat(), "{{COUNT}}": str(count), "{{KPIS}}": kpis,
                     "{{CHART}}": stacked_chart(months, by_cat, cats, colors), "{{LEGEND}}": legend,
                     "{{CATBARS}}": catbars, "{{ROWS}}": rows}.items():
        page = page.replace(key, val)
    return page


def main():
    args = sys.argv[1:]
    arg = lambda flag, default: args[args.index(flag) + 1] if flag in args else default
    db, out = arg("--db", "tracker.db"), arg("--out", "dashboard.html")
    conn = tracker.connect(db)
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html(conn))
    print(f"Wrote {out}. Open it in your browser (double-click the file).")


if __name__ == "__main__":
    main()
