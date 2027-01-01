"""Owner dashboard: sales and expenses of the three branches on one page. Nothing else (by decision)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from apps.accounts.permissions import owner_required
from apps.branch import services
from apps.core import jalali, prewarn
from apps.core.audit import ACTION_LABELS
from apps.core.models import AuditLog, Location


@owner_required
def dashboard(request):
    """T-084 (owner): the new home page (apps.home) — windows, «منتظر شما», closed «سایر». (T-086: the former page
    /owner/old-dashboard/ is removed; its tests now read the new home and the same service functions.)"""
    from apps.home.views import render_home
    return render_home(request)


@owner_required
def more(request):
    """T-086 (owner): «بیشتر» — every owner page that is not in the menu bar, grouped by heading (nothing removed)."""
    from apps.core.context_processors import owner_more_sections
    from apps.files.messaging import unread_count
    sections = [{"title": g["label"], "items": [(label, url) for label, url, _ in g["items"]]}
                for g in owner_more_sections({"inbox": unread_count(request.user)})]
    return render(request, "core/more.html", {"sections": sections, "title": "بیشتر"})


@owner_required
def shortage_seen(request, pk):
    """T-054 (owner, D-065): «دیدم» on a cash-shortage alert of the owner dashboard (POST only)."""
    from apps.branch.models import CashShortageAlert
    if request.method == "POST":
        services.mark_shortage_seen(request, get_object_or_404(CashShortageAlert, pk=pk))
    return redirect("owner:dashboard")


@owner_required
def allowances(request):
    """T-060 (owner, D-074): «حد هشدار کسری» — every card / POS and each branch's cash; entered and shown in TOMAN,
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
                    messages.success(request, f"{changed} حد هشدار کسری ذخیره شد و از همین حالا اعمال می‌شود.")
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


# ------------------------------------------------------------------ owner approval of expenses / exits — REMOVED in T-087
# (owner, D-102): the pages «بررسی خرج‌ها» / «بررسی خروج‌ها», their buttons and the standing-approval revoke page are
# gone. The data (ExpenseReview, StandingApproval, ExitReview) is kept as it was; nothing is deleted.


@owner_required
def warnings_page(request):
    """T-104 part 3e, T-111 (owner, D-123, request 38): records saved in spite of a warning — what was entered, the figures
    of every warning, what happened later (apps.owner.warned). «درست است، دیدم» (POST, one item) only moves the item to
    the history (?seen=1); no figure changes."""
    from . import warned
    request.session.pop(WARN_BACK, None)
    old = request.GET.get("seen") == "1"
    if request.method == "POST":
        raw = request.POST.get("id", "")
        log = prewarn.unseen().filter(pk=int(raw)).first() if raw.isascii() and raw.isdigit() else None
        if log is not None:
            prewarn.mark_seen(request, log)
            messages.success(request, "دیده شد؛ هیچ عددی تغییر نکرد.")
        page = request.POST.get("page", "")
        return redirect(request.path + (f"?page={page}" if page.isascii() and page.isdigit() and page != "1" else ""))
    page = Paginator(prewarn.seen() if old else prewarn.unseen(), 15).get_page(request.GET.get("page"))
    return render(request, "owner/warnings.html", {
        "page": page, "rows": warned.rows(page.object_list.select_related("actor", "location")), "old": old})


WARN_BACK = "warn_back"


