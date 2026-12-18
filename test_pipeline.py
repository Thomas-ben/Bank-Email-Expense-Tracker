"""End-to-end test using a fake Gmail service (no Google account needed)."""
import base64
import tracker
import gmail_client
from sync import process_message

OPAY = """Dear ,
Your transfer of ₦1,550.00 is successful. Your available balance is ₦29,879.96.

Transfer Details:
Name:JOHN DOE
Bank:Guaranty Trust Bank
Account Number:
Amount:₦1,550.00
Transaction No.:
Transaction Date:Dec 15th, 2026 14:36:48"""

PAGA_OTHER = """Money Out
Hello ,
Your money transfer to was successful. See details below:
Amount
₦3,500.00
Transaction Details
Transaction ID
Date\tNOV 27 2026 at 8:15 PM
Payment Source\tWALLET....3524
Fees & Taxes\t₦10.75
Available Balance\t₦427,575.73
Recipient Details
Bank Name\tOpay
Account Number\t
Account Name\tJANE ROE"""

PAGA_OWN = PAGA_OTHER.replace("₦3,500.00", "₦1,550.00").replace("NOV 27", "NOV 24").replace("JANE ROE", "SMITH BEN")
CREDIT = "You have received ₦5,000.00 from SOMEONE"   # no credit parser yet -> review


def b64(s): return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")  # Gmail drops padding


def make_msg(i, plain=None, html=None, nested=False):
    parts = []
    if plain: parts.append({"mimeType": "text/plain", "body": {"data": b64(plain)}})
    if html: parts.append({"mimeType": "text/html", "body": {"data": b64(html)}})
    payload = {"mimeType": "multipart/alternative", "headers": [{"name": "Subject", "value": f"alert {i}"}],
               "parts": parts}
    if nested:  # real emails often wrap the alternatives inside multipart/mixed
        payload = {"mimeType": "multipart/mixed", "headers": payload["headers"], "parts": [payload]}
    return {"id": f"m{i}", "internalDate": "1765800000000", "payload": payload}


MESSAGES = {m["id"]: m for m in [
    make_msg(1, plain=OPAY), make_msg(2, plain=PAGA_OTHER, nested=True),
    make_msg(3, plain=PAGA_OWN), make_msg(4, plain=CREDIT),
]}


class Fake:
    def users(self): return self
    def messages(self): return self
    def list(self, **kw):
        class R:
            def execute(s): return {"messages": [{"id": k} for k in MESSAGES]}
        return R()
    def get(self, userId, id, format):
        class R:
            def execute(s): return MESSAGES[id]
        return R()


def check(label, got, want):
    ok = got == want
    print("PASS" if ok else "FAIL", label, "" if ok else f"\n   got  {got}\n   want {want}")
    return ok


svc, conn = Fake(), tracker.connect(":memory:")
ids = gmail_client.list_message_ids(svc, "anything")
r = [check("lists 4 ids", len(ids), 4)]
msg2 = gmail_client.get_message(svc, "m2")
r.append(check("decodes nested multipart + missing base64 padding", "Money Out" in msg2["plain"], True))

own = {"BEN JAMES SMITH"}
results = [process_message(conn, gmail_client.get_message(svc, i), own, set()) for i in ids]
r.append(check("outcomes", results, ["saved", "saved", "saved", "review"]))

# running again must not duplicate anything
r.append(check("already_seen blocks re-processing", all(tracker.already_seen(conn, i) for i in ids), True))
tracker.save_transaction(conn, "m1", {"source": "opay", "type": "debit", "amount": 1550.0}, "x")
r.append(check("duplicate gmail_id not inserted twice",
               conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 3))

internal = {row["gmail_id"]: row["is_internal"] for row in conn.execute("SELECT gmail_id, is_internal FROM transactions")}
r.append(check("own-name transfer flagged internal", internal, {"m1": 0, "m2": 0, "m3": 1}))
r.append(check("unparsed email kept for review",
               conn.execute("SELECT COUNT(*) FROM needs_review").fetchone()[0], 1))

rows = {x["month"]: dict(x) for x in tracker.monthly_summary(conn)}
# Dec: OPay 1,550 (no fee). Nov: 3,500 + 10.75 fee spent; own move 1,550 costs only its 10.75 fee.
r.append(check("Dec spending", rows["2026-12"]["spending"], 1550.00))
r.append(check("Nov spending (internal counts only its fee)", rows["2026-11"]["spending"], 3500 + 10.75 + 10.75))
r.append(check("Nov own-account moves", rows["2026-11"]["own_out"], 1550.00))
print(f"\n{sum(r)}/{len(r)} passed")

