"""T-108: one registry of everything the owner can edit on the public site.

A Field is one value of the site; build.Site makes the whole list from the current source and the saved content, so a new
text or photo with a mark in the source is editable without any change here. Where a value is saved (`store`):
    ("data", section, id, field[, label])   the copies of menu / packs / branches / site (as before T-108)
    ("texts" | "images", [keys])            the old position keys (slots.py), with the original beside the value
    ("edits", key)                          everything new: {"orig": …, "value": …}
"""
import re
from dataclasses import dataclass, field

from apps.core.jalali import to_ascii_digits
from apps.core.money import format_amount, parse_amount

from .places import LinksChanged, brackets, to_html

ALL = "all"             # texts that stand on every page
GROUP_LABELS = {ALL: "همه‌ی صفحه‌ها", "menu-data": "منو", "packs-data": "پک‌های VIP", "contact": "شعبه‌ها و تماس"}

NAV, FOOT, BAR, WORDS, FORM, BUTTONS = ("منوی بالای سایت", "پایین صفحه", "نوار پایین گوشی", "کلمه‌های ثابت کنار شعبه‌ها و قیمت‌ها",
                                        "پیام‌های فرم نظر", "دکمه‌های تکراری")
LOGOS = "نشان و نام سایت"
# key -> (section, label) for the values that stand on many pages. A new key without a line here gets a plain label.
SHARED = {
    "logo.main.alt": (LOGOS, "توضیح نشان دُرین (برای گوگل و نابینایان)"),
    "logo.name.alt": (LOGOS, "توضیح نام دُرین (برای گوگل و نابینایان)"),
    "nav.index": (NAV, "نام صفحه‌ی اصلی"), "nav.menu": (NAV, "نام صفحه‌ی منو"), "nav.vip1": (NAV, "نام صفحه‌ی پک‌ها، کلمه‌ی اول"),
    "nav.vip2": (NAV, "نام صفحه‌ی پک‌ها، کلمه‌ی دوم"), "nav.branches": (NAV, "نام صفحه‌ی شعب"),
    "nav.order": (NAV, "نام صفحه‌ی ثبت سفارش"), "nav.rice": (NAV, "نام صفحه‌ی مواد اولیه"),
    "nav.about": (NAV, "نام صفحه‌ی درباره ما"), "nav.reviews": (NAV, "نام صفحه‌ی نظرات"), "nav.staff": (NAV, "ورود کارکنان"),
    "foot.copy": (FOOT, "سطر آخر پایین صفحه"), "foot.english": (FOOT, "نام انگلیسی، فقط صفحه‌ی اصلی"),
    "bar.back": (BAR, "دکمه‌ی بازگشت"), "bar.call": (BAR, "دکمه‌ی سفارش تلفنی"),
    "link.menu": (BUTTONS, "دکمه‌ی منو"), "link.branches": (BUTTONS, "دکمه‌ی شعب"), "link.call": (BUTTONS, "دکمه‌ی تماس با شعب"),
    "branchpage.order": (BUTTONS, "دکمه‌ی نحوه‌ی سفارش در صفحه‌ی شعبه"), "branchpage.all": (BUTTONS, "دکمه‌ی همه‌ی شعب در صفحه‌ی شعبه"),
    "word.daily": (WORDS, "پیش از ساعت کار"), "word.call": (WORDS, "دکمه‌ی تماس"), "word.gmaps": (WORDS, "دکمه‌ی گوگل‌مپ"),
    "word.neshan": (WORDS, "دکمه‌ی نشان"), "word.branch_page": (WORDS, "دکمه‌ی صفحه‌ی شعبه"),
    "word.menu_prices": (WORDS, "زیر عنوان بخش‌های منو"), "word.menu_photos": (WORDS, "دکمه‌ی عکس غذاها در منو"),
    "word.toman": (WORDS, "واحد پول کنار قیمت پک"), "word.ask_price": (WORDS, "وقتی پک قیمت ندارد"),
    "word.insta_name": (WORDS, "نام پیوند اینستاگرام (برای نابینایان)"),
    "word.send": (FORM, "دکمه‌ی فرستادن"), "word.sending": (FORM, "هنگام فرستادن"), "word.sent": (FORM, "پس از ثبت پیام"),
    "word.err_name": (FORM, "نام خیلی بلند"), "word.err_phone": (FORM, "شماره‌ی اشتباه"), "word.err_empty": (FORM, "پیام خالی"),
    "word.err_short": (FORM, "پیام کوتاه"), "word.err_long": (FORM, "پیام خیلی بلند"), "word.fail": (FORM, "فرستاده نشد"),
    "word.fail_server": (FORM, "علت: سرور"), "word.fail_net": (FORM, "علت: اینترنت"),
    "word.fail_again": (FORM, "راهنمای تلاش دوباره"), "word.fail_code": (FORM, "کلمه‌ی «کد»"),
}
# better words than the tag gives, for a few places
OWN_LABELS = {"index.hero.title": "شعار سایت", "index.hero.brand": "سطر زیر شعار", "vip.packs.eyebrow": "سطر کوچک بالای عنوان",
              "vip.call.eyebrow": "سطر کوچک بالای عنوان"}
TAG_LABELS = {"h1": "عنوان اصلی", "h2": "عنوان", "h3": "عنوان", "p": "متن", "a": "دکمه یا پیوند", "button": "دکمه",
              "label": "نام کادر", "legend": "عنوان", "option": "گزینه", "div": "سطر کوتاه", "span": "نوشته", "bdi": "نوشته",
              "mark": "متن", "": "نمونه‌ی داخل کادر"}


