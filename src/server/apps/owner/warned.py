"""T-111 (owner, request 38) — «ثبت با وجود هشدار»: what was recorded, the figures behind each warning, where to open it
and what happened to it later. OWNER ONLY (apps.owner.views); read only: nothing here changes or calculates a figure.

* describe(obj) ... what a record IS, in plain words (kind, title, amount, card or cash, day). Used twice: `stored` keeps
                    it at the moment of the warning (core.WarningDetail, called by core.prewarn), and the page reads the
                    record again to see whether it is still the same.
* url_of(obj) ..... the page of that record on its own day and branch, where the usual edit and void are.
* rows(logs) ...... the items of the page. What an item saved before T-111 did not store is said («آن زمان ثبت نشده»),
                    except what the edit log itself kept (`before` of the first later edit); never guessed."""
import logging
from datetime import date, timedelta

from django.urls import NoReverseMatch, reverse

from apps.core import jalali
from apps.core.prewarn import PLAIN, rial

logger = logging.getLogger(__name__)

NOT_STORED = "آن زمان ثبت نشده"
# warnings that are about a figure: an old one without its figures says so
_FIGURES = {"amount_far", "balance", "qty_far", "price_far", "over_debt", "staff", "size_far", "below_cost", "count_far",
            "dish_row", "pack_row", "stock_negative", "cash_far", "old_day", "duplicate", "similar"}
# edit-log actions after which the record is no longer what was entered (voids are read from the record itself)
_EDITS = (".update", ".record_edit", ".change_approve", ".version", ".skewers", ".salary", ".salary_correction",
          ".override", ".money_undo", ".priced", "warehouse.item.update")


def _names(*parts):
    return " — ".join(str(p) for p in parts if p)


def _place(loc):
    return "" if loc is None else "مرکزی" if loc.kind == loc.Kind.KITCHEN else f"شعبه {loc.name}"


def _card(source):
    return source.card_label if source is not None else ""


def _num(x):
    return jalali.to_fa_digits(f"{x.normalize():f}").replace(".", "٫")


# ------------------------------------------------------------------ what a record is: (kind, title, amount, card, day)

def _expense(o):
    from apps.branch.models import Expense
    from apps.personnel.services import staff_payment_title
    staff = staff_payment_title(o)
    amount = o.amount
    if staff and o.staff_split:                     # T-042: two rows = one payment
        amount = sum(Expense.objects.filter(staff_split=o.staff_split, location=o.location_id, is_void=o.is_void)
                     .values_list("amount", flat=True)) or o.amount
    return ("پرداخت به پرسنل" if staff else "هزینه",
            staff or (o.description if o.category in ("", o.description) else _names(o.category, o.description)),
            amount, _card(o.payment_source), o.expense_date)


def _central_payment(o):
    source = o.expense.payment_source if o.expense_id else None
    return ("پرداخت به مرکزی", o.note or ("" if source else o.source_label), o.amount,
            _card(source) if source else "پوز", o.paid_on)


def _goods_exit(o):
    from apps.core.names import letter_name
    return "خروج کالا", _names(letter_name(o.title), o.item.name, o.qty_text), o.value, "", o.exit_date


def _entry(o):
    return o.kind_name, _names(o.counterparty.name, o.description), o.amount, _card(o.payment_source), o.entry_date


def _branch_invoice(o):
    from apps.warehouse import bought
    e = o.expense if o.expense_id else None
    return ("فاکتور خرید شعبه", _names(o.supplier, f"شماره {o.number}" if o.number else ""), o.total,
            _card(e.payment_source) if e is not None else bought.STATE_TEXT.get(bought.state_of(o), ""), o.invoice_date)


def _loan(o):
    return "قرض کالا", f"{o.goods} از {_place(o.lender)} به {_place(o.borrower)}", None, "", o.loan_date


def _loan_change(o):
    day = (o.data or {}).get("loan_date") or (o.data or {}).get("return_date")
    return ("درخواست اصلاح قرض کالا", o.loan.goods, None, "", date.fromisoformat(day) if day else None)


