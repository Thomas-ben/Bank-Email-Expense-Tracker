/* store.js - all data handling for the Expense Tracker PWA.
 *
 * The screen code (app.js) only talks to window.Store, never to localStorage directly.
 * To add accounts and a server later, replace the load()/save() functions below and keep the rest.
 *
 * Money is kept as whole kobo (integers): 1,250.50 naira = 125050. This avoids the rounding
 * errors that decimals give (0.1 + 0.2 !== 0.3 in JavaScript).
 */
(function (global) {
  "use strict";

  const KEY = "expense-tracker.v1";
  const BACKUP_KEY = KEY + ".backup-of-unreadable-data";
  const MAX_KOBO = 1e14;
  const DEFAULTS = {
    expense: ["Food", "Transport", "School fees", "Data & airtime", "Shopping", "Entertainment", "Health", "Family", "Other"],
    income: ["Allowance", "Salary", "Business", "Gift", "Other income"],
  };
  const TYPES = ["expense", "income"];

  let state = freshState();
  const status = { storageOk: true, recovered: false };

  function freshState() {
    return {
      version: 1,
      transactions: [],
      categories: { expense: DEFAULTS.expense.slice(), income: DEFAULTS.income.slice() },
    };
  }

  function uid() {
    try {
      if (global.crypto && global.crypto.randomUUID) return global.crypto.randomUUID();
    } catch (e) { /* fall through */ }
    return "id-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  const clip = (s, n) => String(s == null ? "" : s).trim().slice(0, n);
  const pad = (n) => String(n).padStart(2, "0");

  // ---- money -------------------------------------------------------------------------------

  /** "1,250.50" / "N1500" / "₦1 500" -> 125050. Returns null if it is not a valid amount. */
  function parseAmount(raw) {
    const s = String(raw == null ? "" : raw).replace(/[,\s\u20a6]/g, "").replace(/^N(?=\d)/i, "");
    const m = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(s);
    if (!m) return null;
    return parseInt(m[1], 10) * 100 + parseInt((m[2] || "").padEnd(2, "0") || "0", 10);
  }

  /** 125050 -> "₦1,250.50" (exact: works on integers, never on floating point). */
  function formatNaira(kobo) {
    const neg = kobo < 0;
    const k = Math.abs(Math.round(kobo));
    const whole = Math.floor(k / 100).toLocaleString("en-NG");
    return (neg ? "-" : "") + "\u20a6" + whole + "." + pad(k % 100);
  }

  function plainAmount(kobo) {           // 125050 -> "1250.50" (for CSV)
    return Math.floor(kobo / 100) + "." + pad(kobo % 100);
  }

  // ---- dates -------------------------------------------------------------------------------

  function isValidDate(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || "");
    if (!m) return false;
    const y = +m[1], mo = +m[2], d = +m[3];
    if (y < 2000 || y > 2100) return false;
    const dt = new Date(y, mo - 1, d);
    return dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d;
  }

  function todayISO() {                  // local date, not UTC (UTC would give the wrong day late at night in Nigeria)
    const n = new Date();
    return n.getFullYear() + "-" + pad(n.getMonth() + 1) + "-" + pad(n.getDate());
  }

  // ---- validation of stored / imported data ------------------------------------------------

  function cleanTx(t) {
    if (!t || typeof t !== "object") return null;
    if (TYPES.indexOf(t.type) === -1) return null;
    if (!Number.isSafeInteger(t.amountKobo) || t.amountKobo <= 0 || t.amountKobo > MAX_KOBO) return null;
    if (!isValidDate(t.date)) return null;
    return {
      id: typeof t.id === "string" && t.id.length > 0 && t.id.length <= 64 ? t.id : uid(),
      type: t.type,
      amountKobo: t.amountKobo,
      date: t.date,
      category: clip(t.category, 30) || "Other",
      note: clip(t.note, 120),
      created: Number.isFinite(t.created) ? t.created : Date.now(),
    };
  }

  function cleanCategories(c) {
    const out = { expense: DEFAULTS.expense.slice(), income: DEFAULTS.income.slice() };
    if (c && typeof c === "object") {
      TYPES.forEach(function (type) {
        if (Array.isArray(c[type])) {
          const names = c[type].map(function (x) { return clip(x, 30); }).filter(Boolean);
          out[type] = Array.from(new Set(names)).slice(0, 100);
        }
      });
    }
    return out;
  }

  function ensureCategory(type, name) {
    const list = state.categories[type];
    const found = list.find(function (c) { return c.toLowerCase() === name.toLowerCase(); });
    if (found) return found;
    if (list.length < 100) list.push(name);
    return name;
  }

  // ---- persistence (replace these two functions to move to a server) -----------------------

  function load() {
    let raw = null;
    try {
      raw = global.localStorage.getItem(KEY);
    } catch (e) {
      status.storageOk = false;           // e.g. private browsing: the app still works, but nothing is remembered
      return;
    }
    if (raw == null) return;              // first run
    try {
      const parsed = JSON.parse(raw);
      const list = Array.isArray(parsed.transactions) ? parsed.transactions : [];
      const txs = list.map(cleanTx).filter(Boolean);
      state = { version: 1, transactions: txs, categories: cleanCategories(parsed.categories) };
      txs.forEach(function (t) { ensureCategory(t.type, t.category); });
      if (txs.length !== list.length) keepBackup(raw);      // some entries were unreadable: keep the original text
    } catch (e) {
      keepBackup(raw);                    // never overwrite data we could not read without keeping a copy first
      state = freshState();
    }
  }

  function keepBackup(raw) {
    status.recovered = true;
    try { global.localStorage.setItem(BACKUP_KEY, raw); } catch (e) { /* nothing more we can do */ }
  }

  function save() {
    try {
      global.localStorage.setItem(KEY, JSON.stringify(state));
      return true;
    } catch (e) {
      status.storageOk = false;
      return false;
    }
  }

  // ---- public API ---------------------------------------------------------------------------

  const Store = {
    init: function () { load(); return status; },
    status: function () { return status; },
    transactions: function () { return state.transactions.slice(); },
    categories: function (type) { return state.categories[type].slice(); },

    add: function (t) {
      const tx = cleanTx(Object.assign({}, t, { id: uid(), created: Date.now() }));
      if (!tx) throw new Error("Invalid transaction");
      tx.category = ensureCategory(tx.type, tx.category);
      state.transactions.push(tx);
      return { tx: tx, saved: save() };
    },

    update: function (id, patch) {
      const i = state.transactions.findIndex(function (t) { return t.id === id; });
      if (i === -1) throw new Error("Not found");
      const old = state.transactions[i];
      const tx = cleanTx(Object.assign({}, old, patch, { id: old.id, created: old.created }));
      if (!tx) throw new Error("Invalid transaction");
      tx.category = ensureCategory(tx.type, tx.category);
      state.transactions[i] = tx;
      return { tx: tx, saved: save() };
    },

    remove: function (id) {
      state.transactions = state.transactions.filter(function (t) { return t.id !== id; });
      return save();
    },

    clearAll: function () { state = freshState(); return save(); },

    exportJSON: function () {
      return JSON.stringify({
        app: "expense-tracker", version: 1, exportedAt: new Date().toISOString(),
        transactions: state.transactions, categories: state.categories,
      }, null, 2);
    },

    /** Merge a backup file into the current data. Existing entries (same id) are kept, never duplicated. */
    importJSON: function (text) {
      if (typeof text !== "string" || text.length > 5e6) throw new Error("File is too large or unreadable");
      let data;
      try { data = JSON.parse(text); } catch (e) { throw new Error("This is not a valid backup file"); }
      const list = Array.isArray(data) ? data : data && Array.isArray(data.transactions) ? data.transactions : null;
      if (!list) throw new Error("No transactions found in this file");
      const have = new Set(state.transactions.map(function (t) { return t.id; }));
      let added = 0, skipped = 0, invalid = 0;
      list.forEach(function (raw) {
        const tx = cleanTx(raw);
        if (!tx) { invalid++; return; }
        if (have.has(tx.id)) { skipped++; return; }
        tx.category = ensureCategory(tx.type, tx.category);
        state.transactions.push(tx);
        have.add(tx.id);
        added++;
      });
      return { added: added, skipped: skipped, invalid: invalid, saved: save() };
    },

    toCSV: function () {
      const cell = function (v) {
        let s = String(v);
        if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;          // stops spreadsheets running a note as a formula
        return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
      };
      const rows = state.transactions.slice().sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : a.created - b.created; });
      const lines = ["date,type,category,amount_naira,note"].concat(rows.map(function (t) {
        return [t.date, t.type, cell(t.category), plainAmount(t.amountKobo), cell(t.note)].join(",");
      }));
      return "\ufeff" + lines.join("\r\n") + "\r\n";        // BOM so Excel reads the Naira text correctly
    },

    parseAmount: parseAmount, formatNaira: formatNaira, isValidDate: isValidDate, todayISO: todayISO,
  };

  global.Store = Store;
})(window);
