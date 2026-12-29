/* T-093a (owner) — «ثبت خرید», DISPLAY HELP ONLY. Every number shown (owner's fixed price, row amount, total, ready
   packs, the 25 % lock) comes from the server (office:goods_calc → warehouse.purchases.preview_json, the SAME
   calculation as the save). This file only shows / hides fields and asks the server again while typing. */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹", boss = document.body.getAttribute("data-owner-name") || "";      // T-093c: display name
  function toFa(s) { return String(s).replace(/[0-9]/g, function (d) { return FA[+d]; }); }
  function money(n) { return toFa(String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "٬")); }

  function setup(form) {
    var cat = {};
    try { JSON.parse(document.getElementById("gp-catalog").textContent).forEach(function (c) { cat[String(c.id)] = c; }); } catch (e) {}
    var list = form.querySelector("[data-gp-rows]"), add = form.querySelector("[data-gp-add]");
    var totalOut = form.querySelector("[data-gp-total]"), timer = null, seq = 0;
    var q = function (li, sel) { return li.querySelector(sel); };
    var val = function (li, name) { var el = li.querySelector('[name="' + name + '"]'); return el ? el.value.trim() : ""; };

    function filled(li) {
      return !!(val(li, "g_item") || val(li, "g_name") || val(li, "g_qty") || val(li, "g_price") || val(li, "g_packs") || val(li, "g_loose"));
    }

    // T-105 (D-122): a packaged item is typed in packages (+ loose units); an empty content = the quantity in its unit
    function packShape(li, c) {
      var box = q(li, "[data-gp-pack]"), content = q(li, "[data-gp-content]");
      var qtyNow = val(li, "g_qty"), own = !!content.value.trim() && !content.dataset.prefill;  // a saved package line
      var on = !!(c && (c.pack || own));
      box.hidden = !on;
      if (!on) {
        box.querySelectorAll("input").forEach(function (el) { el.value = ""; });
        q(li, "[data-gp-qty-box]").hidden = false;
        return false;
      }
      q(li, "[data-gp-pname]").textContent = c.pack || "بسته"; q(li, "[data-gp-pname2]").textContent = c.pack || "بسته";
      q(li, "[data-gp-base]").textContent = c.base; q(li, "[data-gp-base2]").textContent = c.base;
      // an old line typed in the item's unit keeps its quantity: no content is prefilled over it (finance review)
      if (!content.value.trim() && !qtyNow && content.dataset.prefill !== String(c.id) && c.content) {
        content.value = toFa(c.content).replace(".", "٫");             // the usual content: changeable for THIS line
        content.dataset.prefill = String(c.id);
      }
      var byPack = !!content.value.trim();
      q(li, "[data-gp-qty-box]").hidden = byPack;
      if (byPack) { var qi = q(li, '[name="g_qty"]'); if (qi) qi.value = ""; }
      return byPack;
    }

    function shape(li) {                 // show / hide by the chosen item (no number is computed here)
      var id = val(li, "g_item"), c = cat[id];
      q(li, "[data-gp-name-box]").hidden = id !== "new";
      var byPack = packShape(li, c);
      var unit = c ? (byPack ? c.pack : c.unit) : "واحد";
      q(li, "[data-gp-unit]").textContent = c ? "(" + c.unit + ")" : "";
      q(li, "[data-gp-unit2]").textContent = unit;
      var price = q(li, "[data-gp-price]"), owner = q(li, "[data-gp-owner]");
      if (c && c.fixed && c.owner_price !== "") {
        price.readOnly = true;
        price.value = money(c.owner_price);
        price.classList.add("is-fixed");
        owner.hidden = false;
        owner.textContent = "قیمت ثابت " + boss + " (قابل تغییر نیست)";
      } else {
        if (price.readOnly) { price.value = ""; }
        price.readOnly = false;
        price.classList.remove("is-fixed");
        owner.hidden = !(c && c.fixed);
        owner.textContent = c && c.fixed ? "قیمت ثابت هنوز تعیین نشده؛ قیمت را بنویسید (" + boss + " می‌بیند)." : "";
        // T-099 (owner): the last purchase price is filled in (it can be changed); a price typed by hand is never replaced
        // T-105: not for a package line (the last price is per unit, the field asks the price of one package)
        if (c && !byPack && c.last !== "" && c.last !== undefined && (!price.value.trim() || (price.dataset.prefill && price.dataset.prefill !== id))) {
          price.value = money(c.last);
          price.dataset.prefill = id;
        } else if (price.dataset.prefill && price.dataset.prefill !== id) { price.value = ""; delete price.dataset.prefill; }
        if (c && c.last !== "" && c.last !== undefined && !c.fixed) {
          owner.hidden = false;
          owner.textContent = "آخرین خرید: " + money(c.last) + " ریال هر " + (c.base || c.unit) + " · " + c.last_day;
        }
      }
      var second = q(li, "[data-gp-second-box]");
      second.hidden = !(c && c.second);
      if (c && c.second) {
        q(li, "[data-gp-second-name]").textContent = c.second;
        q(li, "[data-gp-second-name2]").textContent = c.second;
      }
      if (!(c && c.second)) second.querySelector("input").value = "";
      q(li, "[data-gp-fix]").hidden = !(c && c.stock) || byPack;  // T-093g: every stocked group (T-105: not packages)
    }

    function refreshRows() {           // the filled rows + one empty row; «+ کالای دیگر» adds more
      var shownEmpty = 0;
      list.querySelectorAll("[data-gp-row]").forEach(function (li) {
        if (filled(li) || li.dataset.opened === "1") { li.hidden = false; return; }
        li.hidden = shownEmpty > 0;
        shownEmpty += 1;
      });
    }

    function ask() {
      var params = new URLSearchParams(), sent = [];
      params.set("purchase_date", (form.querySelector('[name="purchase_date"]') || {}).value || "");
      if (form.dataset.purchase) params.set("purchase", form.dataset.purchase);
      list.querySelectorAll("[data-gp-row]").forEach(function (li) {
        if (!filled(li)) return;
        sent.push(li);
        ["g_item", "g_name", "g_qty", "g_price", "g_second", "g_rfull", "g_rpart", "g_srfull", "g_srpart",
         "g_packs", "g_content", "g_loose"].forEach(function (k) {
          params.append(k, val(li, k));
        });
      });
      list.querySelectorAll("[data-gp-row]").forEach(function (li) {
        if (sent.indexOf(li) < 0) {
          q(li, "[data-gp-count]").textContent = ""; q(li, "[data-gp-amount]").textContent = "";
          q(li, "[data-gp-scount]").hidden = true; q(li, "[data-gp-lock]").hidden = true;
        }
      });
      if (!sent.length) { totalOut.textContent = "—"; return; }
      var mine = ++seq;
      fetch(form.dataset.calc + "?" + params.toString(), { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data || mine !== seq) return;
          sent.forEach(function (li) {
            q(li, "[data-gp-amount]").textContent = ""; q(li, "[data-gp-count]").textContent = "";
            q(li, "[data-gp-lock]").hidden = true; q(li, "[data-gp-scount]").hidden = true;
          });
          data.rows.forEach(function (r) {
            var li = sent[r.n - 1];
            if (!li) return;
            var c = cat[val(li, "g_item")];
            q(li, "[data-gp-amount]").textContent = r.amount === null ? "" : "مبلغ: " + money(r.amount) + " ریال" + (r.special ? " (قیمت ویژه‌ی " + boss + ")" : "");
            var pt = q(li, "[data-gp-ptotal]");                 // T-105: the live total in the item's unit
            pt.hidden = !r.qty;
            pt.textContent = r.qty ? "جمع: " + r.qty + " " + (c ? c.base : "") + (r.unit_price ? " · هر " + (c ? c.base : "واحد") + " " + money(r.unit_price) + " ریال" : "") : "";
            var lock = q(li, "[data-gp-lock]");
            lock.hidden = !r.lock; lock.textContent = r.lock || "";
            var cnt = q(li, "[data-gp-count]");
            if (r.count) {
              cnt.textContent = r.count.missing ? (c ? c.name + ": " : "") + r.count.missing + " — تعداد بسته را در «شمارش واقعی» بنویسید."
                : (r.count.simple ? "به موجودی" : "آماده") + (c ? " (" + c.name + ")" : "") + ": " + r.count.text + (r.count.has_pack ? "" : " (اندازه‌ی بسته ثبت نشده)");
              var pu = q(li, "[data-gp-punit]"); if (pu) pu.textContent = r.count.piece ? "(عدد)" : "(کیلو)";
              var rf = q(li, "[data-gp-rf]"), rp = q(li, "[data-gp-rp]");
              if (rf) rf.placeholder = r.count.full === null ? "" : toFa(r.count.full);
              if (rp) rp.placeholder = r.count.partial === null ? "" : toFa(r.count.partial).replace(".", "٫");
            }
            var sc = q(li, "[data-gp-scount]");
            if (r.second) {
              sc.hidden = false;
              sc.textContent = (c ? c.second : "") + ": " + (r.second.missing ? r.second.missing : r.second.text);
              q(li, "[data-gp-sfix]").hidden = false;
            } else {
              q(li, "[data-gp-sfix]").hidden = true;
            }
          });
          totalOut.textContent = data.total === null || data.total === undefined ? "—" : money(data.total);
        })
        .catch(function () {});
    }

    function changed(e) {
      var li = e && e.target && e.target.closest ? e.target.closest("[data-gp-row]") : null;
      if (li && (e.target.matches("[data-gp-item]") || e.target.matches("[data-gp-content]"))) shape(li);
      refreshRows();
      clearTimeout(timer);
      timer = setTimeout(ask, 350);
    }

    if (add) add.addEventListener("click", function () {
      var rows = list.querySelectorAll("[data-gp-row]"), hidden = null;
      rows.forEach(function (li) { if (!hidden && li.hidden) hidden = li; });
      if (!hidden) {
        var last = rows[rows.length - 1];
        hidden = last.cloneNode(true);
        var n = rows.length + 1;
        hidden.querySelectorAll("[id]").forEach(function (el) { el.id = el.id.replace(/-\d+$/, "-" + n); });
        hidden.querySelectorAll("label[for]").forEach(function (el) { el.htmlFor = el.htmlFor.replace(/-\d+$/, "-" + n); });
        hidden.querySelectorAll("input").forEach(function (el) { el.value = ""; el.readOnly = false; delete el.dataset.prefill; el.placeholder = el.name === "g_second" ? "۰" : ""; });
        hidden.querySelector("select").value = "";
        hidden.querySelectorAll("[data-gp-count],[data-gp-amount],[data-gp-scount],[data-gp-lock]").forEach(function (el) { el.textContent = ""; });
        list.appendChild(hidden);
        shape(hidden);
      }
      hidden.dataset.opened = "1";
      hidden.hidden = false;
      var s = hidden.querySelector("select");
      if (s) s.focus();
    });
    form.addEventListener("input", changed);
    form.addEventListener("input", function (e) {          // T-099: a price typed by hand is the person's own
      if (e.target.matches && e.target.matches("[data-gp-price]")) delete e.target.dataset.prefill;
    });
    form.addEventListener("change", changed);
    list.querySelectorAll("[data-gp-row]").forEach(shape);
    refreshRows();
    ask();
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-gp]").forEach(setup);
  });
})();
