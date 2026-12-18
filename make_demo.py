"""Create demo.db: FAKE data for screenshots and the README. Never touches your real tracker.db.

    python make_demo.py
    python dashboard.py --db demo.db --out demo_dashboard.html
"""
import os
import random

import tracker

random.seed(42)
if os.path.exists("demo.db"):
    os.remove("demo.db")
conn = tracker.connect("demo.db")

# (recipient, bank, min, max, how many per month)
VENDORS = [("UNIVERSITY BURSARY", "Example MFB", 90_000, 260_000, 1), ("CAMPUS CANTEEN", "GT Bank", 1_500, 4_500, 12),
           ("COOL BAKERY LTD", "Moniepoint MFB", 2_000, 6_000, 4), ("POS Transfer - AGENT ONE", "MONIE POINT", 3_000, 12_000, 4),
           ("GAMESTORE", None, 5_000, 25_000, 1), ("MY SISTER NAME", "Opay", 5_000, 20_000, 1),
           ("PRINT SHOP", "Palmpay", 500, 3_000, 5)]
n = 0


def add(kind, amount, fee, day, name, bank, internal=False):
    global n
    n += 1
    tracker.save_transaction(conn, f"demo-{n}", {
        "source": random.choice(["opay", "paga"]), "type": kind, "amount": float(amount), "fee": fee,
        "date": day, "counterparty_name": name, "counterparty_bank": bank, "is_internal": internal}, day)


for month in (9, 10, 11, 12):
    for name, bank, lo, hi, per in VENDORS:
        for _ in range(per):
            amount = round(random.randint(lo, hi), -2)
            add("debit", amount, random.choice([0, 0, 10.75]), f"2026-{month:02d}-{random.randint(1, 28):02d}T12:00:00", name, bank)
    add("debit", 50_000, 10.75, f"2026-{month:02d}-05T09:00:00", "DEMO OWNER NAME", "Paga", True)      # own-account move
    add("credit", 50_000, 0, f"2026-{month:02d}-05T09:01:00", "DEMO OWNER NAME", None, True)
    add("credit", 120_000, 0, f"2026-{month:02d}-02T08:00:00", "FAMILY ALLOWANCE", None)               # income

tracker.apply_categories(conn, tracker.load_rules("categories.example.json"))
print(f"Created demo.db with {n} fake transactions.")
