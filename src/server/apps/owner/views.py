"""Owner dashboard: sales and expenses of the three branches on one page. Nothing else (by decision)."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from apps.accounts.permissions import owner_required
from apps.branch import services
from apps.core import jalali
from apps.core.audit import ACTION_LABELS
from apps.core.models import AuditLog, Location
from apps.sitefeed.services import unseen_count as site_unseen_count


@owner_required
def dashboard(request):
    """T-084 (owner): the new home page (apps.home) — windows, «منتظر شما», closed «سایر». The old page below stays
    reachable at owner:dashboard_old until part 2 (T-085) has been checked by the owner."""
    from apps.home.views import render_home
    return render_home(request)


@owner_required
def more(request):
    """T-086 (owner): «بیشتر» — every owner page that is not in the menu bar, grouped by heading (nothing removed)."""
    from apps.core.context_processors import owner_more_sections
    sections = [{"title": g["label"], "items": [(label, url) for label, url, _ in g["items"]]}
                for g in owner_more_sections()]
    return render(request, "core/more.html", {"sections": sections, "title": "بیشتر"})


@owner_required
def dashboard_old(request):
    today = timezone.localdate()
    day = today
    raw = request.GET.get("date")
    if raw:
        try:
            day = jalali.parse(raw)
        except ValueError:
            pass
    branches = []
    for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True):
        s = services.day_summary(loc, day) if loc.branch_ops_enabled else None
        branches.append({"location": loc, "summary": s})

    def total(attr):
        vals = [getattr(b["summary"], attr) for b in branches if b["summary"] and getattr(b["summary"], attr) is not None]
        return {"value": sum(vals) if vals else None, "count": len(vals), "of": len(branches)}

    from apps.branch.review import pending_count
    from apps.finance.services import central_expense_exits, partner_exits, pending_exit_count
    live = [b["location"] for b in branches if b["summary"] is not None]
    pe_start, pe_boxes, pe_total = partner_exits(day, live)
    from apps.finance.guess import branch_hints
    from apps.finance.cards import card_sources
    from apps.finance.services import card_mtd_alerts, ledgers_for, month_to_date
    from apps.branch.cash import page_window
    # T-071: each branch's cards and cash reports read once for the strip and the hints
    ledgers = {loc.pk: ledgers_for(card_sources(loc)) for loc in live}
    windows = {loc.pk: page_window(loc, day) for loc in live}
    mtd = [(loc, month_to_date(loc, day, ledgers[loc.pk], windows[loc.pk])) for loc in live]   # T-060 (D-072)
    from apps.central.services import branches_debt, pending_changes, pending_invoices
    from apps.parties.services import central_supplier_debts
    from apps.personnel.services import pending_bonuses
    return render(request, "owner/dashboard.html", {
        "pending_bonuses": pending_bonuses(),           # T-073 (D-092): manager / partner bonuses waiting
        "site_new_count": site_unseen_count(),          # T-081 (D-098): database only, never a fetch here
        # T-025: debt cards (display only, THE ONE balance calculations, as of the shown day)
        "branch_debts": branches_debt(live, day), "supplier_debts": central_supplier_debts(day),
        "pe_start": pe_start, "pe_boxes": pe_boxes, "pe_total": pe_total,
        "ce_boxes": central_expense_exits(day, live),     # T-010a: separate, never summed with partners
        "pending_reviews": pending_count(), "pending_exits": pending_exit_count(),
        # T-054 (D-065): cash shortages above the threshold, until the owner marks them seen
        "shortage_alerts": services.open_shortage_alerts(),
        "mtd_rows": mtd, "card_alerts": card_mtd_alerts(mtd),          # T-060 (D-072, D-073): live
        "guess_hints": [h for loc in live for h in branch_hints(loc, day, ledgers[loc.pk], windows[loc.pk])],   # T-066 (D-083): hints, read only
        "pending_invoices": pending_invoices(),         # T-042: each with its branch
        "pending_changes": pending_changes(),           # T-066 (D-084): proposed edits of confirmed invoices
        "day": day, "is_today": day == today, "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1), "branches": branches,
        "total_sales": total("sales"), "total_expenses": total("expenses"),
        "updated_at": timezone.localtime()})


@owner_required
def shortage_seen(request, pk):
    """T-054 (owner, D-065): «دیدم» on a cash-shortage alert of the owner dashboard (POST only)."""
    from apps.branch.models import CashShortageAlert
    if request.method == "POST":
        services.mark_shortage_seen(request, get_object_or_404(CashShortageAlert, pk=pk))
    return redirect("owner:dashboard")


@owner_required
def allowances(request):
    """T-060 (owner, D-074): «سقف کسری روزانه» — every card / POS and each branch's cash; entered and shown in TOMAN,
    stored in rial (× 10). Owner only (managers and partners: owner_required refuses). Saves only changed values."""
    from apps.core.money import parse_amount
    from apps.finance.cards import card_sources
    from apps.finance.services import card_shortage_applies
    branches = []
    for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True):
        rows = [{"key": f"cash-{loc.pk}", "label": "صندوق (گزارش صندوق)", "source": None,
                 "amount": services.daily_allowance(loc)}]
        rows += [{"key": f"src-{s.pk}", "label": s.card_label + ("" if s.is_active else " (غیرفعال)"), "source": s,
                  "amount": services.daily_allowance(loc, s)} for s in card_sources(loc)
                 if card_shortage_applies(s)]                  # T-061 (D-077): no allowance for «کارت نقدی»
        for r in rows:
            r["toman"] = r["amount"] // 10
        branches.append({"location": loc, "rows": rows})
    errors = {}
    if request.method == "POST":
        plan = []
        for b in branches:
            for r in b["rows"]:
                raw = request.POST.get(r["key"], "")
                try:
                    toman = parse_amount(raw)
                    parse_amount(toman * 10)                    # the stored rial value within the sanity limit too
                except ValueError as e:
                    errors[r["key"]] = str(e)
                    r["raw"] = raw
                    continue
                if toman * 10 != r["amount"]:
                    plan.append((b["location"], r["source"], toman * 10))
        if errors:
            messages.error(request, "موارد قرمز را اصلاح کنید؛ چیزی ذخیره نشد.")
        else:
            from django.db import transaction
            try:                                   # finance-reviewer WARN: all rows or none
                with transaction.atomic():
                    changed = sum(services.set_allowance(request, loc, src, amount) for loc, src, amount in plan)
            except services.BusinessError as e:
                messages.error(request, f"{e} چیزی ذخیره نشد.")
            else:
                if changed:
                    messages.success(request, f"{changed} سقف کسری ذخیره شد و از همین حالا اعمال می‌شود.")
                else:
                    messages.info(request, "تغییری برای ذخیره نبود.")
                return redirect("owner:allowances")
    return render(request, "owner/allowances.html", {
        "branches": branches, "errors": errors, "default_toman": services.default_allowance() // 10})


@owner_required
def cash_pick(request):
    """T-028 (owner): «گزارش صندوق» → pick a branch → the branch's cash report page (same page as the manager's;
    the owner edits every day). Each button shows the branch's «جمع» of today (read only, apps.branch.cash)."""
    from apps.branch.cash import day_total
    today = timezone.localdate()
    branches = [{"location": loc, "today": day_total(loc, today)}
                for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)]
    return render(request, "owner/cash_pick.html", {"branches": branches, "today": today})


