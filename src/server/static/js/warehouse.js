/* T-092 (owner, D-108) — warehouse stage 1, DISPLAY HELP ONLY: the server computes every amount again on save
   (apps/warehouse/pricing.py is THE rule). Same rounding: half up to a whole rial at each shown price.
   1) «کالاها و قیمت‌ها» item form [data-wh-price]: the selling price per ready kg (and per piece) live.
   2) «فروش به شعبه» [data-wh-sale]: kg and amount per row and the computed total at once; a row without a price
      opens «مبلغ درست نیست؟» (the final amount must be typed then). */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function toFa(s) { return String(s).replace(/[0-9]/g, function (d) { return FA[+d]; }); }
  function num(v, allowNeg) {
    var s = String(v == null ? "" : v).replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); })
      .replace(/[٬,\s]/g, "").replace(/[٫\/،]/g, ".").replace("−", "-").trim();
    if (!s) return null;
    var n = Number(s);
    if (!isFinite(n) || (!allowNeg && n < 0)) return NaN;
    return n;
  }
  function amountNum(v) {             // rial inputs: «۱٬۲۳۴» / «1,234»
    var s = String(v == null ? "" : v).replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
      .replace(/[٬,\s]/g, "").trim();
    if (!s) return null;
    var n = Number(s);
    return isFinite(n) && n >= 0 ? n : NaN;
  }
  function rial(x) { return Math.floor(x + 0.5 + 1e-9); }          // half up (amounts are never negative here)
  function money(n) { return toFa(String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "٬")); }
  function kgShow(n) { return toFa(String(Math.round(n * 1000) / 1000)).replace(".", "٫"); }

  // ---- 1) item form
  function priceForm(form) {
    var f = function (name) { return form.querySelector('[name="' + name + '"]'); };
    var out = form.querySelector("[data-wh-price-out]"), pieceOut = form.querySelector("[data-wh-piece-out]");
    var miss = form.querySelector("[data-wh-missing]"), label = form.querySelector("[data-wh-price-label]");
    var LABELS = { purchase_price: "قیمت خرید هر کیلو", yield_kg: "کیلوی آماده از ۱۰۰ کیلو",
      additives_cost: "هزینهٔ افزودنی‌ها", overhead: "سهم هزینهٔ مرکزی", screw_percent: "پیچ تنظیم",
      piece_kg: "وزن معمول یک عدد" };
    // T-093g: the group is the first field; it decides which fields count (cold / goods = a simple group / additive)
    // and, for «فقط تعداد» / «فقط وزن», the unit. «+ گروه تازه» = a simple group, its name typed right here.
    var gsel = f("group"), kinds = {};
    try { JSON.parse((document.getElementById("wh-groups") || {}).textContent || "[]").forEach(function (g) { kinds[g.code] = g; }); } catch (e) {}
    function kind() { var g = gsel ? kinds[gsel.value] : null; return g ? g.kind : (gsel && gsel.value === "__new" ? "goods" : "cold"); }
    function fixedUnit() { var g = gsel ? kinds[gsel.value] : null; return g ? g.unit : ""; }
    function unit() { var fu = fixedUnit(); if (fu) return fu; var u = f("unit"); return u ? u.value : "kg"; }
    function shapeGroup() {
      var k = kind(), fu = fixedUnit();
      form.querySelectorAll("[data-kinds]").forEach(function (el) { el.hidden = el.getAttribute("data-kinds").split(" ").indexOf(k) < 0; });
      var nb = form.querySelector("[data-wh-newgroup]"); if (nb) nb.hidden = !(gsel && gsel.value === "__new");
      var ub = form.querySelector("[data-wh-unitbox]"), un = form.querySelector("[data-wh-unitnote]");
      if (ub) ub.hidden = k === "additive" || !!fu;
      if (un) { un.hidden = !fu || k === "additive"; un.textContent = fu ? "واحد شمارش این گروه: " + (fu === "piece" ? "عدد" : "کیلو") : ""; }
      form.querySelectorAll("[data-price-label]").forEach(function (el) { el.hidden = el.getAttribute("data-price-label") !== k; });
      return k;
    }
    // T-093a (owner only page): additive rows → their sum with each additive's current price (latest purchase, else
    // the starting price); «روز» items use the latest purchase price when there is one (same rule as the server).
    var adds = {};
    try { JSON.parse((document.getElementById("wh-additives") || {}).textContent || "[]").forEach(function (a) { adds[String(a.id)] = a; }); } catch (e) {}
    var box = form.querySelector("[data-wh-live-purchase]");
    var livePurchase = box && box.dataset.whLivePurchase ? Number(box.dataset.whLivePurchase) : null;
    function additiveRows() {
      var sels = form.querySelectorAll('[name="add_item"]'), amts = form.querySelectorAll('[name="add_amount"]');
      var any = false, total = 0, missing = [];
      sels.forEach(function (sel, i) {
        var a = adds[sel.value], q = num(amts[i] ? amts[i].value : "");
        if (!sel.value) return;
        any = true;
        if (!a || a.price === null || a.price === "") { if (a) missing.push(a.name); return; }
        if (q === null || isNaN(q)) return;
        total += q * Number(a.price);
      });
      return { any: any, sum: missing.length ? null : rial(total), missing: missing };
    }
    function update() {
      var k = shapeGroup(), simple = k === "goods";
      var piece = unit() === "piece";
      form.querySelectorAll("[data-wh-kg-only]").forEach(function (el) { el.hidden = piece; });
      form.querySelectorAll("[data-wh-piece-only]").forEach(function (el) { el.hidden = !piece || simple; });
      form.querySelectorAll("[data-wh-pieces-pack]").forEach(function (el) { el.hidden = !piece; });
      if (k === "additive") return;
      var ar = simple ? { any: false, sum: null, missing: [] } : additiveRows();
      var typedWrap = form.querySelector("[data-wh-typed-additives]");
      if (typedWrap) typedWrap.hidden = ar.any;
      var sumOut = form.querySelector("[data-wh-add-sum]"), addMiss = form.querySelector("[data-wh-add-missing]");
      if (sumOut) sumOut.textContent = !ar.any ? "—" : (ar.sum === null ? "—" : money(ar.sum));
      if (addMiss) { addMiss.hidden = !ar.missing.length; addMiss.textContent = ar.missing.length ? "قیمت ندارد: " + ar.missing.join("، ") : ""; }
      var ptype = f("price_type") ? f("price_type").value : "";
      var v = { purchase_price: (ptype !== "fixed" && livePurchase !== null) ? livePurchase : amountNum(f("purchase_price").value),
        additives_cost: simple ? 0 : (ar.any ? ar.sum : amountNum(f("additives_cost").value)),
        overhead: amountNum(f("overhead").value), yield_kg: simple ? 100 : num(f("yield_kg").value),
        screw_percent: num(f("screw_percent").value, true), piece_kg: simple ? null : num(f("piece_kg").value) };
      var missing = [];
      ["purchase_price", "yield_kg", "additives_cost", "overhead", "screw_percent"].forEach(function (k) {
        if (v[k] === null || isNaN(v[k])) missing.push(LABELS[k]);
      });
      if (v.yield_kg === 0) missing.push(LABELS.yield_kg);
      if (piece && !simple && (v.piece_kg === null || isNaN(v.piece_kg))) missing.push(LABELS.piece_kg);
      var perKg = null;
      if (missing.filter(function (m) { return m !== LABELS.piece_kg; }).length === 0) {
        perKg = rial(((100 * v.purchase_price + v.additives_cost) / v.yield_kg + v.overhead) * (1 + v.screw_percent / 100));
      }
      // T-093g: a simple group is priced per its own unit (a piece item: per piece, the same formula)
      if (label) label.textContent = simple ? (piece ? "قیمت فروش هر عدد" : "قیمت فروش هر کیلو") : "قیمت فروش هر کیلو آماده";
      if (out) out.textContent = perKg === null ? "—" : money(perKg);
      if (pieceOut && simple) { pieceOut.hidden = true; }
      else if (pieceOut) {
        pieceOut.hidden = !piece;
        var strong = pieceOut.querySelector("strong");
        if (strong) strong.textContent = (perKg === null || v.piece_kg === null || isNaN(v.piece_kg)) ? "—" : money(rial(perKg * v.piece_kg));
      }
      if (miss) { miss.hidden = !missing.length; miss.textContent = missing.length ? "خالی است: " + missing.join("، ") : ""; }
    }
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    update();
  }

  // ---- 2) sale form
  function saleForm(form) {
    var data = document.getElementById("wh-catalog");
    var cat = {};
    try { JSON.parse(data ? data.textContent : "[]").forEach(function (c) { cat[String(c.id)] = c; }); } catch (e) {}
    var list = form.querySelector("[data-wh-lines]"), add = form.querySelector("[data-wh-add]");
    var totalOut = form.querySelector("[data-wh-total]"), noPrice = form.querySelector("[data-wh-noprice]");
    var final = form.querySelector("[data-wh-final]");
    var finalInput = form.querySelector('[name="final_amount"]');

    function rowCalc(li) {
      var sel = li.querySelector("[data-wh-item]"), c = cat[sel.value];
      var out = li.querySelector("[data-wh-calc]"), unitEl = li.querySelector("[data-wh-unit]");
      if (unitEl) unitEl.textContent = c && c.piece ? "(عدد)" : "(کیلو)";
      if (!c) { out.textContent = ""; return { empty: true }; }
      var packs = num(li.querySelector("[data-wh-packs]").value), part = num(li.querySelector("[data-wh-partial]").value);
      if (isNaN(packs) || isNaN(part) || (packs !== null && packs % 1) || (c.piece && part !== null && part % 1)) {
        out.textContent = "عدد نامعتبر است."; return { bad: true };
      }
      packs = packs || 0; part = part || 0;
      if (!packs && !part) { out.textContent = "تعداد بسته یا بستهٔ ناقص را بنویسید."; return { bad: true }; }
      var pack = num(c.pack), bits = [];
      if (packs && !pack) { out.textContent = "اندازهٔ بسته ثبت نشده؛ مقدار را در «بستهٔ ناقص» بنویسید."; return { bad: true }; }
      var qty = packs * (pack || 0) + part;
      bits.push(c.piece ? toFa(qty) + " عدد" : kgShow(qty) + " کیلو");
      var amount = null;
      if (c.unit_price !== "" && c.unit_price != null) {
        var up = Number(c.unit_price), pa = Number(c.pack_amount || 0);
        amount = packs * pa + (c.piece ? part * up : rial(up * part));
        if (packs && pa) bits.push(toFa(packs) + " بسته × " + money(pa));
        bits.push(money(amount) + " ریال");
        if (c.purchase !== undefined && c.purchase !== "") bits.push("قیمت هر " + (c.piece ? "عدد " : "کیلو ") + money(up) + " — خرید " + money(c.purchase));
      } else {
        bits.push("بدون قیمت");
      }
      out.textContent = bits.join(" · ");
      return { amount: amount };
    }
    function update() {
      var total = 0, any = false, missing = false, bad = false;
      list.querySelectorAll("[data-wh-line]").forEach(function (li) {
        var r = rowCalc(li);
        if (r.empty) return;
        any = true;
        if (r.bad) bad = true;
        else if (r.amount === null) missing = true;
        else total += r.amount;
      });
      totalOut.textContent = !any || bad || missing ? "—" : money(total);
      if (noPrice) noPrice.hidden = !missing;
      if (final && missing) final.open = true;
      if (finalInput) finalInput.required = missing;
      refreshRows();
    }
    function refreshRows() {         // show the filled rows + one empty row; «+ کالای دیگر» adds more
      var rows = list.querySelectorAll("[data-wh-line]"), shownEmpty = 0;
      rows.forEach(function (li) {
        var filled = li.querySelector("[data-wh-item]").value;
        if (filled) { li.hidden = false; return; }
        if (li.dataset.opened === "1") { li.hidden = false; return; }
        li.hidden = shownEmpty > 0;
        shownEmpty += 1;
      });
      if (add) add.hidden = false;
    }
    if (add) add.addEventListener("click", function () {
      var rows = list.querySelectorAll("[data-wh-line]"), hidden = null;
      rows.forEach(function (li) { if (!hidden && li.hidden) hidden = li; });
      if (!hidden) {                   // clone the last row (empty)
        var last = rows[rows.length - 1];
        hidden = last.cloneNode(true);
        var n = rows.length + 1;
        hidden.querySelectorAll("[id]").forEach(function (el) { el.id = el.id.replace(/-\d+$/, "-" + n); });
        hidden.querySelectorAll("label[for]").forEach(function (el) { el.htmlFor = el.htmlFor.replace(/-\d+$/, "-" + n); });
        hidden.querySelectorAll("input").forEach(function (el) { el.value = ""; });
        hidden.querySelector("select").value = "";
        hidden.querySelector("[data-wh-calc]").textContent = "";
        list.appendChild(hidden);
      }
      hidden.dataset.opened = "1";
      hidden.hidden = false;
      var s = hidden.querySelector("select");
      if (s) s.focus();
    });
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    update();
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-wh-price]").forEach(priceForm);
    document.querySelectorAll("form[data-wh-sale]").forEach(saleForm);
  });
})();
