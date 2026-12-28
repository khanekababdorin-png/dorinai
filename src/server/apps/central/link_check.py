"""T-101 (owner, D-119): READ-ONLY list of old records whose linked copies differ (check_central_links / check_links).

Nothing here writes or "fixes" anything: an old mismatched record is shown, the owner picks the right figure in the
app (central.services.resolve_doc). Each problem is a dict: branch, date, what, amounts, difference, last change.
Names only where the record already shows one; never a salary or a personal detail."""
from django.db.models import Q, Sum

from apps.branch.models import CashClosing, CashClosingPersonLine, Expense
from apps.core import jalali
from apps.core.models import AuditLog
from apps.core.money import format_amount
from . import services
from .models import CentralPayment


def last_change(*objs) -> str:
    """«who, when» of the newest audit entry of any of `objs` (object type + id)."""
    q = Q()
    for o in objs:
        if o is not None:
            q |= Q(object_type=o.__class__.__name__, object_id=str(o.pk))
    log = AuditLog.objects.filter(q).order_by("-created_at", "-id").first() if q else None
    if log is None:
        return "—"
    from django.utils import timezone
    when = timezone.localtime(log.created_at)
    return f"{log.actor_username or '—'} ({log.object_type}) {jalali.format_date(when.date())} {when:%H:%M}"


def _before_start(location, day) -> bool:
    op = services.current_opening(location)
    return bool(op and day < op.start_date)


def expense_problems(location) -> list:
    """Supplier payments / auto payments whose expense, central payment and barat differ (amount, date, void)."""
    from apps.parties.models import Barat
    out = []
    ids = set(CentralPayment.objects.filter(location=location, expense__isnull=False)
              .filter(Q(auto_expense=True) | Q(barat__origin=Barat.Origin.SUPPLIER))
              .values_list("expense_id", flat=True))
    for e in Expense.objects.filter(pk__in=ids).select_related("payment_source").order_by("expense_date", "id"):
        links = services.expense_links(e)
        pays = list(CentralPayment.objects.filter(expense=e).filter(
            Q(auto_expense=True) | Q(barat__origin=Barat.Origin.SUPPLIER)).select_related("barat"))
        live_pays = [p for p in pays if not p.is_void]
        bad = services.doc_mismatch(e, links)
        why = ""
        if bad:
            why = "مبلغ یا تاریخ یکی نیست"
        elif e.is_void and live_pays:
            why = "هزینه باطل است ولی پرداخت به مرکزی فعال است"
        elif not e.is_void and pays and not live_pays and any(_origin(p) == Barat.Origin.SUPPLIER for p in pays) \
                and not CentralPayment.objects.filter(expense=e, is_void=False).exists():
            why = "هزینه فعال است ولی تسویه و پرداخت به مرکزی باطل شده‌اند"
        if not why:
            continue
        p = (bad or live_pays or pays)[0]
        b = p.barat_obj
        expected = links.target(e, p) if not e.is_void else 0
        out.append({
            "branch": location.name, "date": e.expense_date, "kind": "پرداخت به تأمین‌کننده‌ی مرکزی"
            if b is not None and b.origin == Barat.Origin.SUPPLIER else "پرداخت به مرکزی از کارت",
            "why": why,
            "supplier": b.account.counterparty.name if b is not None else "",
            "amounts": f"هزینه {format_amount(e.amount)}{' (باطل)' if e.is_void else ''} / پرداخت "
                       f"{format_amount(p.amount)}{' (باطل)' if p.is_void else ''}"
                       + (f" / تسویه {format_amount(b.amount)}{' (باطل)' if b.is_void else ''}" if b else ""),
            "difference": abs(expected - p.amount) if not e.is_void else p.amount,
            "dates": f"{jalali.format_input(e.expense_date)} / {jalali.format_input(p.paid_on)}"
                     + (f" / {jalali.format_input(b.barat_date)}" if b else ""),
            "others": format_amount(links.fixed_sum) if links.fixed else "",
            "last": last_change(e, p, b),
            "before_start": _before_start(location, e.expense_date),
        })
    return out


def _origin(p):
    b = p.barat_obj
    return b.origin if b is not None else ""


def cash_problems(location) -> list:
    """Cash reports whose «پوز X» rows «بابت حساب مرکزی» and their central payments differ: total, report state
    (deleted / inside «کل شیفت») or date."""
    out = []
    closings = {c.pk: c for c in CashClosing.objects.filter(location=location)}
    rows = (CashClosingPersonLine.objects.filter(closing__location=location, superseded_at__isnull=True,
                                                 account__isnull=False, account__location__isnull=True)
            .values("closing_id", "person_id", "person__name").annotate(total=Sum("amount")))
    seen = set()
    for r in rows:
        c = closings[r["closing_id"]]
        seen.add((c.pk, r["person_id"]))
        used = services.person_pos_used(c.pk, r["person_id"])
        want = r["total"] if c.counted else 0
        if not c.auto_barat and c.counted and used < want:
            continue                       # historic report (before automatic settlement): never a problem
        if used != want:
            out.append(_cash_row(location, c, r["person__name"], want, used,
                                 "گزارش حذف شده یا داخل «کل شیفت» است ولی پرداخت دارد" if not c.counted
                                 else "جمع ردیف‌ها با پرداخت‌ها یکی نیست"))
    for p in (CentralPayment.objects.filter(location=location, closing__isnull=False, is_void=False)
              .select_related("person", "closing")):
        c = p.closing
        if (c.pk, p.person_id) not in seen:
            seen.add((c.pk, p.person_id))
            out.append(_cash_row(location, c, p.person.name if p.person_id else "", 0,
                                 services.person_pos_used(c.pk, p.person_id), "پرداخت بدون ردیف در گزارش"))
        if p.paid_on != c.business_date:
            out.append(_cash_row(location, c, p.person.name if p.person_id else "", p.amount, p.amount,
                                 f"تاریخ پرداخت {jalali.format_input(p.paid_on)} با تاریخ گزارش یکی نیست", p))
    return out


def _cash_row(location, c, name, want, used, why, p=None):
    return {"branch": location.name, "date": c.business_date, "kind": f"گزارش صندوق ({c.get_shift_display()})",
            "why": why, "supplier": name, "amounts": f"ردیف {format_amount(want)} / پرداخت {format_amount(used)}",
            "difference": abs(want - used), "dates": jalali.format_input(c.business_date), "others": "",
            "last": last_change(c, p), "before_start": _before_start(location, c.business_date)}


def central_problems(location) -> list:
    return expense_problems(location) + cash_problems(location)
