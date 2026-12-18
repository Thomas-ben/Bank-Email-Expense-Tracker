"""Fetch new bank emails from Gmail, parse them, and save them.

    python sync.py            # fetch + parse + save, then print the summary
    python sync.py --summary  # just print the summary
    python sync.py --reflag   # re-apply own_names/own_accounts to saved data, then print the summary
    python sync.py --categories  # monthly spending split by category (rules in categories.json)
    python sync.py --reparse  # re-try the "needs review" emails with the current parsers (no re-download)
"""
import json
import sys

import gmail_client
import tracker
from parsers import is_ignorable, is_internal, parse_email


def load_config(path="config.json"):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _completeness(tx):
    return sum(v not in (None, "", 0.0, False) for v in tx.values())


def process_message(conn, msg, own_names, own_accounts, strict=False):
    """Parse one fetched message and store it. Returns 'saved', 'ignored' or 'review'.
    Emails often come in plain-text and HTML versions that can lay things out
    differently, so we parse both and keep whichever result has more fields filled."""
    results = [parse_email(b, own_names, own_accounts, strict) for b in (msg["plain"], msg["html"]) if b]
    results = [r for r in results if r]
    if results:
        tx = max(results, key=_completeness)
        tracker.save_transaction(conn, msg["id"], tx, msg["received_at"])
        return "saved"
    if any(is_ignorable(b) for b in (msg["plain"], msg["html"]) if b):
        tracker.save_ignored(conn, msg["id"], msg["received_at"], msg["subject"])
        return "ignored"
    tracker.save_for_review(conn, msg["id"], msg["received_at"], msg["subject"],
                            msg["plain"] or msg["html"] or "")
    return "review"


def print_summary(conn):
    rows = tracker.monthly_summary(conn)
    print(f"\n{'Month':<9}{'Income':>14}{'Spending':>14}{'Own-acct out':>16}{'Own-acct in':>16}")
    for r in rows:
        print(f"{r['month']:<9}{r['income']:>14,.2f}{r['spending']:>14,.2f}"
              f"{r['own_out']:>16,.2f}{r['own_in']:>16,.2f}")


def run_sync(conn, cfg, list_ids, fetch):
    """Shared loop: works for both IMAP and the Gmail API."""
    ids = list_ids()
    counts = {"saved": 0, "ignored": 0, "review": 0, "skipped": 0}
    print(f"Found {len(ids)} matching emails. Downloading new ones (this can take a minute)...")
    for n, msg_id in enumerate(ids, 1):
        if tracker.already_seen(conn, msg_id):
            counts["skipped"] += 1
        else:
            msg = fetch(msg_id)
            counts[process_message(conn, msg, set(cfg["own_names"]), set(cfg["own_accounts"]),
                                   cfg.get("own_names_strict", False))] += 1
        if n % 10 == 0 or n == len(ids):
            print(f"  {n}/{len(ids)} done", flush=True)
    print(f"Found {len(ids)} emails: {counts['saved']} saved, {counts['ignored']} ignored (not transactions), "
          f"{counts['review']} need review, {counts['skipped']} already done.")
    return counts


def reflag(conn, cfg):
    """Re-check every saved transaction against the current own_names / own_accounts."""
    names, accounts = set(cfg["own_names"]), set(cfg["own_accounts"])
    changed = 0
    for row in conn.execute("SELECT id, counterparty_name, counterparty_account, is_internal FROM transactions").fetchall():
        flag = int(is_internal({"counterparty_name": row["counterparty_name"],
                                "counterparty_account": row["counterparty_account"]}, names, accounts,
                               cfg.get("own_names_strict", False)))
        if flag != row["is_internal"]:
            conn.execute("UPDATE transactions SET is_internal=? WHERE id=?", (flag, row["id"]))
            changed += 1
    conn.commit()
    print(f"Re-checked all transactions: {changed} changed.")


def reparse_review(conn, cfg):
    """Re-try the emails stored in needs_review with the current parsers (no re-download)."""
    names, accounts = set(cfg["own_names"]), set(cfg["own_accounts"])
    outcomes = {"saved": 0, "ignored": 0, "review": 0}
    for row in conn.execute("SELECT gmail_id, received_at, subject, body FROM needs_review").fetchall():
        msg = {"id": row["gmail_id"], "received_at": row["received_at"], "subject": row["subject"],
               "plain": row["body"], "html": None}
        outcome = process_message(conn, msg, names, accounts, cfg.get("own_names_strict", False))
        if outcome in ("saved", "ignored"):
            conn.execute("DELETE FROM needs_review WHERE gmail_id=?", (row["gmail_id"],))
            conn.commit()
        outcomes[outcome] += 1
    print(f"Re-tried the review emails: {outcomes['saved']} saved, {outcomes['ignored']} ignored, "
          f"{outcomes['review']} still need review.")


def sync_from_mailbox(conn):
    cfg = load_config()
    if cfg.get("method", "imap") == "gmail_api":
        service = gmail_client.get_service()
        run_sync(conn, cfg,
                 lambda: gmail_client.list_message_ids(service, cfg["gmail_query"]),
                 lambda i: gmail_client.get_message(service, i))
    else:
        import getpass
        import os
        import imap_client
        password = os.environ.get("GMAIL_APP_PASSWORD") or getpass.getpass("Gmail app password: ")
        box = imap_client.connect(cfg["email"], password.replace(" ", ""))
        try:
            run_sync(conn, cfg,
                     lambda: imap_client.list_message_ids(box, cfg["senders"], cfg.get("since_days", 120)),
                     lambda i: imap_client.get_message(box, i))
        finally:
            box.logout()


def print_categories(conn):
    month = None
    for r in tracker.spending_by_category(conn):
        if r["month"] != month:
            month = r["month"]
            print(f"\n{month}")
        print(f"  {r['cat']:<26}{r['spent']:>14,.2f}")


def main():
    conn = tracker.connect()
    args = sys.argv[1:]
    if "--reparse" in args:
        reparse_review(conn, load_config())
    elif "--reflag" in args:
        reflag(conn, load_config())
    elif not any(a in args for a in ("--summary", "--categorize", "--categories")):
        sync_from_mailbox(conn)
    changed = tracker.apply_categories(conn, tracker.load_rules())
    if changed:
        print(f"Categorized {changed} transactions.")
    print_summary(conn)
    if "--categories" in args:
        print_categories(conn)


if __name__ == "__main__":
    main()
