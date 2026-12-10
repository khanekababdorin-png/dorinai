/*
 * DORIN AI — Owner dashboard prototype (read-only)
 * ------------------------------------------------------------------
 * Renders window.DORIN_DASHBOARD_DATA (see sample-data.js / README.md).
 * - No data is invented here: every figure is read or derived from the data object.
 * - Missing values stay missing (shown as "—" with a reason), never as zero.
 * - No editing, no network calls, no storage.
 * ------------------------------------------------------------------
 */
(function () {
  "use strict";

  var D = window.DORIN_DASHBOARD_DATA;
  if (!D) {
    document.querySelector("main").innerHTML =
      '<section class="block"><p>فایل داده (sample-data.js) بارگذاری نشد.</p></section>';
    return;
  }

  // ---------- formatting ----------
  var nf = new Intl.NumberFormat("fa-IR");
  // Decimal separator: "/" (common Iranian usage). In Persian fonts the standard "٫" looks almost
  // identical to the thousands separator "٬", so "۳٫۱" could be misread as "۳۱" or as a thousands value.
  var _nf1 = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  var nf1 = { format: function (v) { return _nf1.format(v).replace(/٫/g, "/"); } };
  var CUR = D.meta.currency.label;
  var SAMPLE = D.meta.isSample;

  // Unicode bidi isolates. They work in HTML, in textContent and inside the LTR chart SVG.
  // LTR: signed numbers, percentages and Latin codes (so "−18٪" never turns into "18٪−").
  // RTL: Persian labels placed inside the left-to-right chart.
  var LRI = "⁦", RLI = "⁧", PDI = "⁩";
  function ltr(s) { return LRI + s + PDI; }
  function rtl(s) { return RLI + s + PDI; }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function toDate(iso) { return new Date(iso.length === 10 ? iso + "T12:00:00+03:30" : iso); }
  // Jalali dates are assembled from parts in natural Persian order ("سه‌شنبه ۱۷ آذر ۱۴۰۵"),
  // because browsers return different orders and an English comma ("۱۴۰۵ آذر ۱۷, سه‌شنبه").
  var jFmt = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { weekday: "long", year: "numeric", month: "long", day: "numeric", timeZone: "Asia/Tehran" });
  function jParts(iso) {
    var p = {};
    jFmt.formatToParts(toDate(iso)).forEach(function (x) { p[x.type] = x.value; });
    return p;
  }
  function jDay(iso) { var p = jParts(iso); return p.weekday + " " + p.day + " " + p.month + " " + p.year; }
  function jShort(iso) { var p = jParts(iso); return p.day + " " + p.month; }
  function jDateTime(iso) {
    if (!iso) return null;
    return jShort(iso) + "، ساعت " +
      new Intl.DateTimeFormat("fa-IR", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Tehran" }).format(toDate(iso));
  }
  function addDays(iso, n) {
    var t = new Date(iso + "T12:00:00Z");
    t.setUTCDate(t.getUTCDate() + n);
    return t.toISOString().slice(0, 10);
  }
  function million(v, decimals) {
    if (v == null) return null;
    var m = v / 1e6;
    return (decimals ? nf1.format(m) : nf.format(Math.round(m)));
  }
  function signedRial(v) {
    if (v == null) return null;
    return ltr((v > 0 ? "+" : v < 0 ? "−" : "") + nf.format(Math.abs(v))) + " " + CUR;
  }
  function pct(v) {
    if (v == null) return null;
    return ltr((v > 0 ? "+" : v < 0 ? "−" : "") + nf1.format(Math.abs(v)) + "٪");
  }
  function missing(reason) {
    return '<span class="missing">— ' + esc(reason || "داده موجود نیست") + "</span>";
  }

  var STATUS = {
    complete:    { cls: "pill--good",  icon: "✓", label: "کامل" },
    partial:     { cls: "pill--warn",  icon: "!", label: "ناقص" },
    missing:     { cls: "pill--crit",  icon: "✕", label: "نرسیده" },
    not_defined: { cls: "pill--muted", icon: "○", label: "تعریف نشده" }
  };
  function statusPill(s) {
    var x = STATUS[s] || STATUS.not_defined;
    return '<span class="pill ' + x.cls + '"><span aria-hidden="true">' + x.icon + "</span>" + x.label + "</span>";
  }

  // ---------- data access ----------
  var css = getComputedStyle(document.documentElement);
  var branches = D.locations.filter(function (l) { return l.type === "branch"; });
  var kitchen = D.locations.filter(function (l) { return l.type === "kitchen"; })[0];
  branches.forEach(function (b) { b.color = css.getPropertyValue("--" + b.id.toLowerCase()).trim() || "#7a1f3a"; });

  var REPORT = D.meta.reportDate;
  var PREV = addDays(REPORT, -7);
  var NOW = D.meta.simulatedNow ? toDate(D.meta.simulatedNow) : new Date();
  var TH = D.meta.thresholds;

  function rowOf(id, date) {
    var rows = D.dailySales[id] || [];
    for (var i = 0; i < rows.length; i++) if (rows[i].date === date) return rows[i];
    return { date: date, status: "missing", netSales: null, invoices: null, discounts: null, voids: null, cashDiff: null, receivedAt: null, source: null };
  }
  function lastReceived(id) {
    var best = null;
    (D.dailySales[id] || []).forEach(function (r) {
      if (r.receivedAt && (!best || toDate(r.receivedAt) > toDate(best))) best = r.receivedAt;
    });
    return best;
  }
  function branchName(b) {
    return esc(b.name) + (b.nameConfirmed ? "" : ' <span class="placeholder-tag">(نام موقت)</span>');
  }
  function weekChange(id) {
    var a = rowOf(id, REPORT).netSales, p = rowOf(id, PREV).netSales;
    if (a == null || p == null || p === 0) return null;
    return (a - p) / p * 100;
  }
  function sourceLabel(key) { return key ? (D.sources[key] || key) : null; }

  // ---------- header ----------
  document.getElementById("sample-notice").textContent = D.meta.sampleNotice;
  document.getElementById("report-date").textContent = jDay(REPORT) + (SAMPLE ? " (نمونه)" : "");
  var allLast = branches.map(function (b) { return lastReceived(b.id); }).filter(Boolean)
    .sort(function (a, b) { return toDate(b) - toDate(a); })[0];
  document.getElementById("last-update").textContent = allLast ? jDateTime(allLast) : "نامعلوم";
  document.getElementById("currency-note").textContent = "واحد مبالغ: " + CUR + " — " + D.meta.currency.note;
  document.getElementById("threshold-note").textContent = TH.confirmed ? "آستانه‌های تأییدشده" : "آستانه‌ها نمونه — تعیین توسط مالک (U8)";

  // ---------- alerts ----------
  function buildAlerts() {
    var out = [];
    branches.forEach(function (b) {
      var r = rowOf(b.id, REPORT);
      if (r.status === "missing") {
        out.push({ lvl: "critical", code: "A1", title: "داده‌ی " + b.name + " نرسیده است", body: r.note || "داده‌ی روز گزارش وارد نشده است. جمع کل مجموعه ناقص است." });
      } else if (r.status === "partial") {
        out.push({ lvl: "critical", code: "A2", title: "داده‌ی " + b.name + " ناقص است", body: r.note || "بخشی از داده‌ی روز وارد نشده است." });
      }
      var wc = weekChange(b.id);
      if (wc != null && wc <= -TH.salesDropPct) {
        out.push({ lvl: "warning", code: "A3", title: "افت فروش در " + b.name, body: "فروش خالص " + pct(wc) + " نسبت به همان روز هفته‌ی قبل (آستانه: " + nf.format(TH.salesDropPct) + "٪)." });
      }
      if (r.netSales && r.discounts != null) {
        var dp = r.discounts / r.netSales * 100;
        if (dp > TH.discountPct) out.push({ lvl: "warning", code: "A4", title: "تخفیف بالا در " + b.name, body: "تخفیف " + nf1.format(dp) + "٪ فروش خالص (آستانه: " + nf.format(TH.discountPct) + "٪)." });
      }
      if (r.cashDiff != null && Math.abs(r.cashDiff) > TH.cashDiffAbs) {
        out.push({ lvl: "critical", code: "A5", title: "اختلاف صندوق در " + b.name, body: "اختلاف " + signedRial(r.cashDiff) + " (آستانه: " + nf.format(TH.cashDiffAbs) + " " + CUR + ")." });
      }
      var lr = lastReceived(b.id);
      var hrs = lr ? (NOW - toDate(lr)) / 36e5 : Infinity;
      if (hrs > TH.staleHours) {
        out.push({ lvl: "warning", code: "A6", title: "داده‌ی قدیمی: " + b.name, body: lr ? "آخرین داده " + nf.format(Math.floor(hrs)) + " ساعت پیش دریافت شده است (" + jDateTime(lr) + ")." : "هیچ داده‌ای دریافت نشده است." });
      }
    });
    return out.sort(function (a, b) { return (a.lvl === "critical" ? 0 : 1) - (b.lvl === "critical" ? 0 : 1); });
  }
  var alerts = buildAlerts();
  document.getElementById("alerts").innerHTML = alerts.length ? alerts.map(function (a) {
    return '<li class="alert alert--' + a.lvl + '">' +
      '<span class="alert__icon" aria-hidden="true">' + (a.lvl === "critical" ? "!" : "▲") + "</span>" +
      '<div><div class="alert__title">' + (a.lvl === "critical" ? "مهم: " : "توجه: ") + esc(a.title) + "</div>" +
      '<div class="alert__body">' + esc(a.body) + "</div></div>" +
      '<span class="alert__code"><bdi class="ltr">' + a.code + "</bdi>" + (SAMPLE ? " · نمونه" : "") + "</span></li>";
  }).join("") : '<li class="alerts-empty">✓ هشداری برای روز گزارش وجود ندارد.</li>';

  // ---------- group overview (KPIs) ----------
  var reportRows = branches.map(function (b) { return { b: b, r: rowOf(b.id, REPORT) }; });
  var present = reportRows.filter(function (x) { return x.r.netSales != null; });
  var absent = reportRows.filter(function (x) { return x.r.netSales == null; });
  var complete = absent.length === 0;
  function sum(key) { return present.reduce(function (s, x) { return s + (x.r[key] || 0); }, 0); }

  var totNet = present.length ? sum("netSales") : null;
  var totInv = present.length ? sum("invoices") : null;
  var avg = totNet != null && totInv ? totNet / totInv : null;
  var groupWC = null, groupWCReason = null;
  if (!complete) {
    groupWCReason = "داده‌ی " + absent.map(function (x) { return x.b.name; }).join("، ") + " برای روز گزارش موجود نیست.";
  } else {
    var prevOk = branches.every(function (b) { return rowOf(b.id, PREV).netSales != null; });
    if (!prevOk) groupWCReason = "داده‌ی کامل هفته‌ی قبل موجود نیست.";
    else {
      var p = branches.reduce(function (s, b) { return s + rowOf(b.id, PREV).netSales; }, 0);
      groupWC = (totNet - p) / p * 100;
    }
  }

  var coverageTxt = nf.format(present.length) + " از " + nf.format(branches.length) + " شعبه";
  var cov = document.getElementById("overview-coverage");
  cov.className = "pill " + (complete ? "pill--good" : "pill--crit");
  cov.innerHTML = (complete ? "✓ کامل · " : "✕ ناقص · ") + coverageTxt;

  var srcLine = "منبع: " + esc(sourceLabel("sepidz_manual_upload")) + " · آخرین دریافت: " + esc(allLast ? jDateTime(allLast) : "نامعلوم");
  var partialSub = complete ? "جمع هر سه شعبه" : "فقط " + coverageTxt + " — جمع کامل نیست";

  function kpi(label, value, unit, sub, src) {
    var v = value == null
      ? '<div class="kpi__value kpi__value--missing">— قابل محاسبه نیست</div>'
      : '<div class="kpi__value">' + value + (unit ? ' <span class="kpi__unit">' + unit + "</span>" : "") + "</div>";
    return '<article class="kpi"><div class="kpi__label">' + label + "</div>" + v +
      '<div class="kpi__sub">' + sub + '</div><div class="kpi__src">' + src + "</div></article>";
  }
  var wcHtml = groupWC == null ? null :
    '<span class="' + (groupWC >= 0 ? "delta-up" : "delta-down") + '">' + (groupWC >= 0 ? "▲ " : "▼ ") + pct(groupWC) + "</span>";

  document.getElementById("kpis").innerHTML = [
    kpi("فروش خالص روزانه", million(totNet), "میلیون " + CUR, esc(partialSub), srcLine),
    kpi("تعداد فاکتور", totInv == null ? null : nf.format(totInv), "فاکتور", esc(partialSub), srcLine),
    kpi("میانگین مبلغ فاکتور", million(avg, 1), "میلیون " + CUR, "فروش خالص ÷ تعداد فاکتور" + (complete ? "" : " (شعب دارای داده)"), "محاسبه‌ی برنامه از دو شاخص بالا"),
    kpi("تغییر نسبت به همان روز هفته‌ی قبل", wcHtml, "", groupWCReason ? esc(groupWCReason) : "مقایسه با " + esc(jDay(PREV)), "فقط وقتی هر دو روز داده‌ی کامل دارند")
  ].join("");

  // ---------- branch comparison ----------
  var maxNet = Math.max.apply(null, present.map(function (x) { return x.r.netSales; }).concat([1]));
  var thead = "<thead><tr><th>شعبه</th><th>فروش خالص (میلیون " + esc(CUR) + ")</th><th>فاکتور</th><th>میانگین فاکتور (میلیون)</th><th>تغییر هفتگی</th><th>تخفیف</th><th>ابطال/برگشتی</th><th>اختلاف صندوق</th><th>وضعیت داده</th></tr></thead>";
  var tbody = reportRows.map(function (x) {
    var r = x.r, b = x.b, has = r.netSales != null;
    var wc = weekChange(b.id);
    var bar = has
      ? '<div class="bar-cell"><span>' + million(r.netSales) + '</span><div class="bar-cell__track"><div class="bar-cell__fill" style="width:' +
        (r.netSales / maxNet * 100).toFixed(1) + "%;background:" + b.color + '"></div></div></div>'
      : missing("داده موجود نیست");
    return "<tr>" +
      '<td><div class="branch-name"><span class="swatch" style="background:' + b.color + '"></span>' + branchName(b) + "</div></td>" +
      "<td>" + bar + "</td>" +
      '<td class="num">' + (has ? nf.format(r.invoices) : missing("")) + "</td>" +
      '<td class="num">' + (has && r.invoices ? million(r.netSales / r.invoices, 1) : missing("")) + "</td>" +
      '<td class="num">' + (wc == null ? missing(has ? "داده‌ی هفته‌ی قبل نیست" : "") : '<span class="' + (wc >= 0 ? "delta-up" : "delta-down") + '">' + pct(wc) + "</span>") + "</td>" +
      '<td class="num">' + (has && r.discounts != null ? nf1.format(r.discounts / r.netSales * 100) + "٪" : missing("")) + "</td>" +
      '<td class="num">' + (has && r.voids ? nf.format(r.voids.count) + " مورد · " + million(r.voids.amount, 1) + " م" : missing("")) + "</td>" +
      '<td class="num">' + (r.cashDiff != null ? signedRial(r.cashDiff) : missing(has ? "وارد نشده" : "")) + "</td>" +
      "<td>" + statusPill(r.status) + "</td></tr>";
  }).join("");
  document.getElementById("branch-table").innerHTML = thead + "<tbody>" + tbody + "</tbody>";

  // ---------- tooltip ----------
  var tip = document.getElementById("tooltip");
  function showTip(html, x, y) {
    tip.innerHTML = html;
    tip.hidden = false;
    var w = tip.offsetWidth, h = tip.offsetHeight;
    var left = x + 14; if (left + w > window.innerWidth - 8) left = x - w - 14;
    var top = y - h - 12; if (top < 8) top = y + 16;
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = top + "px";
  }
  function hideTip() { tip.hidden = true; }

  // ---------- trend chart (inline SVG) ----------
  var dates = (D.dailySales[branches[0].id] || []).map(function (r) { return r.date; });
  var series = branches.map(function (b) {
    return { b: b, vals: dates.map(function (d) { var r = rowOf(b.id, d); return r.netSales == null ? null : r.netSales / 1e6; }) };
  });

  document.getElementById("trend-legend").innerHTML = series.map(function (s) {
    return '<span class="legend__item"><span class="legend__line" style="background:' + s.b.color + '"></span>' + esc(s.b.name) + "</span>";
  }).join("") + '<span class="legend__item">واحد: میلیون ' + esc(CUR) + (SAMPLE ? " · نمونه" : "") + "</span>";

  function niceStep(raw) {
    var steps = [50, 100, 200, 250, 500, 1000, 2000, 5000];
    for (var i = 0; i < steps.length; i++) if (steps[i] >= raw) return steps[i];
    return steps[steps.length - 1];
  }

  function drawTrend() {
    var host = document.getElementById("trend-chart");
    var W = host.clientWidth, H = host.clientHeight;
    if (!W) return;
    var narrow = W < 480;
    var m = { l: 46, r: narrow ? 58 : 70, t: 14, b: 28 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b;
    var all = [];
    series.forEach(function (s) { s.vals.forEach(function (v) { if (v != null) all.push(v); }); });
    var step = niceStep(Math.max.apply(null, all) / 4);
    var yMax = Math.ceil(Math.max.apply(null, all) / step) * step;
    function X(i) { return m.l + (dates.length === 1 ? iw / 2 : i * iw / (dates.length - 1)); }
    function Y(v) { return m.t + ih - v / yMax * ih; }

    var g = [];
    for (var t = 0; t <= yMax; t += step) {
      g.push('<line x1="' + m.l + '" x2="' + (m.l + iw) + '" y1="' + Y(t) + '" y2="' + Y(t) + '" stroke="' + (t === 0 ? "#cdbfa9" : "#efe7da") + '" stroke-width="1"/>');
      g.push('<text x="' + (m.l - 8) + '" y="' + (Y(t) + 4) + '" text-anchor="end">' + nf.format(t) + "</text>");
    }
    var every = narrow ? 3 : 2;
    dates.forEach(function (d, i) {
      if ((dates.length - 1 - i) % every === 0) g.push('<text x="' + X(i) + '" y="' + (H - 8) + '" text-anchor="middle">' + rtl(jShort(d)) + "</text>");
    });

    // missing-data markers on the x axis
    dates.forEach(function (d, i) {
      var miss = series.filter(function (s) { return s.vals[i] == null; });
      if (miss.length) {
        g.push('<rect x="' + (X(i) - 9) + '" y="' + m.t + '" width="18" height="' + ih + '" fill="url(#hatch)" opacity=".9"/>');
        g.push('<text x="' + X(i) + '" y="' + (m.t + 12) + '" text-anchor="middle" style="fill:#b42318;font-size:10.5px">' + rtl("داده‌ی ناقص") + "</text>");
      }
    });

    var labels = [];
    series.forEach(function (s) {
      var d = "", pen = false, lastI = -1;
      s.vals.forEach(function (v, i) {
        if (v == null) { pen = false; return; }
        d += (pen ? "L" : "M") + X(i).toFixed(1) + "," + Y(v).toFixed(1);
        pen = true; lastI = i;
      });
      g.push('<path d="' + d + '" fill="none" stroke="' + s.b.color + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>');
      if (lastI >= 0) {
        g.push('<circle cx="' + X(lastI) + '" cy="' + Y(s.vals[lastI]) + '" r="4" fill="' + s.b.color + '" stroke="#fffdf9" stroke-width="2"/>');
        labels.push({ s: s, y: Y(s.vals[lastI]) });
      }
    });
    // direct labels in the right margin, de-collided
    labels.sort(function (a, b) { return a.y - b.y; });
    for (var k = 1; k < labels.length; k++) if (labels[k].y - labels[k - 1].y < 15) labels[k].y = labels[k - 1].y + 15;
    labels.forEach(function (lb) {
      g.push('<text x="' + (m.l + iw + 8) + '" y="' + (lb.y + 4) + '" text-anchor="start" style="fill:#5e4b50;font-size:11.5px">' + rtl(esc(lb.s.b.name)) + "</text>");
    });

    host.innerHTML =
      '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="روند فروش خالص سه شعبه در ۱۴ روز اخیر (داده‌ی نمونه)">' +
      '<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#f4b8b1" stroke-width="2"/></pattern></defs>' +
      g.join("") +
      '<line id="xhair" y1="' + m.t + '" y2="' + (m.t + ih) + '" stroke="#9c7a3c" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>' +
      '<g id="xdots"></g>' +
      '<rect x="' + m.l + '" y="' + m.t + '" width="' + iw + '" height="' + ih + '" fill="transparent" id="hit"/>' +
      "</svg>";

    var svg = host.querySelector("svg"), hit = host.querySelector("#hit"),
        xh = host.querySelector("#xhair"), dots = host.querySelector("#xdots");
    function move(ev) {
      var rect = svg.getBoundingClientRect();
      var px = (ev.clientX - rect.left) * (W / rect.width);
      var i = Math.round((px - m.l) / iw * (dates.length - 1));
      i = Math.max(0, Math.min(dates.length - 1, i));
      xh.setAttribute("x1", X(i)); xh.setAttribute("x2", X(i)); xh.setAttribute("visibility", "visible");
      dots.innerHTML = series.map(function (s) {
        return s.vals[i] == null ? "" : '<circle cx="' + X(i) + '" cy="' + Y(s.vals[i]) + '" r="4.5" fill="' + s.b.color + '" stroke="#fffdf9" stroke-width="2"/>';
      }).join("");
      var tot = 0, anyMiss = false;
      var rows = series.map(function (s) {
        var v = s.vals[i];
        if (v == null) anyMiss = true; else tot += v;
        return '<div class="row"><span><span class="swatch" style="background:' + s.b.color + '"></span>' + esc(s.b.name) + "</span><span>" +
          (v == null ? "داده موجود نیست" : nf.format(v)) + "</span></div>";
      }).join("");
      showTip("<b>" + jDay(dates[i]) + "</b>" + rows +
        '<div class="row" style="border-top:1px solid #6e1b33;margin-top:4px;padding-top:4px"><span>جمع' + (anyMiss ? " (ناقص)" : "") + "</span><span>" + nf.format(tot) + "</span></div>" +
        '<div style="opacity:.7;font-size:11px;margin-top:2px">میلیون ' + esc(CUR) + (SAMPLE ? " · داده‌ی نمونه" : "") + "</div>",
        ev.clientX, ev.clientY);
    }
    function leave() { xh.setAttribute("visibility", "hidden"); dots.innerHTML = ""; hideTip(); }
    hit.addEventListener("pointermove", move);
    hit.addEventListener("pointerdown", move);
    hit.addEventListener("pointerleave", leave);
  }

  document.getElementById("trend-table").innerHTML =
    "<thead><tr><th>روز</th>" + series.map(function (s) { return "<th>" + esc(s.b.name) + "</th>"; }).join("") + "</tr></thead><tbody>" +
    dates.map(function (d, i) {
      return "<tr><td>" + jDay(d) + "</td>" + series.map(function (s) {
        return '<td class="num">' + (s.vals[i] == null ? missing("") : nf.format(s.vals[i])) + "</td>";
      }).join("") + "</tr>";
    }).join("") + "</tbody>";

  drawTrend();
  var rz;
  window.addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(drawTrend, 120); });

  // ---------- product sales ----------
  (function () {
    var P = D.productSales;
    var withData = branches.filter(function (b) { return P.byBranch[b.id]; });
    var without = branches.filter(function (b) { return !P.byBranch[b.id]; });
    var pc = document.getElementById("products-coverage");
    pc.className = "pill " + (without.length ? "pill--crit" : "pill--good");
    pc.textContent = (without.length ? "✕ ناقص · " : "✓ کامل · ") + nf.format(withData.length) + " از " + nf.format(branches.length) + " شعبه · " + jShort(P.date);

    var items = P.products.map(function (p) {
      var qty = 0, amt = 0;
      withData.forEach(function (b) { var v = P.byBranch[b.id][p.id]; if (v) { qty += v[0]; amt += v[1]; } });
      return { name: p.name, qty: qty, amt: amt };
    }).sort(function (a, b) { return b.amt - a.amt; });
    var max = Math.max.apply(null, items.map(function (x) { return x.amt; }).concat([1]));

    var host = document.getElementById("products");
    if (!withData.length) { host.innerHTML = missing("داده‌ی فروش محصولات موجود نیست"); return; }
    host.innerHTML = items.map(function (x, i) {
      return '<div class="prod" data-i="' + i + '"><span class="prod__name">' + esc(x.name) + "</span>" +
        '<div class="prod__track"><div class="prod__fill" style="width:' + (x.amt / max * 100).toFixed(1) + '%"></div></div>' +
        '<span class="prod__val">' + million(x.amt) + " م " + esc(CUR) + '<span class="prod__qty">' + nf.format(x.qty) + " عدد</span></span></div>";
    }).join("") +
      (without.length ? '<p class="footnote" style="color:#b42318">✕ داده‌ی محصولات ' + esc(without.map(function (b) { return b.name; }).join("، ")) + " موجود نیست و در این جمع حساب نشده است.</p>" : "");

    host.querySelectorAll(".prod").forEach(function (el) {
      el.addEventListener("pointermove", function (ev) {
        var x = items[+el.dataset.i];
        showTip("<b>" + esc(x.name) + '</b><div class="row"><span>مبلغ</span><span>' + nf.format(x.amt) + " " + esc(CUR) + '</span></div><div class="row"><span>تعداد</span><span>' + nf.format(x.qty) + "</span></div>" +
          '<div style="opacity:.7;font-size:11px;margin-top:2px">' + nf.format(withData.length) + " از " + nf.format(branches.length) + " شعبه" + (SAMPLE ? " · نمونه" : "") + "</div>", ev.clientX, ev.clientY);
      });
      el.addEventListener("pointerleave", hideTip);
    });
  })();

  // ---------- data freshness / status ----------
  var cards = branches.map(function (b) {
    var r = rowOf(b.id, REPORT), lr = lastReceived(b.id);
    return '<article class="status-card"><div class="status-card__head"><span class="status-card__name">' + branchName(b) + "</span>" + statusPill(r.status) + "</div><dl>" +
      "<dt>روز گزارش</dt><dd>" + esc(jShort(REPORT)) + "</dd>" +
      "<dt>دریافت داده</dt><dd>" + (r.receivedAt ? esc(jDateTime(r.receivedAt)) : missing("نرسیده")) + "</dd>" +
      "<dt>آخرین دریافت</dt><dd>" + (lr ? esc(jDateTime(lr)) : missing("هرگز")) + "</dd>" +
      "<dt>منبع</dt><dd>" + esc(sourceLabel(r.source || "sepidz_manual_upload")) + "</dd></dl>" +
      (r.note ? '<div class="status-card__note">' + esc(r.note) + "</div>" : "") + "</article>";
  });
  if (kitchen) {
    cards.push('<article class="status-card"><div class="status-card__head"><span class="status-card__name">' + esc(kitchen.name) + "</span>" +
      statusPill(D.kitchenStatus.status) + '</div><div class="status-card__note">' + esc(D.kitchenStatus.note) + "</div></article>");
  }
  document.getElementById("status").innerHTML = cards.join("");
})();
