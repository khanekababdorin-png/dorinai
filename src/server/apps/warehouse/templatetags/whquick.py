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
