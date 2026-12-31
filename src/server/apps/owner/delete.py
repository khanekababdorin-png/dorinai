"""T-090 (owner, D-106) — «حذف مالک»: the owner removes a wrong expense, exit or card supplier payment COMPLETELY.

OWNER ONLY (every view and every function here refuses anyone else). What happens:
- the chosen record and every record that goes with it are VOIDED in one transaction (never a database delete):
    expense            + the central payments made from it or with it («پرداخت به مرکزی», auto or not) + the barats of
                         those (a «پرداخت به تأمین‌کننده‌ی مرکزی» = expense + barat + central payment) + the other row of
                         a split staff payment (staff_split: one payment of «تسویه حقوق» + «مساعده»)
    exit               alone (a «خروج مرکزی» leaves the branch ↔ central balance by itself: it is read from the exit)
    supplier payment   alone (CounterpartyEntry payment from a card: the supplier ledger reads it)
    supplier return    alone (T-093b, D-112: «مرجوعی بار» on a central account: the debt goes back up; with an item, the
                       goods are in central's stock again)
    count / waste      alone (T-093b: central's stock only, no money)
    goods exit         alone (T-100: a partner's goods — back in that place's stock and out of the person's exits)
  No total counts a voided record, so the card / cash balances of that day and the following days, the branch ↔
  central balance, the supplier ledger and the person's salary account all follow on read. Real balances typed by
  people are never touched (D-105: the following days are calculated from them).
- one apps.core.models.DeletedRecord row per record (same `batch`) hides them from every list (core.deleted);
- AuditLog «owner.delete» per record with the full before / after (who, when, what) — owner only (audit page).
Restore («برگشت») un-voids exactly the records of one batch (owner only, AuditLog «owner.restore»).
Replaces the T-037 hard delete of expenses (D-047 / D-051: rows were erased; managers could delete).
"""
import uuid

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.models import DeletedRecord
from apps.core.money import format_amount

DELETE_REASON = "حذف توسط مالک"
# record_edit keys (same URLs as the ✎ editor) -> model label
KINDS = {"expense": "branch.expense", "exit": "finance.sourceexit", "party_entry": "parties.counterpartyentry",
         "central_invoice": "central.centralinvoice",      # T-092: ITEM invoices only (deletable)
         "stock_count": "warehouse.stockcount", "stock_waste": "warehouse.stockwaste",      # T-093b (D-112): no money
         "goods_exit": "finance.goodsexit",
         "branch_invoice": "warehouse.branchinvoice"}      # T-110 (D-130): with the money it made;       # T-100: a partner's goods (stock back on read; no money anywhere)
STOCK = ("warehouse.stockcount", "warehouse.stockwaste")
KIND_LABELS = {"branch.expense": "هزینه", "finance.sourceexit": "خروج", "parties.counterpartyentry": "پرداخت به تأمین‌کننده",
               "central.centralpayment": "پرداخت به مرکزی", "parties.barat": "تسویه مرکزی",
               "central.centralinvoice": "فاکتور کالا", "finance.goodsexit": "خروج کالا",
               "warehouse.branchinvoice": "فاکتور خرید شعبه"}


def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


def deletable(obj) -> bool:
    """A live expense / exit / card supplier payment (a payment entry with a source)."""
    label = obj._meta.label_lower
    if label not in KINDS.values() or obj.is_void:
        return False
    if label == "parties.counterpartyentry":
        if obj.kind == "invoice" and _is_goods(obj):
            # T-093a (owner): a goods purchase — its rows have no state of their own, so voiding its ONE entry removes
            # the goods and the debt together; restore brings both back
            return True
        if obj.kind == "invoice" and _made_by(obj) is not None:       # T-110: with its branch invoice
            return True
        if obj.kind == "supplier_return":
            return obj.account.is_central         # T-093b: its debt and (with an item) its goods come back together
        return obj.kind == "payment" and obj.payment_source_id is not None
    if label == "central.centralinvoice":
        # T-092 (owner, D-108): an ITEM invoice — its lines belong to it (no state of their own), so voiding it removes
        # the lines and the debt together; restore brings both back. Other invoices keep their own «ابطال».
        return obj.is_items
    return True


def _is_goods(entry) -> bool:
    from apps.warehouse.purchases import is_goods
    return is_goods(entry)


def _made_by(rec):
    from apps.warehouse.bought import made_by
    return made_by(rec)