@owner_required
def audit_log(request):
    qs = AuditLog.objects.select_related("actor", "location")
    action = request.GET.get("action", "")
    if action in ACTION_LABELS:
        qs = qs.filter(action=action)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))        # T-086 (owner): 20 per page, «قدیمی‌تر» for more
    return render(request, "owner/audit_log.html", {"page": page, "action": action, "actions": ACTION_LABELS})


# ------------------------------------------------------------------ owner oversight of expenses (apps/branch/review.py)

def _reviews_url(request=None):
    from django.urls import reverse
    url = reverse("owner:expense_reviews")
    q = request.POST.get("back", "") if request else ""
    return url + (q if q.startswith("?") else "")


@owner_required
def expense_reviews(request):
    """Every expense of every branch with its review status (pending first by default). Read-only for the figures."""
    from apps.branch.models import Expense, ExpenseReview, StandingApproval
    status = request.GET.get("status", "pending")
    code = request.GET.get("branch", "")
    qs = (Expense.objects.select_related("location", "payment_source", "created_by", "review", "review__decided_by")
          .order_by("-expense_date", "-expense_time", "-id"))
    if status == "none":
        qs = qs.filter(review__isnull=True)
    elif status in ExpenseReview.Status.values:
        qs = qs.filter(review__status=status)
    if code:
        qs = qs.filter(location__code=code)
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    standing = StandingApproval.objects.filter(revoked_at__isnull=True).select_related("location", "granted_by")
    if code:
        standing = standing.filter(location__code=code)
    counts = {s: ExpenseReview.objects.filter(status=s).count() for s in ExpenseReview.Status.values}
    return render(request, "owner/expense_reviews.html", {
        "page": page, "status": status, "branch": code, "statuses": ExpenseReview.Status.choices, "counts": counts,
        "branches": Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True), "standing": standing,
        "query": request.GET.urlencode()})


