"""T-024 (owner rule 6): the owner edits or deletes ANY stored record field through one small pencil «✎».

ONE generic editor for a whitelist of models (REGISTRY). Owner only (views AND this module).
- Edit: every plain stored field of the record (amounts, dates, texts, flags). Keys, links to other records,
  «who/when» fields and void fields are not offered. Guards that protect other records still run
  (an expense used for a PARTIAL central payment cannot be moved or lowered below the used amount; T-101: the
  payments that follow an expense — central.services.expense_links — change with it, both ways).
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
from apps.core import audit, jalali
from apps.core.names import exit_labels, named

SKIP = {"id", "created_at", "created_by", "updated_at", "updated_by", "voided_at", "voided_by", "is_void",
        "void_reason", "superseded_at", "superseded_by", "password", "client_token", "origin", "created_side",
        "status", "position", "computed_amount", "lines_json",      # T-092: an item invoice's computed amount
        "no_charge",                                                # T-095: «بدون هزینه» only through the item form (owner)

        "auto_expense", "staff_split"}   # T-043: link markers (a payment↔expense pair, a split staff payment)

# key -> (app label, model name)
REGISTRY = {
    "expense": ("branch", "Expense"),
    "closing": ("branch", "CashClosing"),
    "closing_value": ("branch", "CashClosingValue"),
    "person_line": ("branch", "CashClosingPersonLine"),
    "receivable": ("branch", "Receivable"),
    "receivable_payment": ("branch", "ReceivablePayment"),
    "pos_x": ("branch", "PersonAccount"),
    "central_invoice": ("central", "CentralInvoice"),
    "central_payment": ("central", "CentralPayment"),
    "central_return": ("central", "CentralReturn"),
    "exit": ("finance", "SourceExit"),
    "real_balance": ("finance", "SourceRealBalance"),
    "counterparty": ("parties", "Counterparty"),
    "party_entry": ("parties", "CounterpartyEntry"),
    "barat": ("parties", "Barat"),
    "employee": ("personnel", "Employee"),
    "attendance": ("personnel", "Attendance"),
    "attachment": ("files", "Attachment"),
}
# T-024 decision (2): the owner edits ALL stored fields. Linked records are kept in step AFTER the save (_after_edit):
# a cash report's covered flags and automatic barats are recomputed (refresh_day), a barat and its central payment
# keep the same amount/date. Former guards (e.g. an expense used for a central payment) only WARN for the owner.
ONLY_FIELDS = {}
# T-101 B3 (D-119): fields that change only through their one normal path, never as a plain ✎ field. An employee's
# «فعال» / end of work = personnel.services.deactivate_employee / resign_employee / reactivate_employee (they close or
# open the employment period; a bare is_active=False kept the period open and the following months paid).
SKIP_FOR = {"employee": {"is_active", "deactivated_on", "deactivation_reason"}}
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
    skip = SKIP | SKIP_FOR.get(key, set())
    for f in model._meta.concrete_fields:
        if f.name in skip or not f.editable or f.primary_key or f.is_relation or f.auto_created:
            continue
        if isinstance(f, (models.FileField, models.AutoField)):
            continue
        out.append(f.name)
    return out


# T-057 (owner): a half day is never typed — the old monthly counts (Attendance) are chosen from a list in 0.5 steps
_HALF_STEPS = [(f"{n / 2:.1f}", jalali.to_fa_digits(f"{n // 2}" if n % 2 == 0 else f"{n // 2}٫5")) for n in range(0, 63)]
WIDGETS = {"attendance": {"off_days": forms.Select(choices=_HALF_STEPS, attrs={"data-no-choice": ""}),
                          "leave_days": forms.Select(choices=_HALF_STEPS, attrs={"data-no-choice": ""})}}


def form_class(model):
    cls = forms.modelform_factory(model, fields=editable_fields(model), widgets=WIDGETS.get(key_for_model(model)))
    if model._meta.label_lower == "finance.sourceexit":        # T-093c: the letters with today's display names
        cls.base_fields["title"].choices = list(exit_labels().items())
    return cls


def lock_fields(user, obj, form):
    """T-074 (owner, D-093): fields a non-owner sees read only in the ✎ editor (a posted value is ignored; save_edit
    refuses a change anyway): the monthly salary of a person (personnel.services.can_change_salary)."""
    if key_for(obj) == "employee" and "monthly_salary" in form.fields:
        from apps.personnel.services import can_change_salary
        if not can_change_salary(user, obj):
            form.fields["monthly_salary"].disabled = True
        else:                     # T-106 (D-124): one short line beside the field
            from apps.personnel.services import salary_change_hint
            form.fields["monthly_salary"].help_text = salary_change_hint(obj)


def key_for_model(model):
    return KEY_OF.get(model._meta.label_lower)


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


# T-042 (owner, D-051, pilot): a branch manager may use the same editor for these records of their OWN branch.
# Not offered to managers: counterparties / their entries / barats / POS accounts (owner-only accounts, D-025 / D-048),
# central payments (double-use guards live on their own pages: payment_edit / void, finance-reviewer T-042), a central
# invoice recorded by the CENTRAL side and a return recorded by the owner. A manager's edit of the branch's own central
# invoice sends it back to «در انتظار تأیید» of central (two-sided confirmation, T-012) — save_edit.
MANAGER_KEYS = {"expense", "closing", "closing_value", "person_line", "receivable", "receivable_payment",
                "central_invoice", "central_return", "exit", "real_balance", "employee", "attendance", "attachment"}


def record_date(obj):
    """The business date of a record (for the edit-window / future-date rule), or None."""
    for path in ("expense_date", "business_date", "paid_on", "invoice_date", "return_date", "exit_date", "day",
                 "payment_date", "opened_on", "closing.business_date", "receivable.opened_on"):
        cur = obj
        for part in path.split("."):
            cur = getattr(cur, part, None)
            if cur is None:
                break
        if cur is not None and hasattr(cur, "year"):
            return cur
    return None


def can_edit_record(user, obj) -> bool:
    """THE ONE permission of the generic ✎ editor: the owner — everything registered; a branch manager — MANAGER_KEYS
    records of their own branch on a day they may edit (branch.services.can_edit_day: pilot = any past day, future =
    owner only). The central manager: never (it keeps its own invoice pages)."""
    if getattr(user, "is_owner", False):
        return True
    if not (getattr(user, "is_branch_manager", False) or getattr(user, "is_partner", False)):   # T-059: partner too
        return False
    key = key_for(obj)
    if key not in MANAGER_KEYS:
        return False
    if key == "central_invoice" and obj.created_side != "branch":
        return False
    if key == "central_return" and getattr(obj.created_by, "is_owner", False):
        return False
    if key == "exit":                    # T-074 (D-093): only an exit this user may see one by one
        from apps.finance.services import can_see_exit
        if not can_see_exit(user, obj.title):
            return False
    loc = location_of(obj)
    # T-059: a manager's / partner's ✎ only in a BRANCH they manage (never the central kitchen: the central manager
    # has no ✎ either)
    if loc is None or not user.can_write_location(loc) or not user.manages_branch(loc):
        return False
    day = record_date(obj)
    if day is not None:
        from apps.branch.services import can_edit_day
        return can_edit_day(user, loc, day)
    return True


def _require_owner(request, obj=None):
    if request.user.is_owner:
        return
    if obj is None or not can_edit_record(request.user, obj):
        raise PermissionDenied


def _check_new_values(request, obj):
    """T-042: a manager's edit may not move a record to a future day or out of their editable days (D-050)."""
    if request.user.is_owner:
        return
    if not can_edit_record(request.user, obj):
        raise BusinessError(named("این تغییر تاریخ را به روزی می‌برد که برای شما مجاز نیست (تاریخ آینده فقط برای مالک)."))


