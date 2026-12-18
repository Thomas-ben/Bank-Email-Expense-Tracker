"""Read Gmail over IMAP with an app password. No Google Cloud project or card needed.

Gives the same message dicts as gmail_client.get_message, so sync/parsers don't care
which one is used. The mailbox is opened READ-ONLY and this code never sends mail.
"""
import email
import imaplib
from datetime import datetime, timedelta, timezone
from email import policy
from email.utils import parsedate_to_datetime

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def connect(address, app_password, mailbox="INBOX", imap_cls=imaplib.IMAP4_SSL):
    conn = imap_cls("imap.gmail.com", 993)
    conn.login(address, app_password)
    status, _ = conn.select(mailbox, readonly=True)   # readonly: nothing gets marked as read
    if status != "OK":
        raise RuntimeError(f"Could not open mailbox {mailbox!r}")
    return conn


def _imap_date(days_back):
    d = datetime.now(timezone.utc) - timedelta(days=days_back)
    return f"{d.day:02d}-{MONTHS[d.month - 1]}-{d.year}"    # e.g. 05-Sep-2026


def list_message_ids(conn, senders, since_days=120):
    """IDs of emails whose From header contains any of `senders` (a name or address)."""
    uids = set()
    for sender in senders:
        status, data = conn.uid("search", None, "FROM", sender, "SINCE", _imap_date(since_days))
        if status == "OK" and data and data[0]:
            uids.update(int(u) for u in data[0].split())
    return [f"imap:{u}" for u in sorted(uids)]


def get_message(conn, msg_id):
    uid = msg_id.split(":", 1)[1]
    status, data = conn.uid("fetch", uid, "(BODY.PEEK[])")   # PEEK: don't mark as read
    if status != "OK" or not data or not data[0]:
        raise RuntimeError(f"Could not fetch {msg_id}")
    msg = email.message_from_bytes(data[0][1], policy=policy.default)

    def body(kind):
        part = msg.get_body(preferencelist=(kind,))
        return part.get_content() if part else None

    try:
        received = parsedate_to_datetime(msg["Date"]).astimezone(timezone.utc)
    except (TypeError, ValueError):
        received = datetime.now(timezone.utc)
    return {
        "id": msg_id,
        "subject": str(msg["Subject"] or ""),
        "from": str(msg["From"] or ""),
        "received_at": received.isoformat(),
        "plain": body("plain"),
        "html": body("html"),
    }
