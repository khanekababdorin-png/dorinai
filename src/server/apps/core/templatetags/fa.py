"""Template filters for correct Persian display. Numbers are wrapped in LTR-isolated spans so
signs and separators never get reordered by the bidi algorithm inside RTL text."""
from django import template
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from apps.core import jalali
from apps.core.money import format_amount

register = template.Library()


@register.filter
def fa(value):
    """Persian digits for any value."""
    return "" if value is None else jalali.to_fa_digits(value)


@register.filter
def rial(value):
    """<span class="num" dir="ltr">۱٬۲۳۴</span>, or the missing-data label for None."""
    if value is None or value == "":
        return mark_safe('<span class="missing">داده ثبت نشده</span>')
    return format_html('<span class="num" dir="ltr">{}</span>', format_amount(value))


@register.filter
def abs_rial(value):
    """T-084: like `rial` without the sign — for an amount that already stands next to its word (کسر / اضافه,
    بدهکار / طلبکار). Display only."""
    if value is None or value == "":
        return rial(value)
    return rial(abs(value))


@register.filter
def signed_rial(value):
    """T-060 (D-072): like `rial` with an explicit «+» for a surplus (a shortage already shows «−»)."""
    if value is None or value == "":
        return rial(value)
    return format_html('<span class="num" dir="ltr">{}{}</span>', "+" if value > 0 else "", format_amount(value))


@register.filter
def amount_text(value):
    """Plain formatted amount (for input values)."""
    return "" if value in (None, "") else format_amount(value)


NBSP = "\u00a0"


@register.filter
def jdate(value, arg=""):
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    # T-056 (owner): a shown date is never broken over two lines (tables, boxes) — non-breaking spaces
    return jalali.format_date(value, with_weekday=(arg == "weekday")).replace(" ", NBSP)


@register.filter
def jshort(value, arg=""):
    """T-084: «چهارشنبه ۳ دی» — the home windows' date tab (no year, like the header). «noweek» drops the weekday."""
    if not value:
        return ""
    s = jalali.format_date(value, with_weekday=(arg != "noweek")).rsplit(" ", 1)[0]
    return s.replace(" ", NBSP)


@register.filter
def jinput(value):
    return jalali.format_input(value) if value else ""


@register.filter
def jdatetime(value):
    if not value:
        return ""
    v = timezone.localtime(value)
    return f"{jalali.format_date(v.date())}، ساعت {jalali.to_fa_digits(v.strftime('%H:%M'))}"


@register.filter
def hm(value):
    return jalali.to_fa_digits(value.strftime("%H:%M")) if value else ""


@register.filter
def action_label(code):
    from apps.core.audit import ACTION_LABELS
    from apps.core.names import named_now
    return named_now(ACTION_LABELS.get(code, code))        # T-093c: «حذف مالک» with the owner's display name


@register.filter
def kg(value):
    """T-092: a kg / piece quantity — «۱۰» / «۱٫۳» (no trailing zeros); empty for None."""
    if value is None or value == "":
        return ""
    from decimal import Decimal
    s = format(Decimal(str(value)).normalize(), "f")
    return jalali.to_fa_digits(s).replace(".", "٫")


@register.filter
def days(value):
    """T-042: a day count with half days — «۲» / «۱٫۵»."""
    if value is None or value == "":
        return ""
    from apps.personnel.services import days_label
    return days_label(value)


@register.simple_tag(takes_context=True)
def owner_pencil(context, obj, title="ویرایش / حذف"):
    """T-024: a small «✎» link to the generic editor for registered models. T-042 (owner, D-051, pilot): shown to the
    owner (every record) AND to a branch manager for records of their OWN branch (record_edit.can_edit_record)."""
    from urllib.parse import quote
    from django.urls import reverse
    from django.utils.html import format_html
    request = context.get("request")
    user = getattr(request, "user", None)
    if obj is None or user is None or not getattr(user, "is_authenticated", False):
        return ""
    from apps.owner.record_edit import can_edit_record, key_for
    key = key_for(obj)
    if not key or not can_edit_record(user, obj):
        return ""
    if key == "expense" and not obj.is_void:
        from apps.personnel.payments import is_staff_payment
        if is_staff_payment(obj):              # T-107a (D-126): the one edit page of a staff payment
            return format_html('<a class="pencil" href="{}?next={}" title="{}" aria-label="{}">✎</a>',
                               reverse("branch:staff_payment", args=[obj.location.code, obj.pk]),
                               quote(request.get_full_path()), "ویرایش / ابطال پرداخت", "ویرایش / ابطال پرداخت")
    url = reverse("owner:record_edit" if user.is_owner else "record_edit", args=[key, obj.pk])
    return format_html('<a class="pencil" href="{}?next={}" title="{}" aria-label="{}">✎</a>',
                       url, request.get_full_path(), title, title)


@register.simple_tag(takes_context=True)
def staff_void(context, obj):
    """T-107a (D-126): «ابطال» of a staff payment beside its ✎, for the same people. The owner has 🗑 there and the void
    on the edit page, so nothing twice in one row."""
    from urllib.parse import quote
    from django.urls import reverse
    from django.utils.html import format_html
    request = context.get("request")
    user = getattr(request, "user", None)
    from apps.personnel.payments import is_staff_payment
    if (user is None or not user.is_authenticated or user.is_owner or obj is None
            or obj._meta.label_lower != "branch.expense" or obj.is_void or not is_staff_payment(obj)):
        return ""
    from apps.owner.record_edit import can_edit_record
    if not can_edit_record(user, obj):
        return ""
    return format_html('<a class="row-void" href="{}?next={}">ابطال</a>',
                       reverse("branch:expense_void", args=[obj.location.code, obj.pk]), quote(request.get_full_path()))


@register.simple_tag(takes_context=True)
def owner_delete(context, obj, back=""):
    """T-090 (owner, D-106): the owner's «🗑 حذف» on an expense / exit / card supplier payment (any date). Nothing for
    anyone else (the server refuses them too: owner.delete.can_delete)."""
    from urllib.parse import quote
    from django.urls import reverse
    from django.utils.html import format_html
    request = context.get("request")
    user = getattr(request, "user", None)
    from apps.owner.delete import can_delete, describe, key_for
    if request is None or not can_delete(user, obj):
        return ""
    url = reverse("owner:record_delete", args=[key_for(obj), obj.pk])
    d = describe(obj)
    label = f"حذف {d['kind']} {d['text']}"
    return format_html('<a class="del-btn" href="{}?next={}" title="{}" aria-label="{}">🗑</a>',
                       url, quote(back or request.get_full_path()), label, label)
