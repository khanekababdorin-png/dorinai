/* T-107b part 7 (D-127) — a goods return, DISPLAY HELP ONLY: the starting unit price and the total come from the server
   (the same function that saves them). A price the person typed is never replaced. */
(function () {
  "use strict";
  document.querySelectorAll("form[data-return-form]").forEach(function (f) {
    var el = function (n) { return f.querySelector('[data-ret="' + n + '"]'); };
    var item = el("item"), weight = el("weight"), count = el("count"), price = el("price"), amount = el("amount");
    var from = f.querySelector("[data-ret-from]"), box = f.querySelector("[data-ret-total]"), sum = f.querySelector("[data-ret-sum]");
    if (!item || !box) return;
    var timer = null, seq = 0, auto = null, lastItem = null, first = true;
    var weighed = weight && weight.value.trim() ? item.value : null;      // an old return of a counted item saved by weight
    function field(input) { return input && input.closest(".field"); }
    function show(input, on) { var x = field(input); if (x) x.hidden = !on; if (!on && input && !first) input.value = ""; }
    function money(n) {
      return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "٬").replace(/[0-9]/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹"[+d]; });
    }
    function ask() {
      var my = ++seq, url = f.getAttribute("data-url"), q = (count && count.value.trim()) || (weight ? weight.value : "");
      var p = ["item=" + encodeURIComponent(item.value), "account=" + encodeURIComponent((el("account") || {}).value || ""),
               "date=" + encodeURIComponent((el("date") || {}).value || ""), "qty=" + encodeURIComponent(q),
               "price=" + encodeURIComponent(price ? price.value : "")].join("&");
      fetch(url + (url.indexOf("?") < 0 ? "?" : "&") + p, { credentials: "same-origin", cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
        .then(function (d) {
          if (my !== seq) return;                                    // something was typed meanwhile
          var old = weighed !== null && item.value === weighed && !!amount.value.trim();
          var c = d.counted && !old;
          if (count) { show(count, c); show(weight, !c); }
          from.textContent = d.from; from.hidden = !d.from;
          var again = false;
          if (price && item.value && (price.value.trim() === "" || price.value === auto || (!first && item.value !== lastItem))) {
            if (!(first && amount.value.trim()) && !(old && d.counted)) {                    // an old return with only a total keeps it
              var next = d.price ? money(d.price) : "";
              again = price.value !== next; price.value = next; auto = next;
              if (again) price.dispatchEvent(new Event("input", { bubbles: true }));
            }
          }
          lastItem = item.value; first = false;
          var typed = amount.value.trim();
          box.hidden = !!typed || !d.total;
          if (d.total) sum.textContent = money(d.total);
          if (again) later(0);
        })
        .catch(function () { if (my === seq) { from.textContent = "قیمت خوانده نشد؛ اینترنت را بررسی کنید."; from.hidden = false; } });
    }
    function later(ms) { clearTimeout(timer); timer = setTimeout(ask, ms); }
    f.addEventListener("input", function (e) { if (e.target.hasAttribute("data-ret")) later(300); });
    f.addEventListener("change", function (e) { if (e.target.hasAttribute("data-ret")) later(0); });
    ask();
  });
})();
