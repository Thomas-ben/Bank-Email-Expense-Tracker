"""Look inside tracker.db to see why numbers might look off. Run: python diagnose.py

Everything is printed on YOUR screen only. Names shown are other people's details,
so mask them before sharing this output with anyone.
"""
import json
import sqlite3
import sys

conn = sqlite3.connect("tracker.db")
conn.row_factory = sqlite3.Row
q = lambda sql, *a: conn.execute(sql, a).fetchall()

total = q("SELECT COUNT(*) c FROM transactions")[0]["c"]
print(f"Saved transactions: {total}")
for r in q("SELECT source, type, COUNT(*) c FROM transactions GROUP BY source, type"):
    print(f"  {r['source']:<6} {r['type']:<7} {r['c']}")

rng = q("SELECT MIN(date) a, MAX(date) b FROM transactions")[0]
print(f"Date range: {rng['a']}  ->  {rng['b']}")

no_name = q("SELECT COUNT(*) c FROM transactions WHERE counterparty_name IS NULL OR counterparty_name=''")[0]["c"]
no_date = q("SELECT COUNT(*) c FROM transactions WHERE date LIKE '%+00:00'")[0]["c"]
print(f"\nMissing recipient name: {no_name} of {total}")
print(f"Using email-received time instead of the time printed in the email: {no_date}")
print(f"Flagged as your own accounts (is_internal): {q('SELECT COUNT(*) c FROM transactions WHERE is_internal=1')[0]['c']}")

try:
    cfg = json.load(open("config.json", encoding="utf-8"))
    print(f"Your own_names in config.json: {cfg.get('own_names')}")
except Exception as e:
    print("Could not read config.json:", e)

print("\nTop 10 recipients by total amount (look for YOUR OWN name here):")
for r in q("""SELECT counterparty_name n, counterparty_bank b, COUNT(*) c, ROUND(SUM(amount),2) t
              FROM transactions WHERE type='debit' GROUP BY n, b ORDER BY t DESC LIMIT 10"""):
    print(f"  {str(r['n']):<32} {str(r['b']):<22} x{r['c']:<3} {r['t']:>12,.2f}")

print("\nBiggest 5 single transfers:")
for r in q("SELECT date, source, amount, fee, counterparty_name n FROM transactions ORDER BY amount DESC LIMIT 5"):
    print(f"  {r['date'][:16]}  {r['source']:<5} {r['amount']:>12,.2f}  fee {r['fee']:>6,.2f}  {r['n']}")

rev = q("SELECT subject, received_at, LENGTH(body) len FROM needs_review ORDER BY received_at")
print(f"\nEmails that need review: {len(rev)}")
for r in rev:
    print(f"  {r['received_at'][:10]}  {r['subject'][:70]!r}  ({r['len']} chars)")

if "--accounts" in sys.argv:
    print("\nBiggest recipients NOT flagged as yours, by bank + account (shown only on your screen):")
    print("If one of these is really YOUR account, copy its number into own_accounts in config.json.")
    for r in q("""SELECT counterparty_bank b, counterparty_account a, counterparty_name n,
                         COUNT(*) c, ROUND(SUM(amount),2) t
                  FROM transactions WHERE type='debit' AND is_internal=0
                  GROUP BY b, a, n ORDER BY t DESC LIMIT 15"""):
        print(f"  {str(r['b']):<20} acct {str(r['a']):<12} {str(r['n']):<30} x{r['c']:<3} {r['t']:>12,.2f}")

if "--credits" in sys.argv:
    print("\nAll money received (names shown only on your screen). OWN = counted as your own money, not income:")
    for r in q("SELECT date, source, amount, counterparty_name n, is_internal FROM transactions WHERE type='credit' ORDER BY date"):
        print(f"  {r['date'][:16]}  {r['source']:<5} {r['amount']:>12,.2f}  {'OWN' if r['is_internal'] else 'other':<6} {r['n']}")

if "--uncategorized" in sys.argv:
    print("\nBiggest recipients with NO category yet (write rules for these in categories.json):")
    for r in q("""SELECT counterparty_name n, counterparty_bank b, COUNT(*) c, ROUND(SUM(amount),2) t
                  FROM transactions WHERE type='debit' AND is_internal=0 AND category IS NULL
                  GROUP BY n, b ORDER BY t DESC LIMIT 15"""):
        print(f"  {str(r['n'])[:38]:<38} {str(r['b']):<20} x{r['c']:<3} {r['t']:>12,.2f}")