@owner_required
def warning_open(request, pk):
    """«باز کردن ثبت»: the record on its own day and branch; until the owner comes back, every page shows one link back to
    this item (base.html, core.context_processors.warn_back)."""
    from . import warned
    log = get_object_or_404(AuditLog, pk=pk, action=prewarn.ACCEPTED)
    obj = warned.record_of(log)
    url = warned.url_of(obj) if obj is not None else ""
    if not url:
        messages.error(request, "صفحه‌ی این ثبت پیدا نشد.")
        return redirect("owner:warnings")
    request.session[WARN_BACK] = pk
    return redirect(url)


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
    if request.method == "GET" and key == "expense" and not obj.is_void:
        from apps.personnel.payments import is_staff_payment
        if is_staff_payment(obj):              # T-107a (D-126): a staff payment has its own small page, no raw fields
            from urllib.parse import quote
            from django.urls import reverse
            return redirect(reverse("branch:staff_payment", args=[obj.location.code, obj.pk]) + "?next=" + quote(back))
    form_cls = re_.form_class(model)
    form = form_cls(request.POST if request.method == "POST" and "save" in request.POST else None, instance=obj)
    re_.lock_fields(request.user, obj, form)          # T-074 (D-093): e.g. the monthly salary = owner only
    if request.method == "POST":
        try:
            if "delete" in request.POST:
                if request.POST.get("day"):           # T-101 B3: an employee's last day of work (optional)
                    from apps.core import jalali
                    try:
                        request.t101_day = jalali.parse(request.POST["day"])
                    except ValueError:
                        raise BusinessError("تاریخ آخرین روز کار معتبر نیست.")
                re_.soft_delete(request, obj, request.POST.get("reason", ""))
                messages.success(request, "رکورد حذف (نرم) شد؛ در سوابق باقی می‌ماند و مقدار قبلی در سوابق عملیات ثبت شد.")
                return redirect(back)
            if form.is_valid():
                from django.db import transaction
                from apps.finance import prechecks
                old = model.objects.get(pk=obj.pk)
                with transaction.atomic():                                   # T-107d (D-129): asked before the commit
                    res = re_.save_edit(request, obj, form)
                    prewarn.saved(request, res, prechecks.record_edit(old, form.instance, form.fields, form.cleaned_data),
                                  re_.location_of(res), texts=key != "exit", entered=getattr(res, "t101_proposal", None))
                if getattr(res, "t101_proposal", None) is not None:          # T-101 B4: a confirmed invoice
                    messages.success(request, "پیشنهاد اصلاح ثبت شد؛ تا تأیید طرف مقابل، همان مبلغ قبلی حساب می‌شود.")
                    dropped = getattr(res, "t104_dropped", None)             # T-104 part 3: never silently
                    if dropped:
                        messages.warning(request, "این خانه‌ها تغییر نکرد (در پیشنهاد اصلاح نمی‌آیند): "
                                                  + "، ".join(f"«{d}»" for d in dropped) + ".")
                else:
                    messages.success(request, "تغییرات ذخیره شد؛ مقدار قبلی در سوابق عملیات ثبت شد."
                                     + (f" حقوق: {res.salary_note}" if getattr(res, "salary_note", "") else ""))
                return redirect(back)
        except BusinessError as e:
            messages.error(request, str(e))
    return render(request, "owner/record_edit.html", {
        "form": form, "obj": obj, "label": model._meta.verbose_name, "back": back,
        "proposal_note": re_.proposal_fields_note(request.user, obj),          # T-104 part 3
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
    from apps.branch.cash import closing_view
    calc = closing_view(c, calculated_only=True)[0].get(f.code)           # T-107c: with «کل فیش» of the sales file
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
                from django.db import transaction
                amount = parse_amount(request.POST.get("amount", ""), allow_negative=True)
                with transaction.atomic():
                    services.set_override(request, c, f, amount, request.POST.get("reason", ""))
                    prewarn.saved(request, c, [prewarn.far_from_one(amount, calc, what=f"«{f.label}»",
                                                                    than="عدد محاسبه‌شده")], c.location)      # T-107d
            messages.success(request, "ذخیره شد؛ مقدار قبلی و محاسبه‌ای در سوابق عملیات ثبت شد.")
            return redirect(back)
        except (services.BusinessError, ValueError) as e:
            error = str(e) or "مبلغ نامعتبر است."
    return render(request, "owner/closing_override.html", {"c": c, "f": f, "calc": calc, "current": current,
                                                           "error": error, "back": back})


@owner_required
def invoice_clear(request):
    """T-089 (owner, D-105): bulk clear of UNCONFIRMED central invoices — branch + date range, the list with count and
    sum, tick all or some, ONE confirm. Cleared = voided (logged, undoable). Logic: central.services.bulk_clear."""
    from apps.central import services as central
    from apps.core.money import format_amount
    branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
    src = request.POST if request.method == "POST" else request.GET
    loc = next((b for b in branches if b.code == src.get("branch")), branches[0] if branches else None)

    def day(name):
        try:
            return jalali.parse(src.get(name, "")) if src.get(name) else None
        except ValueError:
            return None
    start, end = day("from"), day("to")
    rows = list(central.unconfirmed_invoices(loc, start, end)) if loc else []
    action = request.POST.get("action", "")
    picked = [r for r in rows if str(r.pk) in request.POST.getlist("ids")] if request.method == "POST" else []
    if action == "undo":
        try:
            batch = request.POST.get("batch", "")
            if not batch.isdigit():
                raise services.BusinessError("این پاک‌سازی پیدا نشد.")
            n = len(central.undo_bulk_clear(request, int(batch)))
            messages.success(request, f"{n} فاکتور برگشت داده شد و دوباره «تأییدنشده» است.")
        except services.BusinessError as e:
            messages.error(request, str(e))
        return redirect(request.path)
    if action == "clear":
        try:
            _, done = central.bulk_clear(request, location=loc, ids=[r.pk for r in picked], start=start, end=end)
            messages.success(request, f"{len(done)} فاکتور تأییدنشده پاک شد (باطل، با سابقه): "
                                      f"{format_amount(sum(r.amount for r in done))} ریال. «برگشت» پایین همین صفحه است.")
            return redirect(request.path + f"?branch={loc.code}")
        except services.BusinessError as e:
            messages.error(request, str(e))
    return render(request, "owner/invoice_clear.html", {
        "branches": branches, "loc": loc, "start": start, "end": end, "rows": rows,
        "total": sum(r.amount for r in rows), "picked": picked if action == "review" else [],
        "picked_total": sum(r.amount for r in picked), "batches": central.bulk_clear_batches()})


# ------------------------------------------------------------------ T-090 (owner, D-106): «حذف مالک» + «برگشت»

def _safe_next(request, default):
    from django.utils.http import url_has_allowed_host_and_scheme
    back = request.GET.get("next") or request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        back = default
    return back


@owner_required
def record_delete(request, key, pk):
    """One confirm (date, amount, description + what goes with it) → the record leaves every list and every total.
    Owner only (owner_required; the service refuses anyone else too)."""
    from django.http import Http404
    from django.urls import reverse
    from . import delete as od
    if key not in od.KINDS:
        raise Http404
    obj = get_object_or_404(od.model_for(key), pk=pk)
    back = _safe_next(request, reverse("owner:dashboard"))
    if not od.can_delete(request.user, obj):
        messages.error(request, "این رکورد قبلاً حذف یا باطل شده است.")
        return redirect(back)
    if request.method == "POST" and request.POST.get("confirm") == "1":
        d = od.describe(obj)
        try:
            od.delete_record(request, obj)
        except services.BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"{d['kind']} {d['amount_text']} حذف شد. "
                                      "برگشت: «بیشتر» ← «حذف‌شده‌ها».")
        return redirect(back)
    return render(request, "owner/record_delete.html", {
        "d": od.describe(obj), "with": [od.describe(x) for x in od.linked(obj)], "back_url": back})


@owner_required
def deleted_list(request):
    """The owner's deletes, newest first, each with «برگشت» (once)."""
    from . import delete as od
    if request.method == "POST":
        try:
            n = od.restore(request, request.POST.get("batch", ""))
            messages.success(request, f"برگشت داده شد ({n} رکورد). همه‌ی جمع‌ها دوباره حساب شدند.")
        except services.BusinessError as e:
            messages.error(request, str(e))
        return redirect(request.path)
    return render(request, "owner/deleted_list.html", {"rows": od.batches()})
