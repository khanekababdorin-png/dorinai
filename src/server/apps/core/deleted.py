"""T-090 (owner, D-106): records the owner deleted («حذف مالک») are VOIDED (no total counts them) AND hidden from every
list. This module is the one place lists ask «is it deleted?» — see apps.owner.delete for the action itself."""
from .models import DeletedRecord


def deleted_ids(model):
    """Subquery of the pks of `model` the owner deleted and did not restore."""
    return (DeletedRecord.objects.filter(model=model._meta.label_lower, restored_at__isnull=True)
            .values("object_id"))


def hide_deleted(qs):
    """`qs` without the records the owner deleted (a voided record of a manager's «ابطال» stays listed)."""
    return qs.exclude(pk__in=deleted_ids(qs.model))


def is_deleted(obj) -> bool:
    return DeletedRecord.objects.filter(model=obj._meta.label_lower, object_id=obj.pk,
                                        restored_at__isnull=True).exists()
