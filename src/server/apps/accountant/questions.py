"""T-110 part C2 (owner, D-130) — «سؤال دارم»: one short sentence of the accountant about one record, sent as a normal
message (files.messaging: who sees it, the answer, «دیده شد»). Replaces «accountant → owner only» of D-111.

* receiver ....... `receivers`: the manager of the record's branch; for central's own records the central manager; nobody
                   there = the owner. The owner and the partners see every message anyway.
* never an exit: TARGETS has no exit, and a card is asked as «card + day».
* link ........... `link_for(user, q)`: an address the reader's own role has; the page itself still decides (no new right)
* state .......... `state_of`: «بسته شد» (closed by the accountant / the owner), «پاسخ داده شد» (the last message of the
                   conversation is not the accountant's), else «منتظر پاسخ». A question never blocks anything."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.models import Location
from apps.core.money import format_amount
from .models import Question

WAITING, ANSWERED, CLOSED = "waiting", "answered", "closed"
STATE_TEXT = {WAITING: "منتظر پاسخ", ANSWERED: "پاسخ داده شد", CLOSED: "بسته شد"}
STATE_CSS = {WAITING: "pill--warn", ANSWERED: "pill--good", CLOSED: "pill--quiet"}
TARGETS = ("day", "expense", "card", "entry", "bought", "invoice")
TEXT_MAX = 300
LATE = timedelta(days=2)


def _branch(code):
    loc = Location.objects.filter(code=code, kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True).first()
    if loc is None:
        raise Http404
    return loc


def resolve(target, ref):
    """{target, object_id, location (None = central), day, title} of what is asked about, or 404. `ref`: an id;
    «code/date» for a day; «id/date» for a card."""
    from apps.branch.models import Expense, PaymentSource
    from apps.central.models import CentralInvoice
    from apps.core.deleted import hide_deleted
    from apps.parties.models import CounterpartyEntry
    from apps.warehouse.models import BranchInvoice
    if target not in TARGETS:
        raise Http404
    head, _, raw = str(ref).partition("/")
    day = None
    if target in ("day", "card"):
        try:
            day = jalali.parse(raw.replace("-", "/"))
        except ValueError:
            raise Http404
    if target == "day":
        loc = _branch(head)
        return {"target": target, "object_id": None, "location": loc, "day": day, "title": f"روز {jalali.format_date(day)}، {loc.name}"}
    if not head.isascii() or not head.isdigit():
        raise Http404
    pk = int(head)

    def one(qs):
        obj = qs.filter(pk=pk).first()
        if obj is None:
            raise Http404
        return obj
    if target == "card":
        s = one(PaymentSource.objects.select_related("location"))
        return {"target": target, "object_id": pk, "location": s.location, "day": day,
                "title": f"کارت {s.card_label}، {jalali.format_date(day)}"[:200]}
    if target == "expense":
        e = one(hide_deleted(Expense.objects).select_related("location"))
        loc, day, what, n = e.location, e.expense_date, f"هزینه‌ی «{e.description or e.category}»", e.amount
    elif target == "entry":
        e = one(hide_deleted(CounterpartyEntry.objects).select_related("account__location", "account__counterparty", "counterparty"))
        loc, day, what, n = e.account.location if e.account_id else None, e.entry_date, f"{e.kind_name} «{e.counterparty.name}»", e.amount
    elif target == "bought":
        e = one(BranchInvoice.objects.select_related("location", "account__counterparty"))
        loc, day, what, n = e.location, e.invoice_date, f"فاکتور خرید «{e.supplier}»", e.total
    else:
        e = one(hide_deleted(CentralInvoice.objects).select_related("location"))
        loc, day, what, n = e.location, e.invoice_date, f"فاکتور مرکزی {e.location.name}", e.amount
    return {"target": target, "object_id": pk, "location": loc, "day": day,
            "title": f"{what}، {format_amount(n)} ریال، {jalali.format_date(day)}"[:200]}


def receivers(about) -> list:
    """Who gets the question (see the module text)."""
    people = User.objects.filter(is_active=True)
    central = about["location"] is None
    if about["target"] == "invoice":
        from apps.central.models import CentralInvoice
        central = CentralInvoice.objects.get(pk=about["object_id"]).created_side != CentralInvoice.Side.BRANCH
    found = list(people.filter(role=Role.CENTRAL_MANAGER) if central
                 else people.filter(role=Role.BRANCH_MANAGER, location=about["location"]))
    return found or list(people.filter(role=Role.OWNER))


@transaction.atomic
def ask(request, target, ref, text):
    from apps.files import messaging
    if not request.user.is_accountant:
        raise PermissionDenied
    about = resolve(target, ref)
    text = " ".join((text or "").split())
    if not text:
        raise BusinessError("سؤال را در یک جمله بنویسید.")
    if len(text) > TEXT_MAX:
        raise BusinessError("سؤال کوتاه‌تر باشد (حداکثر ۳۰۰ نویسه).")
    twin = Question.objects.filter(created_by=request.user, target=target, object_id=about["object_id"], location=about["location"],
                                   day=about["day"], message__text=text, created_at__gte=timezone.now() - timedelta(minutes=2)).first()
    if twin is not None:
        return twin                                                # a second tap sends nothing again
    m = messaging.send(request, to=receivers(about), text=text)
    q = Question.objects.create(message=m, created_by=request.user, **about)
    audit.log(request, "accountant.question", obj=q, location=about["location"], summary=f"سؤال درباره‌ی {about['title']}")
    return q


@transaction.atomic
def close(request, q):
    if not (request.user.is_accountant or request.user.is_owner):
        raise PermissionDenied
    q = Question.objects.select_for_update(of=("self",)).get(pk=q.pk)
    if q.closed_at is None:
        q.closed_by, q.closed_at = request.user, timezone.now()
        q.save(update_fields=["closed_by", "closed_at"])
        audit.log(request, "accountant.question_close", obj=q, location=q.location, summary=f"سؤال بسته شد: {q.title}")
    return q


def with_state(questions) -> list:
    """Each question with `.state` / `.state_text` / `.state_css` / `.answered_at` (one query for all)."""
    from apps.files.models import Message
    questions = list(questions)
    roots = {q.message_id: q for q in questions}
    last = {}
    for m in (Message.objects.filter(Q(pk__in=roots) | Q(root__in=roots)).order_by("id")
              .values("pk", "root_id", "sender__role", "created_at")):
        last[m["root_id"] or m["pk"]] = m
    for q in questions:
        m = last.get(q.message_id)
        q.state = CLOSED if q.closed_at else ANSWERED if m and m["sender__role"] != Role.ACCOUNTANT else WAITING
        q.state_text, q.state_css = STATE_TEXT[q.state], STATE_CSS[q.state]
        q.last_at = m["created_at"] if m else q.created_at
    return questions


def open_ones(**kw) -> list:
    return with_state(Question.objects.filter(closed_at__isnull=True, **kw).select_related("location", "message", "created_by"))


def visible(user):
    """The list page: the accountants, the owner and the partners see every question. A manager sees only those sent to
    them, in the messages."""
    if user.is_accountant or user.is_owner or user.is_partner:
        return Question.objects.select_related("location", "message", "created_by")
    return Question.objects.none()


def waiting_for(user) -> list:
    """«منتظر شما» of a manager: the open questions sent to this person that still wait for an answer."""
    return [q for q in open_ones(message__recipients__user=user) if q.state == WAITING]


def late(now=None) -> list:
    """The owner's line: no answer for 2 days."""
    limit = (now or timezone.now()) - LATE
    return [q for q in open_ones() if q.state == WAITING and q.last_at <= limit]


