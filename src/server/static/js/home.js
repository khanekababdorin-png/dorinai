/* T-084 (owner): the home page — display only. Without this script everything is still on the page (all lists, and
   the details as cards at the bottom). With it: the counterparty switch shows one list at a time, and each detail
   opens as a window over the page (phone back button closes it). No library, no network request. */
(function () {
  "use strict";
  document.documentElement.classList.add("js-home");

  // ---- the small switch of the counterparty window (owner / partner)
  document.querySelectorAll("[data-switch]").forEach(function (group) {
    var name = group.getAttribute("data-switch");
    var panels = document.querySelectorAll('[data-panel="' + name + '"]');
    var buttons = group.querySelectorAll("[data-switch-to]");
    function show(id) {
      panels.forEach(function (p) { p.hidden = p.id !== id; });
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-switch-to") === id)); });
    }
    group.hidden = false;
    if (buttons.length) show(buttons[0].getAttribute("data-switch-to"));
    group.addEventListener("click", function (e) {
      var b = e.target.closest("[data-switch-to]");
      if (b) show(b.getAttribute("data-switch-to"));
    });
  });

  // ---- details: each .sheet becomes a modal window
  var box = document.querySelector("[data-sheets]");
  if (!box || typeof HTMLDialogElement !== "function") return;
  var dialogs = {};
  box.querySelectorAll(".sheet").forEach(function (sheet) {
    var d = document.createElement("dialog");
    d.className = "hdlg";
    var t = sheet.getAttribute("aria-labelledby");
    if (t) d.setAttribute("aria-labelledby", t);
    sheet.parentNode.insertBefore(d, sheet);
    d.appendChild(sheet);
    dialogs[sheet.id] = d;
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); });     // tap on the dark backdrop
    d.addEventListener("close", function () {
      document.documentElement.classList.remove("hdlg-open");
      if (history.state && history.state.homeSheet === sheet.id) {
        history.back();                                    // we added this step when opening
      } else if (location.hash === "#" + sheet.id) {
        history.replaceState(history.state, "", location.pathname + location.search);
      }
    });
  });

  function open(id, push) {
    var d = dialogs[id];
    if (!d || d.open) return false;
    Object.keys(dialogs).forEach(function (k) { if (dialogs[k].open) dialogs[k].close(); });
    if (push) history.pushState({ homeSheet: id }, "", "#" + id);
    d.showModal();
    document.documentElement.classList.add("hdlg-open");
    var body = d.querySelector(".sheet__body");
    if (body) { body.scrollTop = 0; }
    return true;
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-sheet]");
    if (a && dialogs[a.getAttribute("data-sheet")]) {
      e.preventDefault();
      open(a.getAttribute("data-sheet"), true);
      return;
    }
    var c = e.target.closest && e.target.closest("[data-close]");
    if (c) {
      var d = c.closest("dialog");
      if (d) { e.preventDefault(); d.close(); }
    }
  });

  // the phone's back button closes an open window instead of leaving the page
  window.addEventListener("popstate", function () {
    Object.keys(dialogs).forEach(function (k) {
      var d = dialogs[k];
      if (d.open && !(history.state && history.state.homeSheet === k)) {
        history.replaceState(null, "", location.href);     // so the close handler does not go back again
        d.close();
      }
    });
  });

  // a link such as «…/owner/#pending-bonuses» (after an approval) opens that window again
  var start = location.hash.slice(1);
  if (start && dialogs[start]) open(start, false);
})();
