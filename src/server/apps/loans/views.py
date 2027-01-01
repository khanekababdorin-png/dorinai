"""T-076 (owner, D-096): «قرض کالا» pages. Access is decided on the server (services.can_view / can_act and the
finer services.can_* rules); the page only hides buttons. The URL's place is the place the user acts as."""
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.branch.services import BusinessError
from apps.core import once, prewarn
from apps.core.models import AuditLog
from apps.warehouse import prechecks
from . import services
from .forms import UNITS, LoanForm, ReasonForm, ReturnForm
from .models import GoodsLoan, GoodsLoanChange, GoodsLoanReturn, Status


def _place(request, code):
    place = services.place_by_code(code)
    if place is None or not services.can_view(request.user, place):
        raise Http404
    request.location = place          # the menu of that place (a partner on a branch sees the branch's menu)
    return place


def _writer(request, code):
    place = _place(request, code)
    if not services.can_act(request.user, place):
        raise PermissionDenied                     # the owner only views; other places never act here
    return place


def _back(request, place):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return reverse("loans:place", args=[place.code])


def _obj(place, kind, pk):
    if kind == "loan":
        obj = get_object_or_404(GoodsLoan.objects.select_related("lender", "borrower"), pk=pk)
        loan = obj
    elif kind == "return":
        obj = get_object_or_404(GoodsLoanReturn.objects.select_related("loan__lender", "loan__borrower"), pk=pk)
        loan = obj.loan
    else:
        raise Http404
    if place.pk not in (loan.lender_id, loan.borrower_id):
        raise Http404
    return obj


@login_required
def home(request):
    """Owner: every place's loans (view only). Others: their own place (a partner: the first place)."""
    user = request.user
    if user.is_owner:
        return render(request, "loans/overview.html", {
            "places": services.places(),
            "loans": [services.decorate(l, user, l.lender) for l in
                      GoodsLoan.objects.exclude(status=Status.CANCELLED).select_related("lender", "borrower")
                      .prefetch_related("returns", "changes")],
        })
    for p in services.places():
        if services.can_view(user, p):
            return redirect("loans:place", code=p.code)
    raise Http404


def place_context(request, place, back=None):
    """The boxes of `place` — used by this page and by the 4th title of «حساب با مرکزی»."""
    user = request.user
    return {"place": place, "loan_boxes": services.boxes(user, place),
            "loan_can_record": services.can_record_loan(user, place),
            "loan_waiting": services.waiting_count(user, place), "loan_back": back or request.get_full_path()}


@login_required
def place(request, code):
    p = _place(request, code)
    ctx = place_context(request, p)
    ctx["tabs"] = [x for x in services.places() if services.can_view(request.user, x)]
    return render(request, "loans/place.html", ctx)


@login_required
def new(request, code):
    p = _writer(request, code)
    others = [x for x in services.places() if x != p]
    form = LoanForm(request.POST or None, others=others)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            token = request.POST.get("client_token") or None
            repeat = once.find(GoodsLoan, token, request.user) is not None
            with transaction.atomic():
                loan = services.record_loan(request, place=p, borrower=services.place_by_code(d["borrower"]), data=d,
                                            token=token)
                prewarn.saved(request, loan, prechecks.loan(request.user, loan), p, repeat=repeat)                 # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "قرض کالا ثبت شد و منتظر تأیید مکان گیرنده است.")
            return redirect(_back(request, p))
    return render(request, "loans/form.html", {
        "form": form, "place": p, "title": f"ثبت قرض کالا — {p.name} می‌دهد", "units": UNITS,
        "token": uuid.uuid4().hex, "back_url": _back(request, p), "submit": "ثبت قرض"})


@login_required
def detail(request, code, pk):
    p = _place(request, code)
    loan = services.decorate(_obj(p, "loan", pk), request.user, p)
    ids = [str(loan.pk)]
    history = AuditLog.objects.filter(object_type="GoodsLoan", object_id=str(loan.pk)) | AuditLog.objects.filter(
        object_type="GoodsLoanReturn", object_id__in=[str(r.pk) for r in loan.rets]) | AuditLog.objects.filter(
        object_type="GoodsLoanChange", object_id__in=[str(c.pk) for c in loan.changes.all()])
    return render(request, "loans/detail.html", {
        "place": p, "loan": loan, "ids": ids, "history": history.select_related("actor").order_by("-created_at"),
        "changes": loan.changes.select_related("created_by", "reviewed_by", "loan_return"),
        "token": uuid.uuid4().hex, "back_url": _back(request, p)})


