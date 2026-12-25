"""T-093c part B: display names in templates (builtins of every template). Rules: apps.core.names."""
from django import template

from apps.core import names

register = template.Library()


@register.simple_tag
def person_word(role):
    return names.role_name(role)


@register.filter
def named(text):
    """An app text handed to the template (a label, a choice) — never user data."""
    return names.named_now(text)


@register.filter
def letter_name(code):
    return names.letter_name(code)


@register.filter
def letter_names(codes):
    """«AFM» -> «A، F، M» with today's names."""
    return "، ".join(names.letter_name(c) for c in codes or "")


@register.filter
def audit_text(text):
    return names.audit_text(text)