def _sales_gap(o):
    return "فاکتور کم فایل فروش", f"شماره {jalali.to_fa_digits(o.number)} — {o.get_what_display()}", None, "", o.day


def _dish(o):
    from apps.warehouse.dishes import shown_name
    return "آنالیز غذا", shown_name(o.dish.code, o.dish), None, "", None


def _closing(o):
    return "گزارش صندوق", o.get_shift_display(), None, "", o.business_date


DESCRIBE = {
    "branch.expense": _expense,
    "branch.cashclosing": _closing,
    "branch.cashclosingvalue": lambda o: ("ردیف گزارش صندوق", o.field.label, o.amount, "", o.closing.business_date),
    "branch.cashclosingpersonline": lambda o: ("ردیف «اشخاص» گزارش صندوق", o.person.pos_label, o.amount, "", o.closing.business_date),
    "branch.receivable": lambda o: ("طلب (وجه مانده)", o.customer_label, o.amount, "", o.created_on),
    "branch.receivablepayment": lambda o: ("وصول طلب", o.receivable.customer_label, o.amount, "", o.paid_on),
    "central.centralinvoice": lambda o: ("فاکتور مرکزی", _names(o.description, f"شماره {o.external_ref}" if o.external_ref else ""),
                                         o.amount, "", o.invoice_date),
    "central.centralinvoicechange": lambda o: ("پیشنهاد اصلاح فاکتور مرکزی", o.description, o.amount, "", o.invoice_date),
    "central.centralreturn": lambda o: ("برگشت کالا به مرکزی", o.description, o.amount, "", o.return_date),
    "central.centralpayment": _central_payment,
    "central.centralopening": lambda o: ("شروع حساب با مرکزی", o.get_direction_display(), o.amount, "", o.start_date),
    "finance.sourceexit": lambda o: ("خروج", _names(o.get_title_display(), o.note), o.amount, _card(o.source), o.exit_date),
    "finance.goodsexit": _goods_exit,
    "finance.shareopening": lambda o: ("شروع حساب سهم", o.group.name, None, "", o.start_date),
    "finance.sourceopening": lambda o: ("شروع موجودی کارت", "", o.amount, _card(o.source), o.start_date),
    "finance.sourcerealbalance": lambda o: ("موجودی واقعی کارت", o.note, o.amount, _card(o.source), o.day),
    "parties.counterpartyentry": _entry,
    "parties.counterpartyopening": lambda o: ("شروع حساب طرف‌حساب", _names(o.counterparty.name, o.direction_label), o.amount, "", o.start_date),
    "parties.barat": lambda o: ("تسویه با تأمین‌کننده‌ی مرکزی", _names(o.account.counterparty.name, o.description), o.amount, "", o.barat_date),
    "parties.counterparty": lambda o: ("طرف‌حساب", o.name, None, "", None),
    "personnel.employee": lambda o: ("کارمند (حقوق ماهانه)", o.full_name, o.monthly_salary, "", None),
    "personnel.salaryadjustment": lambda o: (f"{o.get_kind_display()} کارمند", _names(o.employee.full_name, o.description), o.amount, "", o.day),
    "personnel.attendance": lambda o: ("حضور و غیاب", o.employee.full_name, None, "", None),
    "loans.goodsloan": _loan,
    "loans.goodsloanreturn": lambda o: ("برگشت قرض کالا", o.loan.goods, None, "", o.return_date),
    "loans.goodsloanchange": _loan_change,
    "home.contestperiod": lambda o: ("فروش ماه‌های مسابقه", "", None, "", None),
    "salesfiles.gapanswer": _sales_gap,
    "warehouse.purchase": lambda o: ("خرید کالای مرکزی", o.entry.counterparty.name, o.entry.amount, "", o.entry.entry_date),
    "warehouse.branchinvoice": _branch_invoice,
    "warehouse.stockcount": lambda o: ("شمارش انبار", o.item.name, None, "", o.day),
    "warehouse.stockwaste": lambda o: ("ضایعات", _names(o.item.name, o.reason), None, "", o.day),
    "warehouse.backwaste": lambda o: ("پشت‌چرخی", "", None, "", o.day),
    "warehouse.item": lambda o: ("تعریف کالای انبار", o.name, None, "", None),
    "warehouse.itemgroup": lambda o: ("گروه کالا", o.name, None, "", None),
    "warehouse.dish": lambda o: ("غذا", o.shown_name or o.name or o.code, None, "", None),
    "warehouse.dishversion": _dish,
    "warehouse.packversion": lambda o: ("کیسه و ظرف هر فاکتور", o.get_part_display(), None, "", None),
}


