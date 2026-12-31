"""T-108: the parts of a page that assets/js/app.js fills from the data (data-render="…"), written into the HTML with the
SAME markup, so nobody (search engines, a browser without JavaScript) sees old names or prices. A change of the markup in
app.js must be made here too — apps/website/tests_t108.py compares both with the source pages."""
from .places import esc

_SVG = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">')
ICON_PIN = _SVG + '<path d="M12 21s7-5.6 7-11a7 7 0 1 0-14 0c0 5.4 7 11 7 11z"></path><circle cx="12" cy="10" r="2.5"></circle></svg>'
ICON_CLOCK = _SVG + '<circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path></svg>'
ICON_PHONE = _SVG + ('<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 '
                     '2-2z"></path></svg>')
LOGO_GMAPS = ('<svg class="rlogo" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path fill="#EA4335" '
              'd="M12 1.5a7.5 7.5 0 0 0-7.5 7.5c0 1.9.7 3.6 1.8 4.9L12 6.5z"></path><path fill="#FBBC04" d="M4.5 9a7.5 7.5 0 0 0 '
              '1.8 4.9L12 6.5z"></path><path fill="#4285F4" d="M12 1.5V6.5l5.7 7.4A7.5 7.5 0 0 0 19.5 9 7.5 7.5 0 0 0 12 1.5z">'
              '</path><path fill="#34A853" d="M6.3 13.9 12 22.5l5.7-8.6L12 6.5z"></path><circle cx="12" cy="9" r="2.7" '
              'fill="#fff"></circle></svg>')
LOGO_NESHAN = '<img class="rlogo" src="assets/img/logo-neshan.png" width="28" height="28" alt="" aria-hidden="true">'
INSTA = ('<svg width="56" height="56" viewBox="0 0 24 24" aria-hidden="true"><defs><radialGradient id="igg" cx="30%" cy="107%" '
         'r="140%"><stop offset="0" stop-color="#FFD76A"></stop><stop offset=".22" stop-color="#FD9A3C"></stop><stop offset=".45" '
         'stop-color="#F0383E"></stop><stop offset=".68" stop-color="#C32AA3"></stop><stop offset="1" stop-color="#5B4FE0"></stop>'
         '</radialGradient></defs><rect width="24" height="24" rx="6.2" fill="url(#igg)"></rect><rect x="5" y="5" width="14" '
         'height="14" rx="4.2" fill="none" stroke="#fff" stroke-width="1.6"></rect><circle cx="12" cy="12" r="3.3" fill="none" '
         'stroke="#fff" stroke-width="1.6"></circle><circle cx="16.1" cy="7.9" r="1" fill="#fff"></circle></svg>')
_FA = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def toman(rial: int) -> str:
    return f"{(rial + 5) // 10:,}".translate(_FA)


def tel_href(phone) -> str:
    p = str(phone or "").replace(" ", "").replace("-", "")
    return "tel:" + ("+98" + p[1:] if p.isdigit() and p.startswith("0") else p)


def gmaps_href(b) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={js_number(b['lat'])}%2C{js_number(b['lng'])}"


def js_number(x) -> str:
    return str(int(x)) if float(x).is_integer() else repr(float(x))