@dataclass
class Field:
    key: str
    kind: str                     # text | price | lines | photo | choice | url | geo | phone
    group: str                    # page id, ALL, "menu-data", "packs-data" or "contact"
    section: str
    label: str
    orig: object                  # the value in the current source
    default: object               # the value when the owner has not changed it (follows branch facts and dish names)
    value: object
    store: tuple
    changed: bool = False
    optional: bool = False        # may be empty; the page leaves no gap
    help: str = ""
    inner: str = ""               # source markup, for texts with links or line breaks
    options: list = field(default_factory=list)          # [(value, label)] of a choice
    alt_key: str = ""             # photo -> its description
    show_key: str = ""            # video poster -> «video or photo»
    ratio: str = ""               # css aspect-ratio of the place of a photo
    fit: str = "cover"            # contain for logos: nothing is cut
    page: str = ""                # a page where it can be seen
    limit: int = 2000
    group_label: str = ""         # name of a group without a fixed name (a branch page)

    @property
    def where(self) -> str:
        from .source import PAGE_LABELS
        group = GROUP_LABELS.get(self.group) or PAGE_LABELS.get(self.group) or self.group_label or self.group
        return " ← ".join(x for x in (group, self.section, self.label) if x)

    @property
    def shown(self) -> str:
        return show(self, self.value)

    @property
    def related(self) -> str:
        """Fields of one thing (a dish, a pack, a branch, a photo) share this name."""
        p = self.key.split(".")
        return ".".join(p[:2]) if p[0] in ("dish", "pack", "branch", "pop", "sec", "video") and len(p) > 2 else ""


def show(f: Field, value) -> str:
    """A value in plain words, for lists and the change summary."""
    if value is None or value == "" or value == []:
        return "خالی"
    if f.kind == "price":
        return f"{format_amount(value)} ریال" if isinstance(value, int) else str(value)
    if f.kind == "lines":
        return "، ".join(value)
    if f.kind == "choice":
        return dict(f.options).get(value, str(value))
    if f.kind == "photo":
        return "عکس شما" if str(value).startswith("assets/img/u/") else "عکس اصلی سایت"
    return str(value)


def clean(f: Field, raw):
    """The typed value of a field, checked. Raises ValueError with a Persian sentence. None = back to the original."""
    if f.kind == "lines":
        rows = raw if isinstance(raw, list) else str(raw or "").splitlines()
        return [r.strip()[:200] for r in rows if r.strip()] or None
    raw = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u2028\u2029]", "", str(raw if raw is not None else "").replace("\r\n", "\n")).strip()
    if f.kind == "price":
        return parse_amount(raw, allow_zero=False)
    if not raw:
        return "" if f.optional else None
    if f.kind == "choice":
        if raw not in dict(f.options):
            raise ValueError("این گزینه در فهرست نیست.")
        return raw
    if f.kind == "phone":
        if not re.fullmatch(r"0\d{9,10}", re.sub(r"\D", "", to_ascii_digits(raw))):
            raise ValueError("شماره تلفن را کامل و با صفر اول بنویسید.")
        return raw[:30]
    if f.kind == "url":
        hosts = {"neshan": ("nshn.ir", "neshan.org"), "instagram": ("instagram.com",)}[f.help]
        m = re.fullmatch(r"https://([a-z0-9.\-]+)(/[^\s\"'<>\\]*)?", raw)
        if not m or not any(m.group(1) == h or m.group(1).endswith("." + h) for h in hosts):
            raise ValueError(f"نشانی باید با https:// شروع شود و از {hosts[0]} باشد.")
        return raw[:300]
    if f.kind == "geo":
        return clean_geo(raw)
    if len(raw) > f.limit:
        raise ValueError(f"متن خیلی بلند است (حداکثر {f.limit} نویسه).")
    if f.inner:
        try:
            to_html(f.inner, raw, lambda k: "")
        except LinksChanged:
            words = " ".join(f"[{w}]" for w in brackets(f.default))
            raise ValueError(f"کلمه‌های داخل [ ] پیوند هستند و باید همگی، به همین ترتیب، بمانند: {words}") from None
    return raw


def clean_geo(raw: str) -> str:
    """«35.71, 51.36» or a Google Maps link that contains the place."""
    s = to_ascii_digits(raw).replace("%2C", ",").replace("،", ",")
    m = (re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", s) or re.search(r"[@=/](-?\d+\.\d+),\s*(-?\d+\.\d+)", s)
         or re.fullmatch(r"\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*", s))
    if not m or not (24 < float(m.group(1)) < 40 and 44 < float(m.group(2)) < 64):
        raise ValueError("مختصات پیدا نشد. در گوگل‌مپ روی محل شعبه نگه دارید و دو عدد بالای صفحه را این‌جا بگذارید؛ مثل 35.7000, 51.4000")
    return f"{float(m.group(1))!r}, {float(m.group(2))!r}"


def long_text(f: Field, value) -> str:
    """A soft warning when a text is much longer than the original."""
    if f.kind != "text" or not f.default or not isinstance(value, str):
        return ""
    a, b = len(str(f.default)), len(value)
    if b > a * 1.6 and b > a + 12:
        return "این متن خیلی بلندتر از متن اصلی است. روی گوشی ببینید که خوب جا شده باشد."
    return ""
