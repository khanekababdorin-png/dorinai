/* T-099 (owner) — small display helps of the simple warehouse (the server checks every value again):
   * waste [data-wh-waste]: the unit of the picked item beside «مقدار»; «روز دیگر» opens the date box; «+ تعریف جدید»
     (when the page has it) adds the new item as a tile, chosen at once.
   * [data-step-for]: + / − beside a whole-number box (packs).
   * [data-day-chips]: «امروز / دیروز / پریروز» write the day into the date box with one tap. */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function num(v) {
    var s = String(v || "").replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); }).replace(/[٫,]/g, ".").trim();
    return s ? Number(s) : 0;
  }
  function fa(n) { return String(n).replace(/[0-9]/g, function (d) { return FA[+d]; }); }

  document.querySelectorAll("[data-wh-waste]").forEach(function (form) {
    var unit = form.querySelector("[data-wh-wunit]"), other = form.querySelector("[data-wh-otherday]");
    function sync() {
      var on = form.querySelector('input[name="item"]:checked');
      if (unit) unit.textContent = on ? "(" + on.getAttribute("data-unit") + ")" : "";
      var d = form.querySelector('input[name="day_pick"]:checked');
      if (other) other.hidden = !(d && d.value === "other");
    }
    form.addEventListener("change", sync);
    sync();
    var pick = form.querySelector("[data-wh-pick]");
    if (pick && window.dorinQuickDef) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "wh-pick__o wh-pick__new"; b.innerHTML = "<span>+ تعریف جدید</span>";
      b.addEventListener("click", function () {
        window.dorinQuickDef("", function (item) {
          if (!item) return;
          var ex = pick.querySelector('input[value="' + item.id + '"]');
          if (!ex) {
            var l = document.createElement("label"), i = document.createElement("input"), sp = document.createElement("span");
            l.className = "wh-pick__o"; i.type = "radio"; i.name = "item"; i.value = item.id;
            i.setAttribute("data-unit", item.unit === "piece" ? "عدد" : "کیلو");
            sp.textContent = item.name;
            l.appendChild(i); l.appendChild(sp); pick.insertBefore(l, b);
            ex = i;
          }
          ex.checked = true; sync();
        });
      });
      pick.appendChild(b);
    }
  });

  document.querySelectorAll("input[data-step-for]").forEach(function (inp) {
    if (inp.closest(".wh-step")) return;
    var wrap = document.createElement("div"), minus = document.createElement("button"), plus = document.createElement("button");
    wrap.className = "wh-step"; minus.type = plus.type = "button";
    minus.textContent = "−"; plus.textContent = "+";
    minus.setAttribute("data-step", "-1"); plus.setAttribute("data-step", "1");
    minus.setAttribute("aria-label", "یکی کمتر"); plus.setAttribute("aria-label", "یکی بیشتر");
    inp.parentNode.insertBefore(wrap, inp);
    wrap.appendChild(minus); wrap.appendChild(inp); wrap.appendChild(plus);
  });
  document.addEventListener("click", function (e) {     // one listener: also for a row copied by «+ کالای دیگر»
    var b = e.target.closest && e.target.closest(".wh-step button[data-step]");
    if (!b) return;
    var inp = b.parentNode.querySelector("input");
    inp.value = fa(Math.max(0, Math.round(num(inp.value)) + Number(b.getAttribute("data-step"))));
    inp.dispatchEvent(new Event("input", { bubbles: true }));
  });

  document.querySelectorAll("[data-day-chips]").forEach(function (box) {
    var target = document.getElementById(box.getAttribute("data-day-chips"));
    if (!target) return;
    function mark() {
      box.querySelectorAll("[data-day]").forEach(function (b) { b.classList.toggle("is-on", b.getAttribute("data-day") === target.value); });
    }
    box.addEventListener("click", function (e) {
      var b = e.target.closest("[data-day]");
      if (!b) return;
      target.value = b.getAttribute("data-day");
      target.dispatchEvent(new Event("change", { bubbles: true }));
      mark();
    });
    target.addEventListener("change", mark);
    mark();
  });
})();
