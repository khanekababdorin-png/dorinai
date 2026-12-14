"""T-024 (owner rule 6): the owner edits or deletes ANY stored record field through one small pencil «✎».

ONE generic editor for a whitelist of models (REGISTRY). Owner only (views AND this module).
- Edit: every plain stored field of the record (amounts, dates, texts, flags). Keys, links to other records,
  «who/when» fields and void fields are not offered. Guards that protect other records still run
  (an expense used for a central payment cannot be moved or lowered below the used amount).
- Delete = SOFT delete, never a database delete: voidable records are voided with a reason (through the existing
  service where one exists, so linked records follow); records with «فعال» are deactivated.
- Every edit/delete writes the AuditLog with the old (before) and new (after) values.
- Computed figures (کل صندوق، کسر و اضافه، فروش، مانده‌ها) are not stored: they are changed by editing their
  inputs (the pencil next to a computed figure opens the inputs of that record).
"""
from django import forms
from django.apps import apps
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.forms.models import model_to_dict
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit

SKIP = {"id", "created_at", "created_by", "updated_at", "updated_by", "voided_at", "voided_by", "is_void",
        "void_reason", "superseded_at", "superseded_by", "password", "client_token", "origin", "created_side",
        "status", "position"}

# key -> (app label, model name)
REGISTRY = {
    "expense": ("branch", "Expense"),
    "closing": ("branch", "CashClosing"),
    "receivable": ("branch", "Receivable"),
    "receivable_payment": ("branch", "ReceivablePayment"),
    "pos_x": ("branch", "PersonAccount"),
    "central_invoice": ("central", "CentralInvoice"),
    "central_payment": ("central", "CentralPayment"),
    "central_return": ("central", "CentralReturn"),
    "exit": ("finance", "SourceExit"),
    "counterparty": ("parties", "Counterparty"),
    "party_entry": ("parties", "CounterpartyEntry"),
    "barat": ("parties", "Barat"),
    "attendance": ("personnel", "Attendance"),
    "attachment": ("files", "Attachment"),
}
# Records whose money is linked to other records are edited ONLY in the safe fields here; their amounts/dates go
# through the normal pages (closing edit = save_closing keeps «اشخاص» rows, barats and POS caps in step; a barat or
# central payment is voided and re-entered). finance-reviewer T-024.
ONLY_FIELDS = {
    "closing": ["note"],
    "central_payment": ["note"],
    "barat": ["description"],
    "expense": ["expense_date", "expense_time", "amount", "source_note"],
    "receivable": ["customer_name", "customer_phone", "note"],   # amounts: overpayment rule → void and re-enter
    "receivable_payment": [],   # description: expense page (review reset)
}
KEY_OF = {f"{a}.{m}".lower(): k for k, (a, m) in REGISTRY.items()}


def key_for(obj):
    return KEY_OF.get(obj._meta.label_lower)


def model_for(key):
    if key not in REGISTRY:
        raise LookupError(key)
    return apps.get_model(*REGISTRY[key])


def editable_fields(model):
    key = KEY_OF.get(model._meta.label_lower)
    if key in ONLY_FIELDS:
        return list(ONLY_FIELDS[key])
    out = []
    for f in model._meta.concrete_fields:
        if f.name in SKIP or not f.editable or f.primary_key or f.is_relation or f.auto_created:
            continue
        if isinstance(f, (models.FileField, models.AutoField)):
            continue
        out.append(f.name)
    return out


def form_class(model):
    return forms.modelform_factory(model, fields=editable_fields(model))


def snapshot(obj):
    if hasattr(obj, "snapshot"):
        try:
            return obj.snapshot()
        except Exception:      # a snapshot helper that needs extra context: fall back to the plain fields
            pass
    data = model_to_dict(obj)
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in data.items()
            if not hasattr(v, "read")}


def location_of(obj):
    for path in ("location", "closing.location", "receivable.location", "account.location", "source.location",
                 "employee.location"):
        cur = obj
        for part in path.split("."):
            cur = getattr(cur, part, None)
            if cur is None:
                break
        if cur is not None:
            return cur
    return None


def _require_owner(request):
    if not request.user.is_owner:
        raise PermissionDenied


