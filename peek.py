"""Show how your real emails are laid out, so the parsers can be matched to them.

    python peek.py --review      # emails the program couldn't parse (from tracker.db)
    python peek.py --transfers   # latest real OPay and Paga transfer emails (asks app password)

Long numbers and email addresses are masked automatically. Names are NOT masked,
so replace any names (yours and other people's) with XXXX before sharing the output.
"""
import getpass
import json
import os
import re
import sqlite3
import sys

from parsers import parse_opay, parse_paga, to_text


def mask(s):
    s = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "<email>", s)
    return re.sub(r"\d{6,}", lambda m: "X" * len(m.group()), s)


def show(label, text, limit=2500):
    print(f"\n===== {label} =====")
    for line in mask(text)[:limit].splitlines():
        print("|" + line.replace("\t", "<TAB>"))


def peek_review(db="tracker.db"):
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT subject, MIN(received_at), body FROM needs_review GROUP BY subject").fetchall()
    for subject, when, body in rows:
        show(f"REVIEW: {subject!r} ({when[:10]})", to_text(body or ""))


def peek_transfers(box, cfg):
    import imap_client
    ids = imap_client.list_message_ids(box, cfg["senders"], cfg.get("since_days", 120))
    found = {}
    for mid in reversed(ids):                       # newest first
        m = imap_client.get_message(box, mid)
        for name, parser in (("OPAY", parse_opay), ("PAGA", parse_paga)):
            if name not in found and any(m[k] and parser(m[k]) for k in ("plain", "html")):
                found[name] = m
        if len(found) == 2:
            break
    for name, m in found.items():
        print(f"\n##### {name}: sender = {m['from']}")
        for kind in ("plain", "html"):
            if m[kind]:
                show(f"{name} - {kind} version, as the program sees it", to_text(m[kind]))
    if not found:
        print("No OPay/Paga transfer emails found.")


if __name__ == "__main__":
    if "--review" in sys.argv:
        peek_review()
    elif "--transfers" in sys.argv:
        import imap_client
        cfg = json.load(open("config.json", encoding="utf-8"))
        pw = os.environ.get("GMAIL_APP_PASSWORD") or getpass.getpass("Gmail app password: ")
        box = imap_client.connect(cfg["email"], pw.replace(" ", ""))
        try:
            peek_transfers(box, cfg)
        finally:
            box.logout()
    else:
        print(__doc__)
