"""SQLite storage and monthly summaries."""
import json
import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    gmail_id TEXT UNIQUE NOT NULL,      -- stops the same email being saved twice
    source TEXT NOT NULL,               -- opay / paga
    type TEXT NOT NULL,                 -- debit / credit
    amount REAL NOT NULL,
    fee REAL NOT NULL DEFAULT 0,
    balance_after REAL,
    date TEXT NOT NULL,                 -- ISO, Nigerian local time
    counterparty_name TEXT,
    counterparty_bank TEXT,
    counterparty_account TEXT,
    reference TEXT,
    is_internal INTEGER NOT NULL DEFAULT 0,   -- 1 = moving your own money
    category TEXT
);
CREATE TABLE IF NOT EXISTS ignored (
    gmail_id TEXT PRIMARY KEY,           -- emails that are not transactions (requests, KYC notices...)
    received_at TEXT,
    subject TEXT
);
CREATE TABLE IF NOT EXISTS needs_review (
    gmail_id TEXT PRIMARY KEY,
    received_at TEXT,
    subject TEXT,
    body TEXT                            -- kept locally so you can fix the parser later
);
"""


def connect(path="tracker.db"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def already_seen(conn, gmail_id) -> bool:
    q = ("SELECT 1 FROM transactions WHERE gmail_id=? UNION SELECT 1 FROM needs_review WHERE gmail_id=? "
         "UNION SELECT 1 FROM ignored WHERE gmail_id=?")
    return conn.execute(q, (gmail_id, gmail_id, gmail_id)).fetchone() is not None


def save_transaction(conn, gmail_id, tx, fallback_date) -> bool:
    cur = conn.execute(
        """INSERT OR IGNORE INTO transactions
           (gmail_id, source, type, amount, fee, balance_after, date, counterparty_name,
            counterparty_bank, counterparty_account, reference, is_internal)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (gmail_id, tx["source"], tx["type"], tx["amount"], tx.get("fee", 0.0),
         tx.get("balance_after"), tx.get("date") or fallback_date,
         tx.get("counterparty_name"), tx.get("counterparty_bank"),
         tx.get("counterparty_account"), tx.get("reference"), int(tx.get("is_internal", False))))
    conn.commit()
    return cur.rowcount == 1


def save_for_review(conn, gmail_id, received_at, subject, body):
    conn.execute("INSERT OR IGNORE INTO needs_review VALUES (?,?,?,?)",
                 (gmail_id, received_at, subject, body))
    conn.commit()


def save_ignored(conn, gmail_id, received_at, subject):
    conn.execute("INSERT OR IGNORE INTO ignored VALUES (?,?,?)", (gmail_id, received_at, subject))
    conn.commit()


def monthly_summary(conn):
    """Income and spending per month. Internal transfers are left out of both,
    except their fees, which are real costs."""
    return conn.execute("""
        SELECT substr(date, 1, 7) AS month,
               ROUND(SUM(CASE WHEN type='credit' AND is_internal=0 THEN amount ELSE 0 END), 2) AS income,
               ROUND(SUM(CASE WHEN type='debit' AND is_internal=0 THEN amount + fee
                              WHEN type='debit' AND is_internal=1 THEN fee ELSE 0 END), 2) AS spending,
               ROUND(SUM(CASE WHEN is_internal=1 AND type='debit' THEN amount ELSE 0 END), 2) AS own_out,
               ROUND(SUM(CASE WHEN is_internal=1 AND type='credit' THEN amount ELSE 0 END), 2) AS own_in
        FROM transactions GROUP BY month ORDER BY month DESC""").fetchall()


# ---- spending categories -------------------------------------------------------
# categories.json maps a category name to keywords, e.g. {"Food": ["spaghetti", "kesh shop"]}.
# A keyword matches if it appears in the recipient's name OR bank (ignoring case).
# The FIRST category in the file that matches wins, so put specific rules first.
# Optional: "_default": "Some name" labels everything that matches no rule.

def load_rules(path="categories.json"):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def category_for(name, bank, rules):
    text = f"{name or ''} {bank or ''}".lower()
    for category, keywords in rules.items():
        if category.startswith("_"):          # settings such as "_default", not categories
            continue
        if any(k.lower() in text for k in keywords):
            return category
    default = rules.get("_default")           # optional catch-all, e.g. "_default": "School vendors"
    return default if isinstance(default, str) else None


def apply_categories(conn, rules):
    """(Re)categorize every money-out transaction. Returns how many changed."""
    if not rules:
        return 0
    changed = 0
    rows = conn.execute("SELECT id, counterparty_name, counterparty_bank, category "
                        "FROM transactions WHERE type='debit'").fetchall()
    for row in rows:
        cat = category_for(row["counterparty_name"], row["counterparty_bank"], rules)
        if cat != row["category"]:
            conn.execute("UPDATE transactions SET category=? WHERE id=?", (cat, row["id"]))
            changed += 1
    conn.commit()
    return changed


def spending_by_category(conn):
    """Same spending rule as monthly_summary (own-account moves cost only their fee),
    split by category, so the numbers add up to the monthly totals."""
    return conn.execute("""
        SELECT substr(date, 1, 7) AS month,
               CASE WHEN is_internal=1 THEN 'Transfer fees' ELSE COALESCE(category, 'Other') END AS cat,
               ROUND(SUM(CASE WHEN is_internal=1 THEN fee ELSE amount + fee END), 2) AS spent
        FROM transactions WHERE type='debit'
        GROUP BY month, cat HAVING spent > 0
        ORDER BY month DESC, spent DESC""").fetchall()
