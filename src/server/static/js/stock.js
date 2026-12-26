/* T-093b (owner, D-112): «شمارش» of central — the difference under each item at once, DISPLAY ONLY (the server measures
   it again on save, apps/warehouse/stock.py). An item with every field empty is not counted: nothing is shown. */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function num(v) {
    var s = String(v || "").replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); }).replace(/[٫\/،,]/g, ".").trim();
    return s ? Number(s) : null;
  }
  function show(n) { return String(Math.round(n * 1000) / 1000).replace(/[0-9]/g, function (d) { return FA[+d]; }).replace(".", "٫"); }
  function update(item) {
    var out = item.querySelector("[data-diff]"), total = 0, any = false, bad = false, empty = false;
    item.querySelectorAll("input[data-size]").forEach(function (i) {
      var v = num(i.value);
      if (v === null) { empty = true; return; }
      if (isNaN(v) || v < 0) { bad = true; return; }
      any = true;
      total += v * Number(i.dataset.size);
    });
    out.className = "wh-diff";
    if (!any || bad) { out.textContent = bad ? "عدد نامعتبر است" : ""; return; }
    if (empty) { out.textContent = "ناقص؛ خانه‌ی خالی را پر کنید (نداریم = ۰)"; return; }
    var unit = " " + item.dataset.unit;
    if (item.dataset.computed === "") { out.textContent = "شمارش: " + show(total) + unit; return; }
    var d = Math.round((total - Number(item.dataset.computed)) * 1000) / 1000;
    if (d === 0) { out.textContent = "بدون کسری"; out.classList.add("is-good"); return; }
    out.textContent = (d < 0 ? "کسری " : "اضافه ") + show(Math.abs(d)) + unit;
    out.classList.add(d < 0 ? "is-bad" : "is-good");
  }
  document.querySelectorAll("[data-stock-count] .wh-item").forEach(function (item) {
    item.addEventListener("input", function () { update(item); });
    /* T-094: one tap writes ۰ in the empty fields of THIS item only (what the person chose, never done by itself) */
    var zero = item.querySelector("[data-zero-rest]");
    if (zero) zero.addEventListener("click", function () {
      item.querySelectorAll("input[data-size]").forEach(function (i) { if (!String(i.value).trim()) i.value = "۰"; });
      update(item);
    });
    if (Array.prototype.some.call(item.querySelectorAll("input[data-size]"), function (i) { return i.value; })) {
      if (item.querySelector("[data-diff]").textContent.trim() === "") update(item);
    }
  });
})();