@login_required
def edit(request, code, kind, pk):
    """Pending / rejected: the recording side edits freely. Approved: an edit REQUEST the other side approves."""
    p = _writer(request, code)
    obj = _obj(p, kind, pk)
    after_approval = obj.status == Status.APPROVED
    allowed = services.can_request_change(request.user, obj, p) if after_approval else services.can_edit_pending(request.user, obj, p)
    if not allowed:
        raise PermissionDenied
    fields = obj.FIELDS
    initial = {k: getattr(obj, k) for k in fields}
    initial["quantity"] = services.format_qty(obj.quantity)
    Form = ReturnForm if kind == "return" else LoanForm
    form = Form(request.POST or None, initial=initial, **({} if kind == "return" else {"fixed_borrower": True}))
    if request.method == "POST" and form.is_valid():
        try:
            old = {"qty": services.parse_qty(obj.quantity), "date": getattr(obj, fields[0])}
            new = {"qty": services.parse_qty(form.cleaned_data["quantity"]), "date": form.cleaned_data[fields[0]]}
            with transaction.atomic():
                asked = None
                if after_approval:
                    asked = services.request_change(request, obj, p, GoodsLoanChange.Kind.EDIT, form.cleaned_data)
                else:
                    services.edit_pending(request, obj, p, form.cleaned_data)
                warns = [] if kind == "return" else prechecks.loan(request.user, obj, new["qty"], new["date"])
                prewarn.saved(request, obj, prewarn.changed(old, new, warns), p, entered=asked)                      # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "درخواست اصلاح ثبت شد؛ تا تأیید طرف مقابل، همان مقدار قبلی می‌ماند."
                             if after_approval else "اصلاح شد و دوباره منتظر تأیید طرف مقابل است.")
            return redirect(_back(request, p))
    loan = obj.loan if kind == "return" else obj
    return render(request, "loans/form.html", {
        "form": form, "place": p, "units": UNITS, "back_url": _back(request, p),
        "title": ("درخواست اصلاح" if after_approval else "اصلاح") + (" برگشت" if kind == "return" else " قرض کالا")
                 + f" — {loan.goods}",
        "submit": "ثبت درخواست اصلاح" if after_approval else "ذخیره"})


@login_required
def cancel(request, code, kind, pk):
    p = _writer(request, code)
    obj = _obj(p, kind, pk)
    after_approval = obj.status == Status.APPROVED
    allowed = services.can_request_change(request.user, obj, p) if after_approval else services.can_edit_pending(request.user, obj, p)
    if not allowed:
        raise PermissionDenied
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            if after_approval:
                services.request_change(request, obj, p, GoodsLoanChange.Kind.CANCEL, reason=form.cleaned_data["reason"])
            else:
                services.cancel_pending(request, obj, p, form.cleaned_data["reason"])
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "درخواست لغو ثبت شد؛ بعد از تأیید طرف مقابل لغو می‌شود." if after_approval
                             else "لغو شد (حذف نشده و در سوابق می‌ماند).")
            return redirect(_back(request, p))
    return render(request, "loans/reason.html", {
        "form": form, "place": p, "back_url": _back(request, p), "danger": True,
        "title": "درخواست لغو" if after_approval else "لغو", "what": _what(obj)})


@login_required
@require_POST
def approve(request, code, kind, pk):
    p = _writer(request, code)
    obj = _obj(p, kind, pk)
    try:
        services.approve(request, obj, p)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "تأیید شد.")
    return redirect(_back(request, p))


@login_required
def reject(request, code, kind, pk):
    p = _writer(request, code)
    obj = _obj(p, kind, pk)
    if not services.can_review(request.user, obj, p):
        raise PermissionDenied
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject(request, obj, p, form.cleaned_data["reason"])
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "رد شد؛ ثبت‌کننده دلیل را می‌بیند.")
            return redirect(_back(request, p))
    return render(request, "loans/reason.html", {"form": form, "place": p, "back_url": _back(request, p),
                                                 "title": "رد", "what": _what(obj)})


@login_required
def return_new(request, code, pk):
    p = _writer(request, code)
    loan = _obj(p, "loan", pk)
    if not services.can_record_return(request.user, loan, p):
        raise PermissionDenied
    form = ReturnForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            token = request.POST.get("client_token") or None
            repeat = once.find(GoodsLoanReturn, token, request.user) is not None
            with transaction.atomic():
                ret = services.record_return(request, loan, p, form.cleaned_data, token=token)
                prewarn.saved(request, ret, prechecks.leaves_stock(request.user, p, loan.stock_item, ret.return_date, ret.quantity, "برگشت",
                                                                   counted=False) + [prewarn.old_day(ret.return_date)],
                              p, repeat=repeat)                                                      # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"برگشت ثبت شد و منتظر تأیید {loan.lender.name} است.")
            return redirect(_back(request, p))
    return render(request, "loans/form.html", {
        "form": form, "place": p, "back_url": _back(request, p), "token": uuid.uuid4().hex, "submit": "ثبت برگشت",
        "title": f"برگشت کالا به {loan.lender.name} — {loan.goods}",
        "hint": f"مانده: {services.format_qty(services.returnable(loan))} {loan.unit}"})


def _change(p, pk):
    ch = get_object_or_404(GoodsLoanChange.objects.select_related("loan", "loan_return"), pk=pk)
    if p.pk not in (ch.loan.lender_id, ch.loan.borrower_id):
        raise Http404
    return ch


@login_required
@require_POST
def change_approve(request, code, pk):
    p = _writer(request, code)
    ch = _change(p, pk)
    try:
        services.approve_change(request, ch, p)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "درخواست تأیید و اعمال شد.")
    return redirect(_back(request, p))


@login_required
def change_reject(request, code, pk):
    p = _writer(request, code)
    ch = _change(p, pk)
    if not services.can_review_change(request.user, ch, p):
        raise PermissionDenied
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_change(request, ch, p, form.cleaned_data["reason"])
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "درخواست رد شد؛ همان مقدار قبلی می‌ماند.")
            return redirect(_back(request, p))
    return render(request, "loans/reason.html", {"form": form, "place": p, "back_url": _back(request, p),
                                                 "title": "رد درخواست", "what": _what(ch.target)})


def _what(obj):
    loan = obj.loan if isinstance(obj, GoodsLoanReturn) else obj
    pre = "برگشت " if isinstance(obj, GoodsLoanReturn) else ""
    return f"{pre}{loan.goods} — {services.format_qty(obj.quantity)} {loan.unit} — {loan.lender.name} → {loan.borrower.name}"
