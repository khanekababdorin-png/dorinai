/* T-095 (owner) part E — «+ تعریف جدید» in place. Needs the dialog of {% quickdef %} on the page (only for a user who
   may define an item). Two kinds of lists use it:
   * <select data-quick>: an option «+ تعریف جدید…» is added at the end; choosing it opens the window. After saving, the
     new item is added to EVERY such select of the page and chosen in the one that opened it.
   * the searchable choice of dish.js: it calls window.dorinQuickDef(name, callback).
   Nothing typed elsewhere on the page is lost: the window never leaves the page. Similar names are shown first. */
(function () {
  "use strict";
  var dlg = document.querySelector("[data-quickdef]");
  if (!dlg) return;
  var form = dlg.querySelector("[data-qd-form]");
  var nameIn = dlg.querySelector("[data-qd-name]");
  var simBox = dlg.querySelector("[data-qd-similar]"), simList = dlg.querySelector("[data-qd-list]");
  var errBox = dlg.querySelector("[data-qd-error]");
  var url = dlg.getAttribute("data-url");
  var NEW = "__quick_new";
  var done = null, timer = null, seq = 0;

  function open(name, cb) {
    done = cb;
    nameIn.value = name || "";
    errBox.hidden = true;
    simBox.hidden = true;
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    nameIn.focus();
    lookup();
  }
  function close() {
    if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open");
  }
  function lookup() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var q = nameIn.value.trim(), my = ++seq;
      if (q.length < 2) { simBox.hidden = true; return; }
      fetch(url + "?q=" + encodeURIComponent(q), { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : { similar: [] }; })
        .then(function (d) {
          if (my !== seq) return;
          simList.innerHTML = "";
          (d.similar || []).forEach(function (s) {
            var li = document.createElement("li"), b = document.createElement("button");
            b.type = "button"; b.className = "btn btn--ghost btn--sm";
            b.textContent = s.name + (s.group ? " · " + s.group : "") + (s.on ? "" : " (غیرفعال)");
            b.addEventListener("click", function () {
              finish({ id: s.id, name: s.name, existing: true });
            });
            li.appendChild(b); simList.appendChild(li);
          });
          simBox.hidden = !(d.similar || []).length;
        }).catch(function () {});
    }, 250);
  }
  function finish(item) {
    close();
    if (done) done(item);
    done = null;
  }
  nameIn.addEventListener("input", lookup);
  dlg.querySelector("[data-qd-cancel]").addEventListener("click", function () { close(); if (done) done(null); done = null; });
  dlg.addEventListener("cancel", function () { if (done) done(null); done = null; });
  dlg.querySelector("[data-qd-save]").addEventListener("click", function () {
    var fd = new FormData(form);
    errBox.hidden = true;
    fetch(url, { method: "POST", body: fd, credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (x) {
        if (!x.ok || !x.d.item) { errBox.textContent = (x.d && x.d.error) || "ذخیره نشد؛ دوباره بزنید."; errBox.hidden = false; return; }
        finish(x.d.item);
      })
      .catch(function () { errBox.textContent = "اتصال برقرار نشد؛ دوباره بزنید."; errBox.hidden = false; });
  });

  // ---- <select data-quick>
  function addNewOption(sel) {
    if (sel.querySelector('option[value="' + NEW + '"]')) return;
    var o = document.createElement("option");
    o.value = NEW; o.textContent = "+ تعریف جدید…";
    sel.appendChild(o);
  }
  function addItem(sel, item) {
    if (sel.querySelector('option[value="' + item.id + '"]')) return;
    if (sel.getAttribute("data-quick") === "goods" && item.group === "additive") return;   // never sold
    var only = sel.getAttribute("data-quick-group");
    if (only && item.group && item.group !== only) return;                                // another group's list
    var o = document.createElement("option");
    o.value = String(item.id); o.textContent = item.name;
    if (item.group) o.setAttribute("data-g", item.group);
    var nw = sel.querySelector('option[value="' + NEW + '"]');
    sel.insertBefore(o, nw);
  }
  document.querySelectorAll("select[data-quick]").forEach(addNewOption);
  document.addEventListener("change", function (e) {
    var sel = e.target;
    if (!sel.matches || !sel.matches("select[data-quick]") || sel.value !== NEW) return;
    e.stopImmediatePropagation();          // the page's own handlers see only the chosen item, never this option
    var prev = sel.getAttribute("data-prev") || "";
    var gsel = dlg.querySelector("#qd-group"), want = sel.getAttribute("data-quick-group");
    if (gsel && want && gsel.querySelector('option[value="' + want + '"]')) gsel.value = want;
    open("", function (item) {
      if (!item) { sel.value = prev; return; }
      document.querySelectorAll("select[data-quick]").forEach(function (s) { if (!item.existing) addItem(s, item); });
      if (!sel.querySelector('option[value="' + item.id + '"]')) addItem(sel, item);
      if (!sel.querySelector('option[value="' + item.id + '"]')) { sel.value = prev; return; }   // not usable here
      sel.value = String(item.id);
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }, true);
  document.addEventListener("focusin", function (e) {
    if (e.target.matches && e.target.matches("select[data-quick]") && e.target.value !== NEW) {
      e.target.setAttribute("data-prev", e.target.value);
    }
  });
  // a cloned row («+ کالای دیگر») keeps the option; a select added later gets it on first focus
  document.addEventListener("focusin", function (e) {
    if (e.target.matches && e.target.matches("select[data-quick]")) addNewOption(e.target);
  });

  window.dorinQuickDef = open;
})();
