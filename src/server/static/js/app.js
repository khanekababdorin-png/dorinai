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

  // ---- whole numbers in Persian words: 1250000 -> "یک میلیون و دویست و پنجاه هزار"
  var ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"];
  var TEENS = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"];
  var TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"];
  var HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"];
  var SCALES = ["", "هزار", "میلیون", "میلیارد", "تریلیون"];
  function under1000(n) {
    var parts = [], h = Math.floor(n / 100), r = n % 100;
    if (h) parts.push(HUNDREDS[h]);
    if (r >= 10 && r < 20) parts.push(TEENS[r - 10]);
    else {
      if (Math.floor(r / 10)) parts.push(TENS[Math.floor(r / 10)]);
      if (r % 10) parts.push(ONES[r % 10]);
    }
    return parts.join(" و ");
  }
  function numberToWords(n) {
    if (n === 0) return "صفر";
    var groups = [], i = 0;
    while (n > 0 && i < SCALES.length) {
      var g = n % 1000;
      if (g) groups.unshift(under1000(g) + (SCALES[i] ? " " + SCALES[i] : ""));
      n = Math.floor(n / 1000); i++;
    }
    return groups.join(" و ");
  }
  // Toman equivalent of a rial amount (rial / 10), in words. The stored value stays in rial.
  function tomanText(rial) {
    var neg = rial < 0, a = Math.abs(rial), toman = Math.floor(a / 10), rem = a % 10, out;
    if (toman && rem) out = numberToWords(toman) + " تومان و " + numberToWords(rem) + " ریال";
    else if (rem) out = numberToWords(rem) + " ریال";
    else out = numberToWords(toman) + " تومان";
    return (neg ? "منفی " : "") + out;
  }

  // ---- format the amount inside the input while typing: "1250000" -> "۱٬۲۵۰٬۰۰۰" (caret kept in place)
  function formatInput(input) {
    var v = input.value, ascii = toAscii(v);
    if (!ascii || /[^0-9,٬،\s_'‌ \-−‐–]/.test(ascii)) return;   // leave other text for the error message
    var neg = /^\s*[-−‐–]/.test(ascii);
    var digits = ascii.replace(/[^0-9]/g, "").replace(/^0+(?=\d)/, "");
    var out = (neg ? "−" : "") + toFa(digits.replace(/\B(?=(\d{3})+(?!\d))/g, "٬"));
    if (out === v) return;
    var focused = document.activeElement === input;
    var caretDigits = focused ? toAscii(v.slice(0, input.selectionStart)).replace(/[^0-9]/g, "").length : 0;
    input.value = out;
    if (!focused) return;
    var pos = neg ? 1 : 0, seen = 0;
    while (pos < out.length && seen < caretDigits) { if (/[۰-۹]/.test(out[pos])) seen++; pos++; }
    try { input.setSelectionRange(pos, pos); } catch (err) { /* some input types do not support it */ }
  }

  // ---- live preview under amount inputs: the Toman equivalent in Persian words
  function previewFor(input) {
    if (input.id) {
      var p = document.querySelector('.amount-preview[data-for="' + input.id + '"]');
      if (p) return p;
    }
    return input.parentElement ? input.parentElement.querySelector(".amount-preview") : null;
  }
  function updatePreview(input) {
    var p = previewFor(input);
    if (!p) return;
    var n = parseAmount(input.value);
    if (n === null) { p.textContent = ""; }
    else if (isNaN(n)) { p.textContent = "فقط عدد صحیح وارد کنید"; }
    else { p.textContent = "معادل: " + tomanText(n); }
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
    // ---- form-wide totals, e.g. «جمع پرداخت‌ها» on the central-account payment form (display only)
    document.querySelectorAll("output[data-total-of]").forEach(function (out) {
      var total = 0, bad = false;
      out.closest("form").querySelectorAll('input[name="' + out.getAttribute("data-total-of") + '"]').forEach(function (i) {
        var n = parseAmount(i.value);
        if (n === null) return;
        if (isNaN(n)) bad = true; else total += n;
      });
      out.textContent = bad ? "مبلغ نامعتبر" : LRI + formatAmount(total) + PDI + " ریال";
    });
    updateFormulas();
    updateDayGrid();
  }

  // ---- T-026 / T-028: the cash grid of «گزارش صندوق». Same formulas as apps/branch/services.py, PER COLUMN (ناهار / شام /
  // جمع); display only, the server recalculates on save. Only editable columns are recalculated live.
  function updateDayGrid() {
    var grid = document.querySelector("table.daygrid");
    // only after the user types: on load the server's figures (incl. owner overrides) stay as they are
    if (!grid || !grid.hasAttribute("data-touched")) return;
    var fileSlips = grid.hasAttribute("data-file-slips") ? parseInt(grid.getAttribute("data-file-slips"), 10) : null;
    var slipsOn = {};      // T-107d (D-129): typed for the whole day («جمع», or both shifts) → the file is not used
    grid.querySelectorAll('input.dg-in[data-drole="total_slips"]').forEach(function (i) { if (parseAmount(i.value)) slipsOn[i.getAttribute("data-dcol")] = 1; });
    if (slipsOn[3] || (slipsOn[1] && slipsOn[2])) fileSlips = null;
    [1, 2, 3].forEach(function (col) {
      if (!grid.querySelector('input.dg-in[data-dcol="' + col + '"]')) return;
      var ok = true;
      function sum(role) {
        var t = 0;
        grid.querySelectorAll('input.dg-in[data-dcol="' + col + '"][data-drole="' + role + '"]').forEach(function (i) {
          var n = parseAmount(i.value);
          if (n === null) return;
          if (isNaN(n)) ok = false; else t += n;
        });
        return t;
      }
      function lines(prefix) {      // T-037: new «وجه مانده» / «پرداختی» rows of the table, this column's amounts
        var t = 0;
        grid.querySelectorAll('input.dg-line[data-line="' + prefix + '"][data-dcol="' + col + '"]').forEach(function (a) {
          var n = parseAmount(a.value);
          if (n !== null && !isNaN(n)) t += n;
        });
        return t;
      }
      var recv = {};
      grid.querySelectorAll('output[data-dcol="' + col + '"][data-base]').forEach(function (o) {
        var role = o.getAttribute("data-drole");
        var v = (parseInt(o.getAttribute("data-base"), 10) || 0) + lines(role === "receivable_created" ? "rc" : "rp");
        recv[role] = (recv[role] || 0) + v;
        o.textContent = LRI + formatAmount(v) + PDI;
      });
      var reg = sum("pos") + sum("deposit") + sum("cash") + (recv.receivable_created || 0)
        - (recv.receivable_paid || 0) + sum("returned");
      var after = reg - sum("returned");
      var vals = { total_register: reg, total_after_returns: after, over_short: reg - sum("total_slips") };   // D-047
      // T-107c (D-128): nobody typed «کل فیش» → the sales file's total, for the whole day («جمع») only; never a split
      if (fileSlips !== null && !slipsOn[col]) vals.over_short = (col === 3 && reg !== 0) ? reg - fileSlips : null;
      grid.querySelectorAll('output[data-dformula][data-dcol="' + col + '"]').forEach(function (o) {
        var v = vals[o.getAttribute("data-dformula")];
        var pill = o.parentElement.querySelector(".pill");
        if (!ok) { o.textContent = "مبلغ نامعتبر"; return; }
        if (v === null) { o.textContent = "—"; o.removeAttribute("data-sign"); if (pill) pill.textContent = ""; return; }
        o.textContent = LRI + formatAmount(v) + PDI;
        o.setAttribute("data-sign", v > 0 ? "plus" : (v < 0 ? "minus" : "zero"));
        if (pill && o.getAttribute("data-dformula") === "over_short") {
          pill.textContent = v > 0 ? "اضافه" : (v < 0 ? "کسری" : "برابر");
          pill.className = "pill " + (v < 0 ? "pill--bad" : (v > 0 ? "pill--warn" : "pill--good"));
        }
      });
    });
  }
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches('select[name="rc_col"], select[name="rp_col"]')) {
      var dg = document.querySelector("table.daygrid");
      if (dg) dg.setAttribute("data-touched", "1");
      updateDayGrid();
    }
  });
  // T-028: «✎ ویرایش» of one row of «گزارش صندوق» opens that row's inputs in place (without JS the link reloads the
  // page with ?edit=<row>, which the server opens). The form always posts every row; unopened rows keep their values.
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-dg-edit]");
    if (!a) return;
    var tr = a.closest("tr");
    if (!tr) return;
    e.preventDefault();
    tr.classList.add("is-editing");
    if (!tr.querySelector('input[name="open_row"]')) {
      var h = document.createElement("input");
      h.type = "hidden"; h.name = "open_row"; h.value = a.getAttribute("data-dg-edit");
      tr.querySelector("th").appendChild(h);
    }
    var grid = tr.closest("table.daygrid");
    var col = grid ? grid.getAttribute("data-show") : null;
    var input = (col && tr.querySelector('input.dg-in[data-dcol="' + col + '"]')) || tr.querySelector("input.dg-in");
    if (input) input.focus();
  });
  // T-037 (owner): «+» on «وجه مانده» / «پرداختی وجه مانده» adds one more entry row of that kind to the table.
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-dg-add]");
    if (!b) return;
    e.preventDefault();
    var kind = b.getAttribute("data-dg-add");
    var rows = document.querySelectorAll('table.daygrid tr[data-new="' + kind + '"]');
    if (!rows.length) return;
    // T-056 (owner): the entry lines stay closed under their ONE row; the first «+» only opens them
    var table = rows[0].closest("table.daygrid");
    if (table && !table.hasAttribute("data-open-" + kind)) {
      table.setAttribute("data-open-" + kind, "");
      var f0 = rows[0].querySelector("input:not([type=hidden]), select");
      if (f0) f0.focus();
      return;
    }
    var last = rows[rows.length - 1], clone = last.cloneNode(true);
    clone.querySelectorAll('input:not([type="hidden"])').forEach(function (i) { i.value = ""; i.removeAttribute("placeholder-hint"); });
    clone.querySelectorAll("select").forEach(function (s) { s.selectedIndex = 0; });
    clone.querySelectorAll(".amount-preview").forEach(function (p) { p.textContent = ""; });
    clone.querySelectorAll(".suggest").forEach(function (u) { u.remove(); });
    last.parentNode.insertBefore(clone, last.nextSibling);
    var first = clone.querySelector("input:not([type=hidden]), select");
    if (first) first.focus();
  });
  // T-037 (owner): ناهار + شام = جمع — when two columns of a row are typed, the third column's empty box shows the
  // calculated figure as a hint (display only; the server calculates the third column itself).
  function dgHint(tr) {
    var box = {};
    tr.querySelectorAll("input.dg-in[data-dcol]").forEach(function (i) { box[i.getAttribute("data-dcol")] = i; });
    var v = {};
    ["1", "2", "3"].forEach(function (c) {
      if (!box[c]) return;
      var n = parseAmount(box[c].value);
      v[c] = (n === null || isNaN(n)) ? null : n;
      if (box[c].hasAttribute("data-hint")) { box[c].removeAttribute("placeholder"); box[c].removeAttribute("data-hint"); }
    });
    function hint(c, n) {
      if (!box[c] || box[c].value.trim() !== "") return;
      box[c].setAttribute("placeholder", "خودکار: " + toFa(formatAmount(n)));
      box[c].setAttribute("data-hint", "1");
    }
    if (v["1"] != null && v["2"] != null) hint("3", v["1"] + v["2"]);
    else if (v["3"] != null && v["1"] != null) hint("2", v["3"] - v["1"]);
    else if (v["3"] != null && v["2"] != null) hint("1", v["3"] - v["2"]);
  }
  document.addEventListener("input", function (e) {
    var t = e.target;
    if (t.classList && t.classList.contains("dg-in") && !t.classList.contains("dg-line")) dgHint(t.closest("tr"));
  });

  // T-036 (owner): «پوز طرف‌حساب شعبه / مرکزی» — a searchable picker adds a counterparty's row; «✕ حذف» hides it again
  // and empties its amounts (saved only with «ذخیره»: an emptied amount = no row, exactly as typing it empty).
  // T-049 (owner): the picker is a <select> of the defined counterparties only; its option value = the row key.
  function posOption(group, key) {
    var list = document.getElementById("pl-" + group);
    if (!list || !key) return null;
    return Array.prototype.find.call(list.options, function (o) { return o.value === key; }) || null;
  }
  function posShow(key) {
    var tr = document.querySelector('table.daygrid tr[data-row="' + key + '"]');
    if (!tr) return;
    tr.classList.remove("is-hidden");
    tr.classList.add("is-editing");
    if (!tr.querySelector('input[name="open_row"]')) {
      var h = document.createElement("input");
      h.type = "hidden"; h.name = "open_row"; h.value = key;
      tr.querySelector("th").appendChild(h);
    }
    var grid = tr.closest("table.daygrid");
    var col = grid ? grid.getAttribute("data-show") : null;
    var input = (col && tr.querySelector('input.dg-in[data-dcol="' + col + '"]')) || tr.querySelector("input.dg-in");
    if (input) input.focus();
  }
  function posAdd(group) {
    var pick = document.querySelector('[data-pos-pick="' + group + '"]');
    if (!pick) return;
    var opt = posOption(group, pick.value);
    pick.value = "";
    pick.hidden = true;
    if (!opt) return;
    opt.disabled = true;
    posShow(opt.value);
    posSync(group);
  }
  // T-056 (owner, strict): ONE row per counterparty POS — the group label is a row only while the group has no row;
  // otherwise its «+» (the picker) sits inside the group's first row.
  function posSync(group) {
    var head = document.querySelector('table.daygrid tr[data-group-head="' + group + '"]');
    var wrap = document.querySelector('[data-pos-wrap="' + group + '"]');
    if (!head) return;
    var first = document.querySelector('table.daygrid tr[data-row][data-group="' + group + '"]:not(.is-hidden)');
    head.classList.toggle("is-hidden", !!first);
    if (wrap) (first || head).querySelector("th").appendChild(wrap);
  }
  ["branch", "central"].forEach(posSync);
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-pos-open]");
    if (b) {
      e.preventDefault();
      var sel = document.getElementById("pl-" + b.getAttribute("data-pos-open"));
      if (sel) { sel.hidden = !sel.hidden; if (!sel.hidden) sel.focus(); }
      return;
    }
    var m = e.target.closest && e.target.closest("[data-dg-more]");
    if (m) {
      e.preventDefault();
      var t = m.closest("table.daygrid"), k = "data-list-" + m.getAttribute("data-dg-more");
      if (t) { if (t.hasAttribute(k)) t.removeAttribute(k); else t.setAttribute(k, ""); }
    }
  });
  document.addEventListener("click", function (e) {
    var rm = e.target.closest && e.target.closest("[data-pos-remove]");
    if (!rm) return;
    e.preventDefault();
    var tr = rm.closest("tr");
    tr.querySelectorAll("input.dg-in").forEach(function (i) { i.value = ""; updatePreview(i); });
    tr.querySelectorAll(".dg-val").forEach(function (v) { v.textContent = "—"; });
    tr.classList.add("is-hidden", "is-editing");
    if (!tr.querySelector('input[name="open_row"]')) {
      var h = document.createElement("input");
      h.type = "hidden"; h.name = "open_row"; h.value = rm.getAttribute("data-pos-remove");
      tr.querySelector("th").appendChild(h);
    }
    var list = document.getElementById("pl-" + tr.getAttribute("data-group"));
    if (list) Array.prototype.forEach.call(list.options, function (o) {
      if (o.value === rm.getAttribute("data-pos-remove")) o.disabled = false;
    });
    var grid = tr.closest("table.daygrid");
    if (grid) { grid.setAttribute("data-touched", "1"); markDirty(tr.querySelector("input.dg-in")); }
    posSync(tr.getAttribute("data-group"));
    updateDayGrid();
  });
  document.addEventListener("change", function (e) {
    var g = e.target.getAttribute && e.target.getAttribute("data-pos-pick");
    if (g) posAdd(g);
  });

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-dg-show]");
    if (!b) return;
    // T-068: every day table (the box and «مصرف ذغال» below it) shows the same column
    document.querySelectorAll("table.daygrid").forEach(function (g) { g.setAttribute("data-show", b.getAttribute("data-dg-show")); });
    b.parentElement.querySelectorAll("[data-dg-show]").forEach(function (x) { x.classList.toggle("is-active", x === b); });
    var keep = document.querySelector("[data-dg-showcol]");      // T-037: the same column after saving
    if (keep) keep.value = b.getAttribute("data-dg-show");
  });

  // ---- live preview of the calculated cash-closing fields (display only; the server recalculates on save)
  // An empty amount counts as zero, exactly as on the server.
  function roleSum(role) {
    var total = 0, ok = true;
    document.querySelectorAll('input.amount[data-role="' + role + '"]').forEach(function (i) {
      var n = parseAmount(i.value);
      if (n === null) return;
      if (isNaN(n)) ok = false; else total += n;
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
    // Same formulas as apps/branch/services.py: «فیش مرجوعی» is added to کل صندوق and taken out once.
    var reg = (parts.indexOf(null) < 0 && paid !== null && ret !== null)
      ? parts.reduce(function (a, b) { return a + b; }, 0) - paid + ret : null;
    var after = reg !== null ? reg - ret : null;
    var vals = {
      total_register: reg,
      total_after_returns: after,
      over_short: (reg !== null && slips !== null) ? reg - slips : null       // D-047: کل صندوق − کل فیش
    };
    // T-107c (D-128): «کل فیش» not typed and a sales file for this day → its total on «کل شیفت»; a shift has no own figure
    var ff = outs[0].closest("form[data-file-slips]"), noOver = false;
    if (ff && slips === 0 && reg !== null) {
      var dayIn = ff.querySelector("#id_business_date"), sh = ff.querySelector('input[name="shift"]');
      if (dayIn && dayIn.value === ff.getAttribute("data-file-day")) {
        if (sh && sh.value === "3" && reg !== 0) vals.over_short = reg - parseInt(ff.getAttribute("data-file-slips"), 10);
        else noOver = true;
      }
    }
    outs.forEach(function (o) {
      var v = vals[o.getAttribute("data-formula")];
      if (noOver && o.getAttribute("data-formula") === "over_short") { o.textContent = "—"; o.removeAttribute("data-sign"); return; }
      if (v === null || v === undefined) { o.textContent = "یکی از مبالغ نامعتبر است"; return; }
      var txt = LRI + formatAmount(v) + PDI + " ریال";
      if (o.getAttribute("data-formula") === "over_short") {
        txt += v > 0 ? " — اضافه" : (v < 0 ? " — کسری" : " — برابر");
        o.setAttribute("data-sign", v > 0 ? "plus" : (v < 0 ? "minus" : "zero"));   // colour only (T-025)
      }
      o.textContent = txt;
    });
  }

  // ---- unsaved changes: warn before leaving a page whose form has not been saved
  var UNSAVED_MSG = "اطلاعات واردشده هنوز ذخیره نشده است. اگر خارج شوید، از بین می‌رود. خارج می‌شوید؟";
  var dirtyForm = null;
  function markDirty(t) {
    var f = t && t.form;
    if (t && t.hasAttribute && t.hasAttribute("data-no-dirty")) return;   // T-093f: the sales box is sent on its own
    if (f && (f.getAttribute("method") || "").toLowerCase() === "post") dirtyForm = f;
  }
  document.addEventListener("submit", function (e) {                          // T-110: «همین است» beside an open form
    if (e.target.hasAttribute("data-no-dirty")) dirtyForm = null;
  });
  window.addEventListener("beforeunload", function (e) {
    if (!dirtyForm) return;
    e.preventDefault();
    e.returnValue = "";
  });

  document.addEventListener("input", function (e) {
    var t = e.target;
    markDirty(t);
    var dg = t.form && t.form.querySelector("table.daygrid");
    if (dg) dg.setAttribute("data-touched", "1");
    if (t.classList && t.classList.contains("amount")) {
      formatInput(t);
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
      clone.querySelectorAll(".amount-preview").forEach(function (p) { p.textContent = ""; });
      clone.querySelectorAll(".suggest").forEach(function (u) { u.remove(); });
      box.appendChild(clone);
      clone.querySelectorAll("select[data-has-targets]").forEach(toggleTarget);
      var first = clone.querySelector("input,select");
      if (first) first.focus();
      return;
    }
    var link = e.target.closest("a[href]");
    if (link && dirtyForm && link.target !== "_blank" && !/^#/.test(link.getAttribute("href"))) {
      if (!window.confirm(UNSAVED_MSG)) { e.preventDefault(); return; }
      dirtyForm = null;   // the user agreed; do not ask a second time on unload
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
      return;
    }
    // T-095 (owner): «بازگشت» goes ONE step back — when the page the user came from is the button's own page (any
    // section, date or tab of it), the browser's back is used, so the same section, date and scroll come back.
    var bb = e.target.closest("a.btn-back[href]");
    if (bb && document.referrer && window.history.length > 1) {
      try {
        var ref = new URL(document.referrer);
        if (ref.origin === location.origin && ref.pathname === bb.pathname && ref.pathname !== location.pathname) {
          e.preventDefault();
          window.history.back();
        }
      } catch (x) {}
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
    markDirty(e.target);
    if (e.target.id === "id_payment_source") toggleSourceNote();
    if (e.target.matches && e.target.matches('[data-suggest="expense.description"]')) toggleSalaryMonth(e.target.form);
  });

  // ---- T-011a: «ماه حقوق» is shown only when the expense description starts with «تسویه حقوق»
  function toggleSalaryMonth(form) {
    if (!form) return;
    var box = form.querySelector("[data-salary-month]");
    var desc = form.querySelector('[data-suggest="expense.description"]');
    if (!box || !desc) return;
    var text = (desc.value || "").replace(/‌/g, " ").replace(/ي/g, "ی").trim();
    box.hidden = !(text.indexOf("تسویه حقوق") === 0 || box.querySelector(".field__error"));
  }
  document.addEventListener("input", function (e) {
    if (e.target.matches && e.target.matches('[data-suggest="expense.description"]')) toggleSalaryMonth(e.target.form);
  });

  // ---- T-011b: employee form — fields used by only one nationality (data-nat) are hidden for the other one
  function toggleNationality(form) {
    if (!form) return;
    var checked = form.querySelector('input[name="nationality"]:checked');
    if (!checked) return;
    form.querySelectorAll("[data-nat]").forEach(function (input) {
      var box = input.closest(".field");
      if (box) box.hidden = input.getAttribute("data-nat") !== checked.value && !box.querySelector(".field__error");
    });
    var hint = form.querySelector("[data-nat-hint]");
    if (hint) hint.textContent = checked.value === "foreign"
      ? "اتباع: فقط نام و نام خانوادگی اجباری است؛ بقیه را می‌توانید خالی بگذارید (اگر وارد شود قالبش بررسی می‌شود)."
      : "ایرانی: فقط نام، نام خانوادگی و کد ملی اجباری است؛ بقیه را می‌توانید خالی بگذارید.";
  }
  document.addEventListener("change", function (e) {
    if (e.target.name === "nationality") toggleNationality(e.target.form);
  });
  document.querySelectorAll('input[name="nationality"]').forEach(function (r) { toggleNationality(r.form); });

  // ---- T-014a: «بابت حساب شعبه / مرکزی» is shown only when the chosen supplier has BOTH accounts (data-both)
  function toggleTarget(sel) {
    var opt = sel.options[sel.selectedIndex];
    var both = !!(opt && opt.getAttribute("data-both") === "1");
    var scope = sel.closest(".line") || sel.form;
    var t = scope && scope.querySelector("[data-target-select]");
    if (!t) return;
    var box = t.closest(".field") || t;
    box.hidden = !both;
    if (!both) t.value = "branch";
  }
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("select[data-has-targets]")) toggleTarget(e.target);
  });
  document.querySelectorAll("select[data-has-targets]").forEach(toggleTarget);

  // ---- T-057 (D-067): «پرداخت به تأمین‌کننده» — the side («مرکزی» / «شعبه») is chosen first; the person list then
  // shows only the people with an account on that side (data-acc). The server checks the pair again.
  function filterPayParty(side) {
    var form = side.form;
    var party = form && form.querySelector("select[data-pay-party]");
    if (!party) return;
    var v = side.value;
    var box = party.closest(".field") || party;
    box.hidden = !v && !box.querySelector(".field__error");
    // T-075: the list is REBUILT from the full copy on every change (iPhone Safari shows hidden <option>s)
    if (!party._all) party._all = Array.prototype.slice.call(party.options).map(function (o) { return o.cloneNode(true); });
    var keep = party.value;
    while (party.options.length) party.remove(0);
    party._all.forEach(function (o) {
      var ok = !o.value || (!!v && (" " + (o.getAttribute("data-acc") || "") + " ").indexOf(" " + v + " ") >= 0);
      if (ok) party.appendChild(o.cloneNode(true));
    });
    party.value = keep;
    if (party.value !== keep) party.value = "";
  }
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("select[data-pay-side]")) filterPayParty(e.target);
  });
  document.querySelectorAll("select[data-pay-side]").forEach(filterPayParty);

  // ---- T-092b (owner): central's current debt to a TICKED counterparty (the server puts data-debt-text only on those
  // options) — large, right under the list when «مرکزی» is chosen; a neutral note when the typed amount is larger.
  // Saving is never blocked (the server shows the same note after saving).
  function payDebt(form) {
    var side = form && form.querySelector("select[data-pay-side]");
    var party = form && form.querySelector("select[data-pay-party]");
    if (!side || !party) return;
    var box = form.querySelector("[data-debt-box]");
    if (!box) {
      box = document.createElement("div");
      box.className = "debt-box";
      box.setAttribute("data-debt-box", "");
      box.setAttribute("aria-live", "polite");
      (party.closest(".field") || party).insertAdjacentElement("afterend", box);
    }
    var opt = party.options[party.selectedIndex];
    var text = side.value === "central" && opt ? opt.getAttribute("data-debt-text") : null;
    box.hidden = !text;
    box.textContent = "";
    if (!text) return;
    var b = document.createElement("b");
    b.textContent = toFa(text);
    box.appendChild(b);
    var debt = opt.getAttribute("data-debt");
    var amt = form.querySelector('input[name="amount"]');
    var n = amt ? parseAmount(amt.value) : null;
    if (debt !== null && typeof n === "number" && n > 0 && n > parseInt(debt, 10)) {
      var w = document.createElement("span");
      w.className = "debt-box__warn";
      w.textContent = "این مبلغ از بدهی مرکزی بیشتر است؛ ثبت ممکن است، فقط دوباره نگاه کنید.";
      box.appendChild(w);
    }
  }
  ["change", "input"].forEach(function (ev) {
    document.addEventListener(ev, function (e) {
      var t = e.target;
      if (t.matches && (t.matches("select[data-pay-side], select[data-pay-party]") ||
          (t.matches('input[name="amount"]') && t.form && t.form.querySelector("select[data-pay-party]")))) payDebt(t.form);
    });
  });
  document.querySelectorAll("select[data-pay-party]").forEach(function (p) { payDebt(p.form); });

  // ---- T-092b: the owner's user form — «همه» / «هیچ‌کدام» for the ticked central counterparties
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-ticks-all], [data-ticks-none]");
    if (!b) return;
    var on = b.hasAttribute("data-ticks-all");
    (b.closest("[data-ticks]") || document).querySelectorAll('input[type="checkbox"]').forEach(function (c) { c.checked = on; });
  });

  // ---- T-057 (D-069): «اضافه‌کاری» = a «نیم‌روز» with no amount / salary month (calculated); description optional
  function toggleAdjKind(form) {
    var kind = form && form.querySelector("[data-adj-kind]");
    if (!kind) return;
    var ot = kind.value === "overtime";
    form.querySelectorAll("[data-adj-money]").forEach(function (b) { b.hidden = ot; });
    var hint = form.querySelector("[data-adj-overtime]");
    if (hint) hint.hidden = !ot;
    var dh = form.querySelector("[data-adj-desc-hint]");
    if (dh) dh.textContent = ot ? "(اختیاری)" : "(برای پاداش و جریمه لازم است)";
  }
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("[data-adj-kind]")) toggleAdjKind(e.target.form);
  });
  document.querySelectorAll("form[data-adj-form]").forEach(toggleAdjKind);

  // ---- prevent double submission of forms (slow mobile connections)
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (dirtyForm && f !== dirtyForm) {          // e.g. «خروج» or a date search while a form is unsaved
      if (!window.confirm(UNSAVED_MSG)) { e.preventDefault(); return; }
    }
    if (e.defaultPrevented) return;
    dirtyForm = null;
    if (f.method.toLowerCase() !== "post") return;
    if (f.dataset.submitted) { e.preventDefault(); return; }
    if (f.hasAttribute("data-pw") && !f.dataset.pwPass && window.fetch && window.FormData) {
      e.preventDefault(); askFirst(f, e.submitter); return;
    }
    delete f.dataset.pwPass;
    f.dataset.submitted = "1";
    rememberSubmit(f);
    // T-036: a disabled button is not sent with the form, so the clicked button's name/value (e.g. decision=approved,
    // final=1) is copied into a hidden field first — this was the cause of «تصمیم نامعتبر».
    var s = e.submitter;
    f.querySelectorAll("input[data-submitter-copy]").forEach(function (h) { h.remove(); });
    if (s && s.name) {
      var h = document.createElement("input");
      h.type = "hidden"; h.name = s.name; h.value = s.value; h.setAttribute("data-submitter-copy", "");
      f.appendChild(h);
    }
    f.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; });
  });
  // T-107d (owner, D-129): the ONE warning window before saving (apps/core/prewarn.py). A form marked data-pw first asks
  // the server (header X-Prewarn-Check: nothing is saved); an answer with a window opens it over the page, so everything
  // typed and every chosen file stays. No answer in time = the form is sent as usual and the server asks on its own page.
  function hiddenIn(f, name, value, mark) {
    var h = document.createElement("input");
    h.type = "hidden"; h.name = name; h.value = value; h.setAttribute(mark, "");
    f.appendChild(h);
  }
  function lockForm(f, on) {
    if (on) f.dataset.submitted = "1"; else delete f.dataset.submitted;
    f.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = on; });
  }
  function clearAsk(f) {
    f.querySelectorAll("input[data-pw-by]").forEach(function (h) { h.remove(); });
    delete f.dataset.pwPass;
  }
  function sendForm(f) {
    lockForm(f, false);
    f.dataset.pwPass = "1";
    if (f.requestSubmit) f.requestSubmit(); else f.submit();
  }
  function askFirst(f, by) {
    clearAsk(f);
    if (by && by.name) hiddenIn(f, by.name, by.value, "data-pw-by");      // the button that was tapped goes along
    var data = new FormData(), all = new FormData(f), done = false;
    all.forEach(function (v, k) { if (typeof v === "string") data.append(k, v); });
    lockForm(f, true);
    function go(d) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (d && d.html) openAsk(f, d); else sendForm(f);
    }
    var timer = setTimeout(function () { go(null); }, 12000);
    fetch(f.getAttribute("action") || window.location.href, {method: "POST", body: data, credentials: "same-origin",
      headers: {"X-Prewarn-Check": "1"}})
      .then(function (r) { return r.ok ? r.json() : null; }).then(go, function () { go(null); });
  }
  function openAsk(f, d) {
    var over = document.createElement("div"), before = document.activeElement;
    over.className = "prewarn-over";
    over.innerHTML = d.html;                                              // our own escaped template
    document.body.appendChild(over);
    var fix = over.querySelector("[data-prewarn-fix]"), ok = over.querySelector("[data-prewarn-ok]");
    function close() { over.remove(); lockForm(f, false); }
    function back(e) {
      if (e) { e.preventDefault(); e.stopPropagation(); }
      close(); clearAsk(f);
      dirtyForm = f;                                                      // typed but not saved
      var el = d.field && (f.querySelector('[name="' + d.field + '"]:not([type="hidden"])') || document.getElementById("id_" + d.field));
      el = el || before;
      if (el && el.focus) { el.focus(); if (el.select) el.select(); }
    }
    fix.addEventListener("click", back);
    ok.addEventListener("click", function (e) {
      e.preventDefault();
      close();
      dirtyForm = null;
      hiddenIn(f, "warn_ok", d.token, "data-pw-by");
      sendForm(f);
    });
    over.addEventListener("keydown", function (e) {
      if (e.key === "Escape") back(e);
      if (e.key === "Tab") { e.preventDefault(); (document.activeElement === fix ? ok : fix).focus(); }
    });
    fix.focus();
  }
  // the window as its own page (no answer in time): «اصلاح» goes back to the form with the typed values
  document.addEventListener("click", function (e) {
    var fix = e.target.closest && e.target.closest("[data-prewarn-fix]");
    if (fix && !fix.closest(".prewarn-over") && window.history.length > 1) { e.preventDefault(); window.history.back(); }
  });
  window.addEventListener("pageshow", function () {
    document.querySelectorAll(".prewarn-over").forEach(function (o) { o.remove(); });
    document.querySelectorAll("form[data-pw]").forEach(clearAsk);
    document.querySelectorAll("form[data-submitted]").forEach(function (f) {
      delete f.dataset.submitted;
      f.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = false; });
    });
  });

  // ---- Jalali date picker. Date inputs (class "jdate") are read-only: a date is picked only from the calendar.
  // Conversion: the same arithmetic algorithm as apps/core/jalali.py.
  function div(a, b) { return Math.floor(a / b); }
  function g2j(gy, gm, gd) {
    var gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
    var gy2 = gm > 2 ? gy + 1 : gy;
    var days = 355666 + 365 * gy + div(gy2 + 3, 4) - div(gy2 + 99, 100) + div(gy2 + 399, 400) + gd + gdm[gm - 1];
    var jy = -1595 + 33 * div(days, 12053); days %= 12053;
    jy += 4 * div(days, 1461); days %= 1461;
    if (days > 365) { jy += div(days - 1, 365); days = (days - 1) % 365; }
    return days < 186 ? [jy, 1 + div(days, 31), 1 + days % 31] : [jy, 7 + div(days - 186, 30), 1 + (days - 186) % 30];
  }
  function j2g(jy, jm, jd) {
    jy += 1595;
    var days = -355668 + 365 * jy + div(jy, 33) * 8 + div(jy % 33 + 3, 4) + jd + (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186);
    var gy = 400 * div(days, 146097); days %= 146097;
    if (days > 36524) { days--; gy += 100 * div(days, 36524); days %= 36524; if (days >= 365) days++; }
    gy += 4 * div(days, 1461); days %= 1461;
    if (days > 365) { gy += div(days - 1, 365); days = (days - 1) % 365; }
    var gd = days + 1, leap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
    var md = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], gm = 0;
    while (gm < 12 && gd > md[gm]) { gd -= md[gm]; gm++; }
    return [gy, gm + 1, gd];
  }
  function jMonthLength(jy, jm) {
    if (jm <= 6) return 31;
    if (jm <= 11) return 30;
    var g = j2g(jy, 12, 30), back = g2j(g[0], g[1], g[2]);   // 30 Esfand exists only in leap years
    return (back[1] === 12 && back[2] === 30) ? 30 : 29;
  }
  var J_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
  var J_WEEK = ["ش", "ی", "د", "س", "چ", "پ", "ج"];
  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function parseJ(v) {
    var m = toAscii(v).match(/^\s*(\d{4})[\/\-.](\d{1,2})[\/\-.](\d{1,2})\s*$/);
    return m ? [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)] : null;
  }
  function tehranToday() {
    var parts = {};
    try {
      new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tehran", year: "numeric", month: "2-digit", day: "2-digit" })
        .formatToParts(new Date(serverNow())).forEach(function (p) { parts[p.type] = parseInt(p.value, 10); });
      return g2j(parts.year, parts.month, parts.day);
    } catch (err) {
      var d = new Date(); return g2j(d.getFullYear(), d.getMonth() + 1, d.getDate());
    }
  }

  var picker = null, pickerInput = null, view = null;
  function closePicker() {
    if (picker) { picker.remove(); picker = null; }
    if (pickerInput) { pickerInput.setAttribute("aria-expanded", "false"); pickerInput = null; }
  }
  function renderPicker() {
    var sel = parseJ(pickerInput.value), today = tehranToday();
    var g = j2g(view[0], view[1], 1);
    var first = (new Date(g[0], g[1] - 1, g[2]).getDay() + 1) % 7;   // Saturday = 0
    var n = jMonthLength(view[0], view[1]);
    var html = '<div class="jdp__head">' +
      '<button type="button" class="jdp__nav" data-jdp="prev" aria-label="ماه قبل">›</button>' +
      '<span class="jdp__title">' + J_MONTHS[view[1] - 1] + " " + toFa(view[0]) + "</span>" +
      '<button type="button" class="jdp__nav" data-jdp="next" aria-label="ماه بعد">‹</button></div>' +
      '<div class="jdp__grid">';
    J_WEEK.forEach(function (w) { html += '<span class="jdp__wd">' + w + "</span>"; });
    for (var i = 0; i < first; i++) html += "<span></span>";
    for (var d = 1; d <= n; d++) {
      var cls = "jdp__day";
      if (sel && sel[0] === view[0] && sel[1] === view[1] && sel[2] === d) cls += " is-selected";
      if (today[0] === view[0] && today[1] === view[1] && today[2] === d) cls += " is-today";
      html += '<button type="button" class="' + cls + '" data-jdp-day="' + d + '">' + toFa(d) + "</button>";
    }
    html += '</div><div class="jdp__foot"><button type="button" class="btn btn--ghost btn--sm" data-jdp="today">امروز</button>' +
      '<button type="button" class="btn btn--ghost btn--sm" data-jdp="close">بستن</button></div>';
    picker.innerHTML = html;
  }
  function openPicker(input) {
    if (input.disabled) return;
    closePicker();
    pickerInput = input;
    var sel = parseJ(input.value) || tehranToday();
    view = [sel[0], sel[1]];
    picker = document.createElement("div");
    picker.className = "jdp";
    picker.setAttribute("role", "dialog");
    picker.setAttribute("aria-label", "انتخاب تاریخ");
    var wrap = input.closest(".jdate-wrap") || input.parentElement;
    wrap.appendChild(picker);
    input.setAttribute("aria-expanded", "true");
    renderPicker();
  }
  function pickDay(y, m, d) {
    var input = pickerInput;
    input.value = toFa(y + "/" + pad2(m) + "/" + pad2(d));
    markDirty(input);
    closePicker();
    input.dispatchEvent(new Event("change", { bubbles: true }));
    var f = input.form;   // a day-navigation form (GET) shows the chosen day at once
    if (f && (f.getAttribute("method") || "get").toLowerCase() === "get") f.submit();
  }
  // T-039 (owner): «پرسنل» payment form — the salary month only for «تسویه حقوق»; a person who left («ترک کار») gets
  // only the final settlement (its month is set by the server).
  function staffForm(f) {
    var kind = f.querySelector("[data-staff-kind]"), month = f.querySelector("[data-staff-month]");
    var emp = f.querySelector('select[name="employee"]'), opt = emp && emp.selectedOptions && emp.selectedOptions[0];
    var left = !!(opt && opt.getAttribute("data-left"));
    if (kind) {
      if (left && kind.value !== "settlement_full") kind.value = "settlement";     // T-107a: «کامل» = the final settlement
      var adv = kind.querySelector('option[value="advance"]');
      if (adv) adv.disabled = left;
    }
    var settle = !!kind && (kind.value === "settlement" || kind.value === "settlement_full");
    if (month) month.hidden = left || !settle;
    staffFull(f, !!kind && kind.value === "settlement_full");
  }
  // T-107a (owner, D-126): «تسویه حقوق کامل» — the SERVER's figure (the function that also saves it) is shown in the amount
  // box as soon as person, month and date are known; it may be changed before saving. No formula here.
  function staffFull(f, full) {
    var amt = f.querySelector('[data-staff-amount] input[name="amount"]'), shown = f.querySelector('input[name="shown"]');
    var why = f.querySelector("[data-full-why]"), how = f.querySelector("[data-full-how]");
    if (!amt || !shown) return;
    function put(v) { amt.value = v; amt.dispatchEvent(new Event("input", { bubbles: true })); }
    function same(a, b) { var x = parseAmount(a), y = parseAmount(b); return x !== null && x === y; }
    amt.classList.toggle("amount--big", full);
    if (!full) {
      if (f._fullKey) { f._fullKey = ""; if (same(amt.value, shown.value)) put(""); }
      shown.value = ""; why.hidden = how.hidden = true;
      return;
    }
    var emp = f.querySelector('select[name="employee"]'), month = f.querySelector('select[name="salary_month"]');
    var id = emp ? emp.value : f.getAttribute("data-employee");
    if (!id) {
      f._fullKey = ""; shown.value = ""; how.hidden = true;
      why.textContent = "کارمند را انتخاب کنید تا مبلغ نشان داده شود."; why.hidden = false;
      return;
    }
    var key = "employee=" + encodeURIComponent(id) + "&salary_month=" + encodeURIComponent(month ? month.value : "") +
      "&date=" + encodeURIComponent((f.querySelector('input[name="date"]') || {}).value || "");
    if (f._fullKey === key) return;
    // a form that came back from the server keeps a lower amount the person typed; every other time the figure is new
    var keep = f._fullKey === undefined && amt.value !== "" && !same(amt.value, shown.value);
    f._fullKey = key;
    shown.value = ""; how.hidden = true;
    if (!keep) put("");
    why.textContent = "در حال حساب…"; why.hidden = false;
    fetch(f.getAttribute("data-quote-url") + "?" + key, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (d) {
        if (f._fullKey !== key) return;                     // person / month / date changed meanwhile
        if (!d.ok) { why.textContent = d.reason; return; }
        why.hidden = true;
        shown.value = String(d.amount);
        if (!keep) put(String(d.amount));
        var ul = how.querySelector("ul");
        ul.textContent = "";
        d.parts.forEach(function (p) {
          var li = document.createElement("li"), b = document.createElement("b");
          b.textContent = (p.minus ? "− " : "") + p.amount;
          li.textContent = p.label + ": ";
          li.appendChild(b); ul.appendChild(li);
        });
        how.hidden = !d.parts.length;                 // central staff: the amount only, not the pay sheet
      })
      .catch(function () {
        if (f._fullKey === key) { f._fullKey = ""; why.textContent = "مبلغ خوانده نشد؛ اینترنت را بررسی و دوباره انتخاب کنید."; }
      });
  }
  document.querySelectorAll("form[data-staff-form]").forEach(staffForm);
  document.addEventListener("change", function (e) {
    var f = e.target.closest && e.target.closest("form[data-staff-form]");
    if (f) staffForm(f);
  });
  // T-038 (owner): no «نمایش» button — a filter select in a GET form (branch, status, account) shows the result at once
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.matches || !t.matches("select")) return;
    var f = t.form;
    if (f && (f.getAttribute("method") || "").toLowerCase() === "get") f.submit();
  });
  function enhanceDateInputs() {
    document.querySelectorAll("input.jdate").forEach(function (input) {
      if (input.dataset.jdp) return;
      input.dataset.jdp = "1";
      input.readOnly = true;                 // no typing: calendar only
      input.setAttribute("aria-haspopup", "dialog");
      var wrap = document.createElement("span");
      wrap.className = "jdate-wrap";
      input.parentNode.insertBefore(wrap, input);
      wrap.appendChild(input);
      if (input.disabled) return;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "jdate-btn";
      btn.setAttribute("aria-label", "باز کردن تقویم");
      btn.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M3 10h18M8 3v4M16 3v4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
      wrap.appendChild(btn);
    });
  }
  // ---- T-025: large date banner at the top of every entry form (POST) that records something on a date, so nobody
  // saves on a wrong day. Display only: the server still validates the date. A day that is not today is highlighted.
  var J_WEEK_LONG = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه"];
  function bannerSource(form) {
    return form.querySelector("input.jdate, input[data-entry-date]") ||
      (form.classList.contains("form") ? form.querySelector('input[type="hidden"][name="date"]') : null);
  }
  function renderDateBanner(form) {
    var input = form._dateInput, box = form._dateBanner;
    var j = parseJ(input.value || "");
    if (!j) { box.hidden = true; return; }
    box.hidden = false;
    var g = j2g(j[0], j[1], j[2]);
    var wd = (new Date(Date.UTC(g[0], g[1] - 1, g[2])).getUTCDay() + 1) % 7;   // Saturday = 0
    var t = tehranToday(), cmp = (j[0] - t[0]) || (j[1] - t[1]) || (j[2] - t[2]);
    var note = cmp === 0 ? "امروز" : (cmp < 0 ? "امروز نیست — روز گذشته" : "امروز نیست — روز آینده");
    box.className = "date-banner" + (cmp === 0 ? "" : " date-banner--warn");
    box.innerHTML = '<span class="date-banner__label"></span>' +
      '<strong class="date-banner__date"></strong><span class="date-banner__note"></span>';
    box.querySelector(".date-banner__label").textContent = form._dateLabel;
    // T-037 (owner, D-047): dates in warning boxes only as numbers (۱۴۰۵/۰۹/۲۵), never written out
    function num(x) { return toFa(x[0] + "/" + ("0" + x[1]).slice(-2) + "/" + ("0" + x[2]).slice(-2)); }
    box.querySelector(".date-banner__date").textContent = num(j);
    box.querySelector(".date-banner__note").textContent = cmp === 0 ? "✓ " + note : "⚠ " + note +
      " (امروز: " + num(t) + ")";
  }
  function enhanceDateBanners() {
    document.querySelectorAll('form[method="post"], form[method="POST"]').forEach(function (form) {
      if (form._dateBanner || form.hasAttribute("data-no-date-banner")) return;
      var input = bannerSource(form);
      if (!input) return;
      var lab = input.id ? form.querySelector('label[for="' + input.id + '"]') : null;
      form._dateInput = input;
      form._dateLabel = (lab && lab.textContent.trim()) || input.getAttribute("aria-label") || "تاریخ ثبت";
      var box = document.createElement("div");
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      form._dateBanner = box;
      form.insertBefore(box, form.firstChild);
      renderDateBanner(form);
      input.addEventListener("change", function () { renderDateBanner(form); });
    });
  }

  document.addEventListener("click", function (e) {
    var t = e.target;
    if (t.closest && t.closest(".jdate-btn")) {
      var inp = t.closest(".jdate-wrap").querySelector("input.jdate");
      if (pickerInput === inp) closePicker(); else openPicker(inp);
      return;
    }
    if (t.matches && t.matches("input.jdate")) { if (pickerInput !== t) openPicker(t); return; }
    if (!picker) return;
    if (!picker.contains(t)) { closePicker(); return; }
    var dayBtn = t.closest("[data-jdp-day]");
    if (dayBtn) { pickDay(view[0], view[1], parseInt(dayBtn.getAttribute("data-jdp-day"), 10)); return; }
    var act = t.closest("[data-jdp]");
    if (!act) return;
    var a = act.getAttribute("data-jdp");
    if (a === "prev") { view = view[1] === 1 ? [view[0] - 1, 12] : [view[0], view[1] - 1]; renderPicker(); }
    else if (a === "next") { view = view[1] === 12 ? [view[0] + 1, 1] : [view[0], view[1] + 1]; renderPicker(); }
    else if (a === "today") { var td = tehranToday(); pickDay(td[0], td[1], td[2]); }
    else if (a === "close") closePicker();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && picker) { var inp = pickerInput; closePicker(); inp.focus(); return; }
    if ((e.key === "Enter" || e.key === " " || e.key === "ArrowDown") && e.target.matches && e.target.matches("input.jdate")) {
      e.preventDefault(); openPicker(e.target);
    }
  });

  // ---- live clock in the top bar: Iran time (Asia/Tehran), Jalali date. It runs from the server's time,
  // so a wrong clock on the phone does not change it.
  var clockOffset = 0;
  function serverNow() { return Date.now() + clockOffset; }
  function startClock() {
    var box = document.querySelector("[data-clock]");
    if (!box) return;
    var serverMs = parseInt(box.getAttribute("data-now"), 10);
    if (!isNaN(serverMs)) clockOffset = serverMs - Date.now();
    var dateEl = box.querySelector("[data-clock-date]");
    var fmtDate;
    try {
      fmtDate = new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-arabext", { timeZone: "Asia/Tehran", weekday: "long", day: "numeric", month: "long" });
    } catch (err) { return; }              // very old browser: the server-rendered date stays
    function tick() {                      // T-072 (owner): date only, no year, no clock — refreshed after midnight
      var now = new Date(serverNow());
      var p = {};
      fmtDate.formatToParts(now).forEach(function (x) { p[x.type] = x.value; });
      dateEl.textContent = p.weekday + " " + p.day + " " + p.month;   // «جمعه ۲۰ آذر»
    }
    tick();
    setInterval(tick, 60000);
  }

  // ---- Smart autocomplete: ONE component for every repeated text field (apps/core/suggest.py).
  // Any <input>/<textarea data-suggest="key"> gets suggestions from SAVED records of its branch (the server decides
  // what the user may see). Typing free text is never blocked: Enter only picks a suggestion when one is highlighted.
  var sg = { input: null, box: null, items: [], active: -1, timer: null, ctrl: null, seq: 0, composing: false };
  function suggestUrl(input) {
    var b = document.body, scope = input.getAttribute("data-suggest-scope") || "branch";
    var base = b.getAttribute(scope === "owner" ? "data-suggest-owner" : "data-suggest-branch");
    return base ? base + encodeURIComponent(input.getAttribute("data-suggest")) + "/" : null;
  }
  function sgClose() {
    if (sg.ctrl) { sg.ctrl.abort(); sg.ctrl = null; }
    clearTimeout(sg.timer);
    if (sg.box) sg.box.remove();
    if (sg.input) { sg.input.setAttribute("aria-expanded", "false"); sg.input.removeAttribute("aria-activedescendant"); }
    sg.box = null; sg.items = []; sg.active = -1;
  }
  function sgSetActive(i) {
    if (!sg.box) return;
    var opts = sg.box.querySelectorAll("[role=option]");
    sg.active = (i + opts.length) % opts.length;
    opts.forEach(function (o, k) { o.classList.toggle("is-active", k === sg.active); o.setAttribute("aria-selected", k === sg.active ? "true" : "false"); });
    var cur = opts[sg.active];
    sg.input.setAttribute("aria-activedescendant", cur.id);
    cur.scrollIntoView({ block: "nearest" });
  }
  function sgPick(i) {
    var input = sg.input, text = sg.items[i];
    if (input == null || text == null) return;
    input.value = text;
    sgClose();
    markDirty(input);
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.focus();
    try { input.setSelectionRange(text.length, text.length); } catch (err) { /* textarea in old browsers */ }
  }
  function sgRender(input, items) {
    sgClose();
    sg.input = input;
    if (!items.length || document.activeElement !== input) return;
    sg.items = items;
    var box = document.createElement("ul");
    box.className = "suggest";
    box.id = "suggest-list";
    box.setAttribute("role", "listbox");
    box.setAttribute("aria-label", "پیشنهادها");
    items.forEach(function (t, k) {
      var li = document.createElement("li");
      li.id = "suggest-opt-" + k;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      li.setAttribute("data-index", String(k));
      li.textContent = t;                    // text only: never HTML
      box.appendChild(li);
    });
    var wrap = input.parentElement;
    wrap.classList.add("suggest-host");
    wrap.appendChild(box);
    sg.box = box;
    input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-controls", box.id);
  }
  function sgQuery(input) {
    var url = suggestUrl(input), q = input.value.trim();
    if (!url || !q) { sgClose(); return; }
    if (sg.ctrl) sg.ctrl.abort();
    var seq = ++sg.seq, ctrl = window.AbortController ? new AbortController() : null;
    sg.ctrl = ctrl;
    fetch(url + "?q=" + encodeURIComponent(q), { credentials: "same-origin", headers: { "Accept": "application/json" },
                                                 signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { return r.ok ? r.json() : { suggestions: [] }; })
      .then(function (d) { if (seq === sg.seq && input.value.trim() === q) sgRender(input, d.suggestions || []); })
      .catch(function () { /* offline or aborted: just no suggestions */ });
  }
  function isSuggestField(t) { return t && t.getAttribute && t.hasAttribute("data-suggest"); }
  document.addEventListener("input", function (e) {
    var t = e.target;
    if (!isSuggestField(t) || sg.composing) return;
    clearTimeout(sg.timer);
    sg.timer = setTimeout(function () { sgQuery(t); }, 180);
  });
  // Persian keyboards with composition (some Android/iOS IMEs): ask only when a word is committed.
  document.addEventListener("compositionstart", function (e) { if (isSuggestField(e.target)) sg.composing = true; });
  document.addEventListener("compositionend", function (e) {
    if (!isSuggestField(e.target)) return;
    sg.composing = false;
    sgQuery(e.target);
  });
  document.addEventListener("keydown", function (e) {
    if (!sg.box || e.target !== sg.input) return;
    if (e.key === "ArrowDown") { e.preventDefault(); sgSetActive(sg.active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sgSetActive(sg.active - 1); }
    else if (e.key === "Enter" && sg.active >= 0) { e.preventDefault(); sgPick(sg.active); }
    else if (e.key === "Escape") { e.preventDefault(); sgClose(); }
    else if (e.key === "Tab") { sgClose(); }
  });
  // Mouse: keep focus in the field while pressing an option. Touch: a tap (click) picks, so swiping the list
  // to scroll it never picks by accident. A press anywhere else closes the list.
  document.addEventListener("mousedown", function (e) {
    if (e.target.closest && e.target.closest(".suggest")) e.preventDefault();
  });
  document.addEventListener("click", function (e) {
    var opt = e.target.closest && e.target.closest(".suggest [role=option]");
    if (opt) { e.preventDefault(); sgPick(parseInt(opt.getAttribute("data-index"), 10)); }
  });
  document.addEventListener("pointerdown", function (e) {
    if (sg.box && e.target !== sg.input && !(e.target.closest && e.target.closest(".suggest"))) sgClose();
  });
  document.addEventListener("focusout", function (e) {
    // Delay so a tap on an option (which moves focus on phones) is handled before the list closes.
    if (e.target === sg.input) setTimeout(function () { if (document.activeElement !== sg.input) sgClose(); }, 250);
  });
  // T-024 (B10, owner): EVERY remaining free-text field gets suggestions by its purpose (reason / note / message).
  // Never: amounts, dates, numbers, LTR codes, phones, names, IDs, addresses (apps/core/suggest.NEVER_SUGGEST).
  var NEVER_SUGGEST = ["username", "password", "first_name", "last_name", "national_id", "doc_number", "phone",
    "relative_phone", "customer_phone", "card_number", "sheba", "address", "external_ref", "number", "transfer_no",
    "name", "new_name", "customer_name", "pos_name", "country", "amount", "q"];
  function autoSuggestKeys(root) {
    var b = document.body, branch = b.getAttribute("data-suggest-branch"), owner = b.getAttribute("data-suggest-owner");
    if (!branch && !owner) return;
    (root || document).querySelectorAll('input[type="text"]:not([data-suggest]), input:not([type]):not([data-suggest]), textarea:not([data-suggest])').forEach(function (i) {
      var n = (i.name || "").replace(/^.*-/, "");
      if (!n || i.readOnly || i.disabled || i.classList.contains("amount") || i.classList.contains("jdate")) return;
      if (i.getAttribute("dir") === "ltr" || /numeric|tel|decimal/.test(i.getAttribute("inputmode") || "")) return;
      if (/username|password/.test(i.getAttribute("autocomplete") || "")) return;
      if (NEVER_SUGGEST.indexOf(n) >= 0 || /name$|phone|national|card|sheba|address|number/.test(n)) return;
      if (/^text$|reply|message/.test(n)) return;       // T-093c: a message is private to its people — never suggested
      var key = /reason|void/.test(n) ? "reason.text" : "note.text";
      if (branch) { i.setAttribute("data-suggest", key); return; }
      if (owner) {
        i.setAttribute("data-suggest", key + ".all");
        i.setAttribute("data-suggest-scope", "owner");
      }
    });
  }
  function enhanceSuggestFields(root) {
    autoSuggestKeys(root);
    (root || document).querySelectorAll("[data-suggest]").forEach(function (i) {
      i.setAttribute("role", "combobox");
      i.setAttribute("aria-autocomplete", "list");
      i.setAttribute("aria-expanded", "false");
      i.setAttribute("autocomplete", "off");
    });
  }

  // ---- T-024: going back returns to the previous page at the SAME scroll position, everywhere
  // (browser/phone Back and every «بازگشت» button). Positions live in sessionStorage of this tab only.
  var SCROLL_KEY = "dorin.scroll";
  function scrollStore() {
    try { return JSON.parse(sessionStorage.getItem(SCROLL_KEY) || "{}"); } catch (e) { return {}; }
  }
  function saveScroll() {
    try {
      var s = scrollStore();
      s[location.pathname + location.search] = window.scrollY;
      s[location.pathname] = window.scrollY;
      var keys = Object.keys(s);
      while (keys.length > 80) { delete s[keys.shift()]; }
      sessionStorage.setItem(SCROLL_KEY, JSON.stringify(s));
    } catch (e) {}
  }
  window.addEventListener("pagehide", saveScroll);
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    saveScroll();
    if (a.classList.contains("btn-back") || a.hasAttribute("data-back")) {
      try { sessionStorage.setItem("dorin.back", "1"); } catch (x) {}
    }
  }, true);
  function restoreScroll() {
    var entry = window.performance && performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
    var viaBack = !!(entry && entry.type === "back_forward");
    try {
      if (sessionStorage.getItem("dorin.back") === "1") { viaBack = true; }
      sessionStorage.removeItem("dorin.back");
    } catch (e) {}
    if (!viaBack || document.querySelector("[data-stay-top]")) return;     // T-092: stay at the top
    var s = scrollStore();
    var y = s[location.pathname + location.search];
    if (typeof y !== "number") y = s[location.pathname];
    if (typeof y === "number" && y > 0) {
      window.scrollTo(0, y);
      window.addEventListener("load", function () { window.scrollTo(0, y); }, { once: true });
    }
  }

  // T-047 (owner): every select with 2–3 real options becomes tap-to-select choice buttons (radio style). The select
  // stays in the form as the value holder (hidden); a tap sets it and fires "change", so every existing handler
  // (staffForm, GET filters, toggles) works unchanged. Not in tables (compact grids) or with data-no-choice.
  function choiceSync(sel) {
    var row = sel._choiceRow;
    if (!row) return;
    Array.prototype.forEach.call(row.children, function (b) {
      var opt = sel.querySelector('option[value="' + b.value.replace(/"/g, '\\"') + '"]');
      b.setAttribute("aria-pressed", sel.value === b.value ? "true" : "false");
      b.disabled = sel.disabled || !opt || opt.disabled;
    });
  }
  function enhanceChoices(root) {
    (root || document).querySelectorAll("select").forEach(function (sel) {
      if (sel._choiceRow || sel.multiple || sel.size > 1 || sel.hasAttribute("data-no-choice") || sel.closest("table")) return;
      var opts = Array.prototype.filter.call(sel.options, function (o) { return o.value !== ""; });
      if (opts.length < 2 || opts.length > 3) return;
      var row = document.createElement("div");
      row.className = "choice-row";
      row.setAttribute("role", "group");
      if (sel.id) {
        var lab = document.querySelector('label[for="' + sel.id + '"]');
        if (lab) row.setAttribute("aria-label", lab.textContent.trim());
      }
      opts.forEach(function (o) {
        var b = document.createElement("button");
        b.type = "button";
        b.value = o.value;
        b.textContent = o.textContent;
        b.addEventListener("click", function () {
          if (sel.value === o.value) return;
          sel.value = o.value;
          sel.dispatchEvent(new Event("change", { bubbles: true }));
          choiceSync(sel);
        });
        row.appendChild(b);
      });
      sel._choiceRow = row;
      sel.classList.add("is-choice");
      sel.parentNode.insertBefore(row, sel.nextSibling);
      choiceSync(sel);
    });
  }
  // handlers may change a select's value / disabled options (e.g. staffForm): keep the buttons in step
  document.addEventListener("change", function () {
    document.querySelectorAll("select.is-choice").forEach(choiceSync);
  });

  // ---- T-063 (owner): image viewer. «مشاهده» / 📎 of an image (a[data-viewer]) opens it over the page instead of a
  // bare image page with no way back. Closes with ✕, the phone's / browser's back button, Esc, or a tap outside the
  // image. Without JS the link still opens the image in a new tab.
  var viewer = null;
  function viewerClose(fromHistory) {
    if (!viewer || viewer.hidden) return;
    viewer.hidden = true;
    viewer.querySelector("img").removeAttribute("src");
    document.body.classList.remove("has-viewer");
    if (viewer._opener) { try { viewer._opener.focus(); } catch (err) { /* gone */ } }
    if (!fromHistory && history.state && history.state.viewer) history.back();
  }
  function viewerBuild() {
    viewer = document.createElement("div");
    viewer.className = "viewer";
    viewer.hidden = true;
    viewer.setAttribute("role", "dialog");
    viewer.setAttribute("aria-modal", "true");
    viewer.innerHTML = '<div class="viewer__bar"><button type="button" class="viewer__close" aria-label="بستن">✕</button>' +
      '<span class="viewer__title"></span><a class="viewer__dl" href="">دریافت</a></div>' +
      '<div class="viewer__body"><img alt=""></div>';
    document.body.appendChild(viewer);
    viewer.addEventListener("click", function (e) {
      if (e.target.closest(".viewer__close") || (!e.target.closest("img") && !e.target.closest("a"))) viewerClose(false);
    });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-viewer]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    if (!viewer) viewerBuild();
    var url = a.getAttribute("href");
    viewer.querySelector(".viewer__title").textContent = a.getAttribute("data-viewer") || "";
    viewer.querySelector(".viewer__dl").setAttribute("href", url.replace(/[?&]inline=1/, ""));
    viewer.querySelector("img").setAttribute("src", url);
    viewer.querySelector("img").setAttribute("alt", a.getAttribute("data-viewer") || "");
    viewer._opener = a;
    viewer.hidden = false;
    document.body.classList.add("has-viewer");
    history.pushState({ viewer: true }, "");      // the back button closes the viewer, not the page
    viewer.querySelector(".viewer__close").focus();
  });
  window.addEventListener("popstate", function () { viewerClose(true); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && viewer && !viewer.hidden) viewerClose(false);
  });

  // ---- T-063 (owner): pull-to-refresh. Pulling down at the very top of a page reloads it (phone, tablet, installed
  // app). Never while the page is scrolled, never when the pull starts inside a form, a field, a sideways-scrolling
  // strip or the image viewer, and never while a form holds unsaved data.
  var PTR_DIST = 80;
  var ptr = { y0: null, x0: 0, dy: 0, el: null };
  function ptrIndicator() {
    if (!ptr.el) {
      ptr.el = document.createElement("div");
      ptr.el.className = "ptr";
      ptr.el.setAttribute("aria-hidden", "true");
      ptr.el.textContent = "↻";
      document.body.appendChild(ptr.el);
    }
    return ptr.el;
  }
  function ptrBlocked(t) {
    if (!t || !t.closest) return true;
    // T-067: + .nav — a swipe on a menu bar (to reach «حساب با مرکزی» on a phone) must never reload the page
    // T-088: + a list that scrolls inside its window and an open home window (pulling there scrolls, never reloads)
    if (t.closest("input, textarea, select, button, [contenteditable], .viewer, .mtd__scroll, .table-wrap, .jdp, .suggest, .nav, .rows--scroll, dialog")) return true;
    var f = t.closest("form");
    return !!(f && !f.closest(".topbar"));
  }
  function ptrReset() {
    ptr.y0 = null; ptr.dy = 0;
    if (ptr.el) { ptr.el.style.transform = ""; ptr.el.style.opacity = ""; ptr.el.classList.remove("is-ready"); }
  }
  document.addEventListener("touchstart", function (e) {
    ptr.y0 = null;
    // data-no-ptr: this page answers a form submit (e.g. errors shown again) — a reload would offer to send it again
    if (e.touches.length !== 1 || window.scrollY > 0 || dirtyForm || document.body.hasAttribute("data-no-ptr") ||
        document.body.classList.contains("has-viewer")) return;
    if (ptrBlocked(e.target)) return;
    ptr.y0 = e.touches[0].clientY; ptr.x0 = e.touches[0].clientX; ptr.dy = 0;
  }, { passive: true });
  document.addEventListener("touchmove", function (e) {
    if (ptr.y0 === null) return;
    var dy = e.touches[0].clientY - ptr.y0, dx = Math.abs(e.touches[0].clientX - ptr.x0);
    if (window.scrollY > 0 || dy < 0 || dx > Math.abs(dy)) { ptrReset(); return; }   // scrolling, or a sideways swipe
    ptr.dy = dy;
    var el = ptrIndicator(), shown = Math.min(dy, PTR_DIST * 1.5);
    el.style.transform = "translateY(" + (shown * 0.8 - 40) + "px)";
    el.style.opacity = String(Math.min(1, dy / PTR_DIST));
    el.classList.toggle("is-ready", dy >= PTR_DIST);
  }, { passive: true });
  document.addEventListener("touchend", function () {
    if (ptr.y0 === null) return;
    if (ptr.dy >= PTR_DIST && window.scrollY <= 0 && !dirtyForm) {
      var el = ptrIndicator();
      el.classList.add("is-loading");
      el.style.transform = "translateY(24px)";
      ptr.y0 = null;
      window.location.reload();
      return;
    }
    ptrReset();
  });
  document.addEventListener("touchcancel", ptrReset);

  // ---- T-064 (owner): return to the SAME place, app-wide. After a save / edit / void / delete — and when leaving an
  // edit page («بازگشت», «انصراف», the menu back to it) — the user lands on the SAME page, at the SAME date (the
  // server's redirect keeps it) and the SAME scroll position, with the entry box that was used open again, so the
  // next entry can be typed at once. One marker in sessionStorage (this tab only); display only, nothing is sent.
  var RETURN_KEY = "dorin.return", RETURN_TTL = 30 * 60 * 1000;
  var ENTRY_BOXES = "details.entry-form, details.inline-form, details[data-keep-open]";   // T-065: + data-keep-open
  // a box is remembered by its id (e.g. «منتظر تأیید», whose title holds a changing count), else by its own title —
  // stable even when the page after saving has a different set of boxes
  function boxKey(box) {
    if (!box) return "";
    if (box.id) return "#" + box.id;
    var s = box.querySelector("summary");
    return s ? s.textContent.trim() : "";
  }
  function readReturn() {
    try { return JSON.parse(sessionStorage.getItem(RETURN_KEY) || "null"); } catch (e) { return null; }
  }
  function clearReturn() { try { sessionStorage.removeItem(RETURN_KEY); } catch (e) {} }
  function writeReturn(r) {
    r.path = location.pathname; r.y = window.scrollY; r.t = Date.now();
    try { sessionStorage.setItem(RETURN_KEY, JSON.stringify(r)); } catch (e) {}
  }
  // A POST form is sent. On a page that was opened from another page (an edit / delete page reached by ✎ / 🗑) the
  // marker of that other page is kept, so the redirect after saving brings the user back THERE.
  function rememberSubmit(form) {
    var r = readReturn();
    if (r && Date.now() - r.t < RETURN_TTL && r.to === location.pathname && r.path !== location.pathname) return;
    writeReturn({ open: boxKey(form.closest(ENTRY_BOXES)) });
  }
  // A link to an edit / void / delete / detail page (✎, 🗑, «ویرایش», «ابطال», …) remembers where it was pressed.
  function isEditLink(a) {
    if (a.matches(".pencil, .icon-btn, .dg-edit, .entry-row__del")) return true;
    var href = a.getAttribute("href") || "";
    return /[?&]next=/.test(href) || /\/(edit|void|delete|new|reject|override(\/\d+)?)\/?(\?|#|$)/.test(href.split("#")[0]);
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || a.target === "_blank" || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (a.origin !== location.origin || a.pathname === location.pathname || !isEditLink(a)) return;
    writeReturn({ to: a.pathname, open: boxKey(a.closest(ENTRY_BOXES)) });
  });
  // The page's messages («ذخیره شد», warnings) sit at its top; when the user is brought back further down they float
  // at the bottom of the screen instead: «ذخیره شد» hides after a few seconds, a warning / error stays until tapped.
  function floatMessages() {
    var box = document.querySelector(".messages");
    if (!box || !box.children.length) return;
    var rc = box.getBoundingClientRect();
    if (rc.bottom > 0 && rc.top < window.innerHeight) return;
    box.classList.add("messages--float");
    box.setAttribute("title", "برای بستن بزنید");
    box.addEventListener("click", function () { box.classList.remove("messages--float"); }, { once: true });
    if (!box.querySelector(".msg--warning, .msg--error, .msg--info")) {
      setTimeout(function () { box.classList.remove("messages--float"); }, 5000);
    }
  }
  function restoreReturn() {
    var r = readReturn();
    if (!r) return;
    if (Date.now() - r.t > RETURN_TTL) { clearReturn(); return; }
    if (location.pathname !== r.path) {
      if (location.pathname !== r.to) clearReturn();    // the user went somewhere else: forget it
      return;
    }
    clearReturn();
    // T-092 (owner): a page marked data-stay-top (e.g. «شروع از این موجودی»: the preview / the saved message sit at
    // the top) is never moved to the remembered position — otherwise the preview is above the screen.
    if (document.querySelector("[data-stay-top]")) { window.scrollTo(0, 0); return; }
    if (r.open) {
      Array.prototype.forEach.call(document.querySelectorAll(ENTRY_BOXES), function (b) {
        if (boxKey(b) === r.open) b.open = true;
      });
    }
    if (location.hash) {          // the server's «#entries» jump is replaced by the remembered position
      try { history.replaceState(history.state, "", location.pathname + location.search); } catch (e) {}
    }
    var y = r.y || 0;
    window.scrollTo(0, y);
    window.addEventListener("load", function () { window.scrollTo(0, y); floatMessages(); }, { once: true });
    if (document.readyState === "complete") floatMessages();
  }
  // Back to the page from the browser's page cache (it is shown exactly as it was left): the marker is used up.
  window.addEventListener("pageshow", function (e) {
    var r = e.persisted ? readReturn() : null;
    if (r && r.path === location.pathname) clearReturn();
  });

  document.addEventListener("DOMContentLoaded", function () {
    enhanceChoices();
    // Phones: the menu scrolls sideways; keep the current page's item in view.
    // (T-007: also the owner's branch tab bar, so every bar is handled.)
    Array.prototype.forEach.call(document.querySelectorAll(".nav a.is-active"), function (active) {
      var nav = active.parentElement;
      if (nav.scrollWidth > nav.clientWidth) {
        nav.scrollLeft = active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;
      }
    });
    startClock();
    enhanceDateInputs();
    enhanceDateBanners();
    enhanceSuggestFields();
    // A form sent back by the server with errors still holds unsaved data.
    dirtyForm = document.querySelector("form[data-dirty]");
    document.querySelectorAll("input.amount").forEach(function (i) { formatInput(i); updatePreview(i); });
    updateSums();
    toggleSourceNote();
    document.querySelectorAll("form").forEach(toggleSalaryMonth);
    restoreScroll();
    // T-065: a link to a closed panel (e.g. the owner dashboard's «بررسی» → #awaiting) opens that panel
    var target = location.hash.length > 1 ? document.getElementById(location.hash.slice(1)) : null;
    if (target && target.tagName === "DETAILS") target.open = true;
    restoreReturn();              // T-064: after a save / leaving an edit page (wins over the Back position)
  });

  // ---- T-068 (owner, D-089): «مصرف ذغال» — جمع کل = ناهار + شام. Two typed → the third is filled (marked data-auto);
  // a filled-in value is replaced as soon as the user types into it. Display help only; the server checks again.
  function kgParse(v) {
    var s = String(v || "").replace(/[۰-۹]/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹".indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); }).replace(/[٫\/,،]/g, ".").trim();
    if (!s) return null;
    var n = Number(s);
    return isFinite(n) && n >= 0 ? n : NaN;
  }
  function kgShow(n) { return toFa(String(Math.round(n * 100) / 100)).replace(".", "٫"); }
  function charcoalUpdate(table) {
    var ins = {};
    table.querySelectorAll("input[data-cc]").forEach(function (i) { ins[i.getAttribute("data-cc")] = i; });
    if (!ins["1"] || !ins["2"] || !ins["3"]) return;
    var typed = ["1", "2", "3"].filter(function (k) { return !ins[k].hasAttribute("data-auto") && ins[k].value.trim(); });
    ["1", "2", "3"].forEach(function (k) {                    // forget earlier auto values first
      if (ins[k].hasAttribute("data-auto")) { ins[k].value = ""; ins[k].removeAttribute("data-auto"); }
    });
    if (typed.length !== 2) return;
    var miss = ["1", "2", "3"].filter(function (k) { return typed.indexOf(k) < 0; })[0];
    var v1 = kgParse(ins["1"].value), v2 = kgParse(ins["2"].value), v3 = kgParse(ins["3"].value), r;
    if (miss === "3") r = v1 + v2; else if (miss === "1") r = v3 - v2; else r = v3 - v1;
    if (r === null || isNaN(r) || r < 0) return;
    ins[miss].value = kgShow(r);
    ins[miss].setAttribute("data-auto", "");
  }
  document.addEventListener("change", function (e) {   // T-072: a new unit = retype (saved kg values are not حلب)
    var sel = e.target;
    if (!sel.matches || !sel.matches('select[name="cc_unit"]')) return;
    sel.closest("table").querySelectorAll("input[data-cc]").forEach(function (i) { i.value = ""; i.removeAttribute("data-auto"); });
  });
  document.addEventListener("input", function (e) {
    var i = e.target;
    if (!i.matches || !i.matches("input[data-cc]")) return;
    i.removeAttribute("data-auto");
    charcoalUpdate(i.closest("table"));
  });
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("table[data-charcoal]").forEach(function (t) {
      var all = t.querySelectorAll("input[data-cc]");
      if (all.length === 3 && Array.prototype.every.call(all, function (i) { return i.value.trim(); })) {
        t.querySelector('input[data-cc="3"]').setAttribute("data-auto", "");    // a saved total = calculated
      }
    });
  });

  // ---- T-067 (owner, D-087): personnel documents — a photo from the camera / gallery is shrunk on the phone before
  // sending (longest side 1600 px, JPEG 0.8). PDFs, HEIC and anything the browser cannot draw are sent unchanged.
  var DOC_MAX_SIDE = 1600, docPending = 0;
  function shrinkImage(file, done) {
    if (!/^image\/(jpeg|png|webp)$/.test(file.type) || !window.DataTransfer || !document.createElement("canvas").toBlob) { done(null); return; }
    var url = URL.createObjectURL(file), img = new Image();
    img.onload = function () {
      var w = img.naturalWidth, h = img.naturalHeight, k = Math.min(1, DOC_MAX_SIDE / Math.max(w, h));
      var c = document.createElement("canvas");
      c.width = Math.round(w * k); c.height = Math.round(h * k);
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      c.toBlob(function (blob) {
        done(blob && blob.size < file.size ? new File([blob], (file.name || "photo").replace(/\.[^.]*$/, "") + ".jpg", { type: "image/jpeg" }) : null);
      }, "image/jpeg", 0.8);
    };
    img.onerror = function () { URL.revokeObjectURL(url); done(null); };
    img.src = url;
  }
  function kb(n) { return toFa(String(Math.max(1, Math.round(n / 1024)))) + " KB"; }
  document.addEventListener("change", function (e) {
    var input = e.target;
    if (!input.matches || !input.matches("input[type=file][data-compress]") || !input.files.length) return;
    var row = input.closest(".docs-form__row"), out = row && row.querySelector("[data-chosen]");
    var file = input.files[0];
    docPending++;
    if (out) out.textContent = "در حال آماده‌سازی…";
    shrinkImage(file, function (small) {
      if (small) { var dt = new DataTransfer(); dt.items.add(small); input.files = dt.files; }
      var f = input.files[0];
      if (out) out.textContent = "✓ انتخاب شد (" + kb(f.size) + ")";
      docPending--;
    });
  });
  document.addEventListener("submit", function (e) {
    if (docPending > 0 && e.target.querySelector("input[data-compress]")) {
      e.preventDefault();
      var form = e.target, wait = setInterval(function () {
        if (docPending <= 0) { clearInterval(wait); form.submit(); }
      }, 150);
    }
  }, true);

  // ---- T-081 (owner, D-098): the owner's site section is fetched AFTER the page opened (never slows the dashboard).
  // The fragment is server-rendered and escaped (comments are plain text); period links reload only the section.
  function loadPanel(box, url) {
    fetch(url, { credentials: "same-origin", headers: { "Accept": "text/html" } })
      .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
      .then(function (html) {
        box.innerHTML = html;
        var p = box.querySelector("[data-new-count]"), note = document.getElementById("site-notice");
        if (p && note) {
          var n = parseInt(p.getAttribute("data-new-count"), 10) || 0, out = note.querySelector("[data-site-new]");
          if (out) out.textContent = String(n).replace(/\d/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹"[d]; });
          note.hidden = n === 0;
        }
      })
      // T-088 (owner): one clear sentence + the comments page link (never an empty section)
      .catch(function (status) {
        box.innerHTML = '<p class="msg msg--warning">بخش سایت باز نشد' + (typeof status === "number" ? " (خطای " + status + ")" : " (اینترنت قطع است)") +
          '؛ صفحه را دوباره باز کنید.</p>' + (box.getAttribute("data-comments")
            ? '<p><a class="btn btn--primary btn--sm" href="' + box.getAttribute("data-comments") + '">نظرات مشتریان</a></p>' : "");
      });
  }
  document.querySelectorAll("[data-load-panel]").forEach(function (box) {
    loadPanel(box, box.getAttribute("data-load-panel"));
    box.addEventListener("click", function (e) {
      var a = e.target.closest("a[data-panel-link]");
      if (!a) return;
      e.preventDefault();
      loadPanel(box, a.getAttribute("data-panel-link"));
    });
  });

  // T-089 (owner): bulk lists — «همه» ticks every row, the ticked count and sum are shown (display only)
  document.querySelectorAll("form[data-bulk]").forEach(function (form) {
    var all = form.querySelector("[data-bulk-all]"), out = form.querySelector("[data-bulk-sum]");
    var boxes = form.querySelectorAll('input[name="ids"]');
    function sum() {
      var n = 0, s = 0;
      boxes.forEach(function (b) { if (b.checked) { n++; s += parseInt(b.getAttribute("data-amount") || "0", 10); } });
      if (out) out.textContent = n ? (n.toLocaleString("fa-IR") + " مورد — " + s.toLocaleString("fa-IR") + " ریال") : "";
    }
    if (all) all.addEventListener("change", function () { boxes.forEach(function (b) { b.checked = all.checked; }); sum(); });
    boxes.forEach(function (b) { b.addEventListener("change", sum); });
  });

  // ---- T-093f / T-107c (owner, D-128): sending sales files (the box in «گزارش صندوق» and the page «فایل فروش»).
  // The chosen file is first read COMPLETELY on the phone (a file still in a messenger or the cloud fails here, not half
  // way), then sent with a progress bar; it stays in memory, so «تلاش دوباره» needs no second choice. In the cash report
  // only the box is replaced, so every unsaved number stays. An answer without the header X-Dorin-Box is never shown: a
  // login page or an error page becomes one clear sentence. Without a script the same forms are posted normally.
  (function () {
    if (!window.FormData || !window.FileReader || !window.XMLHttpRequest) return;
    var STALL = 120000;                        // no byte and no answer for two minutes = no connection
    var TEXT = {
      login: "ورود شما به برنامه تمام شده است. در صفحه‌ی تازه وارد شوید، به همین صفحه برگردید و «تلاش دوباره» را بزنید. عددهای این صفحه پاک نمی‌شود.",
      denied: "شما اجازه‌ی فرستادن فایل فروش این شعبه را ندارید.",
      large: "حجم فایل بیشتر از حد مجاز است.",
      many: "حجم همه‌ی فایل‌ها با هم زیاد است؛ چند تا چند تا بفرستید.",
      server: "برنامه با خطا روبه‌رو شد و فایل ثبت نشد. کمی بعد «تلاش دوباره» را بزنید.",
      offline: "اتصال اینترنت برقرار نیست یا قطع شد. «تلاش دوباره» را بزنید؛ لازم نیست فایل را دوباره انتخاب کنید.",
      unreadable: "فایل روی گوشی کامل نیست؛ اول آن را در گوشی ذخیره کنید و دوباره انتخاب کنید."
    };

    function pageUrl() {                       // a page shown again after a form error has the address of the form
      var box = document.getElementById("sales-day"), page = box && box.getAttribute("data-page");
      return page && page.split("?")[0] !== location.pathname ? page : location.href.split("#")[0];
    }
    // fresh form tokens for the whole page after signing in again in another tab (the old ones are refused then)
    function freshTokens(done) {
      var x = new XMLHttpRequest();
      x.open("GET", pageUrl());
      x.onload = function () {
        var doc = x.status === 200 && new DOMParser().parseFromString(x.responseText, "text/html");
        var t = doc && !doc.querySelector('input[type="password"]') && doc.querySelector('input[name="csrfmiddlewaretoken"]');
        if (t) document.querySelectorAll('input[name="csrfmiddlewaretoken"]').forEach(function (i) { i.value = t.value; });
        done(!!t, doc);
      };
      x.onerror = function () { done(false, null); };
      x.send();
    }
    var signedOut = false;
    document.addEventListener("visibilitychange", function () {     // back from the login tab: «ذخیره» works again too
      if (signedOut && !document.hidden) freshTokens(function (ok) { if (ok) signedOut = false; });
    });

    // reads every file; done(null, [{blob, name}]) or done("unreadable" / "large" / "many", null, the file)
    function readAll(files, maxMb, totalMb, done) {
      var out = [], total = 0, i = 0;
      function next() {
        if (i >= files.length) return done(null, out);
        var f = files[i++];
        if (f.size > maxMb * 1048576) return done("large", null, f);
        total += f.size;
        if (total > totalMb * 1048576) return done("many", null, f);
        var r = new FileReader();
        r.onload = function () {
          if (!r.result || r.result.byteLength !== f.size) return done("unreadable", null, f);
          out.push({ blob: new Blob([r.result], { type: "application/octet-stream" }), name: f.name || "sales.xlsx" });
          next();
        };
        r.onerror = r.onabort = function () { done("unreadable", null, f); };
        try { r.readAsArrayBuffer(f); } catch (err) { done("unreadable", null, f); }
      }
      next();
    }

    // done(problem or null, xhr); a 403 is tried once more with a fresh token (signed in again in another tab)
    function post(url, build, progress, done, again) {
      var x = new XMLHttpRequest(), timer = null, over = false;
      function end(problem) {
        if (over) return;
        over = true;
        clearTimeout(timer);
        if (problem === "login") signedOut = true;
        done(problem, x);
      }
      function alive() { clearTimeout(timer); timer = setTimeout(function () { end("offline"); x.abort(); }, STALL); }
      x.open("POST", url);
      x.setRequestHeader("X-Dorin-Box", "1");
      if (x.upload) x.upload.onprogress = function (e) { alive(); if (e.lengthComputable) progress(Math.round(100 * e.loaded / e.total)); };
      x.onload = function () {
        var ours = x.getResponseHeader("X-Dorin-Box") === "1";
        if (ours && x.status >= 200 && x.status < 300) return end(null);
        if (/\/accounts\/login\//.test(x.responseURL || "")) return end("login");
        if (x.status === 413) return end("large");
        if (x.status === 403 && !again) {
          over = true;
          clearTimeout(timer);
          return freshTokens(function (ok, doc) { if (ok) post(url, build, progress, done, true); else { over = false; end(doc ? "login" : "offline"); } });
        }
        end(x.status === 403 || x.status === 404 ? "denied" : "server");
      };
      x.onerror = function () { end("offline"); };
      alive();
      x.send(build());
    }

    function show(place, problem, login, retry) {
      place.innerHTML = "";
      var d = document.createElement("div");
      d.className = "msg msg--error";
      d.setAttribute("role", "alert");
      d.textContent = TEXT[problem];
      place.appendChild(d);
      var row = document.createElement("div");
      row.className = "sfd__btns";
      if (problem === "login") {
        var a = document.createElement("a");
        a.className = "btn btn--primary btn--sm"; a.href = login; a.target = "_blank"; a.rel = "noopener"; a.textContent = "ورود";
        row.appendChild(a);
      }
      if (retry) {
        var b = document.createElement("button");
        b.type = "button"; b.className = "btn btn--ghost btn--sm"; b.textContent = "تلاش دوباره";
        b.addEventListener("click", retry);
        row.appendChild(b);
      }
      place.appendChild(row);
    }
    function busy(place) {
      place.innerHTML = '<p class="sfd__busy">در حال فرستادن… <span dir="ltr"></span></p><progress class="sfd__bar" max="100" value="0"></progress>';
      return function (pct) {
        var bar = place.querySelector("progress"), n = place.querySelector("span");
        if (bar) bar.value = pct;
        if (n) n.textContent = pct.toLocaleString("fa-IR") + "٪";
      };
    }
    function told(fd, code, file) {              // for the owner's log: the file never left the phone
      fd.append("client_error", code === "large" ? "too_large" : "unreadable");
      fd.append("file_name", (file && file.name) || "");
      fd.append("file_size", file ? String(file.size) : "");
      return fd;
    }

    // ---- the box in «گزارش صندوق»
    var form = document.getElementById("sfd-form"), sending = false;
    function status(box) {
      var place = box.querySelector(".sfd__status");
      if (!place) {
        place = document.createElement("div");
        place.className = "sfd__status";
        box.querySelector(".sfd__body").insertAdjacentElement("afterbegin", place);
        box.querySelectorAll(".sfd__body > .msg").forEach(function (m) { m.remove(); });
      }
      return place;
    }
    // «کل فیش» may now come from the file: the server's figures of the slips and shortage rows and of the past days are
    // read again; typed numbers are not touched
    function refreshCash() {
      freshTokens(function (ok, doc) {
        var grid = document.querySelector("table.daygrid"), now = doc && doc.querySelector("table.daygrid");
        if (!grid || !now) return;
        ["data-file-slips"].forEach(function (n) {
          if (now.hasAttribute(n)) grid.setAttribute(n, now.getAttribute(n)); else grid.removeAttribute(n);
        });
        grid.querySelectorAll("tr[data-slips-row]").forEach(function (tr) {
          var other = now.querySelector('tr[data-slips-row="' + tr.getAttribute("data-slips-row") + '"]');
          if (!other) return;
          Array.prototype.forEach.call(tr.children, function (td, i) {
            var from = other.children[i], input = td.querySelector("input.dg-in"), src = from && from.querySelector("input.dg-in");
            if (!i || !from) return;
            if (!input && !src) { td.innerHTML = from.innerHTML; return; }
            var v = td.querySelector(".dg-val"), w = from.querySelector(".dg-val");
            if (v && w) v.innerHTML = w.innerHTML;
            if (input && src) {
              input.placeholder = src.placeholder;
              if (!grid.hasAttribute("data-touched")) input.value = src.value;
            }
          });
        });
        [".daybox-list", "#slips-note"].forEach(function (sel) {
          var here = document.querySelector(sel), there = doc.querySelector(sel);
          if (here && there) here.innerHTML = there.innerHTML;
        });
        updateDayGrid();
      });
    }
    function sendBox(build, said) {              // said: the phone's own problem, only told to the server
      var box = document.getElementById("sales-day");
      if (!box || sending) return;
      sending = true;
      box.setAttribute("aria-busy", "true");
      box.querySelectorAll("button, input").forEach(function (b) { b.disabled = true; });
      var place = status(box);
      var progress = said ? function () {} : busy(place);
      if (said) show(place, said, "", null);
      post(form.action, build, progress, function (problem, x) {
        sending = false;
        if (!problem) {
          box.outerHTML = x.responseText;
          if (document.querySelector("#sales-day [data-sfd-saved]")) refreshCash();
          return;
        }
        box.removeAttribute("aria-busy");
        box.querySelectorAll("button, input").forEach(function (b) { b.disabled = false; });
        show(place, said || problem, box.getAttribute("data-login"),
             said || problem === "denied" || problem === "large" ? null : function () { sendBox(build); });
      });
    }
    function boxData() {
      var col = document.querySelector("[data-dg-showcol]"), own = form.querySelector('input[name="show_col"]');
      if (col && own) own.value = col.value;
      var fd = new FormData(form);
      fd.delete("file");
      return fd;
    }
    if (form) document.addEventListener("change", function (e) {
      if (!(e.target.matches && e.target.matches("[data-sfd-file]") && e.target.files.length)) return;
      var box = document.getElementById("sales-day"), input = e.target;
      readAll([input.files[0]], parseInt(box.getAttribute("data-max-mb"), 10) || 10, 19, function (problem, got, file) {
        input.value = "";
        if (problem) return sendBox(function () { return told(boxData(), problem, file); }, problem);
        sendBox(function () { var fd = boxData(); fd.append("file", got[0].blob, got[0].name); return fd; });
      });
    });

    // ---- the page «فایل فروش»: one or several files in ONE request (nights sent together help to find their dates)
    var many = document.querySelector("form[data-sf-form]");
    if (many) document.addEventListener("submit", function (e) {
      if (e.target !== many) return;
      var input = many.querySelector('input[type="file"]'), place = many.querySelector("[data-sf-status]");
      if (!input.files.length || input.files.length > (parseInt(many.getAttribute("data-max-files"), 10) || 20)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (sending) return;
      sending = true;
      var button = many.querySelector('button[type="submit"]');
      button.disabled = true;
      function data() { var fd = new FormData(many); fd.delete("files"); return fd; }
      function send(build, said) {
        sending = button.disabled = true;
        post(many.getAttribute("action") || location.href, build, busy(place), function (problem) {
          sending = button.disabled = false;
          if (!problem) { location.href = location.href.split("#")[0]; return; }
          show(place, said || problem, many.getAttribute("data-login"),
               said || problem === "denied" || problem === "large" ? null : function () { if (!sending) send(build); });
        });
      }
      readAll(Array.prototype.slice.call(input.files), parseInt(many.getAttribute("data-max-mb"), 10) || 10, 19, function (problem, got, file) {
        if (problem === "many") { sending = button.disabled = false; return show(place, problem, "", null); }
        if (problem) return send(function () { return told(data(), problem, file); }, problem);
        send(function () { var fd = data(); got.forEach(function (g) { fd.append("files", g.blob, g.name); }); return fd; });
      });
    }, true);
  })();

  // ---- T-109 (owner): a tapped menu item answers at once — it looks pressed and a thin ruby/gold line runs along the
  // top edge until the next page is there. Only a sign: the link itself is followed by the browser as before, and no page
  // is ever fetched ahead (pages remember the selected day). Cleared when the page is shown (also the iPhone back
  // gesture, which brings the page back as it was left), without a connection, when the person goes on using this page
  // (they chose to stay, or pressed stop) and after 30 seconds at the latest.
  (function () {
    var item = null, line = null, timer = 0, since = 0;
    function clear() {
      clearTimeout(timer);
      if (item) { item.classList.remove("is-going"); item.removeAttribute("aria-busy"); item = null; }
      if (line) { line.remove(); line = null; }
    }
    document.addEventListener("click", function (e) {
      var a = e.target.closest ? e.target.closest(".nav a[href], a.hub__item[href], .wh-rows a.sumline[href]") : null;
      if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || a.target) return;
      clear();
      item = a;
      a.classList.add("is-going");
      a.setAttribute("aria-busy", "true");
      line = document.createElement("div");
      line.className = "go-line";
      line.setAttribute("aria-hidden", "true");
      document.body.appendChild(line);
      since = Date.now();
      timer = setTimeout(clear, 30000);
    });
    document.addEventListener("pointerdown", function () { if (item && Date.now() - since > 700) clear(); }, true);
    window.addEventListener("pageshow", clear);
    window.addEventListener("offline", clear);
    window.addEventListener("error", clear);
  })();

  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
    // T-088: ask for a new worker on every page open (an installed app may stay open for days); a new release then
    // replaces the old worker and its cache at once (skipWaiting + clients.claim in sw.js)
    navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" })
      .then(function (reg) { if (reg && reg.update) reg.update().catch(function () {}); })
      .catch(function () {});
  }
})();
