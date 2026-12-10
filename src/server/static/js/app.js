/* DORIN AI — small progressive enhancements. Every page also works without JavaScript;
   all validation and all calculations that are stored happen on the server. */
(function () {
  "use strict";

  var FA = "۰۱۲۳۴۵۶۷۸۹", AR = "٠١٢٣٤٥٦٧٨٩";

  function toAscii(s) {
    return String(s || "").replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
                          .replace(/[٠-٩]/g, function (d) { return AR.indexOf(d); });
  }
  function toFa(s) { return String(s).replace(/[0-9]/g, function (d) { return FA[d]; }); }

  // Same rules as the server (apps/core/money.py). Returns null when not a whole number.
  function parseAmount(v) {
    var s = toAscii(v).replace(/[,٬،\s_'‌ ]/g, "");
    if (!s) return null;
    var neg = /^[-−‐–]/.test(s);
    if (neg) s = s.slice(1);
    if (!/^\d+$/.test(s)) return NaN;
    var n = parseInt(s, 10);
    return neg ? -n : n;
  }
  function formatAmount(n) {
    var body = toFa(Math.abs(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "٬"));
    return (n < 0 ? "−" : "") + body;
  }
  var LRI = "⁦", PDI = "⁩";

  // ---- live preview under amount inputs: "۱٬۲۵۰٬۰۰۰ ریال"
  function updatePreview(input) {
    var p = document.querySelector('.amount-preview[data-for="' + input.id + '"]');
    if (!p) return;
    var n = parseAmount(input.value);
    if (n === null) { p.textContent = ""; }
    else if (isNaN(n)) { p.textContent = "فقط عدد صحیح وارد کنید"; }
    else { p.textContent = LRI + formatAmount(n) + PDI + " ریال"; }
  }

  // ---- computed sums for «وجه مانده» and «پرداختی وجه مانده»
  function updateSums() {
    document.querySelectorAll("output.computed[data-sum]").forEach(function (out) {
      var name = out.getAttribute("data-sum");
      var row = out.closest("li");
      var total = 0, bad = false;
      row.querySelectorAll("[data-amount]").forEach(function (li) { total += parseInt(li.getAttribute("data-amount"), 10) || 0; });
      row.querySelectorAll('input[name="' + name + '"]').forEach(function (i) {
        var n = parseAmount(i.value);
        if (n === null) return;
        if (isNaN(n)) bad = true; else total += n;
      });
      out.textContent = bad ? "مبلغ نامعتبر" : LRI + formatAmount(total) + PDI + " ریال";
      out.dataset.value = bad ? "" : String(total);
    });
    updateFormulas();
  }

  // ---- live preview of the calculated cash-closing fields (display only; the server recalculates on save)
  function roleSum(role) {
    var total = 0, ok = true;
    document.querySelectorAll('input.amount[data-role="' + role + '"]').forEach(function (i) {
      var n = parseAmount(i.value);
      if (n === null || isNaN(n)) ok = false; else total += n;
    });
    document.querySelectorAll('output[data-role="' + role + '"]').forEach(function (o) {
      if (o.dataset.value === "" || o.dataset.value === undefined) ok = false; else total += parseInt(o.dataset.value, 10);
    });
    return ok ? total : null;
  }
  function updateFormulas() {
    var outs = document.querySelectorAll("output[data-formula]");
    if (!outs.length) return;
    var parts = ["pos", "deposit", "cash", "receivable_created"].map(roleSum);
    var paid = roleSum("receivable_paid"), ret = roleSum("returned"), slips = roleSum("total_slips");
    var reg = (parts.indexOf(null) < 0 && paid !== null) ? parts.reduce(function (a, b) { return a + b; }, 0) - paid : null;
    var vals = {
      total_register: reg,
      total_after_returns: (reg !== null && ret !== null) ? reg - ret : null,
      over_short: (reg !== null && slips !== null) ? reg - slips : null
    };
    outs.forEach(function (o) {
      var v = vals[o.getAttribute("data-formula")];
      if (v === null || v === undefined) { o.textContent = "پس از وارد کردن همه‌ی مبالغ محاسبه می‌شود"; return; }
      var txt = LRI + formatAmount(v) + PDI + " ریال";
      if (o.getAttribute("data-formula") === "over_short") txt += v > 0 ? " — اضافه" : (v < 0 ? " — کسری" : " — برابر");
      o.textContent = txt;
    });
  }

  document.addEventListener("input", function (e) {
    var t = e.target;
    if (t.classList && t.classList.contains("amount")) {
      updatePreview(t);
      updateSums();
    }
  });

  // ---- "+ ردیف" buttons clone the last empty line
  document.addEventListener("click", function (e) {
    var add = e.target.closest("[data-add-line]");
    if (add) {
      var box = add.parentElement.querySelector('[data-lines="' + add.getAttribute("data-add-line") + '"]');
      var last = box.lastElementChild;
      var clone = last.cloneNode(true);
      clone.querySelectorAll("input").forEach(function (i) { i.value = ""; });
      clone.querySelectorAll("select").forEach(function (s) { s.selectedIndex = 0; });
      box.appendChild(clone);
      var first = clone.querySelector("input,select");
      if (first) first.focus();
      return;
    }
    var confirmBtn = e.target.closest("[data-confirm]");
    if (confirmBtn && !window.confirm(confirmBtn.getAttribute("data-confirm"))) {
      e.preventDefault();
      return;
    }
    var back = e.target.closest("[data-back]");
    if (back && window.history.length > 1) {
      e.preventDefault();
      window.history.back();
    }
  });

  // ---- «سایر موارد»: show the source-note field only when needed
  function toggleSourceNote() {
    var sel = document.getElementById("id_payment_source");
    var box = document.querySelector("[data-source-note]");
    if (!sel || !box) return;
    var opt = sel.options[sel.selectedIndex];
    var needs = opt && opt.getAttribute("data-requires-note") === "1";
    var hasError = box.querySelector(".field__error");
    box.hidden = !(needs || hasError);
  }
  document.addEventListener("change", function (e) {
    if (e.target.id === "id_payment_source") toggleSourceNote();
  });

  // ---- prevent double submission of forms (slow mobile connections)
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (f.method.toLowerCase() !== "post") return;
    if (f.dataset.submitted) { e.preventDefault(); return; }
    f.dataset.submitted = "1";
    f.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; });
  });
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-submitted]").forEach(function (f) {
      delete f.dataset.submitted;
      f.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = false; });
    });
  });

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("input.amount").forEach(updatePreview);
    updateSums();
    toggleSourceNote();
  });

  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  }
})();
