"""Small shared database helpers (T-016: one place instead of copies in branch/finance/central/parties)."""
from django.db.models import Sum

from .models import Location


def lock_location(location):
    """Locks the branch row for the rest of the transaction: serialises every write that spends one branch's money
    (sources, central payments, barats), so two saves cannot use the same money twice."""
    Location.objects.select_for_update().filter(pk=location.pk).first()


def sum_amount(qs, field="amount") -> int:
    """Σ field of a queryset; 0 when empty."""
    return qs.aggregate(s=Sum(field))["s"] or 0
