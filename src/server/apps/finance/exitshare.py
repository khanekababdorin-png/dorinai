"""T-104 part 1 (owner, 1405/10/09 (2026-12-30), D-123) — REAL exit amounts of persons are for the OWNER only.

Everyone else who sees the exits of persons (partners, the branch persons O / H, a branch manager «همه» / «فقط خودش»)
sees every exit figure of a person — a single record, a person's total, a sum of several persons — DIVIDED BY THE SHARE,
labelled «به نسبت سهم». The real amount is never put into their page (HTML, data attribute, JSON, message). DISPLAY
ONLY: no calculation changes (finance.shares.view still compares the real withdrawals; red and «برای برابر شدن» are the
same for everyone).

Untouched on purpose (owner): the forms where a permitted person records / edits an exit (they type and see the real
amount), the cash and card pages with their totals and balances, the accountant's single exits total.

THE unit, one function (`unit_for`): the weight of the same share sides «سهم خروج‌ها» uses today («هر سهم»):
  1. the letters are exactly whole sides of the branch group of `location` (Shahin: O 25, Dorin 75; Fatemi: H 15,
     Dorin 85) → the sum of those sides' weights (e.g. «خروج درین» of Shahin ÷ 75, all of Shahin ÷ 100);
  2. else every letter is a side of the group over every branch («درین»: A 1, F 2, M 3) → the sum of their weights
     (A ÷ 1, A + F + M ÷ 6);
  3. else one letter that is a side of exactly one branch group (O, H without a location) → that side's weight;
  4. else no unit → the figure is NOT shown («—»), never the real amount."""
from fractions import Fraction

LABEL = "به نسبت سهم"


def real(user) -> bool:
    """Only the owner sees real exit amounts of persons (shares, exit windows, per-person lists)."""
    return bool(getattr(user, "is_owner", False))


def _groups():
    from .models import ShareGroup
    return list(ShareGroup.objects.prefetch_related("sides"))


class Units:
    """One read of the groups for one page; `unit(letters, location)` per the rule in the module docstring."""

    def __init__(self):
        self.groups = _groups()
        self.main = next((g for g in self.groups if g.location_id is None), None)
        self.by_loc = {g.location_id: g for g in self.groups if g.location_id is not None}

    @staticmethod
    def _whole(group, letters):
        sides = list(group.sides.all())
        need = set(letters)
        used, total = set(), 0
        for s in sides:
            ls = set(s.letters)
            if ls <= need:
                used |= ls
                total += s.weight
        return total if used == need and total > 0 else None

    def unit(self, letters, location=None):
        letters = set(letters or "")
        if not letters:
            return None
        loc_id = getattr(location, "pk", location)
        g = self.by_loc.get(loc_id) if loc_id else None
        if g is not None:
            w = self._whole(g, letters)
            if w:
                return w
        if self.main is not None:
            w = self._whole(self.main, letters)
            if w:
                return w
        if len(letters) == 1:
            hits = [w for w in (self._whole(b, letters) for b in self.by_loc.values()) if w]
            if len(hits) == 1:
                return hits[0]
        return None

    def per_share(self, amount, letters, location=None):
        """Whole rial, half up (as «هر سهم»); None = no unit (shown «—»)."""
        if amount is None:
            return None
        w = self.unit(letters, location)
        return None if not w else rial(Fraction(int(amount), w))


def rial(x: Fraction) -> int:
    from .shares import _rial
    return _rial(x)


def unit_for(letters, location=None):
    return Units().unit(letters, location)