def _who(request):
    return "مالک" if request.user.is_owner else "مدیر شعبه"


def _check_stored_doc(request, old):
    """T-102 part 5: `old` = the STORED CentralPayment or Barat. Its STORED payment's STORED expense must not be an old
    mismatched document (central.services.doc_mismatch); otherwise BusinessError, nothing saved."""
    from apps.branch.models import Expense
    from apps.central.models import CentralPayment
    from apps.central.services import doc_mismatch, mismatch_message
    pay_id = old.pk if isinstance(old, CentralPayment) else old.central_payment_id
    if not pay_id:
        return
    exp_id = CentralPayment.objects.filter(pk=pay_id).values_list("expense_id", flat=True).first()
    if not exp_id:
        return
    expense = Expense.objects.get(pk=exp_id)
    if doc_mismatch(expense):
        raise BusinessError(mismatch_message(request.user))


def proposal_only(user, obj) -> bool:
    """T-104 part 3: a non-owner's ✎ on a CONFIRMED central invoice becomes a proposal (only CentralInvoiceChange.FIELDS)."""
    from apps.central.models import CentralInvoice
    return (obj._meta.label_lower == "central.centralinvoice" and not getattr(user, "is_owner", False)
            and obj.status == CentralInvoice.Status.CONFIRMED)


