"""T-076 (owner, D-096): business rules of «قرض کالا». Views call these functions; they never decide access or
compute remaining quantities themselves.

GOODS AND QUANTITY ONLY — no amount exists here and no money / balance / card / cash / debt function reads this app.

THE ONE RULE: the giver records, the receiver approves.
    loan    : recorded by the lender,   approved / rejected by the borrower
    return  : recorded by the borrower, approved / rejected by the lender
    change  : (edit / cancel of an APPROVED loan or return) requested by the recording side, approved by the other
Nobody approves their own record (a partner acts for several places: the person who recorded / last edited / asked
never approves it). The owner only views: every write function refuses the owner. Nothing counts before approval.
The acting place is the place whose page the user is on (`place`), like a partner's `acting_as` (D-071).
"""
import datetime
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.models import Location
from apps.core.names import named
from .models import GoodsLoan, GoodsLoanChange, GoodsLoanReturn, Status, format_qty

CS = GoodsLoanChange.CStatus
MAX_QTY = Decimal("999999999")


# ------------------------------------------------------------------ places and who may act

def places():
    """The 4 places, from the database: active branches with a dashboard, then the active central kitchen."""
    branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
    kitchen = list(Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True)[:1])
    return branches + kitchen


def place_by_code(code):
    return next((p for p in places() if p.code == code), None)


def can_view(user, place) -> bool:
    """Owner: every place. Partner: every place. Branch manager: own branch. Central manager: Central."""
    return place is not None and user.can_view_location(place)


def can_act(user, place) -> bool:
    """May record / approve AS `place`: that place's manager (a partner for any place). Never the owner (view only)."""
    if place is None or user.is_owner or not user.is_active:
        return False
    return place in places() and user.can_write_location(place)


def _own(user, obj) -> bool:
    return user.pk in (obj.created_by_id, obj.updated_by_id)


def parse_qty(raw) -> Decimal:
    s = jalali.to_ascii_digits(str(raw or "")).strip().replace("٫", ".").replace("/", ".").replace(",", "")
    try:
        q = Decimal(s)
    except InvalidOperation:
        raise BusinessError("مقدار را درست بنویسید (مثلاً ۲ یا ۲٫۵).")
    if not q.is_finite() or q <= 0:
        raise BusinessError("مقدار باید بیشتر از صفر باشد.")
    if q > MAX_QTY or q != q.quantize(Decimal("0.001")):
        raise BusinessError("مقدار حداکثر سه رقم اعشار دارد.")
    return q


def _check_date(d, not_before=None):
    if d is None:
        raise BusinessError("تاریخ را وارد کنید.")
    if d > timezone.localdate():
        raise BusinessError("تاریخ آینده قبول نیست.")
    if not_before and d < not_before:
        raise BusinessError("تاریخ برگشت نمی‌تواند پیش از تاریخ قرض باشد.")


# ------------------------------------------------------------------ quantities (never money)

def returned_qty(loan, statuses=(Status.APPROVED,), exclude=None) -> Decimal:
    qs = loan.returns.filter(status__in=statuses)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.aggregate(s=Sum("quantity"))["s"] or Decimal(0)


def remaining(loan) -> Decimal:
    """Open quantity = loan quantity − APPROVED returns (a pending return is not counted yet)."""
    return loan.quantity - returned_qty(loan)


def returnable(loan, exclude=None) -> Decimal:
    """What may still be recorded as returned: quantity − approved − pending returns (each counted once)."""
    return loan.quantity - returned_qty(loan, (Status.APPROVED, Status.PENDING), exclude)


def is_settled(loan) -> bool:
    return loan.status == Status.APPROVED and remaining(loan) <= 0


def open_change(obj):
    flt = {"loan_return": obj} if isinstance(obj, GoodsLoanReturn) else {"loan": obj, "loan_return__isnull": True}
    return GoodsLoanChange.objects.filter(status=CS.PENDING, **flt).first()


# ------------------------------------------------------------------ permission tests used by views and templates

def can_record_loan(user, place) -> bool:
    return can_act(user, place)


def can_edit_pending(user, obj, place) -> bool:
    """Before approval (or after a rejection) the recording side edits / cancels freely."""
    return (obj.status in (Status.PENDING, Status.REJECTED) and place == obj.recorder_place
            and can_act(user, place))