def can_delete(user, obj) -> bool:
    """THE ONE rule of «حذف مالک»: the owner, any date, any branch; nobody else (also not during the pilot)."""
    return bool(obj is not None and getattr(user, "is_owner", False) and deletable(obj))


def model_for(key):
    """The model behind a «حذف مالک» address (the stock records have no ✎ editor, so they are not in its registry)."""
    from django.apps import apps
    return apps.get_model(KINDS[key])


def key_for(obj) -> str:
    label = obj._meta.label_lower
    return next((k for k, v in KINDS.items() if v == label), "")


def linked(obj) -> list:
    """The live records that go with `obj` (see the module docstring). Read only."""
    label = obj._meta.label_lower
    if label == "warehouse.branchinvoice":         # T-110 (D-130): the money it made goes with it; linked money never
        from apps.warehouse.bought import money_of
        rec = money_of(obj) if obj.made else None
        return [rec, *(x for x in linked(rec) if x != obj)] if rec is not None else []
    if label == "parties.counterpartyentry":
        inv = _made_by(obj)
        return [inv] if inv is not None else []
    if label != "branch.expense":
        return []
    from apps.branch.models import Expense
    from apps.branch.services import expense_delete_preview
    inv = _made_by(obj)
    out = [inv] if inv is not None else []
    expenses = [obj]
    if obj.staff_split:
        expenses += list(Expense.objects.filter(staff_split=obj.staff_split, location=obj.location_id, is_void=False)
                         .exclude(pk=obj.pk))
        out += expenses[1:]
    for e in expenses:
        pv = expense_delete_preview(e)
        out += [p for p in pv["payments"] if not p.is_void] + [b for b in pv["barats"] if not b.is_void]
    return out


def day_of(obj):
    for f in ("expense_date", "exit_date", "entry_date", "paid_on", "barat_date", "invoice_date", "day"):
        if hasattr(obj, f):
            return getattr(obj, f)
    return None


def text_of(obj) -> str:
    label = obj._meta.label_lower
    if label == "branch.expense":
        from apps.personnel.services import staff_payment_title
        return staff_payment_title(obj) or obj.description
    if label == "finance.sourceexit":
        return obj.get_title_display() + (f" — {obj.note}" if obj.note else "")
    if label == "parties.counterpartyentry":
        return obj.counterparty.name + (f" — {obj.description}" if obj.description else "")
    if label == "parties.barat":
        return f"{obj.number} — {obj.account.counterparty.name}"
    if label == "central.centralinvoice":
        return obj.description
    if label == "warehouse.branchinvoice":
        return obj.supplier + (f" — شماره {obj.number}" if obj.number else "")
    return getattr(obj, "note", "") or ""


def source_of(obj):
    s = getattr(obj, "payment_source", None) or getattr(obj, "source", None)
    return s.card_label if s is not None else ""


def describe(obj) -> dict:
    """What the confirm page and the restore list show: kind, date, amount, description, branch, card."""
    from .record_edit import location_of
    loc = location_of(obj)
    kind = KIND_LABELS.get(obj._meta.label_lower, "")
    if obj._meta.label_lower in STOCK:            # T-093b: an amount of goods, never money
        from apps.warehouse.stock import describe as stock_describe
        return {"obj": obj, "amount": None, "location": loc, "source": "", **stock_describe(obj)}
    if obj._meta.label_lower == "finance.goodsexit":          # T-100: the value may be missing («بدون قیمت»)
        from apps.core.names import letter_name
        return {"obj": obj, "kind": kind, "day": obj.exit_date, "amount": obj.value,
                "amount_text": f"{format_amount(obj.value)} ریال" if obj.value is not None else "بدون قیمت",
                "text": f"{letter_name(obj.title)} — {obj.item.name} {obj.qty.normalize():f}", "location": loc,
                "source": ""}
    if obj._meta.label_lower == "parties.counterpartyentry" and obj.kind == "invoice":
        kind = "خرید کالا" if _is_goods(obj) else "فاکتور خرید"
    elif obj._meta.label_lower == "parties.counterpartyentry" and obj.kind == "supplier_return":
        kind = "مرجوعی بار"
    return {"obj": obj, "kind": kind, "day": day_of(obj), "amount": obj.amount,
            "amount_text": f"{format_amount(obj.amount)} ریال",
            "text": text_of(obj), "location": loc, "source": source_of(obj)}


