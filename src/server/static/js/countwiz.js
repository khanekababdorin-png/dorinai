/* T-099 (owner) — «شمارش»: one item per page, then a summary before saving. DISPLAY HELP ONLY over the normal form
   (without JavaScript the long form works as before; the server checks everything again).
   * A touched item: its empty boxes become ۰ when moving on (an empty bain-marie / skewer box = «نداریم»).
   * «این کالا را نداریم»: every box of the item = ۰ — shown as «نداریم» in the summary.
   * An item never touched stays empty = «شمرده نشد» (not counted, never zero).
   * The difference from the system is shown ONLY in the summary (a real count first). */
(function () {
  "use strict";
  var form = document.querySelector("[data-stock-count]");
  if (!form) return;
  var all = Array.prototype.slice.call(form.querySelectorAll(".wh-item"));
  var items = all.filter(function (li) { return li.querySelector("input[data-size]"); });
  if (items.length < 2) return;
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function num(v) {
    var s = String(v || "").replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); }).replace(/[٫\/،,]/g, ".").trim();
    return s ? Number(s) : null;
  }
  function fa(n) { return String(Math.round(n * 1000) / 1000).replace(/[0-9]/g, function (d) { return FA[+d]; }).replace(".", "٫"); }
  function inputs(li) { return Array.prototype.slice.call(li.querySelectorAll("input[data-size]")); }
  function total(li) {
    var t = 0, bad = false;
    inputs(li).forEach(function (i) { var v = num(i.value); if (v === null) return; if (isNaN(v) || v < 0) bad = true; else t += v * Number(i.dataset.size); });
    return bad ? NaN : t;
  }
  var touched = items.map(function (li) { return inputs(li).some(function (i) { return i.value.trim() !== ""; }); });
  var none = items.map(function () { return false; });
  var actions = form.querySelector(".form__actions");
  form.classList.add("is-wiz");
  all.forEach(function (li) { if (items.indexOf(li) < 0) li.hidden = true; });

  var bar = document.createElement("div");
  bar.className = "wh-wiz__bar";
  bar.innerHTML = '<span class="wh-wiz__n" aria-live="polite"></span><span class="wh-wiz__prog"><i></i></span>';
  var list = form.querySelector(".wh-count");
  list.parentNode.insertBefore(bar, list);
  var nav = document.createElement("div");
  nav.className = "wh-wiz__nav";
  nav.innerHTML = '<button type="button" class="btn btn--ghost" data-w="none">این کالا را نداریم</button>' +
    '<button type="button" class="btn btn--primary" data-w="next">بعدی ←</button>' +
    '<button type="button" class="btn btn--ghost btn--sm" data-w="prev">→ کالای قبلی</button>' +
    '<button type="button" class="btn btn--ghost btn--sm" data-w="sum">خلاصه و ثبت</button>';
  list.parentNode.insertBefore(nav, list.nextSibling);
  var sum = document.createElement("section");
  sum.className = "card wh-wiz__sum";
  sum.hidden = true;
  nav.parentNode.insertBefore(sum, nav.nextSibling);

  // + / − beside each «بستهٔ کامل» box
  items.forEach(function (li, k) {
    li.querySelectorAll('input[name^="p-"]').forEach(function (inp) {
      var wrap = document.createElement("div");
      wrap.className = "wh-step";
      var minus = document.createElement("button"), plus = document.createElement("button");
      minus.type = plus.type = "button";
      minus.textContent = "−"; plus.textContent = "+";
      minus.setAttribute("aria-label", "یکی کمتر"); plus.setAttribute("aria-label", "یکی بیشتر");
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(minus); wrap.appendChild(inp); wrap.appendChild(plus);
      function step(d) {
        var v = num(inp.value) || 0;
        v = Math.max(0, Math.round(v) + d);
        inp.value = fa(v);
        touched[k] = true; none[k] = false;
        inp.dispatchEvent(new Event("input", { bubbles: true }));
      }
      minus.addEventListener("click", function () { step(-1); });
      plus.addEventListener("click", function () { step(1); });
    });
    li.addEventListener("input", function () { touched[k] = true; none[k] = false; });
  });

  var idx = 0;
  function fill(k) {
    if (!touched[k]) return;
    inputs(items[k]).forEach(function (i) { if (!i.value.trim()) i.value = "۰"; });
  }
  function show(k) {
    idx = Math.max(0, Math.min(items.length - 1, k));
    items.forEach(function (li, j) { li.hidden = j !== idx; });
    list.hidden = false; nav.hidden = false; sum.hidden = true; bar.hidden = false;
    if (actions) actions.hidden = true;
    bar.querySelector(".wh-wiz__n").textContent = fa(idx + 1) + " از " + fa(items.length);
    bar.querySelector("i").style.width = (idx / items.length * 100) + "%";
    nav.querySelector('[data-w="prev"]').hidden = idx === 0;
    var first = items[idx].querySelector("input[data-size]");
    if (first && document.activeElement && form.contains(document.activeElement)) first.focus();
    window.scrollTo(0, Math.max(0, form.getBoundingClientRect().top + window.scrollY - 80));
  }
  function summary() {
    fill(idx);
    items.forEach(function (li) { li.hidden = true; });
    nav.hidden = true; bar.hidden = true; sum.hidden = false;
    if (actions) actions.hidden = false;
    var html = '<div class="card__head"><h2>خلاصهٔ شمارش</h2></div><p class="hint">پیش از ثبت نگاه کنید؛ روی هر کالا بزنید تا اصلاح شود.</p><ul class="wh-rows">';
    var counted = 0;
    items.forEach(function (li, k) {
      var t = total(li), unit = " " + li.dataset.unit, right, diff = "";
      var any = inputs(li).some(function (i) { return i.value.trim() !== ""; });
      if (!any) right = '<span class="pill pill--muted">شمرده نشد</span>';
      else if (isNaN(t)) right = '<span class="is-bad">عدد نامعتبر</span>';
      else {
        counted++;
        right = t === 0 ? '<span class="pill pill--bad">نداریم</span>' : "<strong>" + fa(t) + unit + "</strong>";
        if (li.dataset.computed !== "") {
          var d = Math.round((t - Number(li.dataset.computed)) * 1000) / 1000;
          diff = d === 0 ? '<span class="wh-diff is-good">برابر سیستم</span>' :
            '<span class="wh-diff ' + (d < 0 ? "is-bad" : "is-good") + '">' + fa(Math.abs(d)) + unit + (d < 0 ? " کسری" : " اضافه") + "</span>";
        }
      }
      html += '<li><button type="button" class="sumline wh-wiz__row" data-go="' + k + '"><span class="sumline__label"></span>' +
        '<span class="sumline__amt">' + right + diff + "</span></button></li>";
    });
    html += "</ul>";
    sum.innerHTML = html + '<p class="hint">کالایی که شمرده نشد «ناقص» نمی‌شود؛ فقط ثبت نمی‌شود. ' + fa(counted) + " کالا شمرده شد.</p>" +
      '<button type="button" class="btn btn--ghost" data-w="back">→ بازگشت به شمارش</button>';
    sum.querySelectorAll("[data-go]").forEach(function (b) {
      b.querySelector(".sumline__label").textContent = items[+b.getAttribute("data-go")].dataset.name;
      b.addEventListener("click", function () { show(+b.getAttribute("data-go")); });
    });
    sum.querySelector('[data-w="back"]').addEventListener("click", function () { show(idx); });
  }
  nav.addEventListener("click", function (e) {
    var b = e.target.closest("[data-w]");
    if (!b) return;
    var w = b.getAttribute("data-w");
    if (w === "none") {
      inputs(items[idx]).forEach(function (i) { i.value = "۰"; });
      touched[idx] = true; none[idx] = true;
      if (idx < items.length - 1) show(idx + 1); else summary();
    } else if (w === "next") {
      fill(idx);
      if (idx < items.length - 1) show(idx + 1); else summary();
    } else if (w === "prev") { fill(idx); show(idx - 1); }
    else if (w === "sum") summary();
  });
  // Enter in a box = «بعدی» (never an early submit of the whole count)
  form.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.matches("input[data-size]") && sum.hidden) { e.preventDefault(); nav.querySelector('[data-w="next"]').click(); }
  });
  show(0);
})();