def can_review(user, obj, place) -> bool:
    """Approve / reject a pending loan or return: the receiving side only, never the person who recorded it."""
    if obj.status != Status.PENDING or place != obj.approver_place or not can_act(user, place):
        return False
    if isinstance(obj, GoodsLoanReturn) and obj.loan.status != Status.APPROVED:
        return False
    return not _own(user, obj)


def can_record_return(user, loan, place) -> bool:
    return (loan.status == Status.APPROVED and place == loan.borrower and can_act(user, place)
            and returnable(loan) > 0 and open_change(loan) is None)


def can_request_change(user, obj, place) -> bool:
    """After approval: the recording side asks for an edit / cancel (one open request at a time)."""
    if obj.status != Status.APPROVED or place != obj.recorder_place or not can_act(user, place):
        return False
    if isinstance(obj, GoodsLoanReturn) and obj.loan.status != Status.APPROVED:
        return False
    return open_change(obj) is None


def can_review_change(user, change, place) -> bool:
    target = change.target
    if change.status != CS.PENDING or place != target.approver_place or not can_act(user, place):
        return False
    return user.pk != change.created_by_id and not _own(user, target)


# ------------------------------------------------------------------ loans

def _stock_item(value):
    """T-101: the optional warehouse item (an Item, its id, or empty)."""
    if value in (None, "", "None"):
        return None
    from apps.warehouse.stock import stock_items
    pk = getattr(value, "pk", value)
    item = stock_items().filter(pk=int(pk)).first() if str(pk).isdigit() else None   # the same list as the form
    if item is None:
        raise BusinessError("کالای انبار پیدا نشد.")
    return item


def _validate_loan(data):
    item = _stock_item(data.get("stock_item"))
    goods, unit = (data.get("goods") or "").strip(), (data.get("unit") or "").strip()
    if item is not None:          # T-101: with a warehouse item the name and the unit are the item's (kg / piece)
        goods, unit = item.name, item.get_unit_display()
    if not goods:
        raise BusinessError("نام کالا را بنویسید.")
    if not unit:
        raise BusinessError("واحد را بنویسید (مثلاً کارتن، کیلو، عدد).")
    _check_date(data.get("loan_date"))
    return {"loan_date": data["loan_date"], "goods": goods[:120], "quantity": parse_qty(data.get("quantity")),
            "unit": unit[:30], "note": (data.get("note") or "").strip()[:300], "stock_item": item}


def _by_token(model, token):
    return model.objects.filter(client_token=token).first() if token else None


@transaction.atomic
def record_loan(request, *, place, borrower, data, token=None) -> GoodsLoan:
    """The LENDING place (`place`) records goods it gives to `borrower`. Waits for the borrower's approval."""
    user = request.user
    if not can_record_loan(user, place):
        raise BusinessError(named("فقط مکانی که کالا را می‌دهد قرض را ثبت می‌کند (مالک فقط می‌بیند)."))
    if borrower is None or borrower == place or borrower not in places():
        raise BusinessError("مکان گیرنده را درست انتخاب کنید.")
    dup = _by_token(GoodsLoan, token)
    if dup is not None:                                       # double click: the first one is the record
        return dup
    clean = _validate_loan(data)
    loan = GoodsLoan(lender=place, borrower=borrower, created_by=user, client_token=token or None, **clean)
    try:
        with transaction.atomic():
            loan.save()
    except IntegrityError:
        return GoodsLoan.objects.get(client_token=token)
    audit.log(request, "goods_loan.create", obj=loan, location=place, after=loan.snapshot(),
              summary=f"ثبت قرض کالا: {loan.goods} {format_qty(loan.quantity)} {loan.unit} از {place.name} به {borrower.name}")
    return loan


@transaction.atomic
def edit_pending(request, obj, place, data):
    """The recording side corrects a pending / rejected loan or return -> pending again."""
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not can_edit_pending(request.user, obj, place):
        raise BusinessError("این مورد را فقط طرف ثبت‌کننده، پیش از تأیید، اصلاح می‌کند.")
    before = obj.snapshot()
    if isinstance(obj, GoodsLoan):
        clean = _validate_loan(data)
    else:
        clean = _validate_return(obj.loan, data, exclude=obj)
    for k, v in clean.items():
        setattr(obj, k, v)
    obj.status, obj.review_note = Status.PENDING, ""
    obj.updated_by, obj.updated_at = request.user, timezone.now()
    obj.save()
    audit.log(request, f"{_code(obj)}.update", obj=obj, location=place, before=before, after=obj.snapshot(),
              summary=f"اصلاح {_label(obj)} پیش از تأیید")
    return obj