def proposal_dropped(old, new) -> list:
    """T-104 part 3: the labels of the fields changed in `new` that a proposal cannot carry (they stay as they are)."""
    from apps.central.models import CentralInvoiceChange
    out = []
    for f in editable_fields(type(old)):
        if f in CentralInvoiceChange.FIELDS:
            continue
        if getattr(new, f) != getattr(old, f):
            out.append(str(type(old)._meta.get_field(f).verbose_name))
    return out


def proposal_fields_note(user, obj) -> str:
    """T-104 part 3: the note shown on the ✎ page BEFORE saving (empty when every field may change)."""
    if not proposal_only(user, obj):
        return ""
    from apps.central.models import CentralInvoiceChange
    names = "، ".join(CentralInvoiceChange.LABELS[f] for f in CentralInvoiceChange.FIELDS)
    return (f"این فاکتور تأیید شده است: فقط {names} به‌صورت پیشنهاد اصلاح ثبت می‌شود و تا تأیید طرف مقابل همان "
            "مبلغ قبلی حساب می‌شود. تغییر بقیه‌ی خانه‌ها انجام نمی‌شود.")


@transaction.atomic
def save_edit(request, obj, form):
    """Applies the owner's edit. Raises BusinessError when a guard refuses it (nothing is saved then)."""
    model = type(obj)
    old = model.objects.get(pk=obj.pk)
    _require_owner(request, old)          # the STORED record (the form already changed `obj` in memory)
    before = snapshot(old)
    from apps.parties.models import Barat
    if (isinstance(old, Barat) and old.origin == Barat.Origin.CLOSING) or             (model._meta.label_lower == "central.centralpayment" and
             Barat.objects.filter(central_payment_id=old.pk, origin=Barat.Origin.CLOSING).exists()):
        raise BusinessError("این تسویه‌ی مرکزی خودکار از گزارش صندوق ساخته شده است؛ آن را از ردیف «اشخاص» همان گزارش "
                            "(✎ کنار ردیف) تغییر دهید تا دو بار حساب نشود.")
    if model._meta.label_lower in ("central.centralpayment", "parties.barat"):
        # T-102 part 5 (D-119 reverse direction): the card expense follows the payment / barat (sync_auto_expense), so
        # ANY save — also only the note — of an old mismatched document is refused until the owner picked the right
        # figure on the expense page (resolve_doc). Read from the STORED rows, before form.save.
        _check_stored_doc(request, old)
    if model._meta.label_lower == "branch.expense" and old.staff_split:      # T-107a: two rows = one payment
        raise BusinessError("این پرداخت دو بخش دارد؛ آن را در صفحه‌ی خودش (پرداخت کارمند) اصلاح کنید.")
    new = form.save(commit=False)
    salary_wanted = None
    if model._meta.label_lower == "personnel.employee":       # T-074 (D-093): salary change = owner only
        from apps.personnel.services import check_salary_change
        check_salary_change(request.user, old, new.monthly_salary)
        # T-106 (D-124): the salary is never written here as a plain field — set_salary (history row from the 1st of
        # this month + the copy) runs after the save, in the same transaction
        salary_wanted, new.monthly_salary = (new.monthly_salary,), old.monthly_salary
    if model._meta.label_lower == "finance.sourceexit":        # T-074 (D-093): exit access per user
        from apps.finance.services import check_exit_write
        check_exit_write(request.user, old.title)
        check_exit_write(request.user, new.title)
    if model._meta.label_lower == "parties.counterpartyentry":
        from apps.parties.services import GOODS_MSG, is_goods_entry
        if old.soft:                      # T-107b (D-127): one amount = the whole debt of that moment
            raise BusinessError("تسویه نرم اصلاح نمی‌شود؛ در صورت نیاز آن را باطل کنید.")
        if not request.user.is_owner and (old.is_writeoff or new.is_writeoff):      # never a way around its limit
            raise BusinessError(named("حذف اختلاف فقط با داشبورد مالک عوض می‌شود."))
        if is_goods_entry(old):           # T-093a: goods and debt change only together, on the purchase page
            raise BusinessError(GOODS_MSG)
        from apps.warehouse.bought import refuse_made
        refuse_made(old)                  # T-110 (D-130): with its branch invoice only
        # T-088 (finance-reviewer WARN): «مرجوعی بار» is never made from / turned into another kind here (a payment
        # would keep its source); it is changed only with its own form on «خرید مرکزی» (central accounts only)
        if (old.kind == "supplier_return") != (new.kind == "supplier_return") or (new.kind == "supplier_return"):
            raise BusinessError("«مرجوعی بار» فقط در «خرید مرکزی» با فرم خودش اصلاح می‌شود و نوع رویداد عوض نمی‌شود.")
    if (model._meta.label_lower == "central.centralreturn" and old.unit_price is not None        # T-107b (D-127)
            and (old.stock_qty, old.stock_item_id) != (new.stock_qty, new.stock_item_id)):
        raise BusinessError("مبلغ این برگشت از مقدار و قیمت حساب شده است؛ کالا یا مقدار را در صفحه‌ی خودش "
                            "(برگشت کالا به مرکزی) اصلاح کنید تا مبلغ هم درست شود.")
    if model._meta.label_lower == "central.centralinvoice":
        from apps.central.services import check_item_record_edit
        check_item_record_edit(old, new, request.user)      # T-092: after «شروع رسمی» an item invoice's amount never changes here
        from apps.central.models import CentralInvoice, CentralInvoiceChange
        if not request.user.is_owner and old.status == CentralInvoice.Status.CONFIRMED:
            # T-101 B4 (D-084, D-119): the same as the invoice page — a PROPOSAL; the confirmed figures keep counting
            # until the other side approves (was: sent back to «pending», out of the branch's debt)
            from apps.central.services import propose_change
            # T-104 part 3 (owner): a changed field that cannot be part of the proposal is NOT changed — and the person
            # is told which (the message after saving; before, an «only these fields» note on the ✎ page)
            dropped = proposal_dropped(old, new)
            ch = propose_change(request, old, {f: getattr(new, f) for f in CentralInvoiceChange.FIELDS})
            old.t101_proposal = ch
            old.t104_dropped = dropped
            return old
    if model._meta.label_lower == "branch.expense":
        from apps.central.services import check_expense_change
        # KEPT blocking (T-024, finance-reviewer): an expense used for a central payment / barat
        check_expense_change(old, new_amount=new.amount, new_date=new.expense_date, user=request.user)
        # T-101 B1 / B2 (D-119): the same result as the expense page — person, kind, salary month (and so the branch's
        # debt to central for central staff, read live); the saved link holds by the employee id
        from apps.personnel.services import link_expense
        month = (new.salary_jyear, new.salary_jmonth) if new.salary_jyear and new.salary_jmonth else None
        link_expense(new, month, stored=old)        # also runs check_central_staff_link (T-049)
    if hasattr(new, "updated_by_id"):
        new.updated_by = request.user
    if hasattr(new, "updated_at"):
        new.updated_at = timezone.now()
    try:
        new.full_clean(exclude=[f.name for f in model._meta.fields if f.name not in editable_fields(model)])
    except ValidationError as e:
        raise BusinessError("؛ ".join(e.messages))
    from django.db import IntegrityError
    try:
        with transaction.atomic():
            new.save()
    except IntegrityError:
        raise BusinessError("این تغییر با یک رکورد فعال دیگر تکراری می‌شود (مثلاً همان روز و شیفت)؛ "
                            "اول آن رکورد را حذف کنید.")
    _check_new_values(request, new)
    if salary_wanted is not None:
        from apps.personnel.services import salary_change_hint, set_salary
        row = set_salary(request, employee=new, amount=salary_wanted[0])
        if row is not None:
            new.salary_note = salary_change_hint(new) if row.from_month is not None else "حقوق از شروع کار حساب می‌شود."
    if model._meta.label_lower == "central.centralinvoice" and not request.user.is_owner:
        # T-042 (finance-reviewer): a branch manager's change goes back to central for confirmation (as save_invoice)
        from apps.central.models import CentralInvoice
        type(new).objects.filter(pk=new.pk).update(status=CentralInvoice.Status.PENDING, review_note="")
        new.refresh_from_db()
    if model._meta.label_lower == "central.centralinvoice" and request.user.is_owner:
        # T-101 B5 (D-119): an owner edit ends an open proposal on every path (as _apply_invoice does), so approving
        # it later can never overwrite the owner's figure
        from apps.central.services import _close_open_change
        _close_open_change(request, new, "مالک فاکتور را مستقیم اصلاح کرد")
    _after_edit(request, old, new)
    if model._meta.label_lower == "branch.expense":
        from apps.central.services import sync_auto_payment
        sync_auto_payment(request, new, old_amount=old.amount)   # T-029 / T-101: the payments that follow it
    elif model._meta.label_lower in ("central.centralpayment", "parties.barat"):
        # T-101 (D-119): the card expense (and the barat / payment) follow; then the same double-use cap as creating
        # a payment (T-043; rolls the whole edit back)
        from apps.central.models import CentralPayment
        from apps.central.services import check_payment_caps, sync_auto_expense
        pay = CentralPayment.objects.filter(pk=new.pk if model is CentralPayment else new.central_payment_id).first()
        if pay is not None:
            sync_auto_expense(request, pay, old_amount=old.amount)
            pay.refresh_from_db()
            check_payment_caps(pay)
    changed = {k: (before.get(k), v) for k, v in snapshot(new).items() if before.get(k) != v}
    audit.log(request, "owner.record_edit", obj=new, location=location_of(new), before=before, after=snapshot(new),
              summary=f"ویرایش {_who(request)}: {model._meta.verbose_name} #{new.pk} — "
                      f"{'، '.join(changed) if changed else 'بدون تغییر'}")
    return new


