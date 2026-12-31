"""T-107d part 3 (owner, D-129): «جمع پرداختی هر هزینه در ماه» — for the owner and the partners, READ ONLY.

One title in one Jalali month: the total of its recorded expenses, per branch and together, with the payments behind it.
* only branch.Expense rows (each payment is one row, counted once); a voided one is never counted
* title = what the card page shows for the expense: its «شرح», else its category, else «بدون شرح»; the search also finds a title
  by its category
* titles that only look alike stay apart — each its own total, one under the other — and are never merged
Nothing is stored: every figure is the sum of the listed payments, read when the page opens."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from apps.core.suggest import normalize

from .models import Expense

ALIKE = 0.75           # similarity (0..1) of two titles shown under each other
NO_TITLE = "بدون شرح"


@dataclass
class Title:
    text: str
    rows: list = field(default_factory=list)                 # [Expense], newest first
    exact: bool = False

    @property
    def total(self):
        return sum(e.amount for e in self.rows)

    @property
    def branches(self):
        """[(Location, total)] in the order of the branches."""
        out = {}
        for e in self.rows:
            out.setdefault(e.location_id, [e.location, 0])[1] += e.amount
        return sorted(((loc, n) for loc, n in out.values()), key=lambda x: (x[0].sort_order, x[0].pk))


def title_of(e) -> str:
    return " ".join((e.description or e.category or "").split()) or NO_TITLE


def _like(q, title):
    words = [normalize(title.text)] + sorted({normalize(e.category) for e in title.rows if e.category})
    return any(q in w or SequenceMatcher(None, q, w).ratio() >= ALIKE for w in words)


def month_titles(first, last, query="") -> list:
    """[Title] of the days first..last: with a `query` the same title first, then the ones like it; else the largest first."""
    found = {}
    for e in (Expense.objects.filter(is_void=False, expense_date__range=(first, last))
              .select_related("location", "payment_source").order_by("-expense_date", "-expense_time", "-pk")):
        t = title_of(e)
        found.setdefault(t, Title(t)).rows.append(e)
    q = normalize(query)
    out = list(found.values())
    if q:
        out = [t for t in out if _like(q, t)]
        for t in out:
            t.exact = normalize(t.text) == q
    return sorted(out, key=lambda t: (not t.exact, -t.total, t.text))