@transaction.atomic
def cancel_pending(request, obj, place, reason):
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not can_edit_pending(request.user, obj, place):
        raise BusinessError("این مورد را فقط طرف ثبت‌کننده، پیش از تأیید، لغو می‌کند.")
    reason = _reason(reason)
    before = obj.snapshot()
    obj.status, obj.cancel_reason = Status.CANCELLED, reason
    obj.updated_by, obj.updated_at = request.user, timezone.now()
    obj.save()
    audit.log(request, f"{_code(obj)}.cancel", obj=obj, location=place, before=before, after=obj.snapshot(),
              summary=f"لغو {_label(obj)} پیش از تأیید. دلیل: {reason}")
    return obj


@transaction.atomic
def approve(request, obj, place):
    """The receiving side approves a pending loan (borrower) or return (lender). Approving twice records nothing."""
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not can_review(request.user, obj, place):
        raise BusinessError("این مورد منتظر تأیید شما نیست (ثبت‌کننده نمی‌تواند خودش تأیید کند).")
    if isinstance(obj, GoodsLoanReturn) and obj.quantity > obj.loan.quantity - returned_qty(obj.loan, exclude=obj):
        raise BusinessError("مقدار برگشتی بیشتر از مانده‌ی قرض است.")
    before = obj.snapshot()
    obj.status, obj.review_note = Status.APPROVED, ""
    obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
    obj.save()
    audit.log(request, f"{_code(obj)}.approve", obj=obj, location=place, before=before, after=obj.snapshot(),
              summary=f"تأیید {_label(obj)}")
    return obj


@transaction.atomic
def reject(request, obj, place, reason):
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not can_review(request.user, obj, place):
        raise BusinessError("این مورد منتظر تأیید شما نیست.")
    reason = _reason(reason)
    before = obj.snapshot()
    obj.status, obj.review_note = Status.REJECTED, reason
    obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
    obj.save()
    audit.log(request, f"{_code(obj)}.reject", obj=obj, location=place, before=before, after=obj.snapshot(),
              summary=f"رد {_label(obj)}. دلیل: {reason}")
    return obj


# ------------------------------------------------------------------ returns (settlement)

def _validate_return(loan, data, exclude=None):
    _check_date(data.get("return_date"), not_before=loan.loan_date)
    q = parse_qty(data.get("quantity"))
    if q > returnable(loan, exclude):
        raise BusinessError(f"بیشتر از مانده نمی‌شود: حداکثر {format_qty(returnable(loan, exclude))} {loan.unit}.")
    return {"return_date": data["return_date"], "quantity": q, "note": (data.get("note") or "").strip()[:300]}


@transaction.atomic
def record_return(request, loan, place, data, token=None) -> GoodsLoanReturn:
    """The borrower (giving the goods back now) records a full or partial return; the lender approves it."""
    loan = GoodsLoan.objects.select_for_update().get(pk=loan.pk)
    dup = _by_token(GoodsLoanReturn, token)
    if dup is not None:
        return dup
    if not can_record_return(request.user, loan, place):
        raise BusinessError("برگشت را فقط مکانی که کالا را پس می‌دهد، برای قرض تأییدشده‌ی باز، ثبت می‌کند.")
    clean = _validate_return(loan, data)
    ret = GoodsLoanReturn(loan=loan, created_by=request.user, client_token=token or None, **clean)
    try:
        with transaction.atomic():
            ret.save()
    except IntegrityError:
        return GoodsLoanReturn.objects.get(client_token=token)
    audit.log(request, "goods_loan_return.create", obj=ret, location=place, after=ret.snapshot(),
              summary=f"ثبت برگشت قرض کالا: {loan.goods} {format_qty(ret.quantity)} {loan.unit} از {place.name} به {loan.lender.name}")
    return ret


# ------------------------------------------------------------------ edit / cancel after approval (two sides)

