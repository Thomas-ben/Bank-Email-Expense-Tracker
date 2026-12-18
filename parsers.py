"""Parsers for OPay and Paga transfer alert emails.

Each parser takes the email body (plain text or HTML) and returns a dict,
or None if the email is not a transaction it understands.
Times are naive (as printed in the email, i.e. Nigerian local time).
"""
import re
from datetime import datetime
from html import unescape

NAIRA = r"[₦N]\s*([\d,]+(?:\.\d{1,2})?)"


def to_text(body: str) -> str:
    """Turn an HTML or plain-text email body into clean text lines."""
    body = re.sub(r"(?i)<br\s*/?>|</p>|</tr>|</div>|</h\d>", "\n", body)
    body = re.sub(r"(?i)</td>|</th>", "\t", body)
    body = re.sub(r"<[^>]+>", "", body)
    body = unescape(body).replace("\xa0", " ")
    return re.sub(r"[ ]+\n", "\n", body)


def money(s: str) -> float:
    return float(s.replace(",", ""))


def _grab(pattern: str, text: str, flags=re.MULTILINE):
    m = re.search(pattern, text, flags)
    if not m:
        return None
    value = m.group(1).strip()
    return value or None


# ---- Tolerant label/value reading --------------------------------------------
# Real emails lay "Label  Value" out in different ways: same line, next line,
# separate table cells, or separated by runs of spaces. We split the email into
# tokens and take the token after a label (unless that token is itself a label,
# which means the value was empty).
def _cells(text: str):
    return [t.strip() for t in re.split(r"[\t\n\r]+| {2,}", text) if t.strip()]


def _lab(s: str) -> str:
    return s.lower().strip().rstrip(":").strip()


def field(tokens, label, known_labels):
    want = _lab(label)
    for i, tok in enumerate(tokens):
        low = tok.lower()
        if _lab(tok) == want:                         # label on its own
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if nxt is None or _lab(nxt) in known_labels or _lab(nxt.split(":")[0]) in known_labels:
                return None                           # value was empty
            return nxt
        if low.startswith(want + ":"):                # "Name:JOHN" on one line
            return tok[len(want) + 1:].strip() or None
    return None


def _naira(value):
    m = re.search(NAIRA, value or "")
    return money(m.group(1)) if m else None


