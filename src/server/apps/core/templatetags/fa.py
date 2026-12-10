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
def amount_text(value):
    """Plain formatted amount (for input values)."""
    return "" if value in (None, "") else format_amount(value)


@register.filter
def jdate(value, arg=""):
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    return jalali.format_date(value, with_weekday=(arg == "weekday"))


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
    return ACTION_LABELS.get(code, code)