@transaction.atomic
def request_change(request, obj, place, kind, data=None, reason=""):
    obj = type(obj).objects.select_for_update().get(pk=obj.pk)
    if not can_request_change(request.user, obj, place):
        raise BusinessError("اصلاح / لغو بعد از تأیید را فقط طرف ثبت‌کننده درخواست می‌کند (یک درخواست باز در هر زمان).")
    reason = _reason(reason) if kind == GoodsLoanChange.Kind.CANCEL else (reason or "").strip()[:300]
    payload = {}
    if kind == GoodsLoanChange.Kind.CANCEL:
        _check_cancel(obj)
    else:
        clean = _validate_loan(data) if isinstance(obj, GoodsLoan) else _validate_return(obj.loan, data, exclude=obj)
        if isinstance(obj, GoodsLoan):
            _check_loan_qty(obj, clean["quantity"])
        payload = {k: (v.isoformat() if hasattr(v, "isoformat") else (v.pk if hasattr(v, "pk") else
                                                                       ("" if v is None else str(v))))
                   for k, v in clean.items()}
    try:
        with transaction.atomic():           # DB constraint: one pending request per loan / return (two clicks at once)
            ch = GoodsLoanChange.objects.create(loan=obj if isinstance(obj, GoodsLoan) else obj.loan,
                                                loan_return=obj if isinstance(obj, GoodsLoanReturn) else None,
                                                kind=kind, data=payload, reason=reason, created_by=request.user)
    except IntegrityError:
        raise BusinessError("برای این مورد یک درخواست باز هست؛ منتظر پاسخ طرف مقابل بمانید.")
    audit.log(request, "goods_loan.change_request", obj=ch, location=place, before=obj.snapshot(), after=ch.snapshot(),
              summary=f"درخواست {ch.get_kind_display()} {_label(obj)} (منتظر تأیید {obj.approver_place.name})")
    return ch


def _check_cancel(obj):
    if isinstance(obj, GoodsLoan) and returned_qty(obj, (Status.APPROVED, Status.PENDING)) > 0:
        raise BusinessError("این قرض برگشت ثبت‌شده دارد؛ اول برگشت‌ها را لغو کنید.")


def _check_loan_qty(loan, q):
    used = returned_qty(loan, (Status.APPROVED, Status.PENDING))
    if q < used:
        raise BusinessError(f"مقدار نمی‌تواند کمتر از برگشت‌های ثبت‌شده ({format_qty(used)} {loan.unit}) باشد.")


@transaction.atomic
def approve_change(request, change, place):
    change = GoodsLoanChange.objects.select_for_update().get(pk=change.pk)
    if not can_review_change(request.user, change, place):
        raise BusinessError("این درخواست منتظر تأیید شما نیست (درخواست‌کننده نمی‌تواند خودش تأیید کند).")
    obj = type(change.target).objects.select_for_update().get(pk=change.target.pk)
    before = obj.snapshot()
    if change.kind == GoodsLoanChange.Kind.CANCEL:
        _check_cancel(obj)
        obj.status, obj.cancel_reason = Status.CANCELLED, change.reason
    else:
        d = dict(change.data)
        date_key = "loan_date" if isinstance(obj, GoodsLoan) else "return_date"
        d[date_key] = datetime.date.fromisoformat(d[date_key])
        if isinstance(obj, GoodsLoan) and "stock_item" not in d:     # a request made before T-101 keeps the item
            d["stock_item"] = obj.stock_item_id
        clean = _validate_loan(d) if isinstance(obj, GoodsLoan) else _validate_return(obj.loan, d, exclude=obj)
        if isinstance(obj, GoodsLoan):
            _check_loan_qty(obj, clean["quantity"])
        elif clean["quantity"] > obj.loan.quantity - returned_qty(obj.loan, exclude=obj):
            raise BusinessError("مقدار برگشتی بیشتر از مانده‌ی قرض است.")
        for k, v in clean.items():
            setattr(obj, k, v)
    obj.updated_by, obj.updated_at = change.created_by, timezone.now()
    obj.save()
    change.status, change.reviewed_by, change.reviewed_at = CS.APPROVED, request.user, timezone.now()
    change.save()
    audit.log(request, "goods_loan.change_approve", obj=obj, location=place, before=before, after=obj.snapshot(),
              summary=f"تأیید {change.get_kind_display()} {_label(obj)}")
    return obj


@transaction.atomic
def reject_change(request, change, place, reason):
    change = GoodsLoanChange.objects.select_for_update().get(pk=change.pk)
    if not can_review_change(request.user, change, place):
        raise BusinessError("این درخواست منتظر تأیید شما نیست.")
    reason = _reason(reason)
    before = change.snapshot()
    change.status, change.review_note = CS.REJECTED, reason
    change.reviewed_by, change.reviewed_at = request.user, timezone.now()
    change.save()
    audit.log(request, "goods_loan.change_reject", obj=change, location=place, before=before, after=change.snapshot(),
              summary=f"رد درخواست {change.get_kind_display()} {_label(change.target)}. دلیل: {reason}")
    return change


