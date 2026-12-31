"""T-110 part C: «بررسی شد» and «سؤال دارم» on the existing pages. Managers get nothing from these tags."""
from django import template

from .. import checks, questions

register = template.Library()


def _user(context):
    u = getattr(context.get("request"), "user", None)
    return u if u is not None and u.is_authenticated else None


@register.inclusion_tag("accountant/_mark.html", takes_context=True)
def check_mark(context, loc, day, kind):
    """The mark of one branch, day and section: the accountant marks, owner and partners read, nobody else."""
    u = _user(context)
    if u is None or loc is None or not checks.sees_marks(u):
        return {"show": False}
    return {"show": True, "mark": checks.mark_of(loc, day, kind), "loc": loc, "day": day, "kind": kind,
            "may": u.is_accountant, "ask": u.is_accountant, "path": context["request"].get_full_path(),
            "csrf_token": context.get("csrf_token")}


@register.inclusion_tag("accountant/_ask.html", takes_context=True)
def ask_about(context, target, ref):
    u = _user(context)
    return {"show": bool(u and u.is_accountant), "target": target, "ref": ref, "path": context["request"].get_full_path() if u else ""}


@register.inclusion_tag("accountant/_ask.html", takes_context=True)
def ask_row(context, obj):
    """«سؤال دارم» beside a listed record: an expense or a supplier entry; anything else (an exit!) gets nothing."""
    target = {"branch.expense": "expense", "parties.counterpartyentry": "entry"}.get(
        obj._meta.label_lower if hasattr(obj, "_meta") else "")
    return ask_about(context, target, obj.pk) if target else {"show": False}


@register.inclusion_tag("accountant/_asked.html", takes_context=True)
def asked_me(context):
    """«منتظر شما» of the central manager: the open questions sent to this person, in neutral words."""
    u = _user(context)
    return {"asked": questions.waiting_for(u) if u is not None and u.is_central_manager else []}


@register.inclusion_tag("accountant/_question.html", takes_context=True)
def question_of(context, message):
    """On a conversation: what it is about, its state and the link the reader's own role has."""
    from ..models import Question
    u = _user(context)
    q = Question.objects.select_related("location").filter(message_id=message.root_id or message.pk).first() if u and message else None
    if q is None:
        return {"q": None}
    questions.with_state([q])
    return {"q": q, "url": questions.link_for(u, q), "may_close": (u.is_accountant or u.is_owner) and q.closed_at is None,
            "csrf_token": context.get("csrf_token")}