def _summary(obj) -> str:
    d = describe(obj)
    return (f"{d['kind']} — {jalali.format_input(d['day'])} — {d['amount_text']} — {d['text']}")[:300]


@transaction.atomic
def delete_record(request, obj) -> str:
    """Owner only. Voids `obj` and everything linked to it, hides them from every list. Returns the batch id."""
    from .record_edit import location_of, snapshot
    _require_owner(request.user)
    loc = location_of(obj)
    if loc is not None:            # the branch FIRST, then the row: the order every other writer uses (no deadlock)
        lock_location(loc)
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not deletable(obj):
        raise BusinessError("این رکورد قبلاً حذف یا باطل شده است.")
    items = [obj] + linked(obj)
    batch, now = uuid.uuid4().hex, timezone.now()
    for it in items:
        before = snapshot(it)
        it.is_void, it.voided_by, it.voided_at, it.void_reason = True, request.user, now, DELETE_REASON
        it.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
        DeletedRecord.objects.create(batch=batch, model=it._meta.label_lower, object_id=it.pk, main=it is obj,
                                     summary=_summary(it), location=location_of(it), deleted_by=request.user)
        audit.log(request, "owner.delete", obj=it, location=location_of(it), before=before, after=snapshot(it),
                  summary=("حذف مالک: " if it is obj else f"حذف همراه با {describe(obj)['kind']}: ")
                          + _summary(it))
        if it._meta.label_lower == "central.centralinvoice":        # T-092: an open edit proposal ends with it
            from apps.central.services import _close_open_change
            _close_open_change(request, it, "فاکتور توسط مالک حذف شد")
        if it._meta.label_lower == "parties.counterpartyentry" and _is_goods(it):   # T-101: an open request too
            from apps.warehouse.purchases import close_stale_drafts
            close_stale_drafts(request, it.goods)
    return batch


def batches(limit=200):
    """The owner's deletes, newest first: one row per chosen record (DeletedRecord.main) + how many went with it."""
    from django.db.models import Count
    mains = list(DeletedRecord.objects.filter(main=True).select_related("location", "deleted_by", "restored_by")[:limit])
    counts = dict(DeletedRecord.objects.filter(batch__in=[m.batch for m in mains]).values("batch")
                  .annotate(n=Count("id")).values_list("batch", "n"))
    for m in mains:
        m.extra = counts.get(m.batch, 1) - 1
    return mains


@transaction.atomic
def restore(request, batch: str) -> int:
    """Owner only. Un-voids exactly the records of `batch` (the double-use cap of central payments runs again)."""
    from django.apps import apps
    from .record_edit import location_of, snapshot
    _require_owner(request.user)
    rows = list(DeletedRecord.objects.select_for_update().filter(batch=batch, restored_at__isnull=True))
    if not rows:
        raise BusinessError("این مورد پیدا نشد یا قبلاً برگشت داده شده است.")
    restored = []
    for r in rows:
        model = apps.get_model(r.model)
        loc = location_of(model.objects.get(pk=r.object_id))
        if loc is not None:
            lock_location(loc)                   # T-110: the branch first, then the record (the order of every writer)
        obj = model.objects.select_for_update().get(pk=r.object_id)
        if not obj.is_void:
            continue
        if r.model in STOCK:
            from apps.warehouse.stock import check_restore
            check_restore(obj)                    # two live counts of one item and day are never possible
        if r.model == "warehouse.branchinvoice":
            from apps.warehouse.bought import check_restore
            check_restore(obj)                    # T-110: the same paper recorded again meanwhile = refused
        before = snapshot(obj)
        obj.is_void, obj.voided_by, obj.voided_at, obj.void_reason = False, None, None, ""
        obj.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
        restored.append(obj)
        audit.log(request, "owner.restore", obj=obj, location=loc, before=before, after=snapshot(obj),
                  summary="برگشت حذف مالک: " + r.summary)
    if any(o._meta.label_lower == "finance.goodsexit" for o in restored):
        from apps.finance.goods import fill_unpriced        # T-101: a restored exit «بدون قیمت» takes a valid price
        fill_unpriced(request)
    from apps.central.services import check_payment_caps
    for obj in restored:
        if obj._meta.label_lower == "central.centralpayment":
            check_payment_caps(obj)          # blocking (D-040: double-use guards stay); rolls the whole restore back
    DeletedRecord.objects.filter(pk__in=[r.pk for r in rows]).update(restored_by=request.user, restored_at=timezone.now())
    return len(restored)