@transaction.atomic
def save_edit(request, obj, form):
    """Applies the owner's edit. Raises BusinessError when a guard refuses it (nothing is saved then)."""
    _require_owner(request)
    model = type(obj)
    before = snapshot(model.objects.get(pk=obj.pk))
    old = model.objects.get(pk=obj.pk)
    new = form.save(commit=False)
    if model._meta.label_lower == "branch.expense":
        from apps.central.services import check_expense_change
        check_expense_change(old, new_amount=new.amount, new_date=new.expense_date)
        from apps.central.services import expense_used
        if new.amount != old.amount and expense_used(old.pk):
            raise BusinessError("از این هزینه برای پرداخت به مرکزی / برات استفاده شده؛ مبلغ آن را نمی‌توان با مداد عوض کرد. "
                                "ابتدا پرداخت یا برات مربوط را باطل کنید.")
    if hasattr(new, "updated_by_id"):
        new.updated_by = request.user
    if hasattr(new, "updated_at"):
        new.updated_at = timezone.now()
    try:
        new.full_clean(exclude=[f.name for f in model._meta.fields if f.name not in editable_fields(model)])
    except ValidationError as e:
        raise BusinessError("؛ ".join(e.messages))
    new.save()
    changed = {k: (before.get(k), v) for k, v in snapshot(new).items() if before.get(k) != v}
    audit.log(request, "owner.record_edit", obj=new, location=location_of(new), before=before, after=snapshot(new),
              summary=f"ویرایش مالک: {model._meta.verbose_name} #{new.pk} — "
                      f"{'، '.join(changed) if changed else 'بدون تغییر'}")
    return new


def _generic_void(request, obj, reason):
    obj.is_void, obj.voided_by, obj.voided_at, obj.void_reason = True, request.user, timezone.now(), reason
    obj.save()


@transaction.atomic
def soft_delete(request, obj, reason):
    """Soft delete: void (with reason) or deactivate. Never removes a row. Audited with the old values."""
    _require_owner(request)
    if not reason.strip():
        raise BusinessError("دلیل حذف الزامی است.")
    label = obj._meta.label_lower
    before = snapshot(obj)
    if getattr(obj, "is_void", False) or (hasattr(obj, "is_active") and not hasattr(obj, "is_void")
                                          and not obj.is_active):
        raise BusinessError("این رکورد قبلاً حذف (باطل / غیرفعال) شده است.")
    from apps.branch import services as branch_services
    from apps.central import services as central_services
    from apps.files import services as files_services
    from apps.finance import services as finance_services
    from apps.parties import services as parties_services
    services_void = {
        "branch.receivable": branch_services.void_receivable,
        "branch.receivablepayment": branch_services.void_payment,
        "central.centralpayment": central_services.void_payment,
        "central.centralreturn": central_services.void_return,
        "central.centralinvoice": central_services.void_invoice,
        "files.attachment": files_services.void_attachment,
        "finance.sourceexit": finance_services.void_exit,
        "parties.counterpartyentry": parties_services.void_entry,
        "parties.barat": parties_services.void_barat,
    }
    if label in services_void:
        services_void[label](request, obj, reason)        # the service writes its own audit entry too
    elif label == "branch.expense":
        central_services.check_expense_change(obj, voiding=True)
        _generic_void(request, obj, reason)
    elif hasattr(obj, "is_void"):
        _generic_void(request, obj, reason)
    elif hasattr(obj, "is_active"):
        obj.is_active = False
        obj.save(update_fields=["is_active"])
    elif hasattr(obj, "superseded_at"):
        obj.superseded_at = timezone.now()
        if hasattr(obj, "superseded_by_id"):
            obj.superseded_by = request.user
        obj.save()
    else:
        raise BusinessError("این نوع رکورد حذف نرم ندارد؛ مقدارهای آن را ویرایش کنید.")
    obj.refresh_from_db()
    audit.log(request, "owner.record_delete", obj=obj, location=location_of(obj), before=before,
              after=snapshot(obj), summary=f"حذف (نرم) توسط مالک: {obj._meta.verbose_name} #{obj.pk}. دلیل: {reason}")
    return obj