class Blocks:
    """edit=True (owner's preview only): every text and photo carries the key of its field."""

    def __init__(self, data, words, edit=False):
        self.d, self.w, self.edit = data, words, edit
        self.items = {i["id"]: i for i in data["menu"]["items"]}

    def t(self, key, text):
        return f'<dorin-e data-edit="{esc(key)}">{esc(text)}</dorin-e>' if self.edit else esc(text)

    def word(self, k):
        return self.t(f"word.{k}", self.w[k])

    def photo(self, key):
        return f' data-photo="{esc(key)}"' if self.edit else ""

    def render(self, name, attrs="") -> str:
        fn = {"popular": self.popular, "menu": self.menu, "menu-jump": self.menu_jump, "dish-gallery": self.gallery,
              "branches": self.branches, "foot-branches": self.foot_branches, "foot-social": self.foot_social,
              "packs": self.packs, "pack-common": self.pack_common}.get(name)
        return None if fn is None else fn()

    def popular(self):
        out = ""
        for p in self.d["menu"].get("popular") or []:
            it, key = self.items.get(p["item"]), f"pop.{p.get('key', p['item'])}"
            if not it:
                continue
            src = p.get("image") or it.get("image")
            pic = (f'<img src="{esc(src)}" alt="{esc(p.get("imageAlt") or p["name"])}" loading="lazy" decoding="async"'
                   f'{self.photo(key + ".photo")}>' if src else '<i class="lat-tile" aria-hidden="true"></i>')
            out += (f'<a class="hm-dish" href="menu.html"><div class="hm-frame"><div class="rf-rim"></div><div class="rf-in">{pic}'
                    f'</div></div><h3>{self.t(key + ".name", p["name"])}</h3><span class="hm-dglow"></span></a>')
        return out

    def menu(self):
        out = ""
        for sec in self.d["menu"]["layout"]:
            s, rows = f"sec.{sec['id']}", ""
            for r in sec["rows"]:
                it = self.items.get(r["item"])
                if not it:
                    continue
                v = next((x for x in it["variants"] if x["label"] == r["v"]), it["variants"][0])
                row = f"row.{sec['id']}.{r['item']}.{r['v']}"
                desc, desc_key = (r["desc"], row + ".desc") if "desc" in r else (it["description"], f"dish.{it['id']}.description")
                name_key = row + ".name" if r.get("name") else f"dish.{it['id']}.name"
                small = f"<small>{self.t(desc_key, desc)}</small>" if desc else ""
                rows += (f'<li><span class="mn">{self.t(name_key, r.get("name") or it["name"])}{small}</span><i class="dots" '
                         f'aria-hidden="true"></i><b class="mp">{self.t(price_key(it["id"], v["label"]), toman(v["price_rial"]))}</b></li>')
            sub = (self.t(s + ".subtitle", sec["subtitle"]) + "؛ ") if sec.get("subtitle") else ""
            i = esc(sec["id"])
            out += (f'<section class="mp-sec mp-{i}" aria-labelledby="mp-{i}"><h2 class="mp-title" id="mp-{i}">'
                    f'{self.t(s + ".title", sec["title"])}</h2><p class="mp-sub">{sub}{self.word("menu_prices")}</p>'
                    f'<div class="mp-rule" aria-hidden="true"><i></i><b></b><i></i></div><ul class="mp-list">{rows}</ul></section>')
        return out

    def menu_jump(self):
        return "".join(f'<a href="#mp-{esc(s["id"])}">{self.t("sec." + s["id"] + ".title", s["title"])}</a>'
                       for s in self.d["menu"]["layout"]) + f'<a href="#gal-h">{self.word("menu_photos")}</a>'

    def gallery(self):
        return "".join(
            f'<figure class="dg"><div class="dg-media arch"><img class="media" src="{esc(i["image"])}" '
            f'alt="{esc(i.get("imageAlt") or i["name"])}" loading="lazy" decoding="async"{self.photo("dish." + i["id"] + ".image")}>'
            f'</div><figcaption>{self.t("dish." + i["id"] + ".caption", i.get("caption") or i["name"])}</figcaption></figure>'
            for i in self.d["menu"]["items"] if i.get("image"))

    def branches(self):
        out = ""
        for b in self.d["branches"]["branches"]:
            k, page, tel = f"branch.{b['id']}", esc(b["id"]) + ".html", esc(tel_href(b["phone"]))
            blank = 'target="_blank" rel="noopener"'
            routes = (f'<a class="btn btn-ghost btn-route" data-b="{esc(b["id"])}" href="{esc(gmaps_href(b))}" {blank}>{LOGO_GMAPS}'
                      f'<span>{self.word("gmaps")}</span></a>')
            if b.get("neshanUrl"):
                routes += (f'<a class="btn btn-ghost btn-route" data-b="{esc(b["id"])}" href="{esc(b["neshanUrl"])}" {blank}>'
                           f'{LOGO_NESHAN}<span>{self.word("neshan")}</span></a>')
            out += (f'<article class="br"><h3><a href="{page}">{self.t(k + ".name", b["name"])}</a></h3>'
                    f'<div class="br-row">{ICON_PIN}<span>{self.t(k + ".address", b["address"])}</span></div>'
                    f'<div class="br-row">{ICON_CLOCK}<span>{self.word("daily")} {self.t(k + ".hours", b["hours"])}</span></div>'
                    f'<div class="br-row">{ICON_PHONE}<a class="tel" href="{tel}"><bdi dir="ltr">'
                    f'{self.t(k + ".phoneDisplay", b["phoneDisplay"])}</bdi></a></div>'
                    f'<div class="br-actions"><a class="btn btn-primary" href="{tel}">{self.word("call")}</a>{routes}'
                    f'<a class="btn btn-ghost br-page" href="{page}">{self.word("branch_page")}</a></div></article>')
        return out

    def foot_branches(self):
        return "".join(f'<li><span class="tn"><a href="{esc(b["id"])}.html">{self.t("branch." + b["id"] + ".name", b["name"])}</a></span>'
                       f'<a class="tel" href="{esc(tel_href(b["phone"]))}"><bdi dir="ltr">'
                       f'{self.t("branch." + b["id"] + ".phoneDisplay", b["phoneDisplay"])}</bdi></a></li>'
                       for b in self.d["branches"]["branches"])

    def foot_social(self):
        s = self.d["site"]
        if not s.get("instagram"):
            return ""
        return (f'<a class="ig" href="{esc(s["instagramUrl"])}" target="_blank" rel="noopener" aria-label="{esc(self.w["insta_name"])}">'
                f'{INSTA}<bdi dir="ltr">{self.t("site.instagram", s["instagram"])}</bdi></a>')

    def packs(self):
        out = ""
        for p in self.d["packs"]["packs"]:
            k = f"pack.{p['id']}"
            if p.get("image"):
                media = (f'<div class="vp-media "><img class="media" src="{esc(p["image"])}" alt="{esc(p.get("imageAlt") or p["name"])}" '
                         f'loading="lazy" decoding="async"{self.photo(k + ".image")}></div>')
            else:
                media = '<div class="vp-media lat-tile " aria-hidden="true"><i></i></div>'
            if isinstance(p.get("price_rial"), int):
                price = f'<span class="price">{self.t(k + ".price", toman(p["price_rial"]))}<small>{self.word("toman")}</small></span>'
            else:
                price = f'<span class="price tbd">{self.word("ask_price")}</span>'
            out += (f'<article class="vp">{media}<div class="vp-body"><h3>{self.t(k + ".name", p["name"])}</h3><ul class="vp-list">'
                    + "".join(f"<li>{self.t(k + '.contents', c)}</li>" for c in p["contents"])
                    + f'</ul><div class="vp-price">{price}</div></div></article>')
        return out

    def pack_common(self):
        return "".join(f'<li>{self.t("pack.common", c)}</li>' for c in self.d["packs"]["common"])


def price_key(dish, label) -> str:
    return f"dish.{dish}.price.{label}"
