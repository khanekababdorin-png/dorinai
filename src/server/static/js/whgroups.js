/* T-093g (owner) — group buttons of a FORM («ثبت خرید», «فروش به شعبه»), DISPLAY HELP ONLY. A button shows only the
   items of that group in every item list of the form ([data-wh-gsel] selects; options carry data-g); «همه» shows all.
   An item already chosen in a row always stays (one invoice may hold items of several groups). Nothing typed is lost:
   the page is not reloaded. The choice is remembered for the next warehouse page (cookie «wh_g», a group code only).
   Options are rebuilt from a kept copy, because a hidden <option> still shows on iPhone Safari. */
(function () {
  "use strict";
  function setup(nav) {
    var form = nav.closest("form") || document;
    var first = form.querySelector("select[data-wh-gsel]");
    var master = first ? Array.prototype.map.call(first.options, function (o) { return o.cloneNode(true); }) : [];
    function apply(code) {
      form.querySelectorAll("select[data-wh-gsel]").forEach(function (sel) {      // rows added later too
        var keep = sel.value;
        while (sel.options.length) sel.remove(0);
        master.forEach(function (o) {
          var g = o.getAttribute("data-g");
          if (!code || !g || g === code || o.value === keep) sel.appendChild(o.cloneNode(true));
        });
        sel.value = keep;
      });
      nav.querySelectorAll("[data-wh-g]").forEach(function (b) {
        var on = b.getAttribute("data-wh-g") === code;
        b.classList.toggle("is-on", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }
    nav.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("[data-wh-g]") : null;
      if (!b) return;
      var code = b.getAttribute("data-wh-g");
      if (code) document.cookie = "wh_g=" + encodeURIComponent(code) + "; path=/; max-age=31536000; samesite=lax";
      apply(code);
    });
    var on = nav.querySelector("[data-wh-g].is-on");
    apply(on ? on.getAttribute("data-wh-g") : "");
  }
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-wh-groups]").forEach(setup);
  });
})();