def _quantity(o) -> str:
    """Goods have a quantity in place of an amount."""
    label = o._meta.label_lower
    if label in ("warehouse.stockcount", "warehouse.stockwaste"):
        from apps.warehouse.stock import describe as stock_describe
        return stock_describe(o)["amount_text"]
    if label == "warehouse.backwaste":
        return f"{_num(o.kg)} کیلو"
    if label in ("loans.goodsloan", "loans.goodsloanreturn"):
        return f"{o.qty_label} {o.unit}"
    if label == "loans.goodsloanchange" and (o.data or {}).get("quantity"):
        from apps.loans.models import format_qty
        return f"{format_qty(o.data['quantity'])} {(o.data or {}).get('unit') or o.loan.unit}"
    return ""


def describe(obj) -> dict:
    """{kind, title, amount (rial or None), qty, card, day (ISO or None)} of a record; names as they read today."""
    make = DESCRIBE.get(obj._meta.label_lower)
    kind, title, amount, card, day = make(obj) if make else (str(obj._meta.verbose_name), str(obj), None, "", None)
    return {"kind": str(kind), "title": str(title or "")[:300], "amount": amount, "qty": _quantity(obj), "card": str(card),
            "day": day.isoformat() if day else None}


def stored(obj, entered=None) -> dict:
    """What is kept with a new warning. A description never stops the saving of a record: a failure is logged and the
    page says the details were not stored."""
    try:
        out = describe(entered if entered is not None else obj)
        if entered is not None:
            out["proposal"] = [entered._meta.label_lower, entered.pk]
        return out
    except Exception:
        logger.exception("warning detail of %s %s", obj._meta.label, obj.pk)
        return {}


# ------------------------------------------------------------------ where it opens

def _day(d):
    return f"?date={jalali.format_input(d)}" if d else ""


def _loan_url(loan):
    return reverse("loans:detail", args=[loan.lender.code, loan.pk])


def _entry_url(o):
    """A payment from a card: that card's page on its day; anything else: the supplier's account, with its edit and void."""
    acc, src = o.account, o.payment_source
    if src is not None:
        return reverse("finance:card", args=[src.location.code, src.pk]) + _day(o.entry_date) + "#entries"
    return reverse("owner:party_account", args=[acc.pk]) if acc.is_central else reverse("parties:supplier", args=[acc.location.code, acc.pk])


def _adjustment_url(o):
    from apps.personnel.services import month_of
    jy, jm = month_of(o.day)
    return reverse("personnel:adjustments", args=[o.employee.location.code, o.employee_id, jy, jm])


def _waste_url(o):
    if o.is_void:
        return reverse("warehouse:waste", args=[o.location.code]) + _day(o.day)
    return reverse("warehouse:waste_edit", args=[o.location.code, o.pk])


def _purchase_url(o):
    return (reverse("owner:party_account", args=[o.entry.account_id]) if o.entry.is_void
            else reverse("office:goods_edit", args=[o.pk]))


def _cash(loc, day):
    return reverse("branch:cash", args=[loc.code]) + _day(day)


