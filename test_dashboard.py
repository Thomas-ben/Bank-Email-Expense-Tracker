"""Tests for dashboard.py (no browser needed)."""
import tracker
from dashboard import build_html, compact, month_label


def check(label, ok):
    print("PASS" if ok else "FAIL", label)
    return ok


conn = tracker.connect(":memory:")
def add(gid, typ, amt, fee, date, name, internal=0, cat=None):
    conn.execute("INSERT INTO transactions (gmail_id, source, type, amount, fee, date, counterparty_name, is_internal, category) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", (gid, "opay", typ, amt, fee, date, name, internal, cat))
add("1", "debit", 1000, 10.75, "2026-11-10T10:00:00", "SHOP", cat="Food")
add("2", "debit", 2000, 0, "2026-12-02T10:00:00", "<script>alert(1)</script>", cat="Food")
add("3", "debit", 500, 10.75, "2026-12-03T10:00:00", "ME", internal=1)
add("4", "credit", 7000, 0, "2026-12-04T10:00:00", "EMPLOYER")
conn.commit()
page = build_html(conn)
r = [check("builds a full HTML page", page.startswith("<!doctype html>") and page.rstrip().endswith("</html>")),
     check("total spending shown (1010.75 + 2000 + 10.75 fee)", "\u20a63,021.50" in page),
     check("income shown", "\u20a67,000.00" in page),
     check("own-account move shown", "\u20a6500.00" in page),
     check("untrusted names are HTML-escaped", "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page),
     check("both months appear on the chart", "Nov 2026" in page and "Dec 2026" in page),
     check("no leftover template placeholders", "{{" not in page),
     check("helpers: compact()/month_label()", (compact(1_250_000), compact(48_000), month_label("2026-09")) == ("\u20a61.2M", "\u20a648k", "Sep 2026"))]
empty = build_html(tracker.connect(":memory:"))
r.append(check("empty database does not crash", "No spending yet" in empty))
print(f"\n{sum(r)}/{len(r)} passed")
