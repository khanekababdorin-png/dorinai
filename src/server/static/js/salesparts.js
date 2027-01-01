/* T-110 part D: «تحلیل فروش» — a closed section is loaded when it is opened, one request at a time. Without JavaScript the link
   inside the row opens the same section as a page. */
(function () {
  "use strict";
  var line = Promise.resolve();
  function load(url, box) {
    box.setAttribute("aria-busy", "true");
    line = line.then(function () {
      return fetch(url, { headers: { "X-Part": "1" }, credentials: "same-origin" }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error("part");
        return r.text();
      }).then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html"), part = doc.querySelector("[data-sa-part]");
        if (!part) throw new Error("part");
        box.replaceChildren(document.importNode(part, true));
      }).catch(function () {
        var a = document.createElement("a");
        a.href = url;
        a.textContent = "باز نشد؛ دوباره";
        box.replaceChildren(a);
      }).then(function () { box.removeAttribute("aria-busy"); });
    });
  }
  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (!d.open || !d.dataset || !d.dataset.saLazy || d.dataset.saDone) return;
    d.dataset.saDone = "1";
    load(d.dataset.saLazy, d.querySelector("[data-sa-body]"));
  }, true);
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-sa-go]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var part = a.closest("[data-sa-part]");
    if (!part) return;
    e.preventDefault();
    load(a.href, part.parentNode.matches("[data-sa-body]") ? part.parentNode : wrap(part));
  });
  function wrap(part) {
    var box = document.createElement("div");
    box.setAttribute("data-sa-body", "");
    part.parentNode.replaceChild(box, part);
    box.appendChild(part);
    return box;
  }
})();