OPEN = {
    "branch.expense": lambda o: reverse("finance:card", args=[o.location.code, o.payment_source_id]) + _day(o.expense_date) + "#entries",
    "branch.cashclosing": lambda o: _cash(o.location, o.business_date),
    "branch.cashclosingvalue": lambda o: _cash(o.closing.location, o.closing.business_date),
    "branch.cashclosingpersonline": lambda o: _cash(o.closing.location, o.closing.business_date),
    "branch.receivable": lambda o: reverse("branch:receivable_detail", args=[o.location.code, o.pk]),
    "branch.receivablepayment": lambda o: reverse("branch:receivable_detail", args=[o.receivable.location.code, o.receivable_id]),
    "central.centralinvoice": lambda o: reverse("central:invoice_detail", args=[o.location.code, o.pk]),
    "central.centralreturn": lambda o: reverse("central:return_detail", args=[o.location.code, o.pk]),
    "central.centralpayment": lambda o: reverse("central:payment_detail", args=[o.location.code, o.pk]),
    "central.centralopening": lambda o: reverse("owner:central_opening", args=[o.location.code]),
    "finance.sourceexit": lambda o: reverse("finance:card", args=[o.location.code, o.source_id]) + _day(o.exit_date) + "#entries",
    "finance.goodsexit": lambda o: reverse("exits:goods") + _day(o.exit_date),
    "finance.shareopening": lambda o: reverse("exits:share_settings", args=[o.group.code]),
    "finance.sourceopening": lambda o: reverse("owner:source_opening", args=[o.source_id]),
    "finance.sourcerealbalance": lambda o: reverse("finance:card", args=[o.source.location.code, o.source_id]) + _day(o.day) + "#summary",
    "parties.counterpartyentry": _entry_url,
    "parties.counterpartyopening": lambda o: reverse("owner:party_account", args=[o.account_id]),
    "parties.barat": lambda o: reverse("central:payment_detail", args=[o.location.code, o.central_payment_id]),
    "parties.counterparty": lambda o: reverse("owner:party_detail", args=[o.pk]),
    "personnel.employee": lambda o: reverse("personnel:detail", args=[o.location.code, o.pk]),
    "personnel.salaryadjustment": _adjustment_url,
    "personnel.attendance": lambda o: reverse("personnel:detail", args=[o.employee.location.code, o.employee_id]),
    "loans.goodsloan": _loan_url,
    "loans.goodsloanreturn": lambda o: _loan_url(o.loan),
    "home.contestperiod": lambda o: reverse("home:contest"),
    "salesfiles.gapanswer": lambda o: reverse("sales:gaps", args=[o.file.location.code]) + _day(o.day),
    "warehouse.purchase": _purchase_url,
    "warehouse.branchinvoice": lambda o: reverse("warehouse:bought_one", args=[o.location.code, o.pk]),
    "warehouse.stockcount": lambda o: reverse("warehouse:count", args=[o.location.code]) + _day(o.day) + f"&g={o.item.group_id}",
    "warehouse.stockwaste": _waste_url,
    "warehouse.backwaste": lambda o: reverse("warehouse:waste", args=[o.location.code]) + _day(o.day) + "&kind=back",
    "warehouse.item": lambda o: reverse("warehouse:item", args=[o.pk]),
    "warehouse.itemgroup": lambda o: reverse("warehouse:group", args=[o.pk]),
    "warehouse.dish": lambda o: reverse("warehouse:dish", args=[o.code]),
    "warehouse.dishversion": lambda o: reverse("warehouse:dish", args=[o.dish.code]),
    "warehouse.packversion": lambda o: reverse("warehouse:packs") + f"#pack-{o.part}",
}


def url_of(obj) -> str:
    make = OPEN.get(obj._meta.label_lower)
    if make is not None:
        try:
            return make(obj)
        except NoReverseMatch:
            logger.exception("no page for %s %s", obj._meta.label, obj.pk)
    from .record_edit import key_for
    key = key_for(obj)
    return reverse("owner:record_edit", args=[key, obj.pk]) if key else ""


# ------------------------------------------------------------------ the record behind a log line

