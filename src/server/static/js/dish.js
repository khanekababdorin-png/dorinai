/* T-095 (owner) — «آنالیز غذاها» and «کوبیده»: the row editor and the searchable choice.
   * [data-pick]: a text box that searches the options (JSON from json_script) — names that START with the typed text
     first, then names that contain it; picking sets the hidden value and the row's unit (allowed + default).
   * [data-drows]: «+ افزودن کالا» adds a row, × removes one (row numbers may have gaps; the server reads them all).
   * [data-dish-search]: the list filters while typing (the server filters too, without JavaScript).
   T-099 (owner): ONE unit per choice, shown beside the number (opt.u = gram / piece / portion, opt.w = its word). When
   a new choice has ANOTHER unit and an amount was typed, the amount is cleared and a note says why (never kept
   silently; the server refuses it too).
   Display only: the server checks every value again. */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function norm(s) {
    return String(s || "").replace(/[0-9]/g, function (d) { return FA[+d]; })
      .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[‌\s]+/g, " ").trim().toLowerCase();
  }
  var cache = {};
  function options(id) {
    if (!cache[id]) {
      var el = document.getElementById(id);
      try { cache[id] = el ? JSON.parse(el.textContent) : []; } catch (e) { cache[id] = []; }
    }
    return cache[id];
  }
  function find(id, v) {
    var all = options(id);
    for (var i = 0; i < all.length; i++) if (all[i].v === v) return all[i];
    return null;
  }
  function rank(id, q) {
    var n = norm(q), starts = [], has = [];
    options(id).forEach(function (o) {
      var l = norm(o.l);
      if (!n || l.indexOf(n) === 0) starts.push(o);
      else if (l.indexOf(n) > 0 || norm(o.g).indexOf(n) === 0) has.push(o);
    });
    return starts.concat(has).slice(0, 40);
  }

  var WORD = { gram: "گرم", piece: "عدد", portion: "عدد" };
  function setUnit(row, opt, keep) {
    var hid = row.querySelector("[data-unit]"), word = row.querySelector("[data-unit-word]");
    var qty = row.querySelector(".drow__qty"), note = row.querySelector("[data-drow-note]");
    if (!hid) return;
    var u = opt ? (typeof opt.u === "string" ? opt.u : opt.d) : "";
    var same = function (a, b) { return a === b || (WORD[a] && WORD[a] === WORD[b]); };
    if (!keep && qty && qty.value.trim() && hid.value && u && !same(hid.value, u)) {
      qty.value = "";
      if (note) { note.textContent = "واحد عوض شد (" + (WORD[u] || "") + ")؛ مقدار را دوباره بنویسید."; note.hidden = false; }
    } else if (!keep && note) { note.hidden = true; }
    if (!keep || !hid.value) hid.value = u;
    if (word) word.textContent = opt ? (opt.w || WORD[u] || "") : "";
  }

  function closeList(box) {
    var ul = box.querySelector(".suggest");
    if (ul) ul.remove();
    box.querySelector("[data-pick-q]").setAttribute("aria-expanded", "false");
  }
  function pick(box, opt) {
    box.querySelector("[data-pick-value]").value = opt ? opt.v : "";
    box.querySelector("[data-pick-q]").value = opt ? opt.l : "";
    box.classList.remove("is-bad");
    var row = box.closest("[data-drow]");
    if (row) setUnit(row, opt, false);
    closeList(box);
  }
  function openList(box) {
    var id = box.closest("[data-drows]").getAttribute("data-opts");
    var q = box.querySelector("[data-pick-q]");
    var list = rank(id, q.value === (find(id, box.querySelector("[data-pick-value]").value) || {}).l ? "" : q.value);
    closeList(box);
    var ul = document.createElement("ul");
    ul.className = "suggest";
    ul.setAttribute("role", "listbox");
    if (!list.length) {
      var li0 = document.createElement("li");
      li0.className = "suggest__none";
      li0.textContent = "پیدا نشد";
      ul.appendChild(li0);
    }
    list.forEach(function (o, k) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.textContent = o.l;
      if (o.g) { var g = document.createElement("small"); g.textContent = " · " + o.g; li.appendChild(g); }
      if (k === 0) li.classList.add("is-active");
      li.addEventListener("mousedown", function (e) { e.preventDefault(); pick(box, o); });
      ul.appendChild(li);
      li._opt = o;
    });
    if (window.dorinQuickDef) {      // T-095 part E: define a new item right here
      var nw = document.createElement("li");
      nw.setAttribute("role", "option");
      nw.className = "suggest__new";
      nw.textContent = "+ تعریف جدید" + (q.value.trim() ? " «" + q.value.trim() + "»" : "");
      nw._new = true;
      nw.addEventListener("mousedown", function (e) { e.preventDefault(); quick(box); });
      ul.appendChild(nw);
    }
    box.classList.add("suggest-host");
    box.appendChild(ul);
    q.setAttribute("aria-expanded", "true");
  }
  function quick(box) {
    var id = box.closest("[data-drows]").getAttribute("data-opts");
    var q = box.querySelector("[data-pick-q]");
    closeList(box);
    window.dorinQuickDef(q.value.trim(), function (item) {
      if (!item) { q.focus(); return; }
      var v = "i" + item.id, opt = find(id, v);
      if (!opt && !item.existing) {
        opt = { v: v, l: item.name, g: item.group_name || "", u: item.default, w: WORD[item.default] || "" };
        options(id).push(opt);
      }
      if (opt) pick(box, opt);
    });
  }
  function move(box, d) {
    var items = box.querySelectorAll(".suggest [role=option]");
    if (!items.length) return;
    var cur = -1;
    items.forEach(function (li, k) { if (li.classList.contains("is-active")) cur = k; li.classList.remove("is-active"); });
    var nx = Math.max(0, Math.min(items.length - 1, cur + d));
    items[nx].classList.add("is-active");
    items[nx].scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("focusin", function (e) {
    var q = e.target.closest && e.target.closest("[data-pick-q]");
    if (q) { openList(q.closest("[data-pick]")); q.select && q.select(); }
  });
  document.addEventListener("input", function (e) {
    var q = e.target.closest && e.target.closest("[data-pick-q]");
    if (q) openList(q.closest("[data-pick]"));
    var s = e.target.closest && e.target.closest("[data-dish-search]");
    if (s) {
      var n = norm(s.value);
      document.querySelectorAll("[data-dish-row]").forEach(function (li) {
        li.hidden = !!n && norm(li.getAttribute("data-key")).indexOf(n) < 0;
      });
    }
  });
  document.addEventListener("keydown", function (e) {
    var q = e.target.closest && e.target.closest("[data-pick-q]");
    if (!q) return;
    var box = q.closest("[data-pick]");
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (!box.querySelector(".suggest")) openList(box); move(box, e.key === "ArrowDown" ? 1 : -1); }
    else if (e.key === "Enter") {
      var act = box.querySelector(".suggest [role=option].is-active");
      if (act && act._new) { e.preventDefault(); quick(box); }
      else if (act) { e.preventDefault(); pick(box, act._opt); }
    } else if (e.key === "Escape") closeList(box);
  });
  document.addEventListener("focusout", function (e) {
    var q = e.target.closest && e.target.closest("[data-pick-q]");
    if (!q) return;
    var box = q.closest("[data-pick]");
    setTimeout(function () {
      if (box.contains(document.activeElement)) return;
      var id = box.closest("[data-drows]").getAttribute("data-opts");
      var cur = find(id, box.querySelector("[data-pick-value]").value);
      if (!q.value.trim()) pick(box, null);
      else if (!cur || cur.l !== q.value) {
        var m = rank(id, q.value);
        if (m.length === 1 || (m.length && norm(m[0].l) === norm(q.value))) pick(box, m[0]);
        else { box.querySelector("[data-pick-value]").value = ""; box.classList.add("is-bad"); closeList(box); }
      } else closeList(box);
    }, 120);
  });

  // ---- rows: add / remove
  function nextIndex(drows) {
    var max = -1, p = drows.getAttribute("data-prefix") || "";
    drows.querySelectorAll("[data-pick-value]").forEach(function (h) {
      var m = h.name.slice(p.length).match(/^r-(\d+)-what$/);
      if (m) max = Math.max(max, +m[1]);
    });
    return max + 1;
  }
  document.addEventListener("click", function (e) {
    var add = e.target.closest && e.target.closest("[data-drow-add]");
    if (add) {
      var drows = add.closest("[data-drows]"), list = drows.querySelector(".drows__list");
      var proto = list.querySelector("[data-drow]");
      var row = proto.cloneNode(true), n = nextIndex(drows), p = drows.getAttribute("data-prefix") || "";
      row.querySelectorAll("[name]").forEach(function (f) {
        f.name = f.name.replace(/r-\d+-/, "r-" + n + "-");
        f.value = "";
      });
      var nt = row.querySelector("[data-drow-note]");
      if (nt) { nt.hidden = true; nt.textContent = ""; }
      row.querySelectorAll("[data-pick-q]").forEach(function (q) { q.value = ""; });
      row.querySelectorAll(".suggest").forEach(function (u) { u.remove(); });
      row.querySelector("[data-pick]").classList.remove("is-bad");
      setUnit(row, null, false);
      list.appendChild(row);
      row.querySelector("[data-pick-q]").focus();
      return;
    }
    var del = e.target.closest && e.target.closest("[data-drow-del]");
    if (del) {
      var r = del.closest("[data-drow]"), lst = r.parentNode;
      if (lst.querySelectorAll("[data-drow]").length > 1) r.remove();
      else {                                   // the last row is emptied, not removed (the «+» needs a pattern)
        r.querySelectorAll("input").forEach(function (f) { f.value = ""; });
        setUnit(r, null, false);
      }
    }
  });
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("[data-nostock]")) {
      var box = document.querySelector("[data-rows-box]");
      if (box) box.hidden = e.target.value === "1" && e.target.checked;
    }
  });
  // the starting rows: the unit choices follow the item already chosen (the stored unit is kept)
  document.querySelectorAll("[data-drows]").forEach(function (d) {
    var id = d.getAttribute("data-opts");
    d.querySelectorAll("[data-drow]").forEach(function (row) {
      setUnit(row, find(id, row.querySelector("[data-pick-value]").value), true);
    });
  });
  // T-104 part 3c (owner): the dish name ✎ — saved with fetch, the page is NOT reloaded (unsaved rows stay). Without
  // JavaScript the form is shown and posts normally.
  var pen = document.querySelector("[data-dish-pen]"), nf = document.querySelector("[data-dish-name-form]");
  if (pen && nf) {
    nf.hidden = true;                          // shown on ✎ (without JavaScript it stays visible)
    pen.addEventListener("click", function () {
      nf.hidden = !nf.hidden;
      pen.setAttribute("aria-expanded", nf.hidden ? "false" : "true");
      if (!nf.hidden) nf.querySelector("input[name=shown_name]").focus();
    });
    nf.addEventListener("submit", function (e) {
      if (!window.fetch || !window.FormData) return;
      e.preventDefault();
      var msg = nf.querySelector("[data-dish-name-msg]"), btn = nf.querySelector("button[type=submit]");
      btn.disabled = true;
      fetch(window.location.pathname, {method: "POST", body: new FormData(nf), credentials: "same-origin",
                                       headers: {"X-Requested-With": "fetch"}})
        .then(function (r) { return r.json(); })
        .then(function (j) {
          btn.disabled = false;
          if (j.ok) {
            document.querySelectorAll("[data-dish-name]").forEach(function (el) { el.textContent = j.name; });
            msg.textContent = "نام ذخیره شد: " + j.name;
            nf.hidden = true;
            pen.setAttribute("aria-expanded", "false");
            pen.focus();
          } else { msg.textContent = j.error || "ذخیره نشد؛ دوباره امتحان کنید."; }
        })
        .catch(function () { btn.disabled = false; msg.textContent = "ذخیره نشد؛ اتصال را بررسی کنید."; });
    });
  }
})();