def _after_edit(request, old, new):
    """Keeps linked records in step after an owner edit (T-024)."""
    from apps.branch import services as bs
    label = new._meta.label_lower
    if label == "branch.cashclosing":
        bs.refresh_day(request, old.location, old.business_date)
        bs.refresh_day(request, new.location, new.business_date)
        _check_uncounted(old.location, {old.business_date, new.business_date})
    elif label in ("branch.cashclosingvalue", "branch.cashclosingpersonline"):
        bs.refresh_day(request, old.closing.location, old.closing.business_date)
        bs.refresh_day(request, new.closing.location, new.closing.business_date)
        if label == "branch.cashclosingpersonline":
            _check_person_amounts({old.closing_id, new.closing_id})
    elif label in ("branch.receivable", "branch.receivablepayment"):
        # T-054 (finance-reviewer W1): a receivable / its payment is part of its report's figures -> shortage alert
        from apps.branch.models import CashClosing
        for c in CashClosing.objects.filter(pk__in={o.closing_id for o in (old, new) if o.closing_id}):
            bs.refresh_shortage_alert(c.location, c.business_date)
    elif label == "parties.barat" and new.central_payment_id:
        cp = type(new.central_payment).objects.get(pk=new.central_payment_id)
        before = snapshot(cp)
        type(cp).objects.filter(pk=cp.pk).update(amount=new.amount, paid_on=new.barat_date)
        cp.refresh_from_db()
        audit.log(request, "owner.record_edit", obj=cp, location=location_of(cp), before=before, after=snapshot(cp),
                  summary=f"هم‌گام با تسویه مرکزی {new.number}: پرداخت مرکزی #{cp.pk}")
    elif label == "personnel.employee":   # T-047: the first employment period follows hire date / half (pay uses it)
        first = new.periods.order_by("start_date").first()
        if first is not None and new.hire_date and (first.start_date, first.start_half) != (new.hire_date, new.hire_half):
            before = first.snapshot()
            first.start_date, first.start_half = new.hire_date, new.hire_half
            first.save(update_fields=["start_date", "start_half"])
            audit.log(request, "owner.record_edit", obj=first, location=new.location, before=before,
                      after=first.snapshot(), summary=f"هم‌گام با شروع به کار «{new.full_name}»: دوره‌ی اول کار")
    elif label == "central.centralpayment":
        if new.closing_id:          # T-043: the report's automatic settlement follows the changed manual payment
            bs.refresh_day(request, new.closing.location, new.closing.business_date)
        from apps.parties.models import Barat
        b = Barat.objects.filter(central_payment=new).first()
        if b is not None:
            before = snapshot(b)
            Barat.objects.filter(pk=b.pk).update(amount=new.amount, barat_date=new.paid_on)
            b.refresh_from_db()
            audit.log(request, "owner.record_edit", obj=b, location=location_of(b), before=before, after=snapshot(b),
                      summary=f"هم‌گام با پرداخت مرکزی #{new.pk}: تسویه مرکزی {b.number}")


