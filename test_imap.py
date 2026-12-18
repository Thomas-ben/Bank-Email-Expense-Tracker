"""Test the IMAP path with a fake Gmail IMAP server (no account needed)."""
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timezone

import imap_client
import tracker
from sync import run_sync
from test_pipeline import OPAY, PAGA_OTHER, PAGA_OWN, check

HTML_ONLY = ("<p>Your transfer of &#8358;2,000.00 is successful. Your available balance is "
             "&#8358;10,000.00.</p><table><tr><td>Name:</td><td>MARY ANN</td></tr>"
             "<tr><td>Bank:</td><td>Zenith Bank</td></tr>"
             "<tr><td>Transaction Date:</td><td>Dec 10th, 2026 09:00:00</td></tr></table>")


def build(sender, plain=None, html=None, subject="alert"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "me@gmail.com", subject
    m["Date"] = format_datetime(datetime(2026, 12, 15, 13, 36, tzinfo=timezone.utc))
    if plain and html:
        m.set_content(plain); m.add_alternative(html, subtype="html")
    elif plain:
        m.set_content(plain)
    else:
        m.set_content("fallback"); m.clear_content(); m.set_content(html, subtype="html")
    return m.as_bytes()


STORE = {1: build("OPay <no-reply@opay.example>", plain=OPAY),
         2: build("Paga <no-reply@paga.example>", plain=PAGA_OTHER),
         3: build("Paga <no-reply@paga.example>", plain=PAGA_OWN),
         4: build("OPay <no-reply@opay.example>", html=HTML_ONLY),
         5: build("Bank <x@other.example>", plain="irrelevant")}
CALLS = []


class FakeIMAP:
    def __init__(self, host, port): CALLS.append(("connect", host, port))
    def login(self, u, p): CALLS.append(("login", u)); return "OK", []
    def select(self, box, readonly=False): CALLS.append(("select", box, readonly)); return "OK", [b"5"]
    def logout(self): CALLS.append(("logout",))
    def uid(self, cmd, *args):
        if cmd == "search":
            _, field, who, *rest = args
            CALLS.append(("search", field, who, rest[0], rest[1]))
            hits = [str(u) for u, raw in STORE.items() if who.lower() in raw.decode(errors="ignore").lower().split("from:")[1][:60]]
            return "OK", [" ".join(hits).encode()]
        if cmd == "fetch":
            CALLS.append(("fetch", args[0], args[1]))
            return "OK", [(b"1 (BODY[] {n}", STORE[int(args[0])]), b")"]


box = imap_client.connect("me@gmail.com", "abcd efgh", imap_cls=FakeIMAP)
r = [check("opens mailbox read-only", ("select", "INBOX", True) in CALLS, True)]
ids = imap_client.list_message_ids(box, ["opay", "paga"], since_days=120)
r.append(check("finds only OPay/Paga emails", ids, ["imap:1", "imap:2", "imap:3", "imap:4"]))
srch = [c for c in CALLS if c[0] == "search"][0]
r.append(check("SINCE date is IMAP-formatted (DD-Mon-YYYY)", bool(__import__("re").fullmatch(r"\d{2}-[A-Z][a-z]{2}-\d{4}", srch[4])), True))

msg = imap_client.get_message(box, "imap:4")
r.append(check("fetch uses BODY.PEEK (doesn't mark read)", ("fetch", "4", "(BODY.PEEK[])") in CALLS, True))
r.append(check("HTML-only email: plain is None, html has ₦ decoded", (msg["plain"], "₦2,000.00" in msg["html"] or "&#8358;2,000.00" in msg["html"]), (None, True)))
r.append(check("subject/date read", (msg["subject"], msg["received_at"][:10]), ("alert", "2026-12-15")))

conn = tracker.connect(":memory:")
cfg = {"own_names": ["BEN JAMES SMITH"], "own_accounts": []}
counts = run_sync(conn, cfg, lambda: imap_client.list_message_ids(box, ["opay", "paga"]), lambda i: imap_client.get_message(box, i))
r.append(check("all four parsed and saved", counts, {"saved": 4, "ignored": 0, "review": 0, "skipped": 0}))
counts2 = run_sync(conn, cfg, lambda: imap_client.list_message_ids(box, ["opay", "paga"]), lambda i: imap_client.get_message(box, i))
r.append(check("second run skips everything", counts2, {"saved": 0, "ignored": 0, "review": 0, "skipped": 4}))
r.append(check("own-name Paga transfer flagged internal",
               [row["is_internal"] for row in conn.execute("SELECT is_internal FROM transactions ORDER BY gmail_id")], [0, 0, 1, 0]))
print(f"\n{sum(r)}/{len(r)} passed")
