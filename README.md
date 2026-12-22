# Bank-Email Expense Tracker

A small Python tool that turns the transaction alert emails from Nigerian wallet apps (**OPay** and **Paga**)
into a personal income-and-expense tracker, with spending categories and an offline HTML dashboard.

![Dashboard built from fake demo data](docs/dashboard.png)
*Screenshot uses generated demo data (`make_demo.py`), not real transactions.*

## Mobile app (installable web app)

The `docs/` folder is also a small **offline-first expense tracker you install on your phone**: add expenses and income by hand,
see monthly totals and a category breakdown, and keep working with no internet.

<img src="docs/app-screenshot.png" alt="Expense Tracker mobile app, sample data" width="280">

- **Manual entry:** amount, category (add your own), date, note. Tap an entry to edit or delete it.
- **Private by design:** your data is stored only in your phone's browser storage; nothing is sent anywhere.
- **Exact money maths:** amounts are stored as whole kobo, so totals never show rounding errors.
- **Backups:** save a JSON backup, restore it later (entries are merged, never duplicated), or export CSV for Excel.
- **Works offline and installs like an app:** a service worker caches the app and a web-app manifest makes it installable.
- **Light and dark mode**, large touch targets, labelled form fields.

**Run it:** publish the `docs/` folder with GitHub Pages (Settings, Pages, Deploy from a branch, `main`, `/docs`), open the
site on your phone, then use *Install app* (Android Chrome) or *Share, Add to Home Screen* (iPhone Safari).
To try it locally: `python -m http.server 8000 --directory docs` and open `http://localhost:8000`.

`docs/store.js` holds all data handling and `docs/app.js` the screens, so storage can later be replaced by a server API.

## What it does

- Reads alert emails from Gmail over IMAP (read-only, no Google Cloud project or card needed).
- Parses each email into a transaction: amount, fee, date, recipient/sender, bank, balance, reference.
- Stores everything in a local SQLite database, and never saves the same email twice.
- Tells **your own money** apart from real income and spending: moving money between your own accounts
  is not counted as spending (only its fee is) and a deposit from your own name is not counted as income.
- Sorts spending into categories using simple keyword rules you write yourself.
- Builds a self-contained dashboard (`dashboard.html`): monthly spending by category, category totals, latest transactions.

## How it works

```
Gmail (IMAP, read-only) -> imap_client.py -> parsers.py -> tracker.py (SQLite) -> sync.py / dashboard.py
                                               |
                                      unknown emails -> needs_review table
```

- **`parsers.py`** one parser per email type (OPay transfer, OPay merchant payment, Paga money out, Paga money in).
  Real emails lay out "label / value" pairs differently (same line, next line, table cells), so values are read
  from tokens rather than fixed positions. If an email has both plain-text and HTML parts, the more complete parse wins.
- **Own-account detection:** a transfer is "yours" if the account number is in `own_accounts`, or the name parts match
  `own_names` (any order). Set `"own_names_strict": true` if a relative shares two of your names.
- **Unrecognised emails are kept, not dropped:** non-transactions (payment requests, KYC notices) are filed as *ignored*;
  everything else goes to `needs_review` so a parser can be written for it later.

## Privacy and security

- Everything runs on your own computer; nothing is uploaded anywhere. The dashboard uses no external scripts or fonts.
- Your Gmail **app password is never saved**. It is typed in at run time (or read from the `GMAIL_APP_PASSWORD` environment variable).
- Use a dedicated app password and revoke it from your Google Account when you stop using the tool.
  App passwords cannot be limited to read-only, so keep the code that uses it small and reviewable. This code only reads mail.
- `.gitignore` keeps your config, database, category rules and dashboard out of Git. **Check `git status` before every commit.**

## Quick start

1. Install Python 3.10+ (no extra packages needed for the IMAP version).
2. Turn on 2-Step Verification for your Google account and create an app password at `myaccount.google.com/apppasswords`.
3. Copy `config.example.json` to `config.json` and fill in your email, your name(s) as the banks print them, and optionally your own account numbers.
4. Copy `categories.example.json` to `categories.json` and edit the keywords.
5. Run:

```bash
python sync.py              # fetch + parse + save, then print the monthly table
python sync.py --categories # monthly spending split by category
python dashboard.py         # write dashboard.html (double-click to open)
```

## Commands

| Command | Purpose |
|---|---|
| `python sync.py` | Fetch new emails, parse, save, print the monthly table |
| `python sync.py --categories` | Spending by category per month |
| `python sync.py --reparse` | Re-try emails in `needs_review` with the current parsers (no re-download) |
| `python sync.py --reflag` | Re-apply `own_names` / `own_accounts` to saved transactions |
| `python diagnose.py [--accounts\|--credits\|--uncategorized]` | Inspect the database to debug numbers |
| `python peek.py --review\|--transfers` | Show how real emails are laid out (masked) to help write parsers |
| `python make_demo.py` | Create fake `demo.db` for screenshots |
| `python dashboard.py --db demo.db --out demo_dashboard.html` | Dashboard from the demo data |

## Tests

```bash
python parsers.py        # parser + own-account tests (self-contained)
python test_pipeline.py  # fake Gmail, database, categories, summaries
python test_imap.py      # fake IMAP server: search, MIME decoding, dedupe
python test_dashboard.py # HTML output, escaping of untrusted names
python test_app_e2e.py   # optional: mobile app in a real headless browser (pip install playwright; playwright install chromium)
```

All tests use invented names and amounts. The mobile app is covered by 45 browser checks (adding, editing, validation, backups, offline use, corrupt storage).

## Limitations

- Only OPay and Paga email formats are supported; other providers need their own parser in `parsers.py`.
- Wallet apps may not email every transaction type (for example airtime), so totals only cover what is emailed.
- Income paid into accounts that do not send alert emails is invisible to this tool.
- Email layouts can change; the `needs_review` table and `peek.py` exist to make fixing parsers quick.

## Ideas for next steps

- Per-category monthly budgets and alerts
- Export to CSV
- Parsers for more banks and wallets
