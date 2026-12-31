"""T-108: the data search engines read (JSON-LD in the head) follows the same content as the page: menu names and prices,
lowest–highest price, branch name, address, phone, hours, place, page names, share photo. Untouched when nothing differs."""
import copy
import json
import re

from .blocks import tel_href, toman

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def rebuild(raw: str, site) -> str:
    old = json.loads(raw)
    new = copy.deepcopy(old)
    for node in new.get("@graph", [new]):
        fn = {"Restaurant": restaurant, "Menu": menu, "BreadcrumbList": breadcrumb, "Organization": organization}.get(node.get("@type"))
        if fn:
            fn(node, site)
    if new == old:
        return raw
    # «</script>» inside a text must never end the block
    return json.dumps(new, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def price_range(site) -> str:
    prices = [v["price_rial"] for i in site.data["menu"]["items"] for v in i["variants"] if isinstance(v.get("price_rial"), int)]
    return f"{toman(min(prices))} تا {toman(max(prices))} تومان" if prices else ""


def _urls(node, site):
    if "sameAs" in node:
        links = site._links()
        node["sameAs"] = [links.get(u, u) for u in node["sameAs"]]
    share = site.fields.get("share.photo")
    if share and isinstance(node.get("image"), list):
        base = node["url"].rsplit("/", 1)[0] + "/"
        node["image"] = [base + share.value if u == base + share.orig else u for u in node["image"]]


def organization(node, site):
    _urls(node, site)


def restaurant(node, site):
    b = next((b for b in site.data["branches"]["branches"] if node.get("@id", "").endswith("#" + b["id"])), None)
    _urls(node, site)
    if b is None:
        return
    fact = site.facts.on_page(b["id"])
    node["name"] = fact(node["name"])
    node["telephone"] = tel_href(b["phone"]).removeprefix("tel:")
    node["address"]["streetAddress"] = b["address"]
    node["geo"].update(latitude=b["lat"], longitude=b["lng"])
    node["hasMap"] = f"https://www.google.com/maps/search/?api=1&query={b['lat']},{b['lng']}"
    node["priceRange"] = price_range(site) or node["priceRange"]
    times = re.findall(r"\b(\d{1,2})(?::(\d{2}))?\b", b["hours"].translate(_DIGITS))
    if len(times) == 2:
        opens, closes = (f"{int(h):02d}:{m or '00'}" for h, m in times)
        closes = "23:59" if closes == "24:00" else closes
        node["openingHours"] = f"Mo-Su {opens}-{closes}"
        for spec in node.get("openingHoursSpecification") or []:
            spec.update(opens=opens, closes=closes)
    else:                                                     # «فقط ناهار» …: no hours is better than wrong hours
        node.pop("openingHours", None)
        node.pop("openingHoursSpecification", None)


def menu(node, site):
    items = {i["id"]: i for i in site.data["menu"]["items"]}
    out = []
    for sec in site.data["menu"]["layout"]:
        rows = []
        for r in sec["rows"]:
            it = items.get(r["item"])
            if not it:
                continue
            v = next((x for x in it["variants"] if x["label"] == r["v"]), it["variants"][0])
            row = {"@type": "MenuItem", "name": r.get("name") or it["name"]}
            desc = r["desc"] if "desc" in r else it["description"]
            if desc:
                row["description"] = desc
            row["offers"] = {"@type": "Offer", "price": v["price_rial"], "priceCurrency": "IRR"}
            rows.append(row)
        s = {"@type": "MenuSection", "name": sec["title"]}
        if sec.get("subtitle"):
            s["description"] = sec["subtitle"]
        out.append({**s, "hasMenuItem": rows})
    node["hasMenuSection"] = out


def breadcrumb(node, site):
    names = {b["id"]: b["name"] for b in site.data["branches"]["branches"]}
    for row in node.get("itemListElement") or []:
        page = row.get("item", "").rsplit("/", 1)[-1].removesuffix(".html")
        if page in names:
            row["name"] = names[page]
        elif page == "vip":
            row["name"] = f"{site.value_of('nav.vip1')} {site.value_of('nav.vip2')}"
        elif f"nav.{page}" in site.fields:
            row["name"] = site.value_of(f"nav.{page}")