# ---- best-of-two-versions test ----
from sync import process_message as _pm
_conn = tracker.connect(":memory:")
_msg = {"id": "z1", "subject": "s", "received_at": "2026-12-15T00:00:00+00:00",
        "plain": "Your transfer of \u20a61,000.00 is successful.\nName:\nBank:\n",
        "html": "<p>Your transfer of &#8358;1,000.00 is successful.</p><div>Name:</div><div>JANE DOE</div>"
                "<div>Bank:</div><div>Zenith Bank</div>"}
_pm(_conn, _msg, set(), set())
_row = _conn.execute("SELECT counterparty_name, counterparty_bank FROM transactions").fetchone()
print("PASS" if tuple(_row) == ("JANE DOE", "Zenith Bank") else "FAIL", "keeps the more complete of plain vs HTML", tuple(_row))

# ---- reflag test ----
from sync import reflag as _reflag
_c = tracker.connect(":memory:")
_c.execute("INSERT INTO transactions (gmail_id, source, type, amount, date, counterparty_name, counterparty_account, is_internal) "
           "VALUES ('a','opay','debit',100,'2026-12-01','SOME SAVINGS LTD','2012345678',0)")
_c.commit()
_reflag(_c, {"own_names": ["BEN JAMES SMITH"], "own_accounts": ["2012345678"]})
_f = _c.execute("SELECT is_internal FROM transactions").fetchone()[0]
print("PASS" if _f == 1 else "FAIL", "reflag marks a saved row via own_accounts")
_reflag(_c, {"own_names": ["BEN JAMES SMITH"], "own_accounts": []})
_f = _c.execute("SELECT is_internal FROM transactions").fetchone()[0]
print("PASS" if _f == 0 else "FAIL", "reflag un-marks it when removed from config")

# ---- category tests ----
rules = {"Campus": ["CAMPUS SHOP"], "University": ["UNIVERSITY BURSARY"], "POS": ["pos transfer"]}
r2 = [tracker.category_for("CAMPUS SHOP UNIVERSITY VENT LTD HALL 2", "GT Bank", rules) == "Campus",   # first rule wins
      tracker.category_for("UNIVERSITY BURSARY", "Example MFB", rules) == "University",
      tracker.category_for("POS Transfer - IDOWU SAMUEL", "MONIE POINT", rules) == "POS",                # case-insensitive
      tracker.category_for("RANDOM SHOP", "Opay", rules) is None,
      tracker.category_for("anything", "Campus Shop Bank", rules) == "Campus"]                         # bank is searched too
print("PASS" if all(r2) else "FAIL", "category rules:", r2)
_c = tracker.connect(":memory:")
def _add(gid, typ, amt, fee, name, internal=0):
    _c.execute("INSERT INTO transactions (gmail_id, source, type, amount, fee, date, counterparty_name, is_internal) "
               "VALUES (?,?,?,?,?,?,?,?)", (gid, "paga", typ, amt, fee, "2026-11-10T10:00:00", name, internal))
_add("1", "debit", 1000, 10.75, "UNIVERSITY BURSARY"); _add("2", "debit", 500, 0, "RANDOM SHOP")
_add("3", "debit", 198000, 10.75, "ME", internal=1);   _add("4", "credit", 5000, 0, "ADA OBI")
_c.commit()
_changed = tracker.apply_categories(_c, rules)
print("PASS" if _changed >= 1 else "FAIL", "apply_categories categorized rows:", _changed)
_cats = {(x["cat"]): x["spent"] for x in tracker.spending_by_category(_c)}
print("PASS" if _cats == {"University": 1010.75, "Other": 500.0, "Transfer fees": 10.75} else "FAIL", "by-category numbers", _cats)
_total_cats = round(sum(_cats.values()), 2)
_total_summary = tracker.monthly_summary(_c)[0]["spending"]
print("PASS" if _total_cats == _total_summary else "FAIL", "categories add up to the monthly spending total:", _total_cats, _total_summary)
print("PASS" if tracker.apply_categories(_c, rules) == 0 else "FAIL", "re-applying changes nothing")
print("PASS" if _c.execute("SELECT category FROM transactions WHERE type='credit'").fetchone()[0] is None else "FAIL", "credits are never categorized")

# ---- _default category ----
_r = {"Family": ["MY SISTER"], "_default": "School vendors"}
_ok = [tracker.category_for("MY SISTER X", None, _r) == "Family",
       tracker.category_for("SOME VENDOR", "Opay", _r) == "School vendors",
       tracker.category_for("SOME VENDOR", "Opay", {"Family": ["MY SISTER"]}) is None]
print("PASS" if all(_ok) else "FAIL", "_default is a catch-all, never a category keyword list:", _ok)