@owner_required
def expense_review_detail(request, pk):
    from apps.branch.models import Expense
    from apps.central.models import CentralPayment
    e = get_object_or_404(Expense.objects.select_related("location", "payment_source", "created_by", "review"), pk=pk)
    rv = getattr(e, "review", None)
    history = AuditLog.objects.filter(
        Q(object_type="Expense", object_id=str(e.pk)) |
        Q(object_type="ExpenseReview", object_id=str(rv.pk) if rv else "-")).select_related("actor").order_by("created_at")
    return render(request, "owner/expense_review_detail.html", {
        "e": e, "rv": rv, "history": history,
        "central_payments": CentralPayment.objects.filter(expense=e).select_related("created_by")})


@owner_required
@require_POST
def expense_review_decide(request, pk):
    from django.contrib import messages
    from apps.branch import review
    from apps.branch.models import ExpenseReview
    from apps.branch.services import BusinessError
    rv = get_object_or_404(ExpenseReview, pk=pk)
    try:
        review.decide(request, rv, request.POST.get("decision", ""), request.POST.get("note", ""))
    except BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, f"«{rv.expense.description}»: {rv.get_status_display()} ثبت شد.")
    return redirect(_reviews_url(request))


@owner_required
def standing_revoke(request, pk):
    from django.contrib import messages
    from apps.branch import review
    from apps.branch.models import StandingApproval
    from apps.branch.services import BusinessError
    sa = get_object_or_404(StandingApproval, pk=pk)
    error = None
    if request.method == "POST":
        try:
            review.revoke(request, sa, request.POST.get("reason", ""))
        except BusinessError as err:
            error = str(err)
        else:
            messages.success(request, f"تأیید موقت «{sa.label}» لغو شد؛ ثبت‌های بعدی دوباره برای بررسی می‌آیند.")
            return redirect(_reviews_url())
    return render(request, "owner/standing_revoke.html", {"sa": sa, "error": error})


# ------------------------------------------------------------------ owner review of partner exits (T-005; control only)

@owner_required
def exit_reviews(request):
    """Partner exits of every branch with their review status (pending first by default). Never changes a figure."""
    from apps.finance.models import ExitReview, SourceExit
    status = request.GET.get("status", "pending")
    code = request.GET.get("branch", "")
    qs = (SourceExit.objects.select_related("location", "source", "created_by", "review", "review__decided_by")
          .order_by("-exit_date", "-id"))
    if status == "none":
        qs = qs.filter(review__isnull=True)
    elif status in ExitReview.Status.values:
        qs = qs.filter(review__status=status)
    if code:
        qs = qs.filter(location__code=code)
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    counts = {s: ExitReview.objects.filter(status=s).count() for s in ExitReview.Status.values}
    return render(request, "owner/exit_reviews.html", {
        "page": page, "status": status, "branch": code, "statuses": ExitReview.Status.choices, "counts": counts,
        "branches": Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True), "query": request.GET.urlencode()})


@owner_required
@require_POST
def exit_review_decide(request, pk):
    from django.contrib import messages
    from django.urls import reverse
    from apps.branch.services import BusinessError
    from apps.finance import services as finance
    from apps.finance.models import ExitReview
    rv = get_object_or_404(ExitReview.objects.select_related("exit__source", "location"), pk=pk)
    try:
        finance.decide_exit(request, rv, request.POST.get("decision", ""), request.POST.get("note", ""))
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"تصمیم ثبت شد: {rv.get_status_display()}")
    from apps.core.nexturl import safe_next
    nxt = safe_next(request)                    # T-084: «تأیید» on the home page returns to the home page
    if nxt:
        return redirect(nxt)
    q = request.POST.get("back", "")
    return redirect(reverse("owner:exit_reviews") + (q if q.startswith("?") else ""))


# ------------------------------------------------------------------ T-024: owner edits / soft-deletes any record