def _parse_date(raw):
    if not raw:
        return None
    s = re.sub(r"\s+", " ", raw).strip()
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s).title().replace(" At ", " ")
    for fmt in ("%b %d, %Y %H:%M:%S", "%b %d %Y %I:%M %p", "%b %d, %Y %I:%M %p", "%b %d %Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _account(value):
    if not value:
        return None
    m = re.fullmatch(r"[\dXx*]{6,}", value.replace(" ", ""))
    return m.group(0) if m else None


OPAY_LABELS = {"name", "bank", "account number", "amount", "transaction no.", "transaction no",
               "transaction date", "transfer details"}
PAGA_LABELS = {"amount", "transaction details", "transaction id", "date", "payment source", "note",
               "fees & taxes", "available balance", "recipient details", "bank name",
               "account number", "account name"}


def parse_opay(body: str):
    text = to_text(body)
    m = re.search(r"Your transfer of\s*" + NAIRA + r"\s*is successful", text)
    if not m:
        return None
    tk = _cells(text)
    balance = _grab(r"available balance is\s*" + NAIRA, text)
    raw_date = field(tk, "Transaction Date", OPAY_LABELS) or _grab(r"Transaction Date:\s*(.+)$", text)
    when = _parse_date(raw_date)
    return {
        "source": "opay",
        "type": "debit",
        "amount": money(m.group(1)),
        "fee": 0.0,
        "balance_after": money(balance) if balance else None,
        "date": when.isoformat() if when else None,
        "counterparty_name": field(tk, "Name", OPAY_LABELS),
        "counterparty_bank": field(tk, "Bank", OPAY_LABELS),
        "counterparty_account": _account(field(tk, "Account Number", OPAY_LABELS)),
        "reference": field(tk, "Transaction No.", OPAY_LABELS),
    }


def parse_paga(body: str):
    text = to_text(body)
    if "Money Out" not in text or "Payment Source" not in text:
        return None
    tk = _cells(text)
    amount = _naira(field(tk, "Amount", PAGA_LABELS)) or _naira(_grab(r"Amount\s*(" + NAIRA + ")", text))
    if amount is None:
        return None
    fee = _naira(field(tk, "Fees & Taxes", PAGA_LABELS))
    balance = _naira(field(tk, "Available Balance", PAGA_LABELS))
    when = _parse_date(field(tk, "Date", PAGA_LABELS) or _grab(r"^Date[ \t]+(.+)$", text))
    return {
        "source": "paga",
        "type": "debit",
        "amount": amount,
        "fee": fee or 0.0,
        "balance_after": balance,
        "date": when.isoformat() if when else None,
        "counterparty_name": field(tk, "Account Name", PAGA_LABELS),
        "counterparty_bank": field(tk, "Bank Name", PAGA_LABELS),
        "counterparty_account": _account(field(tk, "Account Number", PAGA_LABELS)),
        "reference": field(tk, "Transaction ID", PAGA_LABELS),
    }


def _amount(value):
    """Like _naira, but the currency symbol is optional (Paga prints some balances without it)."""
    m = re.search(r"([\d,]+(?:\.\d{1,2})?)", value or "")
    return money(m.group(1)) if m else None


PAGA_CREDIT_LABELS = {"amount", "transaction details", "transaction id", "date",
                      "external reference", "note", "available balance"}
OPAY_PAYMENT_LABELS = {"payment details", "transaction no.", "transaction no", "merchant name",
                       "merchant order number", "transaction date"}


def parse_paga_credit(body: str):
    """Paga 'Incoming Money Transfer' email (money coming in)."""
    text = to_text(body)
    if "You just received a money transfer" not in text:
        return None
    tk = _cells(text)
    amount = _amount(field(tk, "Amount", PAGA_CREDIT_LABELS))
    if amount is None:
        return None
    sentence_name = _grab(r"received a money transfer from[ \t]+([^\n]+?)\.?[ \t]*$", text)
    note = field(tk, "Note", PAGA_CREDIT_LABELS)
    note_name = re.sub(r"(?i)^transfer from\s+", "", note).strip() if note else None
    when = _parse_date(field(tk, "Date", PAGA_CREDIT_LABELS))
    return {
        "source": "paga",
        "type": "credit",
        "amount": amount,
        "fee": 0.0,
        "balance_after": _amount(field(tk, "Available Balance", PAGA_CREDIT_LABELS)),
        "date": when.isoformat() if when else None,
        "counterparty_name": note_name or sentence_name,
        "alt_name": sentence_name if note_name else None,   # used only to spot your own accounts
        "counterparty_bank": None,
        "counterparty_account": None,
        "reference": field(tk, "Transaction ID", PAGA_CREDIT_LABELS),
    }


def parse_opay_payment(body: str):
    """OPay 'Payment Successful' email (paying a merchant)."""
    text = to_text(body)
    m = re.search(r"Your payment of\s*" + NAIRA + r"\s*is successful", text)
    if not m:
        return None
    tk = _cells(text)
    balance = _grab(r"available balance is\s*" + NAIRA, text)
    when = _parse_date(field(tk, "Transaction Date", OPAY_PAYMENT_LABELS))
    return {
        "source": "opay",
        "type": "debit",
        "amount": money(m.group(1)),
        "fee": 0.0,
        "balance_after": money(balance) if balance else None,
        "date": when.isoformat() if when else None,
        "counterparty_name": field(tk, "Merchant Name", OPAY_PAYMENT_LABELS),
        "counterparty_bank": None,
        "counterparty_account": None,
        "reference": field(tk, "Transaction No.", OPAY_PAYMENT_LABELS),
    }


# Emails that are NOT transactions. They are filed as "ignored" so they stop
# cluttering the needs-review list.
IGNORE_MARKERS = [
    "You Received a Payment Request",                 # someone asked you to pay; no money moved
    "Your KYC limit stopped this transaction",        # failed attempt
    "Proof of Address Verification failed",
    "Your account has been refunded",                 # failed airtime purchase refunded
]


def is_ignorable(body: str) -> bool:
    low = to_text(body or "").lower()
    return any(m.lower() in low for m in IGNORE_MARKERS)


PARSERS = [parse_opay, parse_paga, parse_paga_credit, parse_opay_payment]

# ---- Internal transfers (moving your own money between your own accounts) ----
# Fill these in with YOUR details. Names are matched ignoring case and word
# order, and extra middle names are fine ("BEN JAMES SMITH" matches "SMITH BEN").
OWN_NAMES = {"FIRSTNAME LASTNAME"}      # your name as banks print it
OWN_ACCOUNTS = set()                    # e.g. {"0123456789", "9012345678"}


def _tokens(name: str) -> set:
    return set(re.sub(r"[^A-Za-z ]", " ", name).upper().split())


def is_internal(tx: dict, own_names=None, own_accounts=None, strict=False) -> bool:
    """True if the other side of this transfer is one of your own accounts.
    strict=True: the name parts must match exactly (any order). Use it if a relative who shares
    two of your names is being mistaken for you."""
    own_names = OWN_NAMES if own_names is None else own_names
    own_accounts = OWN_ACCOUNTS if own_accounts is None else own_accounts

    acct = tx.get("counterparty_account")
    if acct and acct in own_accounts:
        return True

    other = tx.get("counterparty_name")
    if other:
        other_tokens = _tokens(other)
        for mine in own_names:
            mine_tokens = _tokens(mine)
            # Both sides need at least 2 name parts, so a single common first
            # name can't match. Either side may be the shorter version
            # ("SMITH BEN" vs "BEN JAMES SMITH").
            if len(mine_tokens) >= 2 and len(other_tokens) >= 2:
                if strict:
                    if mine_tokens == other_tokens:
                        return True
                elif mine_tokens <= other_tokens or other_tokens <= mine_tokens:
                    return True
    return False


def expense_amount(tx: dict) -> float:
    """What this transaction really cost you.
    Internal transfers cost nothing except the fee (e.g. Paga's NGN 10.75);
    everything else costs amount + fee. Credits cost 0."""
    if tx["type"] != "debit":
        return 0.0
    if tx.get("is_internal"):
        return tx.get("fee", 0.0)
    return tx["amount"] + tx.get("fee", 0.0)


def parse_email(body: str, own_names=None, own_accounts=None, strict=False):
    """Try each parser; return the first match, or None (send to 'needs review')."""
    for parser in PARSERS:
        result = parser(body)
        if result:
            result["is_internal"] = is_internal(result, own_names, own_accounts, strict) or (
                bool(result.get("alt_name"))
                and is_internal({**result, "counterparty_name": result["alt_name"]}, own_names, own_accounts, strict))
            return result
    return None


# ---------------------------------------------------------------- tests
if __name__ == "__main__":
    opay = """Dear ,
Your transfer of ₦1,550.00 is successful. Your available balance is ₦29,879.96.


Transfer Details:
Name:
Bank:Guaranty Trust Bank
Account Number:
Amount:₦1,550.00
Transaction No.:
Transaction Date:Dec 15th, 2026 14:36:48"""

    paga1 = """Money Out
Hello ,
Your money transfer to was successful. See details below:
Amount
₦3,500.00
Transaction Details
Transaction ID
Date\tNOV 27 2026 at 8:15 PM
Payment Source\tWALLET....3524
Note\tSent from my Paga NGN account
Fees & Taxes\t₦10.75
Available Balance\t₦427,575.73
Recipient Details
Bank Name\tOpay
Account Number\t
Account Name\t"""

    paga2 = """Money Out
Hello ,
Your money transfer to was successful. See details below:
Amount
₦1,550.00
Transaction Details
Transaction ID\t
Date\tNOV 24 2026 at 3:57 PM
Payment Source\tWALLET....3524
Note\tSent from my Paga NGN account
Fees & Taxes\t₦10.75
Available Balance\t₦456,884.86
Recipient Details
Bank Name\tOpay
Account Number\tAccount Name\tJOHN DOE"""

    opay_html = (
        "<p>Your transfer of &#8358;1,550.00 is successful. Your available "
        "balance is &#8358;29,879.96.</p><table><tr><td>Name:</td><td>JANE DOE</td></tr>"
        "<tr><td>Bank:</td><td>Guaranty Trust Bank</td></tr>"
        "<tr><td>Transaction No.:</td><td>2612150001</td></tr>"
        "<tr><td>Transaction Date:</td><td>Dec 15th, 2026 14:36:48</td></tr></table>"
    )

    def check(label, got, want):
        ok = got == want
        print(("PASS" if ok else "FAIL"), label, "" if ok else f"\n   got  {got}\n   want {want}")
        return ok

    r = []
    o = parse_email(opay)
    r += [check("opay source", o["source"], "opay"),
          check("opay amount", o["amount"], 1550.0),
          check("opay balance", o["balance_after"], 29879.96),
          check("opay date", o["date"], "2026-12-15T14:36:48"),
          check("opay bank", o["counterparty_bank"], "Guaranty Trust Bank"),
          check("opay blank name -> None", o["counterparty_name"], None),
          check("opay blank ref -> None", o["reference"], None)]

    p1 = parse_email(paga1)
    r += [check("paga1 source", p1["source"], "paga"),
          check("paga1 amount", p1["amount"], 3500.0),
          check("paga1 fee", p1["fee"], 10.75),
          check("paga1 balance", p1["balance_after"], 427575.73),
          check("paga1 date", p1["date"], "2026-11-27T20:15:00"),
          check("paga1 bank", p1["counterparty_bank"], "Opay"),
          check("paga1 blank ref -> None (not 'Date')", p1["reference"], None)]

    p2 = parse_email(paga2)
    r += [check("paga2 amount", p2["amount"], 1550.0),
          check("paga2 date", p2["date"], "2026-11-24T15:57:00"),
          check("paga2 name", p2["counterparty_name"], "JOHN DOE")]

    h = parse_email(opay_html)
    r += [check("opay html amount", h["amount"], 1550.0),
          check("opay html name", h["counterparty_name"], "JANE DOE"),
          check("opay html ref", h["reference"], "2612150001")]

    r += [check("unrelated email -> None", parse_email("Your OTP is 123456"), None)]

    # ---- internal-transfer tests ----
    me = {"BEN JAMES SMITH"}
    tx = lambda name, acct=None: {"type": "debit", "amount": 100.0, "fee": 10.75,
                                  "counterparty_name": name, "counterparty_account": acct}
    r += [check("internal: other side prints only two of your three names", is_internal(tx("SMITH BEN"), me, set()), True),
          check("internal: name, different word order", is_internal(tx("SMITH BEN"), me, set()), True),
          check("internal: extra middle name", is_internal(tx("Ben James Smith"), me, set()), True),
          check("internal: other person", is_internal(tx("JOHN DOE"), me, set()), False),
          check("internal: blank name", is_internal(tx(None), me, set()), False),
          check("internal: matches own account number", is_internal(tx(None, "0123456789"), me, {"0123456789"}), True),
          check("internal: single-word counterparty never matches", is_internal(tx("BEN"), me, set()), False),
          check("internal: single-word own name never matches", is_internal(tx("BEN OKAFOR"), {"BEN"}, set()), False)]
    t = tx("SMITH BEN"); t["is_internal"] = True
    r += [check("expense: internal costs only the fee", expense_amount(t), 10.75),
          check("expense: normal transfer = amount + fee", expense_amount(tx("JOHN DOE")), 110.75)]
    pi = parse_email(paga2.replace("JOHN DOE", "SMITH BEN"), own_names=me, own_accounts=set())
    r += [check("parse_email sets is_internal=True", pi["is_internal"], True),
          check("parse_email sets is_internal=False", p2["is_internal"], False)]

    # ---- layout-variation tests (real emails differ from pasted samples) ----
    paga_nl = ("Money Out\nHello X,\nAmount\n\u20a63,500.00\nTransaction Details\nTransaction ID\n7XK2Q\nDate\n"
               "NOV 27 2026 at 8:15 PM\nPayment Source\nWALLET....3524\nNote\nSent\nFees & Taxes\n\u20a610.75\n"
               "Available Balance\n\u20a6427,575.73\nRecipient Details\nBank Name\nOpay\nAccount Number\n9012345678\n"
               "Account Name\nJANE ROE\n")
    q = parse_email(paga_nl)
    r += [check("paga newline layout: name", q["counterparty_name"], "JANE ROE"),
          check("paga newline layout: bank", q["counterparty_bank"], "Opay"),
          check("paga newline layout: fee", q["fee"], 10.75),
          check("paga newline layout: date", q["date"], "2026-11-27T20:15:00"),
          check("paga newline layout: account", q["counterparty_account"], "9012345678"),
          check("paga newline layout: reference", q["reference"], "7XK2Q")]
    paga_sp = paga_nl.replace("\nDate\n", "\nDate      ").replace("\nFees & Taxes\n", "\nFees & Taxes      ").replace("\nAccount Name\n", "\nAccount Name    ")
    q = parse_email(paga_sp)
    r += [check("paga multi-space layout: date+fee+name", (q["date"], q["fee"], q["counterparty_name"]),
                ("2026-11-27T20:15:00", 10.75, "JANE ROE"))]
    opay_nl = ("Your transfer of \u20a61,550.00 is successful. Your available balance is \u20a629,879.96.\n"
               "Transfer Details:\nName:\nJANE DOE\nBank:\nZenith Bank\nAccount Number:\n2012345678\n"
               "Amount:\n\u20a61,550.00\nTransaction No.:\n2612150001\nTransaction Date:\nDec 15th, 2026 14:36:48\n")
    q = parse_email(opay_nl)
    r += [check("opay newline layout", (q["counterparty_name"], q["counterparty_bank"], q["counterparty_account"], q["reference"], q["date"]),
                ("JANE DOE", "Zenith Bank", "2012345678", "2612150001", "2026-12-15T14:36:48"))]
    opay_div = ("<div>Your transfer of &#8358;1,550.00 is successful. Your available balance is &#8358;29,879.96.</div>"
                "<div>Name:</div><div>JANE DOE</div><div>Bank:</div><div>Zenith Bank</div>"
                "<div>Transaction Date:</div><div>Dec 15th, 2026 14:36:48</div>")
    q = parse_email(opay_div)
    r += [check("opay div layout", (q["counterparty_name"], q["counterparty_bank"]), ("JANE DOE", "Zenith Bank"))]
    q = parse_email("Your transfer of \u20a6500.00 is successful.\nName:\nBank:Zenith Bank\nTransaction Date:Dec 15th, 2026 14:36:48")
    r += [check("empty name stays None, bank still read", (q["counterparty_name"], q["counterparty_bank"]), (None, "Zenith Bank"))]

    # ---- real-layout tests: Paga money-in, OPay merchant payment, ignorable emails ----
    paga_credit = ("Paga\n\nIncoming Transfer Image\n\nIncoming Money Transfer\n\nHello BEN,\n"
                   "You just received a money transfer from CHIDI JAMES OBI.\nSee details below:\n\n"
                   "Amount\n\n\u20a6120,000.00\n\nTransaction Details\n-------------------\n\nTransaction ID\nRXXYG\n\n"
                   "Date\nOCT 03, 2026 8:34 PM\n\nExternal Reference\nABC123\n\nNote\n"
                   "Transfer from CHIDI JAMES OBI\n\nAvailable Balance\n120,051.49\n\n"
                   "Facebook ( https://www.facebook.com/mypaga/ )\n")
    mine = {"OBI CHIDI JAMES"}
    c = parse_email(paga_credit, own_names=mine, own_accounts=set())
    r += [check("paga credit: type/amount", (c["type"], c["amount"]), ("credit", 120000.0)),
          check("paga credit: balance without naira sign", c["balance_after"], 120051.49),
          check("paga credit: date", c["date"], "2026-10-03T20:34:00"),
          check("paga credit: reference + name", (c["reference"], c["counterparty_name"]),
                ("RXXYG", "CHIDI JAMES OBI")),
          check("paga credit from your own name -> internal", c["is_internal"], True),
          check("paga credit from someone else -> not internal",
                parse_email(paga_credit, own_names={"BEN JAMES SMITH"}, own_accounts=set())["is_internal"], False)]
    other = paga_credit.replace("CHIDI JAMES OBI", "ADA OBI").replace("120,000.00", "5,000.00")
    r += [check("paga credit from other person: amount/name/internal",
                (lambda x: (x["amount"], x["counterparty_name"], x["is_internal"]))(parse_email(other, mine, set())),
                (5000.0, "ADA OBI", False))]
    opay_pay = ("    Dear BEN,\n   Your payment of\n   \u20a633,000.00\n   is successful.\n   Your available balance is\n"
                "   \u20a690,723.52 .\n   Payment Details:\n   Transaction No.:\n   \n   ABC123456789\n"
                "   Merchant Name:\n   \n   ACME STORES\n   Merchant Order Number:\n   \n   C-DIH508N\n"
                "   Transaction Date:\n   \n   Dec 4th, 2026 14:02:04\n")
    p = parse_email(opay_pay, mine, set())
    r += [check("opay payment: amount/type/balance", (p["amount"], p["type"], p["balance_after"]), (33000.0, "debit", 90723.52)),
          check("opay payment: merchant/ref/date", (p["counterparty_name"], p["reference"], p["date"]),
                ("ACME STORES", "ABC123456789", "2026-12-04T14:02:04")),
          check("opay payment: not internal", p["is_internal"], False)]
    req = "You Received a Payment Request!\nHello X, you just received a payment request from Y.\n\u20a624,700.00"
    r += [check("payment request is ignorable, not a transaction", (is_ignorable(req), parse_email(req)), (True, None)),
          check("KYC failure is ignorable", is_ignorable("Your KYC limit stopped this transaction!"), True),
          check("a real transfer is NOT ignorable", is_ignorable(opay), False)]

    # ---- strict name matching ----
    me3 = {"OBI CHIDI JAMES"}
    rel = {"type": "credit", "amount": 1.0, "counterparty_name": "CHIDI OBI"}
    same = {"type": "credit", "amount": 1.0, "counterparty_name": "CHIDI JAMES OBI"}
    r += [check("default: relative sharing two of your names matches (the known risk)", is_internal(rel, me3, set()), True),
          check("strict: relative sharing two names does NOT match", is_internal(rel, me3, set(), strict=True), False),
          check("strict: your full name in another order matches", is_internal(same, me3, set(), strict=True), True),
          check("strict flows through parse_email",
                (parse_email(paga_credit.replace("CHIDI JAMES OBI", "CHIDI OBI"), me3, set(), True)["is_internal"],
                 parse_email(paga_credit.replace("CHIDI JAMES OBI", "CHIDI OBI"), me3, set(), False)["is_internal"]),
                (False, True))]
    print(f"\n{sum(r)}/{len(r)} passed")