def _models():
    """{class name, as the edit log stores it: model}"""
    from django.apps import apps
    return {m.__name__: m for m in apps.get_models() if m._meta.label_lower in DESCRIBE or m.__module__.startswith("apps.")}


def record_of(log, models=None):
    """The record of a warning as it is now, or None."""
    model = (models or _models()).get(log.object_type)
    return model.objects.filter(pk=log.object_id).first() if model is not None and log.object_id.isdigit() else None


# ------------------------------------------------------------------ the items of the page

def _as_day(iso):
    try:
        return date.fromisoformat(str(iso)[:10]) if iso else None
    except ValueError:
        return None


def _money_line(rec) -> str:
    """Amount (or quantity), card and day in one line — for «اکنون …»."""
    day = _as_day(rec.get("day"))
    return "، ".join(x for x in (rial(rec["amount"]) if rec.get("amount") is not None else "", rec.get("qty", ""),
                                 rec.get("card", ""), jalali.format_date(day) if day else "") if x)


def _same(a, b) -> bool:
    return all((a.get(k) or None) == (b.get(k) or None) for k in ("amount", "qty", "card", "day"))


def _before_edit(edits):
    """What the edit log itself kept of an old item: the record before its first later edit."""
    b = next((e.before for e in edits if e.before), None) or {}
    amount = next((b[k] for k in ("amount", "total", "value", "monthly_salary") if isinstance(b.get(k), int)), None)
    day = next((b[k] for k in ("date", "day", "expense_date", "exit_date", "invoice_date", "entry_date", "return_date",
                               "paid_on", "start_date") if isinstance(b.get(k), str)), None)
    return amount, _as_day(day)


def _ended(obj):
    """(what happened, who, when, reason) when the record no longer counts, else None."""
    from apps.core.deleted import is_deleted
    o = getattr(obj, "entry", None) if obj._meta.label_lower == "warehouse.purchase" else obj
    if getattr(o, "is_void", False):
        who = getattr(o, "voided_by", None)
        return ("حذف شد" if is_deleted(o) else "باطل شد", who.label if who else "", getattr(o, "voided_at", None),
                getattr(o, "void_reason", "") or "")
    if getattr(o, "superseded_at", None):
        who = getattr(o, "superseded_by", None)
        return "با یک ثبت تازه‌تر جایگزین شد", who.label if who else "", o.superseded_at, ""
    if getattr(o, "status", "") == "cancelled":
        return "لغو شد", "", getattr(o, "updated_at", None), getattr(o, "cancel_reason", "") or ""
    if obj._meta.label_lower.startswith("loans.") and o.status == "rejected":
        return "رد شد", o.reviewed_by.label if o.reviewed_by else "", o.reviewed_at, o.review_note
    return None


def _later(log, obj, rec, edits) -> list:
    """[{css, text}]: what happened to the record after the warning."""
    out = []
    if obj is None:
        return [{"css": "is-off", "text": "این ثبت دیگر در برنامه نیست."}]
    proposal = rec.get("proposal")
    if proposal:
        from django.apps import apps
        ch = apps.get_model(proposal[0]).objects.filter(pk=proposal[1]).first()
        if ch is not None:
            out.append({"css": "", "text": f"وضعیت پیشنهاد: {ch.get_status_display()}"})
    end = _ended(obj)
    now = describe(obj)
    if not proposal and end is None:
        if edits or not _same(rec, now):
            last = edits[-1] if edits else None
            text = "بعداً اصلاح شد" + (f"، {_iso(last.actor.label if last.actor else last.actor_username)}، {_when(last.created_at)}" if last else "")
            out.append({"css": "is-edit", "text": text + ".", "now": "" if _same(rec, now) else _money_line(now)})
    if end is not None:
        what, who, when, reason = end
        out.append({"css": "is-off", "text": f"بعداً {what}" + (f"، {_iso(who)}" if who else "") + (f"، {_when(when)}" if when else "")
                    + (f". دلیل: {reason}" if reason else "") + "."})
    return out


