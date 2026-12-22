"""End-to-end tests for the Expense Tracker web app (docs/) in a real headless browser.

Optional: needs   pip install playwright   and   playwright install chromium
Run:   python test_app_e2e.py
The app is served from a sub-folder (/repo/) the same way GitHub Pages serves a project site.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8765
results = []


def check(label, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"   -> {detail}"))


def naira(kobo):
    sign = "-" if kobo < 0 else ""
    k = abs(kobo)
    return f"{sign}\u20a6{k // 100:,}.{k % 100:02d}"


site = tempfile.mkdtemp()
shutil.copytree(os.path.join(HERE, "docs"), os.path.join(site, "repo"))
server = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "--directory", site],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
URL = f"http://localhost:{PORT}/repo/"

try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, accept_downloads=True)
        page = ctx.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.goto(URL)

        def add(kind, amount, category, date, note="", new_category=None):
            page.click("#fab")
            page.click("label[for=type-income]" if kind == "income" else "label[for=type-expense]")
            page.fill("#amount", amount)
            if new_category:
                page.select_option("#category", "__new__")
                page.fill("#new-cat", new_category)
            else:
                page.select_option("#category", category)
            page.fill("#date", date)
            page.fill("#note", note)
            page.click("#tx-form button[type=submit]")

        def tiles():
            return (page.inner_text("#t-income"), page.inner_text("#t-spend"), page.inner_text("#t-bal"), page.inner_text("#t-all"))

        ledger = []                      # (type, kobo, date) of everything we add, to compute expected totals

        def expect_month(month_prefix, label):
            inc = sum(k for t, k, d in ledger if t == "income" and d.startswith(month_prefix))
            exp = sum(k for t, k, d in ledger if t == "expense" and d.startswith(month_prefix))
            alli = sum(k for t, k, d in ledger if t == "income") - sum(k for t, k, d in ledger if t == "expense")
            check(label, tiles() == (naira(inc), naira(exp), naira(inc - exp), naira(alli)),
                  f"{tiles()} vs {(naira(inc), naira(exp), naira(inc - exp), naira(alli))}")

        # ---- first run ----
        check("starts with the empty-state message", page.is_visible("#empty"))
        check("page title + manifest link", page.title() == "Expense Tracker" and page.get_attribute("link[rel=manifest]", "href") == "manifest.webmanifest")

        # ---- adding ----
        add("expense", "1,250.50", "Food", "2026-12-10", "Lunch"); ledger.append(("expense", 125050, "2026-12-10"))
        check("jumps to the month of the new entry", page.inner_text("#month-label") == "December 2026")
        check("empty state hidden once there is data", not page.is_visible("#empty"))
        expect_month("2026-12", "totals after first expense")
        add("income", "50000", "Allowance", "2026-12-01"); ledger.append(("income", 5000000, "2026-12-01"))
        expect_month("2026-12", "totals after income")
        add("expense", "0.1", "Transport", "2026-12-11"); ledger.append(("expense", 10, "2026-12-11"))
        add("expense", "0.2", "Transport", "2026-12-11"); ledger.append(("expense", 20, "2026-12-11"))
        expect_month("2026-12", "0.1 + 0.2 adds up exactly (no floating-point error)")

        # ---- validation ----
        for bad in ["abc", "0", "-5", "12.345", ""]:
            page.click("#fab")
            page.fill("#amount", bad)
            page.click("#tx-form button[type=submit]")
            shown = page.is_visible("#form-error") and page.is_visible("#tx-dialog")
            check(f"rejects amount {bad!r} and keeps the form open", shown)
            page.click("#cancel-btn")
        page.click("#fab"); page.fill("#amount", "10"); page.fill("#date", ""); page.click("#tx-form button[type=submit]")
        check("rejects an empty date (the date field itself blocks impossible dates like 31 Feb)", page.is_visible("#form-error") and page.is_visible("#tx-dialog")); page.click("#cancel-btn")

        # ---- persistence ----
        page.reload()
        page.wait_for_selector("#month-label")
        page.click("#prev"); page.click("#next")        # month nav round trip
        check("data survives a reload", page.locator(".row").count() == 4, page.locator(".row").count())

        # ---- editing ----
        page.click(".row:has-text('Lunch')")
        check("edit form is pre-filled", page.input_value("#amount") == "1250.50" and page.input_value("#note") == "Lunch" and page.is_visible("#delete-btn"))
        page.fill("#amount", "1,300.25")
        page.click("#tx-form button[type=submit]")
        ledger[0] = ("expense", 130025, "2026-12-10")
        expect_month("2026-12", "totals after editing an amount")

        # ---- categories ----
        add("expense", "500", None, "2026-12-12", "Project", new_category="Printing"); ledger.append(("expense", 50000, "2026-12-12"))
        page.click("#fab")
        options = page.eval_on_selector_all("#category option", "els => els.map(e => e.textContent)")
        page.click("#cancel-btn")
        check("new category is remembered", "Printing" in options, options)
        check("breakdown card lists the category", page.is_visible("#breakdown-card") and "Printing" in page.inner_text("#breakdown"))
        page.click("#fab"); page.click("label[for=type-income]")
        inc_opts = page.eval_on_selector_all("#category option", "els => els.map(e => e.textContent)")
        page.click("#cancel-btn")
        check("income and expense have separate category lists", "Allowance" in inc_opts and "Food" not in inc_opts, inc_opts)

        # ---- untrusted text ----
        evil = "<img src=x onerror=window.__pwned=1>"
        add("expense", "100", "Other", "2026-12-12", evil); ledger.append(("expense", 10000, "2026-12-12"))
        page.wait_for_timeout(300)
        check("HTML in a note is shown as text and never runs",
              page.evaluate("window.__pwned") is None and evil in page.inner_text("#list") and page.locator("#list img").count() == 0)

        # ---- other month ----
        add("income", "20,000", "Salary", "2026-11-15"); ledger.append(("income", 2000000, "2026-11-15"))
        check("view moves to the earlier month", page.inner_text("#month-label") == "November 2026")
        expect_month("2026-11", "totals for another month + all-time")

        # ---- formula-injection note, delete, then restore from backup ----
        add("expense", "1", "Other", "2026-12-12", "=1+1"); ledger.append(("expense", 100, "2026-12-12"))
        page.click("#menu-btn")
        with page.expect_download() as dl:
            page.click("#export-json")
        backup_path = dl.value.path()
        backup = json.load(open(backup_path, encoding="utf-8"))
        n_total = len(ledger)
        check("JSON backup contains every transaction, amounts as whole kobo",
              len(backup["transactions"]) == n_total and all(isinstance(t["amountKobo"], int) for t in backup["transactions"])
              and any(t["amountKobo"] == 130025 for t in backup["transactions"]), len(backup["transactions"]))
        with page.expect_download() as dl:
            page.click("#export-csv")
        csv = open(dl.value.path(), encoding="utf-8").read()
        check("CSV has BOM + header and defuses '=' formulas", csv.startswith("\ufeffdate,type,category,amount_naira,note") and "'=1+1" in csv and ",=1+1" not in csv)
        check("CSV amounts are plain decimals", "1300.25" in csv and "50000.00" in csv)
        page.click("#menu-close")

        check("still on December after exporting", page.inner_text("#month-label") == "December 2026")
        page.click(".row:has-text('=1+1')")
        page.click("#delete-btn")
        check("first tap on Delete only arms it", page.is_visible("#tx-dialog") and "again" in page.inner_text("#delete-btn"))
        page.click("#delete-btn")
        ledger.pop()
        expect_month("2026-12", "totals after deleting")

        page.click("#menu-btn")
        page.set_input_files("#import-file", backup_path)
        page.wait_for_timeout(300)
        page.click("#menu-close")
        ledger.append(("expense", 100, "2026-12-12"))
        expect_month("2026-12", "restore from backup brings the deleted entry back")
        page.click("#menu-btn"); page.set_input_files("#import-file", backup_path); page.wait_for_timeout(300)
        page.click("#menu-close")
        check("importing the same backup again adds nothing", page.locator(".row").count() == len([1 for t, k, d in ledger if d.startswith("2026-12")]))
        page.click("#menu-btn")
        page.set_input_files("#import-file", {"name": "bad.json", "mimeType": "application/json", "buffer": b"not json"})
        page.wait_for_timeout(300)
        check("rejects a file that is not a backup", "not a valid backup" in page.inner_text("#toast"))
        page.click("#menu-close")

        # ---- accessibility basics ----
        page.click("#fab")
        labelled = all(page.get_by_label(l, exact=False).count() >= 1 for l in ["Amount", "Category", "Date", "Note", "Expense", "Income"])
        check("every form field has a label", labelled)
        page.click("#cancel-btn")
        check("icon buttons have accessible names", all(page.get_by_role("button", name=n).count() >= 1 for n in ["Previous month", "Next month", "Menu", "Add transaction"]))

        # ---- screenshots ----
        page.click("#prev"); page.click("#next")
        page.screenshot(path=os.path.join(tempfile.gettempdir(), "app_main.png"))
        page.click("#fab"); page.fill("#amount", "2500"); page.fill("#note", "Bus fare")
        page.screenshot(path=os.path.join(tempfile.gettempdir(), "app_form.png"))
        page.click("#cancel-btn")

        # ---- installable + offline ----
        manifest = json.loads(page.evaluate("fetch('manifest.webmanifest').then(r => r.text())"))
        sizes = {i["sizes"] for i in manifest["icons"]}
        check("manifest meets install criteria (name, start_url, standalone, 192+512 icons)",
              manifest["name"] and manifest["start_url"] == "./" and manifest["display"] == "standalone" and {"192x192", "512x512"} <= sizes)
        icon_ok = all(page.evaluate("src => fetch(src).then(r => r.ok && r.headers.get('content-type'))", i["src"]) == "image/png" for i in manifest["icons"])
        check("all manifest icons load as PNG", icon_ok)
        page.evaluate("navigator.serviceWorker.ready.then(() => true)")
        page.reload(); page.wait_for_selector("#month-label")
        check("service worker is controlling the page", page.evaluate("!!navigator.serviceWorker.controller"))
        ctx.set_offline(True)
        page.reload(); page.wait_for_selector("#month-label")
        check("app opens offline and still shows the saved data", page.locator(".row").count() > 0)
        page.click("#fab"); page.fill("#amount", "75"); page.fill("#date", "2026-12-20"); page.click("#tx-form button[type=submit]")
        check("can add entries while offline", "\u20a675.00" in page.inner_text("#list"))
        ctx.set_offline(False)

        # ---- dark mode screenshot ----
        dark = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="dark")
        dpage = dark.new_page(); dpage.goto(URL)
        dpage.evaluate("(d) => localStorage.setItem('expense-tracker.v1', d)", json.dumps({"version": 1, "transactions": backup["transactions"], "categories": backup["categories"]}))
        dpage.reload(); dpage.screenshot(path=os.path.join(tempfile.gettempdir(), "app_dark.png"))
        dark.close()

        # ---- wipe ----
        page.click("#menu-btn")
        page.click("summary:has-text('Delete all data')")
        check("'Delete everything' is disabled until DELETE is typed", page.is_disabled("#clear-btn"))
        page.fill("#clear-confirm", "DELETE")
        page.click("#clear-btn")
        check("delete-all clears the data", page.is_visible("#empty") or page.locator(".row").count() == 0)

        check("no console or page errors in the whole session", not problems, problems)

        # ---- hostile storage: unreadable data is never overwritten ----
        c2 = browser.new_context(); p2 = c2.new_page(); p2.goto(URL)
        p2.evaluate("localStorage.setItem('expense-tracker.v1', '{broken')"); p2.reload()
        check("corrupt saved data -> warning banner", p2.is_visible("#banner") and "could not be read" in p2.inner_text("#banner"))
        p2.click("#fab"); p2.fill("#amount", "5"); p2.click("#tx-form button[type=submit]")
        kept = p2.evaluate("localStorage.getItem('expense-tracker.v1.backup-of-unreadable-data')")
        check("the unreadable original is kept as a backup before saving", kept == "{broken", kept)
        check("app keeps working after recovery", p2.locator(".row").count() == 1)
        c2.close()

        c3 = browser.new_context(); c3.add_init_script("Storage.prototype.setItem = function () { throw new Error('blocked'); };")
        p3 = c3.new_page(); p3.goto(URL)
        p3.click("#fab"); p3.fill("#amount", "5"); p3.click("#tx-form button[type=submit]")
        check("storage blocked -> warning shown but the app still works in memory", p3.is_visible("#banner") and p3.locator(".row").count() == 1)
        c3.close()
        browser.close()
finally:
    server.terminate()
    shutil.rmtree(site, ignore_errors=True)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
