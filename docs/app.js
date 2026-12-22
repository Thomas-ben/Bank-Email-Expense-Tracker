/* app.js - screens and interactions. Data lives in store.js (window.Store).
 * Everything the user types is shown with textContent / text nodes, never innerHTML,
 * so a note like "<script>" is displayed as plain text. */
(function () {
  "use strict";

  var VERSION = "1.0.0";
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var NEW_CAT = "__new__";

  var $ = function (id) { return document.getElementById(id); };
  var pad = function (n) { return String(n).padStart(2, "0"); };

  function el(tag, props) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.indexOf("on") === 0) n.addEventListener(k.slice(2), v);
      else if (v === true) n.setAttribute(k, "");
      else if (v !== false && v != null) n.setAttribute(k, v);
    });
    for (var i = 2; i < arguments.length; i++) {
      var kids = [].concat(arguments[i]);
      kids.forEach(function (kid) { if (kid != null) n.append(kid); });
    }
    return n;
  }

  // ---- state -------------------------------------------------------------------------------

  var today = Store.todayISO();
  var view = { y: +today.slice(0, 4), m: +today.slice(5, 7) };      // month being looked at
  var editingId = null;
  var deleteArmed = false, deleteTimer = null, toastTimer = null, deferredInstall = null;

  function monthKey() { return view.y + "-" + pad(view.m); }

  function shiftMonth(delta) {
    var d = new Date(view.y, view.m - 1 + delta, 1);
    view = { y: d.getFullYear(), m: d.getMonth() + 1 };
    render();
  }

  function sumKobo(list, type) {
    return list.reduce(function (s, t) { return t.type === type ? s + t.amountKobo : s; }, 0);
  }

  function dayLabel(iso) {
    var d = new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
    return d.toLocaleDateString("en-NG", { weekday: "short", day: "numeric", month: "short" });
  }

  // ---- main screen -------------------------------------------------------------------------

  function render() {
    var all = Store.transactions();
    var key = monthKey();
    var inMonth = all.filter(function (t) { return t.date.indexOf(key) === 0; }).sort(function (a, b) {
      return a.date < b.date ? 1 : a.date > b.date ? -1 : b.created - a.created;
    });
    var income = sumKobo(inMonth, "income"), spend = sumKobo(inMonth, "expense");

    $("month-label").textContent = MONTHS[view.m - 1] + " " + view.y;
    $("t-income").textContent = Store.formatNaira(income);
    $("t-spend").textContent = Store.formatNaira(spend);
    $("t-bal").textContent = Store.formatNaira(income - spend);
    $("t-all").textContent = Store.formatNaira(sumKobo(all, "income") - sumKobo(all, "expense"));

    renderBreakdown(inMonth);
    $("empty").hidden = inMonth.length > 0;

    var frag = document.createDocumentFragment();
    var lastDay = null;
    inMonth.forEach(function (t) {
      if (t.date !== lastDay) {
        frag.append(el("h3", { class: "day", text: dayLabel(t.date) }));
        lastDay = t.date;
      }
      frag.append(txRow(t));
    });
    $("list").replaceChildren(frag);
  }

  function txRow(t) {
    var sign = t.type === "income" ? "+" : "-";
    var amount = sign + Store.formatNaira(t.amountKobo);
    var label = (t.type === "income" ? "Income" : "Expense") + ", " + t.category + (t.note ? ", " + t.note : "") + ", " + amount + ". Tap to edit.";
    return el("button", { class: "row", type: "button", "data-id": t.id, "aria-label": label, onclick: function () { openForm(t); } },
      el("span", { class: "main" },
        el("span", { class: "cat", text: t.category }),
        t.note ? el("span", { class: "note", text: t.note }) : null),
      el("span", { class: "amt " + t.type, text: amount }));
  }

  function renderBreakdown(inMonth) {
    var totals = {};
    inMonth.forEach(function (t) { if (t.type === "expense") totals[t.category] = (totals[t.category] || 0) + t.amountKobo; });
    var names = Object.keys(totals).sort(function (a, b) { return totals[b] - totals[a]; });
    $("breakdown-card").hidden = names.length === 0;
    var max = names.length ? totals[names[0]] : 1;
    $("breakdown").replaceChildren.apply($("breakdown"), names.map(function (n) {
      var fill = el("div", { class: "fill" });
      fill.style.width = Math.max(2, Math.round(100 * totals[n] / max)) + "%";
      return el("div", { class: "bar-row" },
        el("span", { class: "name", text: n }),
        el("div", { class: "track", "aria-hidden": "true" }, fill),
        el("span", { class: "num", text: Store.formatNaira(totals[n]) }));
    }));
  }

  // ---- messages ----------------------------------------------------------------------------

  function toast(msg) {
    var t = $("toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 3500);
  }

  function showBanner() {
    var s = Store.status(), b = $("banner"), msg = "";
    if (!s.storageOk) msg = "This browser is not letting the app save data (private mode?). Your entries will be lost when you close it. Use the menu to save a backup.";
    else if (s.recovered) msg = "Some saved data could not be read. A copy of it was kept on this device, and nothing was overwritten. Open the menu and restore from a backup if you have one.";
    b.textContent = msg;
    b.hidden = !msg;
  }

  function afterSave(saved) {
    if (!saved) { toast("Could not save on this device. Save a backup from the menu."); showBanner(); return; }
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function () {});   // ask the browser not to evict our data
  }

  // ---- add / edit form ---------------------------------------------------------------------

  function currentType() { return document.querySelector('input[name="type"]:checked').value; }

  function fillCategories(selected) {
    var sel = $("category"), names = Store.categories(currentType());
    if (selected && names.indexOf(selected) === -1) names.push(selected);
    var opts = names.map(function (n) { return el("option", { value: n, text: n }); });
    opts.push(el("option", { value: NEW_CAT, text: "+ New category..." }));
    sel.replaceChildren.apply(sel, opts);
    sel.value = selected && names.indexOf(selected) !== -1 ? selected : names[0];
    $("new-cat-wrap").hidden = true;
  }

  function showError(msg, field) {
    var e = $("form-error");
    e.textContent = msg || "";
    e.hidden = !msg;
    ["amount", "date", "new-cat"].forEach(function (id) { $(id).removeAttribute("aria-invalid"); });
    if (field) { $(field).setAttribute("aria-invalid", "true"); $(field).focus(); }
  }

  function disarmDelete() {
    deleteArmed = false;
    clearTimeout(deleteTimer);
    $("delete-btn").textContent = "Delete";
  }

  function openForm(tx) {
    editingId = tx ? tx.id : null;
    disarmDelete();
    showError("");
    $("tx-title").textContent = tx ? "Edit transaction" : "Add transaction";
    $("delete-btn").hidden = !tx;
    document.getElementById(tx && tx.type === "income" ? "type-income" : "type-expense").checked = true;
    fillCategories(tx ? tx.category : null);
    $("amount").value = tx ? (tx.amountKobo / 100).toFixed(2) : "";
    $("date").value = tx ? tx.date : Store.todayISO();
    $("note").value = tx ? tx.note : "";
    $("new-cat").value = "";
    $("tx-dialog").showModal();
    if (!tx) $("amount").focus();
  }

  function submitForm(e) {
    e.preventDefault();
    var kobo = Store.parseAmount($("amount").value);
    if (kobo === null) return showError("Enter an amount like 1500 or 1,500.50 (up to 2 decimals).", "amount");
    if (kobo <= 0) return showError("The amount must be more than zero.", "amount");
    var date = $("date").value;
    if (!Store.isValidDate(date)) return showError("Please choose a valid date.", "date");

    var category = $("category").value;
    if (category === NEW_CAT) {
      category = $("new-cat").value.trim();
      if (!category) return showError("Type a name for the new category.", "new-cat");
    }
    var data = { type: currentType(), amountKobo: kobo, date: date, category: category, note: $("note").value.trim() };
    var result;
    try {
      result = editingId ? Store.update(editingId, data) : Store.add(data);
    } catch (err) {
      return showError("Could not save: " + err.message);
    }
    $("tx-dialog").close();
    view = { y: +date.slice(0, 4), m: +date.slice(5, 7) };         // jump to the month of the entry so you see it
    render();
    toast(editingId ? "Saved changes" : "Added " + Store.formatNaira(kobo));
    afterSave(result.saved);
  }

  function onDelete() {
    if (!deleteArmed) {                                            // first tap arms, second tap deletes
      deleteArmed = true;
      $("delete-btn").textContent = "Tap again to delete";
      deleteTimer = setTimeout(disarmDelete, 4000);
      return;
    }
    var saved = Store.remove(editingId);
    $("tx-dialog").close();
    render();
    toast("Deleted");
    afterSave(saved);
  }

  // ---- menu: backup, restore, install, clear -----------------------------------------------

  function download(filename, text, mime) {
    var file;
    try { file = new File([text], filename, { type: mime }); } catch (e) { file = null; }
    if (file && navigator.canShare && navigator.canShare({ files: [file] })) {          // phones: share sheet (Drive, WhatsApp, Files)
      return navigator.share({ files: [file], title: filename }).catch(function () {});
    }
    var url = URL.createObjectURL(new Blob([text], { type: mime }));
    var a = el("a", { href: url, download: filename });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  function onImport(e) {
    var file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    file.text().then(function (text) {
      var r = Store.importJSON(text);
      render();
      toast("Restored " + r.added + " new, skipped " + r.skipped + " already here" + (r.invalid ? ", " + r.invalid + " unreadable" : ""));
      afterSave(r.saved);
    }).catch(function (err) { toast(err.message || "Could not read that file"); });
  }

  function wireMenu() {
    $("menu-btn").addEventListener("click", function () { $("menu-dialog").showModal(); });
    $("menu-close").addEventListener("click", function () { $("menu-dialog").close(); });
    $("export-json").addEventListener("click", function () { download("expense-tracker-backup-" + Store.todayISO() + ".json", Store.exportJSON(), "application/json"); });
    $("export-csv").addEventListener("click", function () { download("expense-tracker-" + Store.todayISO() + ".csv", Store.toCSV(), "text/csv"); });
    $("import-btn").addEventListener("click", function () { $("import-file").click(); });
    $("import-file").addEventListener("change", onImport);
    $("clear-confirm").addEventListener("input", function () { $("clear-btn").disabled = $("clear-confirm").value.trim() !== "DELETE"; });
    $("clear-btn").addEventListener("click", function () {
      var saved = Store.clearAll();
      $("clear-confirm").value = "";
      $("clear-btn").disabled = true;
      $("menu-dialog").close();
      render();
      toast("All data deleted");
      afterSave(saved);
    });
    $("install-btn").addEventListener("click", function () {
      if (!deferredInstall) return;
      deferredInstall.prompt();
      deferredInstall = null;
      $("install-btn").hidden = true;
    });
    window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); deferredInstall = e; $("install-btn").hidden = false; });
    window.addEventListener("appinstalled", function () { $("install-btn").hidden = true; });
    $("version").textContent = VERSION;
  }

  // ---- start -------------------------------------------------------------------------------

  function init() {
    Store.init();
    showBanner();
    $("prev").addEventListener("click", function () { shiftMonth(-1); });
    $("next").addEventListener("click", function () { shiftMonth(1); });
    $("fab").addEventListener("click", function () { openForm(null); });
    $("tx-form").addEventListener("submit", submitForm);
    $("cancel-btn").addEventListener("click", function () { $("tx-dialog").close(); });
    $("delete-btn").addEventListener("click", onDelete);
    document.querySelectorAll('input[name="type"]').forEach(function (r) {
      r.addEventListener("change", function () { fillCategories(null); });
    });
    $("category").addEventListener("change", function () {
      var isNew = $("category").value === NEW_CAT;
      $("new-cat-wrap").hidden = !isNew;
      if (isNew) $("new-cat").focus();
    });
    ["tx-dialog", "menu-dialog"].forEach(function (id) {          // tapping the dark area closes the sheet
      $(id).addEventListener("click", function (e) { if (e.target === $(id)) $(id).close(); });
    });
    wireMenu();
    render();

    if ("serviceWorker" in navigator) {
      var hadController = !!navigator.serviceWorker.controller;
      navigator.serviceWorker.addEventListener("controllerchange", function () {
        if (hadController) toast("The app was updated. Close and reopen it to use the new version.");
      });
      window.addEventListener("load", function () { navigator.serviceWorker.register("sw.js").catch(function () {}); });
    }
  }

  init();
})();
