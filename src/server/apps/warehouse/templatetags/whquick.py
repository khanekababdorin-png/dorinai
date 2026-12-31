"""T-095 part E: {% quickdef %} — the small «+ تعریف جدید» window, rendered only for a user who may define an item."""
from django import template
from django.urls import reverse

register = template.Library()


@register.inclusion_tag("warehouse/_quickdef.html", takes_context=True)
def quickdef(context):
    from apps.warehouse import quick
    request = context.get("request")
    user = getattr(request, "user", None)
    if user is None or not quick.can_define(user):
        return {"show": False}
    return {"show": True, "url": reverse("warehouse:quick_item"), "groups": quick.define_groups(user),
            "csrf_token": context.get("csrf_token")}


def _loc(context):
    return getattr(context.get("request"), "location", None)


@register.inclusion_tag("parties/_quickparty.html", takes_context=True)
def quickparty(context):
    """T-107b part 9: the window for a new counterparty — the owner only (the same right as before). On a branch page with
    its side, on a central page always a central account."""
    user = getattr(context.get("request"), "user", None)
    if not getattr(user, "is_owner", False):
        return {"show": False}
    loc = _loc(context)
    return {"show": True, "sides": loc is not None, "csrf_token": context.get("csrf_token"),
            "url": reverse("parties:quick_party", args=[loc.code]) if loc is not None else reverse("office:quick_party")}


@register.inclusion_tag("personnel/_quickperson.html", takes_context=True)
def quickperson(context):
    """T-107b part 9: the window for a new employee — whoever may record one in this branch already."""
    user, loc = getattr(context.get("request"), "user", None), _loc(context)
    if user is None or loc is None or not user.can_write_location(loc):
        return {"show": False}
    return {"show": True, "url": reverse("personnel:quick", args=[loc.code]), "csrf_token": context.get("csrf_token")}
