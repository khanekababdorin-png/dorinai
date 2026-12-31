"""T-107a (owner, D-126): the amount of a «تسویه حقوق کامل» for the two payment forms, and the one edit page of a staff
payment. Both live under the PAYING branch (also for central staff); branch_access scopes them to that branch."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import branch_access
from apps.branch import services as branch_services
from apps.branch.forms import VoidForm
from apps.branch.models import Expense, PaymentSource
from apps.branch.services import BusinessError
from apps.core import jalali, prewarn
from apps.core.models import AuditLog
from apps.core.money import format_amount, parse_amount
from apps.core.nexturl import follow_next, safe_next

from . import payments, services


@branch_access(write=True)
def full_quote(request):
    """GET ?employee=&salary_month=&date= → what «تسویه حقوق کامل» pays now (services.full_settlement, the function that
    also saves it) with its parts, or one sentence why not. Only people THIS branch may pay. Nothing is saved."""
    g = request.GET
    emp = (services.payee_employees(request.location).filter(pk=int(g["employee"])).first()
           if (g.get("employee") or "").isdigit() else None)
    if emp is None:
        return JsonResponse({"ok": False, "reason": "کارمند را انتخاب کنید."})
    try:
        day = jalali.parse(g.get("date") or "")
    except ValueError:
        day = timezone.localdate()
    try:
        q = services.full_settlement(emp, day, services.parse_month(g.get("salary_month")))
    except BusinessError as err:
        return JsonResponse({"ok": False, "reason": str(err)})
    # the parts are the person's pay sheet: only for someone who may open that person's page (central staff paid from a
    # branch: its manager sees the amount, as before, not how it is made up)
    parts = q.parts if request.user.can_view_location(emp.location) else []
    r = JsonResponse({"ok": True, "amount": q.amount, "month": services.month_label(*q.month),
                      "parts": [{"label": label, "amount": format_amount(abs(v)), "minus": v < 0} for label, v in parts]})
    r["Cache-Control"] = "no-store"
    return r


def read_full(post):
    """(amount, shown) of a posted «تسویه حقوق کامل»: the figure the user SAW travels with the form. Without it nothing
    is saved (NotShown) — the page opens again with the figure."""
    def rial(name):
        return parse_amount(post.get(name, ""))
    try:
        shown = rial("shown")
    except ValueError:
        shown = None
    if shown is None:
        return None, None
    try:
        return rial("amount"), shown
    except ValueError as err:
        raise BusinessError(f"مبلغ: {err}")


def refill(post, quote):
    """The typed values with the NEW figure in place of the old one (a lower amount the user typed stays)."""
    p = post.copy()
    if not p.get("amount") or p.get("amount") == p.get("shown") or _same(p.get("amount"), p.get("shown")):
        p["amount"] = str(quote.amount)
    p["shown"] = str(quote.amount)
    return p


def _same(a, b):
    try:
        return parse_amount(a or "") == parse_amount(b or "")
    except ValueError:
        return False


def tell(request, notes, gate):
    """The after-save lines of a staff payment; a «هشدار» already confirmed in the window is not said twice."""
    for m in notes:
        if not m.startswith("هشدار"):
            messages.info(request, m)
        elif not any(w.code == "staff" for w in gate.warns):
            messages.warning(request, m)


def _sources(location, current):
    from apps.finance import cards
    out = [s for s in cards.card_sources(location) if s.is_active]
    if current.pk not in {s.pk for s in out}:
        out.append(current)
    return out


@follow_next
@branch_access(write=True)
def payment_edit(request, pk):
    """THE edit page of a staff payment (✎ on the person's page, the card list and the expense list)."""
    loc = request.location
    e = get_object_or_404(Expense.objects.select_related("employee__location", "payment_source"), pk=pk, location=loc)
    if e.is_void or not payments.is_staff_payment(e):
        raise Http404
    back = safe_next(request) or f"{reverse('branch:expense_list', args=[loc.code])}?date={jalali.format_input(e.expense_date)}"
    if not branch_services.can_edit_day(request.user, loc, e.expense_date):
        messages.error(request, branch_services.edit_window_message())
        return redirect(back)
    rows = payments.payment_rows(e)
    post, error = {}, ""
    if request.method == "POST":
        post = request.POST
        try:
            try:
                amount = parse_amount(post.get("amount", ""))
            except ValueError as err:
                raise BusinessError(f"مبلغ: {err}")
            try:
                day = jalali.parse(post.get("date") or "")
            except ValueError:
                raise BusinessError("تاریخ پرداخت را انتخاب کنید.")
            src = PaymentSource.objects.filter(location=loc, pk=post["source"]).first() \
                if (post.get("source") or "").isdigit() else None
            if src is None:
                raise BusinessError("منبع پرداخت را انتخاب کنید.")
            with transaction.atomic():
                old = {"amount": e.amount, "date": e.expense_date}
                moved = src.pk != e.payment_source_id
                x, msgs = payments.edit_payment(request, e, amount=amount, source=src, day=day, note=post.get("note", ""))
                from apps.finance import prechecks                                               # T-107d (D-129)
                gate = prewarn.saved(request, x, prewarn.changed(
                    old, {"amount": -1 if moved else x.amount, "date": x.expense_date},
                    prechecks.staff(request.user, x.employee, [x] + [r for r in payments.payment_rows(x) if r.pk != x.pk],
                                    msgs)), loc, texts=request.user.can_view_location(x.employee.location))
        except BusinessError as err:
            error = f"{err} چیزی ذخیره نشد."
            e.refresh_from_db()
        else:
            messages.success(request, f"{x.description}: {format_amount(x.amount)} ریال از «{src.card_label}» ذخیره شد.")
            tell(request, msgs, gate)
            return redirect(back)
    from apps.files.services import attachments_for
    return render(request, "personnel/payment_edit.html", {
        "x": e, "title": services.staff_payment_title(e), "others": [r for r in rows if r.pk != e.pk],
        "total": sum(r.amount for r in rows), "sources": _sources(loc, e.payment_source),
        "source_value": str(post.get("source") or e.payment_source_id), "amount": post.get("amount", e.amount),
        "date": post.get("date") or jalali.format_input(e.expense_date), "note": post.get("note", e.source_note),
        "error": error, "back_url": back, "void_form": VoidForm(), "expense": e,
        "files": attachments_for(e), "link": f"expense:{e.pk}",
        "history": AuditLog.objects.filter(object_type="Expense", object_id=str(e.pk)).select_related("actor")})