# ------------------------------------------------------------------ lists for a place (display only)

def loans_of(place):
    return (GoodsLoan.objects.filter(Q(lender=place) | Q(borrower=place))
            .select_related("lender", "borrower", "created_by").prefetch_related("returns", "changes"))


def decorate(loan, user, place):
    """Attach display facts for `place`'s page: direction, remaining, waiting items and allowed actions."""
    loan.we_owe = loan.borrower_id == place.pk           # «ما بدهکاریم» (we received the goods)
    loan.other = loan.lender if loan.we_owe else loan.borrower
    loan.remaining = remaining(loan)
    loan.remaining_label = format_qty(loan.remaining)
    loan.settled = loan.status == Status.APPROVED and loan.remaining <= 0
    loan.change = open_change(loan)
    loan.rets = list(loan.returns.all())
    for r in loan.rets:
        r.change = open_change(r)
        r.can_review = can_review(user, r, place)
        r.can_edit = can_edit_pending(user, r, place)
        r.can_change = can_request_change(user, r, place)
        r.can_review_change = bool(r.change and can_review_change(user, r.change, place))
    loan.can_review = can_review(user, loan, place)
    loan.can_edit = can_edit_pending(user, loan, place)
    loan.can_change = can_request_change(user, loan, place)
    loan.can_return = can_record_return(user, loan, place)
    loan.can_review_change = bool(loan.change and can_review_change(user, loan.change, place))
    # items waiting for me (loan + its returns + change requests) — counted like waiting_count
    loan.waiting_n = (int(loan.can_review) + int(loan.can_review_change)
                      + sum(int(r.can_review) + int(r.can_review_change) for r in loan.rets))
    loan.waiting_me = loan.waiting_n > 0
    return loan


def boxes(user, place):
    """«قرض کالا» of `place`: one box per other place. For a branch the FIRST and main box is Central, then the
    other branches (smaller). Each box: open loans (direction «ما بدهکاریم» / «ما طلبکاریم»), and the settled
    history. Cancelled records are listed only in the history."""
    others = [p for p in places() if p != place]
    others.sort(key=lambda p: (p.kind != Location.Kind.KITCHEN, p.sort_order, p.pk))
    loans = [decorate(l, user, place) for l in loans_of(place)]
    out = []
    for o in others:
        mine = [l for l in loans if l.other.pk == o.pk]
        out.append({"place": o, "main": o.kind == Location.Kind.KITCHEN and place.kind == Location.Kind.BRANCH,
                    "open": [l for l in mine if not l.settled and l.status != Status.CANCELLED],
                    "closed": [l for l in mine if l.settled or l.status == Status.CANCELLED],
                    "waiting": sum(l.waiting_n for l in mine)})
    return out


def waiting_count(user, place) -> int:
    """Items waiting for THIS user's approval as `place` (badge on «قرض کالا»). Owner: 0 (view only)."""
    if not can_act(user, place):
        return 0
    n = sum(1 for l in GoodsLoan.objects.filter(borrower=place, status=Status.PENDING) if can_review(user, l, place))
    n += sum(1 for r in GoodsLoanReturn.objects.filter(loan__lender=place, status=Status.PENDING).select_related("loan")
             if can_review(user, r, place))
    for ch in GoodsLoanChange.objects.filter(status=CS.PENDING).filter(
            Q(loan_return__isnull=True, loan__borrower=place) | Q(loan_return__isnull=False, loan__lender=place)
    ).select_related("loan", "loan_return", "loan_return__loan"):
        n += can_review_change(user, ch, place)
    return n


# ------------------------------------------------------------------ helpers

def _reason(reason):
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise BusinessError("دلیل را بنویسید.")
    return reason[:300]


def _code(obj):
    return "goods_loan_return" if isinstance(obj, GoodsLoanReturn) else "goods_loan"


def _label(obj):
    loan = obj.loan if isinstance(obj, GoodsLoanReturn) else obj
    what = "برگشت قرض کالا" if isinstance(obj, GoodsLoanReturn) else "قرض کالا"
    return f"{what} «{loan.goods}» {format_qty(obj.quantity)} {loan.unit}"