def link_for(user, q) -> str:
    """The record's page for this reader ("" = no page of their own)."""
    if not (user.is_owner or user.is_partner or user.is_accountant or user.is_central_manager
            or (user.is_branch_manager and q.location_id is not None and user.location_id == q.location_id)):
        return ""
    code = q.location.code if q.location_id else ""
    date = f"?date={jalali.format_input(q.day)}" if q.day else ""
    if q.target == "invoice":
        if user.is_central_manager:
            return reverse("office:branch", args=[code]) + date
        if user.is_accountant:
            return f"{reverse('accountant:invoices')}{date}&branch={code}#i{q.object_id}"
        return reverse("central:invoice_detail", args=[code, q.object_id])
    if q.location_id is None:                                  # a record on a central supplier account
        return reverse("accountant:central_debts") + date if user.is_accountant else reverse("office:purchases")
    if user.is_central_manager:
        return ""
    if q.target == "card":
        return reverse("finance:card", args=[code, q.object_id]) + date
    if q.target == "expense":
        return reverse("branch:expense_list", args=[code]) + date
    if q.target == "bought":
        return reverse("warehouse:bought_one", args=[code, q.object_id])
    if q.target == "entry":
        from apps.parties.models import CounterpartyEntry
        acc = CounterpartyEntry.objects.filter(pk=q.object_id).values_list("account_id", flat=True).first()
        return reverse("parties:supplier", args=[code, acc]) if acc else ""
    return reverse("branch:cash", args=[code]) + date