def _check_uncounted(location, days):
    """KEPT blocking (finance-reviewer T-024): an owner edit may not make a report with hand-made central payments
    uncounted (deleted / inside «کل شیفت»). save_edit is atomic: raising rolls the edit back."""
    from apps.branch import services as bs
    from apps.branch.models import CashClosing
    for d in days:
        bs.check_no_manual_payments([c for c in CashClosing.objects.filter(location=location, business_date=d)
                                     if not c.counted], "این تغییر")


def _check_person_amounts(closing_ids):
    """KEPT blocking: a «پوز X» row may not go below what central payments already used from it."""
    from apps.branch.models import CashClosing
    from apps.central.services import check_closing_person_amounts
    for c in CashClosing.objects.filter(pk__in=closing_ids):
        check_closing_person_amounts(c)


def _generic_void(request, obj, reason):
    obj.is_void, obj.voided_by, obj.voided_at, obj.void_reason = True, request.user, timezone.now(), reason
    obj.save()


@transaction.atomic
def soft_delete(request, obj, reason):
    """Soft delete: void (with reason) or deactivate. Never removes a row. Audited with the old values."""
    _require_owner(request, obj)
    if request.user.is_owner:
        # T-090 (owner, D-106): the owner's delete of an expense / exit / card supplier payment is «حذف مالک» on every
        # path (also this ✎ page): gone from every list and total, linked records with it, restorable
        from .delete import deletable, delete_record
        if deletable(obj):
            delete_record(request, obj)
            obj.refresh_from_db()
            return obj
    reason = reason.strip() or f"بدون توضیح ({_who(request)})"        # T-024: never blocked for a missing reason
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
    from apps.personnel.payments import is_staff_payment, void_payment
    services_void = {
        "branch.receivable": branch_services.void_receivable,
        "branch.receivablepayment": branch_services.void_payment,
        "central.centralpayment": central_services.void_direct,
        "central.centralreturn": central_services.void_return,
        "central.centralinvoice": central_services.void_invoice,
        "files.attachment": files_services.void_attachment,
        "finance.sourceexit": finance_services.void_exit,
        "parties.counterpartyentry": parties_services.void_entry,
        "parties.barat": parties_services.void_barat,
    }
    if label == "personnel.employee":
        # T-101 B3 (D-119): the one normal way — the last day (default today) ends the employment period, with reason
        from apps.personnel.services import deactivate_employee
        day = getattr(request, "t101_day", None) or timezone.localdate()
        deactivate_employee(request, employee=obj, day=day, reason=reason)
    elif label == "branch.cashclosing":
        branch_services.void_closing(request, obj, reason)
    elif label in services_void:
        services_void[label](request, obj, reason)        # the service writes its own audit entry too
    elif label == "branch.expense" and is_staff_payment(obj):       # T-107a: ONE payment (both rows of a split one)
        void_payment(request, obj, reason)
    elif label == "branch.expense":
        central_services.check_expense_change(obj, voiding=True, user=request.user)
        _generic_void(request, obj, reason)
        central_services.sync_auto_payment(request, obj)    # T-029 / T-101: its followers are voided too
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
        if label == "branch.cashclosingpersonline":
            branch_services.refresh_day(request, obj.closing.location, obj.closing.business_date)
            _check_person_amounts({obj.closing_id})
    else:
        raise BusinessError("این نوع رکورد حذف نرم ندارد؛ مقدارهای آن را ویرایش کنید.")
    obj.refresh_from_db()
    audit.log(request, "owner.record_delete", obj=obj, location=location_of(obj), before=before,
              after=snapshot(obj), summary=f"حذف (نرم) توسط {_who(request)}: {obj._meta.verbose_name} #{obj.pk}. دلیل: {reason}")
    return obj
