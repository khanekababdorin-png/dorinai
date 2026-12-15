"""T-028 (owner-approved source change, 1405/09/24 (2026-12-15)), Shahin only:

* «سایر موارد» is hidden: deactivated (with its cash-closing row, if any). NOT deleted — every earlier expense and
  report keeps it and is still counted (closing_fields_for shows a deactivated source's row on the reports that hold it).
* «منبع نقدی» (kind cash) exists, is active and has its active cash-closing row «مجموع دریافتی نقدی» (role cash).

Data-safe and idempotent: only flags, kinds and links are set; a missing source or row is ADDED; no amount, record or
history is changed or removed. On a database where this is already true (e.g. after 0007/0008) nothing changes.
Every real change is written to the audit log (actor empty = migration). Backward: no-op (nothing to undo safely).
Other branches are not touched (Fatemi «انتقال تنخواه» stays a cash-report row).
"""
from django.db import migrations
from django.db.models import Max

SHAHIN = "shahin"
CASH_NAME = "منبع نقدی"
OTHER_NAME = "سایر موارد"


def _log(AuditLog, loc, action, obj_type, obj_id, summary, before=None, after=None):
    AuditLog.objects.create(action=action, object_type=obj_type, object_id=str(obj_id), location=loc,
                            summary=summary[:300], before=before, after=after)


def forward(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    PaymentSource = apps.get_model("branch", "PaymentSource")
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    AuditLog = apps.get_model("core", "AuditLog")
    loc = Location.objects.filter(code=SHAHIN).first()
    if loc is None:
        return
    tag = "T-028 (مهاجرت داده، تأیید مالک)"

    # 1) «سایر موارد»: deactivate (keep its history)
    for src in PaymentSource.objects.filter(location=loc).filter(code="other") | \
            PaymentSource.objects.filter(location=loc, name=OTHER_NAME):
        if src.is_active:
            src.is_active = False
            src.save(update_fields=["is_active"])
            _log(AuditLog, loc, "source.deactivate", "PaymentSource", src.pk,
                 f"غیرفعال‌سازی منبع «{src.name}» شاهین (سوابق حفظ شد). {tag}",
                 before={"is_active": True}, after={"is_active": False})
        for f in CashFieldDef.objects.filter(source=src, is_active=True):
            f.is_active = False
            f.save(update_fields=["is_active"])
            _log(AuditLog, loc, "cash_field.deactivate", "CashFieldDef", f.pk,
                 f"پنهان شدن ردیف «{f.label}» از گزارش صندوق شاهین (سوابق حفظ شد). {tag}",
                 before={"is_active": True}, after={"is_active": False})

    # 2) «منبع نقدی»: exists, kind cash, active
    cash = (PaymentSource.objects.filter(location=loc, kind="cash").order_by("-is_active", "sort_order", "id").first()
            or PaymentSource.objects.filter(location=loc, code="cash").first()
            or PaymentSource.objects.filter(location=loc, name=CASH_NAME).first())
    if cash is None:
        code = "cash" if not PaymentSource.objects.filter(location=loc, code="cash").exists() else "cash_t028"
        sort = (PaymentSource.objects.filter(location=loc).aggregate(m=Max("sort_order"))["m"] or 0) + 1
        cash = PaymentSource.objects.create(location=loc, code=code, name=CASH_NAME, kind="cash", sort_order=sort,
                                            is_active=True, exit_titles=loc.exit_titles or "")
        _log(AuditLog, loc, "source.create", "PaymentSource", cash.pk, f"افزودن منبع «{CASH_NAME}» به شاهین. {tag}",
             after={"code": cash.code, "name": cash.name, "kind": "cash", "is_active": True})
    elif not cash.is_active or cash.kind != "cash":
        before = {"is_active": cash.is_active, "kind": cash.kind}
        cash.is_active, cash.kind = True, "cash"
        cash.save(update_fields=["is_active", "kind"])
        _log(AuditLog, loc, "source.activate", "PaymentSource", cash.pk, f"فعال‌سازی منبع «{cash.name}» شاهین. {tag}",
             before=before, after={"is_active": True, "kind": "cash"})

    # 3) its cash-closing row (role cash), active. A source-less «cash_received» row is linked only when it holds NO
    #    stored amount (linking a row with history would move past amounts into the cash card afterwards).
    CashClosingValue = apps.get_model("branch", "CashClosingValue")
    field = CashFieldDef.objects.filter(location=loc, source=cash).first()
    if field is None:
        orphan = CashFieldDef.objects.filter(location=loc, code="cash_received", source__isnull=True).first()
        if orphan is not None and not CashClosingValue.objects.filter(field=orphan).exists():
            field = orphan
    if field is None:
        last = CashFieldDef.objects.filter(location=loc, source__isnull=False).aggregate(m=Max("sort_order"))["m"]
        pos = (last or 0) + 1
        for f in CashFieldDef.objects.filter(location=loc, sort_order__gte=pos).order_by("-sort_order"):
            f.sort_order += 1
            f.save(update_fields=["sort_order"])
        code = "cash_received" if not CashFieldDef.objects.filter(location=loc, code="cash_received").exists() \
            else f"f_{cash.code}"
        field = CashFieldDef.objects.create(location=loc, code=code, label="مجموع دریافتی نقدی", sort_order=pos,
                                            kind="manual", role="cash", source=cash, is_active=True)
        _log(AuditLog, loc, "cash_field.create", "CashFieldDef", field.pk,
             f"افزودن ردیف «{field.label}» به گزارش صندوق شاهین. {tag}",
             after={"code": field.code, "source": cash.pk, "is_active": True, "role": "cash"})
    elif field.source_id != cash.pk or not field.is_active or field.kind != "manual" or field.role != "cash":
        before = {"source": field.source_id, "is_active": field.is_active, "kind": field.kind, "role": field.role}
        field.source, field.is_active, field.kind, field.role = cash, True, "manual", "cash"
        field.save(update_fields=["source", "is_active", "kind", "role"])
        _log(AuditLog, loc, "cash_field.activate", "CashFieldDef", field.pk,
             f"فعال شدن ردیف «{field.label}» (منبع نقدی) در گزارش صندوق شاهین. {tag}",
             before=before, after={"source": cash.pk, "is_active": True, "kind": "manual", "role": "cash"})


class Migration(migrations.Migration):
    dependencies = [
        ("branch", "0020_closing_void_covered_override"),
        ("core", "0005_fatemi_central_exit"),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