@login_required
def record_edit(request, key, pk):
    """The page behind the small pencil «✎». Edit every stored field, or soft-delete with a reason. T-042 (owner,
    D-051, pilot): the owner — every record; a branch manager — records of their own branch (record_edit.can_edit_record;
    anything else -> 404, so another branch's record is never confirmed)."""
    from django.http import Http404
    from django.shortcuts import get_object_or_404
    from apps.branch.services import BusinessError
    from . import record_edit as re_
    try:
        model = re_.model_for(key)
    except LookupError:
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    if not re_.can_edit_record(request.user, obj):
        raise Http404
    back = request.GET.get("next") or request.POST.get("next") or ""
    from django.utils.http import url_has_allowed_host_and_scheme
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        back = "/owner/" if request.user.is_owner else "/"
    form_cls = re_.form_class(model)
    form = form_cls(request.POST if request.method == "POST" and "save" in request.POST else None, instance=obj)
    re_.lock_fields(request.user, obj, form)          # T-074 (D-093): e.g. the monthly salary = owner only
    if request.method == "POST":
        try:
            if "delete" in request.POST:
                re_.soft_delete(request, obj, request.POST.get("reason", ""))
                messages.success(request, "رکورد حذف (نرم) شد؛ در سوابق باقی می‌ماند و مقدار قبلی در سوابق عملیات ثبت شد.")
                return redirect(back)
            if form.is_valid():
                re_.save_edit(request, obj, form)
                messages.success(request, "تغییرات مالک ذخیره شد؛ مقدار قبلی در سوابق عملیات ثبت شد.")
                return redirect(back)
        except BusinessError as e:
            messages.error(request, str(e))
    return render(request, "owner/record_edit.html", {
        "form": form, "obj": obj, "label": model._meta.verbose_name, "back": back,
        "can_delete": hasattr(obj, "is_void") or hasattr(obj, "is_active") or hasattr(obj, "superseded_at")})


# ------------------------------------------------------------------ T-024: cash report delete / restore / override

def _closing_back(c):
    from django.urls import reverse
    return reverse("branch:closing_detail", args=[c.location.code, c.pk])


@owner_required
@require_POST
def closing_void(request, pk):
    from apps.branch.models import CashClosing
    c = get_object_or_404(CashClosing, pk=pk)
    try:
        services.void_closing(request, c, request.POST.get("reason", ""))
        messages.success(request, "گزارش حذف (نرم) شد؛ در هیچ جمعی حساب نمی‌شود و قابل بازگردانی است.")
    except services.BusinessError as e:
        messages.error(request, str(e))
    return redirect(_closing_back(c))


@owner_required
@require_POST
def closing_restore(request, pk):
    from apps.branch.models import CashClosing
    c = get_object_or_404(CashClosing, pk=pk)
    try:
        services.restore_closing(request, c)
        messages.success(request, "گزارش بازگردانده شد.")
    except services.BusinessError as e:
        messages.error(request, str(e))
    return redirect(_closing_back(c))


@owner_required
def closing_override(request, pk, field_id):
    """T-024 (2): the owner's manual value for one figure of a cash report (calculated value kept and shown)."""
    from apps.branch.models import CashClosing, CashFieldDef
    from apps.core.money import parse_amount
    c = get_object_or_404(CashClosing, pk=pk)
    f = get_object_or_404(CashFieldDef.objects.exclude(kind=CashFieldDef.Kind.MANUAL), pk=field_id, location=c.location)
    calc = services.closing_figures(c, calculated_only=True)[0].get(f.code)
    current = services.current_overrides(c).get(f.code)
    error = None
    back = _closing_back(c)
    if request.GET.get("from") == "cash":          # T-028: opened from «گزارش صندوق» -> back to that day
        from django.urls import reverse
        back = f"{reverse('branch:cash', args=[c.location.code])}?date={jalali.format_input(c.business_date)}#cash"
    if request.method == "POST":
        try:
            if "clear" in request.POST:
                services.set_override(request, c, f, None, request.POST.get("reason", ""))
            else:
                services.set_override(request, c, f, parse_amount(request.POST.get("amount", ""), allow_negative=True),
                                      request.POST.get("reason", ""))
            messages.success(request, "ذخیره شد؛ مقدار قبلی و محاسبه‌ای در سوابق عملیات ثبت شد.")
            return redirect(back)
        except (services.BusinessError, ValueError) as e:
            error = str(e) or "مبلغ نامعتبر است."
    return render(request, "owner/closing_override.html", {"c": c, "f": f, "calc": calc, "current": current,
                                                           "error": error, "back": back})
