from django import template

from apps.branch import services

register = template.Library()


@register.filter
def editable(day, request):
    """True when the signed-in user may create/edit/void records of this date in the current branch."""
    loc = getattr(request, "location", None)
    return bool(loc and day and services.can_edit_day(request.user, loc, day))


@register.filter
def over_short_label(value):
    """کسر و اضافه: positive = اضافه, negative = کسری, zero = برابر."""
    if value is None:
        return ""
    return "اضافه" if value > 0 else ("کسری" if value < 0 else "برابر")
