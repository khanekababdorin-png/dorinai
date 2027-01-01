"""T-110 part D (owner, D-130): how many koobideh skewers ONE sold dish takes. ONLY the number of skewers per size leaves this
module: no item, no gram, nothing of what koobideh is made of (CONFIDENTIAL); it does not even read those columns.

Counted on every level: the koobideh dishes 5 / 30 / 4 inside a dish and the old «سیخ کوبیده» rows, with the analysis in
force on that night (dishes._in_force, the one rule of the versions)."""
from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q

from .dishes import _in_force
from .models_dishes import Dish, DishRow, DishVersion, KoobidehSize

SIZE_OF_DISH = {"5": 110, "30": 150, "4": 180}
SIZE_OF_CODE = {"k110": 110, "k150": 150, "k180": 180}


class Skewers:
    def __init__(self):
        self.codes = dict(Dish.objects.values_list("pk", "code"))
        self.sizes = {pk: SIZE_OF_CODE.get(c) for pk, c in KoobidehSize.objects.values_list("pk", "code")}
        self.versions, self.rows = defaultdict(list), defaultdict(list)
        for v in DishVersion.objects.filter(superseded_at__isnull=True).only("pk", "dish_id", "effective_from", "no_stock"):
            self.versions[self.codes[v.dish_id]].append(v)
        live = DishRow.objects.filter(version__superseded_at__isnull=True).exclude(version__dish__code__in=SIZE_OF_DISH)
        self.filled = set(live.order_by().values_list("version_id", flat=True).distinct())
        for version, sub, koob, qty in (live.filter(Q(sub__isnull=False) | Q(koob__isnull=False))
                                        .values_list("version_id", "sub_id", "koob_id", "qty")):
            self.rows[version].append((sub, koob, qty))
        self._starts = sorted({v.effective_from for vs in self.versions.values() for v in vs if v.effective_from is not None})
        self._known = {}

    def of(self, code, day):
        """({size: skewers of one portion}, known) — known False = the dish, or one inside it, has no analysis."""
        key = (code, bisect_right(self._starts, day))
        if key not in self._known:
            self._known[key] = self._of(code, day, ())
        return self._known[key]

    def _of(self, code, day, path):
        if code in SIZE_OF_DISH:
            return {SIZE_OF_DISH[code]: Decimal(1)}, True
        v = _in_force(self.versions.get(code, ()), day)
        if v is None or code in path:
            return {}, False
        if v.no_stock:
            return {}, True
        out, known = defaultdict(Decimal), v.pk in self.filled
        for sub, koob, qty in self.rows.get(v.pk, ()):
            inner, ok = ({self.sizes[koob]: Decimal(1)}, True) if koob and self.sizes.get(koob) else \
                self._of(self.codes.get(sub), day, path + (code,)) if sub else ({}, False)
            if qty is None:
                known = False
                continue
            known = known and ok
            for size, n in inner.items():
                out[size] += n * Decimal(qty)
        return dict(out), known
