// T-102 (owner only): live preview of the share opening form. The figures come from the SERVER (shares.preview = the
// same calculation as the page «سهم خروج‌ها»); nothing is calculated here and nothing is saved. A late answer to an older
// entry is ignored. Without JavaScript the form still saves.
(function () {
  "use strict";
  var form = document.querySelector("[data-share-form]");
  if (!form) return;
  var out = form.querySelector("[data-share-preview]");
  if (!out) return;
  var seq = 0, timer = null;

  function ask() {
    var params = new URLSearchParams();
    form.querySelectorAll('[name="start_date"], [name^="side_"]').forEach(function (el) {
      params.set(el.name, el.value || "");
    });
    var mine = ++seq;
    fetch(form.dataset.shareForm + "?" + params.toString(),
          { credentials: "same-origin", headers: { "Accept": "text/html" } })
      .then(function (r) { return r.ok ? r.text() : null; })
      .then(function (html) {
        if (html === null || mine !== seq) return;      // an older entry's late answer
        out.innerHTML = html;
      })
      .catch(function () {});
  }

  function later(e) {
    var n = e.target && e.target.name;
    if (!n || (n !== "start_date" && n.indexOf("side_") !== 0)) return;
    clearTimeout(timer);
    timer = setTimeout(ask, 300);
  }
  form.addEventListener("input", later);
  form.addEventListener("change", later);
})();
