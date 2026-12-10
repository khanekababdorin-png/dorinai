/*
 * DORIN AI — Owner dashboard prototype
 * ------------------------------------------------------------------
 * SAMPLE DATA ONLY. Every number in this file is fabricated for the
 * visual prototype. None of it comes from Sepidz, Sepidar or any real
 * DORIN record. Branch names are placeholders (spec item U9).
 *
 * This file is the ONLY data source of the prototype. In the real
 * system it will be replaced by an API response with the same shape
 * (see README.md → "Data contract"). app.js never generates numbers.
 * ------------------------------------------------------------------
 */
(function () {
  "use strict";

  // 14 report days: 2026-11-25 (Wed) … 2026-12-08 (Tue)
  var DATES = [];
  for (var d = 25; d <= 30; d++) DATES.push("2026-11-" + d);
  for (var e = 1; e <= 8; e++) DATES.push("2026-12-0" + e);

  function nextDay(iso) {
    var t = new Date(iso + "T12:00:00Z");
    t.setUTCDate(t.getUTCDate() + 1);
    return t.toISOString().slice(0, 10);
  }

  // Net sales per day, in million rial. null = data not received.
  var NET = {
    B1: [980, 1240, 1390, 910, 870, 920, 950, 1010, 1280, 1420, 940, 890, 905, 965],
    B2: [760, 980, 1110, 720, 700, 735, 790, 745, 1010, 1080, 700, 690, 710, 648],
    B3: [640, 820, 910, 600, 590, 610, 630, 655, 845, 930, 615, 600, 625, null]
  };
  var AVG_TICKET = { B1: 3.2, B2: 2.9, B3: 3.0 }; // million rial, sample only

  // Exceptions on the last report day (index 13), to demonstrate states.
  var LAST = {
    B1: { cashDiff: -3200000, status: "complete", note: null },
    B2: { cashDiff: null, status: "partial", note: "شمارش صندوق پایان روز وارد نشده است." },
    B3: { status: "missing", note: "فایل فروش این روز هنوز بارگذاری نشده است." }
  };

  function build(id) {
    return DATES.map(function (date, i) {
      var net = NET[id][i];
      var isLast = i === DATES.length - 1;
      var ex = isLast ? LAST[id] : null;
      if (net === null) {
        return {
          date: date, status: "missing", netSales: null, invoices: null,
          discounts: null, voids: null, cashDiff: null,
          receivedAt: null, source: null, note: ex ? ex.note : null
        };
      }
      var m = 1e6;
      return {
        date: date,
        status: ex ? ex.status : "complete",
        netSales: net * m,
        invoices: Math.round(net / (AVG_TICKET[id] + ((i % 3) - 1) * 0.08)),
        discounts: Math.round(net * (0.035 + (i % 4) * 0.004) * m / 1e5) * 1e5,
        voids: { count: (i * 7 + id.charCodeAt(1)) % 4, amount: ((i * 7 + id.charCodeAt(1)) % 4) * 2400000 },
        cashDiff: ex && "cashDiff" in ex ? ex.cashDiff : ((i % 5) - 2) * 150000,
        receivedAt: nextDay(date) + "T09:" + (10 + ((i * 7) % 45)) + ":00+03:30",
        source: "sepidz_manual_upload",
        note: ex ? ex.note : null
      };
    });
  }

  window.DORIN_DASHBOARD_DATA = {
    meta: {
      schemaVersion: "0.1",
      isSample: true,
      sampleNotice: "تمام اعداد این صفحه نمونه و ساختگی هستند و هیچ ارتباطی با فروش واقعی خانه کباب دُرین ندارند.",
      reportDate: "2026-12-08",
      // Fixed "now" so freshness alerts behave the same on every run of the prototype.
      simulatedNow: "2026-12-09T10:30:00+03:30",
      currency: { label: "ریال", confirmed: false, note: "واحد نهایی نمایش (ریال یا تومان) هنوز تعیین نشده است (U6)." },
      thresholds: {
        confirmed: false,
        note: "آستانه‌ها نمونه هستند و باید توسط مالک تعیین شوند (U8).",
        salesDropPct: 15,
        discountPct: 8,
        cashDiffAbs: 2000000,
        staleHours: 24
      }
    },
    sources: {
      sepidz_manual_upload: "سپیدز — بارگذاری دستی فایل (روش واقعی نامعلوم، U1)"
    },
    locations: [
      { id: "B1", name: "شعبه ۱", type: "branch", nameConfirmed: false },
      { id: "B2", name: "شعبه ۲", type: "branch", nameConfirmed: false },
      { id: "B3", name: "شعبه ۳", type: "branch", nameConfirmed: false },
      { id: "CK", name: "آشپزخانه‌ی مرکزی", type: "kitchen", nameConfirmed: true }
    ],
    dailySales: { B1: build("B1"), B2: build("B2"), B3: build("B3") },
    kitchenStatus: {
      status: "not_defined",
      note: "آشپزخانه‌ی مرکزی فروش مستقیم ندارد. منبع داده‌ی تولید و انبار در فاز ۳ تعریف می‌شود."
    },
    // Product sales for the report day. null = not available for that branch.
    // Availability in real Sepidz exports is unknown (U4). Amounts in rial, before discount.
    productSales: {
      date: "2026-12-08",
      products: [
        { id: "P01", name: "کباب کوبیده" },
        { id: "P02", name: "جوجه‌کباب" },
        { id: "P03", name: "کباب برگ" },
        { id: "P04", name: "چنجه" },
        { id: "P05", name: "کباب بختیاری" },
        { id: "P06", name: "نوشابه" },
        { id: "P07", name: "دوغ" },
        { id: "P08", name: "سالاد" }
      ],
      byBranch: {
        B1: { P01: [186, 300e6], P02: [142, 240e6], P03: [64, 195e6], P04: [38, 110e6], P05: [29, 70e6], P06: [240, 36e6], P07: [170, 30e6], P08: [96, 22e6] },
        B2: { P01: [131, 205e6], P02: [92, 150e6], P03: [41, 120e6], P04: [25, 70e6], P05: [20, 48e6], P06: [175, 26e6], P07: [118, 20e6], P08: [70, 15e6] },
        B3: null
      }
    }
  };
})();
