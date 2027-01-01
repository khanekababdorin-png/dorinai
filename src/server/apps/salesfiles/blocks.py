"""T-110 part D: the one shape of every section of «تحلیل فروش» (title, one sentence, one chart, exact figures on tap) and how its
figures are written. Display only; the calculations are in report.py and sections*.py."""
from dataclasses import dataclass, field
from decimal import Decimal

from apps.core.money import format_amount
from apps.home.charts import _million

from .analysis import _width, fmt_qty
from .plots import fa

NONE = "داده ثبت نشده"
FIRST = 10                                # long lists: the first ten, the rest on tap


@dataclass
class Row:
    label: str
    value: str = ""
    sub: str = ""
    bars: list = field(default_factory=list)      # [(css, percent)]
    lines: list = field(default_factory=list)     # [(text, value)] on tap
    url: str = ""


@dataclass
class Block:
    """kind: columns / rows / stack / ranges / squares / note / tap (inner blocks behind a tap) / lazy (own address)."""
    kind: str
    title: str = ""
    data: object = None
    rows: list = field(default_factory=list)
    key: list = field(default_factory=list)       # [(css, label)] the legend
    blocks: list = field(default_factory=list)

    @property
    def head(self):
        return self.rows[:FIRST]

    @property
    def rest(self):
        return self.rows[FIRST:]


@dataclass
class Table:
    title: str
    head: list
    rows: list


@dataclass
class Section:
    key: str
    title: str
    sentence: str = ""
    blocks: list = field(default_factory=list)
    tables: list = field(default_factory=list)
    switch: list = field(default_factory=list)    # [(key, label, active)]

    def note(self, text):
        self.blocks.append(Block("note", text))
        return self


def rial(v):
    return NONE if v is None else format_amount(v)


def mt(v):
    return NONE if v is None else f"{_million(v)} میلیون تومان"


def qty(v):
    return NONE if v is None else fmt_qty(Decimal(v).quantize(Decimal("0.01")))


def pct(part, whole):
    """«۱۲٫۵٪» of two whole figures, or «—»."""
    if not whole:
        return "—"
    v = (Decimal(part) * 1000 / Decimal(whole)).quantize(Decimal(1)) / 10
    return fa(f"{v.normalize():f}".replace(".", "٫")) + "٪"


def change(now, old):
    """«۸٪ بیشتر» / «۳٪ کمتر» / «بدون تغییر»; "" when there is nothing to compare with."""
    if not old or now is None:
        return ""
    d = Decimal(now) - Decimal(old)
    return "بدون تغییر" if d == 0 else f"{pct(abs(d), old)} {'بیشتر' if d > 0 else 'کمتر'}"


width = _width