def _iso(name) -> str:
    """A name inside a Persian sentence: a Latin username must not pull the date after it to its other side."""
    return f"\u2068{name}\u2069"


def _when(dt):
    from django.utils import timezone
    v = timezone.localtime(dt)
    return f"{jalali.format_date(v.date())} ساعت {jalali.to_fa_digits(v.strftime('%H:%M'))}"


def _warnings(log, detail) -> list:
    """[{text, facts, missing}] of one item."""
    after = log.after or {}
    codes, texts = after.get("codes") or [], after.get("warnings") or []
    facts = detail.facts if detail is not None else []
    out = []
    for i, code in enumerate(codes):
        text = texts[i] if i < len(texts) else PLAIN.get(code, "هشدار")
        have = facts[i] if i < len(facts) else []
        if have:                              # the figures stand in their own rows: the short sentence is enough
            out.append({"text": PLAIN.get(code, text), "facts": have, "missing": False})
        else:                                 # an old sentence holds its figures itself, or they were not stored
            out.append({"text": text, "facts": [], "missing": code in _FIGURES and not any(c.isdigit() for c in text)
                        and "«" not in text})
    return out


def rows(logs) -> list:
    from django.db.models import Q
    from apps.core.models import AuditLog, WarningDetail
    logs = list(logs)
    if not logs:
        return []
    details = {d.log_id: d for d in WarningDetail.objects.filter(log__in=[r.pk for r in logs])}
    models, objs, keys = _models(), {}, {}
    for r in logs:
        k = (r.object_type, r.object_id)
        if k not in objs:
            objs[k] = record_of(r, models)
        entry = getattr(objs[k], "entry_id", None) if r.object_type == "Purchase" else None
        keys[r.pk] = [k] + ([("CounterpartyEntry", str(entry))] if entry else [])
    edits = {}
    for kind in {k[0] for ks in keys.values() for k in ks}:
        ids = {k[1] for ks in keys.values() for k in ks if k[0] == kind}
        ends = Q()
        for e in _EDITS:
            ends |= Q(action__endswith=e)
        for a in (AuditLog.objects.filter(ends, object_type=kind, object_id__in=ids, id__gt=min(r.pk for r in logs))
                  .select_related("actor").order_by("id")):
            edits.setdefault((kind, a.object_id), []).append(a)
    out = []
    for r in logs:
        obj, detail = objs[(r.object_type, r.object_id)], details.get(r.pk)
        later = [a for k in keys[r.pk] for a in edits.get(k, []) if a.pk > r.pk]
        rec = dict(detail.record) if detail is not None else {}
        unsure = False
        if not rec and obj is not None:                # saved before T-111: read from the record and the edit log
            rec = describe(obj)
            if later:
                amount, day = _before_edit(later)
                unsure = amount is None and (rec["amount"] is not None or bool(rec["qty"]))
                rec.update(amount=amount, qty="", card="", day=day.isoformat() if day else None)
        loc = r.location
        if loc is None and obj is not None:
            from .record_edit import location_of
            loc = location_of(obj)
        made = getattr(obj, "created_at", None)
        first = getattr(obj, "created_by", None)
        was_edit = made is not None and made < r.created_at - timedelta(minutes=1)
        out.append({
            "log": r, "pk": r.pk, "obj": obj, "kind": rec.get("kind") or NOT_STORED, "title": rec.get("title", ""),
            "amount": rec.get("amount"), "qty": rec.get("qty", ""), "card": rec.get("card", ""), "day": _as_day(rec.get("day")),
            "unsure": unsure, "place": _place(loc) or "همهٔ شعبه‌ها و مرکزی",
            "who": r.actor.label if r.actor else r.actor_username, "when": r.created_at,
            "was_edit": was_edit, "first": first.label if was_edit and first is not None else "", "first_at": made,
            "warnings": _warnings(r, detail), "later": _later(r, obj, rec, later) if rec or obj is None else [],
            "open": obj is not None and bool(url_of(obj))})
    return out
