/* T-110 (owner, D-130) — «ثبت فاکتور خرید» of a branch, DISPLAY HELP ONLY: shows / hides fields and asks the server
   (warehouse:bought_look, the SAME calculation as the save) for the amounts, the recent invoices and the money records. */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function money(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "٬").replace(/[0-9]/g, function (d) { return FA[+d]; }); }
  document.querySelectorAll("form[data-bg]").forEach(function (form) {
    var cat = {}, timer = null, seq = 0;
    try { JSON.parse(document.getElementById("bg-catalog").textContent).forEach(function (c) { cat[String(c.id)] = c; }); } catch (e) {}
    var list = form.querySelector("[data-bg-rows]"), out = form.querySelector("[data-bg-look]"), total = form.querySelector("[data-bg-total]");
    var rows = function () { return Array.prototype.slice.call(list.querySelectorAll("[data-bg-row]")); };
    var get = function (li, n) { return li.querySelector('[name="' + n + '"]'); };
    function filled(li) { return ["b_item", "b_name", "b_packs", "b_loose", "b_price"].some(function (n) { return get(li, n).value.trim(); }); }
    function shape(li, chosen) {
      var id = get(li, "b_item").value, c = cat[id];
      li.querySelector("[data-bg-rname]").hidden = id !== "new";
      if (id !== "new") get(li, "b_name").value = "";
      li.querySelectorAll("[data-bg-pack]").forEach(function (e) { e.textContent = c && c.pack ? c.pack : "بسته"; });
      li.querySelectorAll("[data-bg-unit]").forEach(function (e) { e.textContent = c ? c.unit : "واحد"; });
      var per = get(li, "b_per"), last = li.querySelector("[data-bg-last]"), content = get(li, "b_content");
      per.options[0].textContent = "هر " + (c ? c.unit : "واحد");
      per.options[1].textContent = "هر " + (c && c.pack ? c.pack : "بسته");
      last.hidden = !(c && c.last !== "");
      if (c && c.last !== "") last.textContent = "آخرین خرید این شعبه: " + money(c.last) + " ریال " + (c.per === "pack" ? per.options[1].textContent : per.options[0].textContent);
      if (chosen) { content.value = c && c.content ? c.content : ""; per.value = c ? (c.per || (c.pack ? "pack" : "unit")) : per.value; }
    }
    function refresh() {
      var free = 0;
      rows().forEach(function (li) { li.hidden = !filled(li) && li.dataset.opened !== "1" && free++ > 0; });
      var m = form.querySelector('[name="money"]:checked'), paid = form.querySelector("[data-bg-paid]");
      if (paid && form.querySelector('[name="money"]')) paid.hidden = !(m && m.value === "paid");
      var links = out.querySelector("[data-bg-links]");
      if (links) links.hidden = !(m && m.value === "link");
      var acc = form.querySelector('[name="account"]:checked'), name = form.querySelector("[data-bg-name]");
      if (name) name.hidden = !!(acc && acc.value);
    }
    function ask() {
      var p = new URLSearchParams(), sent = rows().filter(filled), mine = ++seq;
      new FormData(form).forEach(function (v, k) { if (k !== "csrfmiddlewaretoken" && k !== "client_token" && k.slice(0, 2) !== "b_") p.append(k, v); });
      sent.forEach(function (li) { ["b_item", "b_name", "b_packs", "b_content", "b_loose", "b_price", "b_per"].forEach(function (n) { p.append(n, get(li, n).value); }); });
      if (form.dataset.inv) p.set("inv", form.dataset.inv);
      if (!p.get("link") && out.dataset.link) p.set("link", out.dataset.link);
      fetch(form.dataset.look + "?" + p, { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d || mine !== seq) return;
          rows().forEach(function (li) { li.querySelector("[data-bg-amount]").textContent = ""; });
          d.amounts.forEach(function (a, n) { if (sent[n]) sent[n].querySelector("[data-bg-amount]").textContent = "مبلغ: " + a + " ریال"; });
          total.textContent = d.total || "—";
          out.innerHTML = d.html;
          refresh();
        }).catch(function () {});
    }
    function changed(e) {
      if (e && e.target.matches && e.target.matches("[data-bg-item]") && e.type === "change") shape(e.target.closest("[data-bg-row]"), true);
      if (e && e.target.name === "link") { out.dataset.link = e.target.value; return; }
      refresh();
      if (e && e.target.name === "money") return;
      clearTimeout(timer); timer = setTimeout(ask, 350);
    }
    form.querySelector("[data-bg-add]").addEventListener("click", function () {
      var all = rows(), li = all.filter(function (x) { return x.hidden; })[0];
      if (!li) {
        li = all[all.length - 1].cloneNode(true);
        li.querySelectorAll("[id]").forEach(function (el) { el.id = el.id.replace(/-\d+$/, "-" + (all.length + 1)); });
        li.querySelectorAll("label[for]").forEach(function (el) { el.htmlFor = el.htmlFor.replace(/-\d+$/, "-" + (all.length + 1)); });
        li.querySelectorAll("input").forEach(function (el) { el.value = ""; });
        get(li, "b_item").value = ""; li.querySelector("[data-bg-amount]").textContent = "";
        list.appendChild(li); shape(li);
      }
      li.dataset.opened = "1"; li.hidden = false; get(li, "b_item").focus();
    });
    form.addEventListener("input", changed);
    form.addEventListener("change", changed);
    rows().forEach(function (li) { shape(li); });
    refresh(); ask();
  });
})();
