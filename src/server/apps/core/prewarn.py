"""T-104 part 3e (owner, 1405/10/09 (2026-12-30), D-123) — ONE warning-before-saving mechanism for the whole app.

PILOT: it only WARNS, it never blocks and never changes a figure. Blocks that existed before stay as they are.

How a form uses it (server side, every check on the server):
    warns = [...]                                   # Warn(...) from the check functions below / the app's own checks
    gate = prewarn.Gate(request, warns, figures)    # figures = the exact values the warnings are about
    obj = save(...)                                 # the normal service (its own rules unchanged)
    gate.record(request, obj, location)             # saved in spite of a warning -> edit log + row mark + owner line

T-107d (owner, stage 2): `gate = prewarn.ask(request, warns)` is the usual call. Warnings not confirmed yet = it raises
`Held`: NOTHING is saved (inside transaction.atomic everything done so far is undone, so a form may save first, work out
its warnings from the real new figures and ask before the commit — the blocks of the service then always come first).
`PrewarnMiddleware` turns Held into the ONE window (core/_prewarn.html):
* with JavaScript (app.js, forms marked `data-pw`) the form asks first with the header X-Prewarn-Check; that request never
  saves (always rolled back) and the window opens over the page, which keeps everything typed, also chosen files;
* without it the window is a small page that carries every typed value (core/prewarn_page.html).

* the confirmation (`warn_ok`) is a signature of exactly the warnings and figures shown: change a figure and the check
  runs again; a double tap is stopped by the form's own duplicate guard (client token / duplicate warning).
* an ✎ warns only about what changed (`changed`).
* «usual» = the median of the app's own recent records of the same kind and place, only with at least
  LIMITS["min_history"] of them (`usual`); otherwise only the fixed checks.
* a warning never shows a figure the user may not see: pass hidden=True and the sentence has no number.
* the owner gets ONE line in «منتظر شما» with the count (`unseen_count`), opening the list; «دیدم» clears one item.
* T-111 (request 38): `Warn.facts` = the figures behind a sentence, for the owner's page only (apps.owner.warned). They are
  kept in core.WarningDetail, never in the edit log, in the window or in any page of another role, so a sentence that
  hides a figure still hides it.
The table of every warning (place, condition, limit, sentence) is in docs/DEVELOPER_GUIDE.md §13."""
import hashlib
import hmac
from dataclasses import dataclass
from datetime import timedelta
from statistics import median

from django.conf import settings
from django.utils import timezone

from apps.core import audit, jalali
from apps.core.jalali import to_fa_digits
from apps.core.money import format_amount

# THE one settings place (careful starting values: a manager's normal work gives no warning)
LIMITS = {
    "times": 8,            # «حدود ۱۰ برابر»: amount ≥ 8 × usual (or ≤ usual ÷ 8) of the same title / person / supplier
    "min_history": 5,      # «usual» needs at least this many recent records of the same kind and place
    "history_days": 120,   # … from this many days back
    "history_max": 40,     # … at most this many (the newest)
    "old_days": 30,        # a business day older than this = «unusually old»
    "qty_times": 8,        # warehouse: quantity ≥ 8 × the usual quantity of the same item and place
    "price_times": 3,      # warehouse: price per unit ≥ 3 × (or ≤ ÷ 3) the last purchase price
    # T-107d (stage 2)
    "cash_part": 4,        # cash report: «کل صندوق» and «کل فیش» differ by ≥ 1/4 of «کل فیش»
    "salary_times": 3,     # monthly salary ≥ 3 × (or ≤ ÷ 3) the person's own salary before
    "size_times": 3,       # package content / yield / skewers per kilo ≥ 3 × (or ≤ ÷ 3) the value before
    "name_alike": 0.88,    # two names this alike (0 … 1) = «similar name»
    "dish_gram_low": 5,    # a dish row under this many grams (1 gram, or kilo typed as gram) …
    "dish_gram_high": 5000,    # … or over this many
    "dish_count_high": 30,     # … or more than this many of a counted thing
    "count_part": 2,       # a count differs from the computed stock by ≥ 1/2 of it …
    "count_min": 5,        # … and by at least 5 (kilo or pieces)
    "count_empty_max": 5,  # an item written as 0 although the computed stock is above this
}

ACCEPTED, SEEN = "warning.accepted", "warning.seen"


@dataclass
class Warn:
    code: str              # stable id, e.g. "amount_far"
    text: str              # ONE short simple sentence (Persian), with the typed and the usual figure when allowed
    field: str = ""        # the form field to go back to on «اصلاح»
    facts: tuple = ()      # T-111: ((label, value as text), …) — OWNER ONLY, never rendered in the window


def rial(n) -> str:
    """An amount as text; a minus stays on the left of the number."""
    return f"\u2066−{format_amount(-n)}\u2069 ریال" if n < 0 else f"{format_amount(n)} ریال"


def against(what, typed, than, base, show=rial) -> tuple:
    """T-111: the typed figure beside the one it is compared with, and the difference."""
    d = typed - base
    return ((what, show(typed)), (than, show(base))) + ((("بیشتر" if d > 0 else "کمتر", show(abs(d))),) if d else ())


# ------------------------------------------------------------------ the checks shared by every form

def usual(values):
    """The median of `values` (ints), or None when there are fewer than LIMITS["min_history"]."""
    vals = [int(v) for v in values if v is not None and v > 0]
    if len(vals) < LIMITS["min_history"]:
        return None
    return int(median(vals))


def recent(qs, date_field, value_field="amount", today=None):
    """The `value_field` of the newest LIMITS["history_max"] records of `qs` from the last LIMITS["history_days"]."""
    today = today or timezone.localdate()
    since = today - timedelta(days=LIMITS["history_days"])
    return list(qs.filter(**{f"{date_field}__gte": since}).order_by(f"-{date_field}", "-pk")
                .values_list(value_field, flat=True)[:LIMITS["history_max"]])


def far_from_usual(amount, history, *, what="این مبلغ", field="amount", hidden=False, code="amount_far",
                   times=None, unit="ریال"):
    """«این مبلغ حدود ۱۰ برابر همیشه است …» — None when normal or when there is no usual."""
    u = usual(history)
    if amount is None or u is None or amount <= 0:
        return None
    t = times or LIMITS["times"]
    facts = against(what, amount, "معمول همیشه", u, lambda n: f"{format_amount(n)} {unit}")
    if amount >= u * t:
        ratio = round(amount / u)
        tail = "؛ شاید تومان به‌جای ریال یا یک صفر اضافه" if unit == "ریال" else "؛ شاید بسته به‌جای واحد"
        if hidden:
            return Warn(code, f"{what} خیلی بیشتر از همیشه است{tail}.", field, facts)
        return Warn(code, f"{what} ({format_amount(amount)} {unit}) حدود {to_fa_digits(ratio)} برابر همیشه "
                          f"({format_amount(u)} {unit}) است{tail}.", field, facts)
    if amount * t <= u:
        tail = "؛ شاید یک صفر کم است" if unit == "ریال" else "؛ شاید واحد به‌جای بسته"
        if hidden:
            return Warn(code, f"{what} خیلی کمتر از همیشه است{tail}.", field, facts)
        return Warn(code, f"{what} ({format_amount(amount)} {unit}) خیلی کمتر از همیشه "
                          f"({format_amount(u)} {unit}) است{tail}.", field, facts)
    return None


def far_from_one(amount, before, *, what="این مبلغ", field="amount", hidden=False, code="amount_far", times=None,
                 unit="ریال", than="مقدار قبلی", show=None):
    """The same check against ONE known figure (the value before, a balance, the last price) instead of a «usual»."""
    if amount is None or not before or amount <= 0 or before <= 0:
        return None
    t, show = times or LIMITS["times"], show or format_amount
    more = amount >= before * t
    if not more and amount * t > before:
        return None
    word = "خیلی بیشتر از" if more else "خیلی کمتر از"
    facts = against(what, amount, than, before, lambda n: f"{show(n)} {unit}")
    if hidden:
        return Warn(code, f"{what} {word} {than} است.", field, facts)
    return Warn(code, f"{what} ({show(amount)} {unit}) {word} {than} ({show(before)} {unit}) است.", field, facts)


def old_day(day, *, field="date", today=None):
    today = today or timezone.localdate()
    if day is not None and (today - day).days > LIMITS["old_days"]:
        return Warn("old_day", f"این تاریخ بیش از {to_fa_digits(LIMITS['old_days'])} روز پیش است؛ تاریخ درست است؟", field,
                    (("تاریخ نوشته‌شده", jalali.format_date(day)), ("فاصله تا روز ثبت", f"{to_fa_digits((today - day).days)} روز")))
    return None


def changed(old: dict, new: dict, warns):
    """✎: keep only the warnings about a field whose value changed (old / new = {field: value})."""
    moved = {k for k in new if old.get(k) != new.get(k)}
    return [w for w in warns if not w.field or w.field in moved]


# ------------------------------------------------------------------ the gate (confirm once, exactly these figures)

def token(warns, figures) -> str:
    raw = "|".join(sorted(w.code + ":" + w.text for w in warns)) + "||" + repr(sorted(
        (str(k), str(v)) for k, v in dict(figures).items()))
    return hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:24]


class Gate:
    def __init__(self, request, warns, figures):
        self.warns = [w for w in warns if w] if getattr(settings, "PREWARN_ENABLED", True) else []
        self.figures = dict(figures)
        self.token = token(self.warns, self.figures) if self.warns else ""
        sent = request.POST.get("warn_ok", "") if request.method == "POST" else ""
        self.passed = not self.warns or hmac.compare_digest(sent, self.token)
        self.show = bool(self.warns) and not self.passed

    def record(self, request, obj, location=None, texts=True, entered=None):
        """Saved in spite of warnings: the fact (which, who, when) in the edit log — the row mark and the owner's line
        read it. Nothing else changes. The history of a record is read by other roles too, so its line (summary) never
        holds a figure; the full sentences stay in `after`, which only the owner's pages show. texts=False (exits of
        persons, recipes, additives): not there either (finance review). T-111: what was entered and the figures of every
        warning go to core.WarningDetail (owner's page only). entered = the proposal, when `obj` itself keeps its figures
        until the other side approves."""
        if not self.warns or obj is None:
            return
        from apps.core.models import AuditLog, WarningDetail
        from apps.owner import warned
        last = (AuditLog.objects.filter(action=ACCEPTED, object_type=obj.__class__.__name__, object_id=str(obj.pk))
                .order_by("-id").first())
        if last is not None and last.after.get("token") == self.token:
            return                                   # the same form again (double tap): noted once; a later edit = its own row
        plain = list(dict.fromkeys(PLAIN.get(w.code, "هشدار") for w in self.warns))
        said = [w.text for w in self.warns] if texts else plain
        log = audit.log(request, ACCEPTED, obj=obj, location=location,
                  after={"codes": [w.code for w in self.warns], "warnings": said, "token": self.token},
                  summary=("ثبت با وجود هشدار: " + " / ".join(plain))[:290])
        WarningDetail.objects.create(log=log, record=warned.stored(obj, entered),
                                     facts=[[list(f) for f in w.facts] for w in self.warns])


class Held(Exception):
    """Warnings not confirmed yet: nothing is saved. PrewarnMiddleware shows the window."""
    def __init__(self, gate):
        super().__init__("prewarn")
        self.gate = gate


_NOT_FIGURES = {"csrfmiddlewaretoken", "warn_ok", "client_token", "next", "show_col"}


def posted(request) -> dict:
    """Everything typed in the form = what a confirmation is tied to."""
    return {k: tuple(v) for k, v in request.POST.lists() if k not in _NOT_FIGURES}


def ask(request, warns, figures=None, done=None) -> Gate:
    """THE call of a form: returns the gate when there is nothing to ask or exactly these warnings and figures were
    confirmed; otherwise raises Held. done = the record this form already saved (double tap): never asked again."""
    gate = Gate(request, warns, posted(request) if figures is None else figures)
    if getattr(request, "prewarn_check", False) or (not gate.passed and done is None):
        raise Held(gate)
    return gate


def saved(request, obj, warns, location=None, *, texts=True, repeat=False, entered=None) -> Gate:
    """`ask` + `record` for a form that was just saved inside transaction.atomic(): the warnings are worked out from the
    real new figures, and an unconfirmed one undoes the save. repeat = a double tap gave back the first record."""
    gate = ask(request, [] if repeat else warns, done=obj if repeat else None)
    if not repeat:
        gate.record(request, obj, location, texts=texts, entered=entered)
    return gate


class PrewarnMiddleware:
    """T-107d: shows the window of `Held`, and answers the check request of app.js (never saves, see the top)."""
    HEADER = "X-Prewarn-Check"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != "POST" or request.headers.get(self.HEADER) != "1":
            return self.get_response(request)
        from django.db import transaction
        from django.http import JsonResponse
        request.prewarn_check = True
        with transaction.atomic():
            response = self.get_response(request)
            transaction.set_rollback(True)
        self._quiet(request)
        gate = getattr(response, "prewarn_gate", None)
        if gate is None or not gate.show:
            return JsonResponse({})
        from django.template.loader import render_to_string
        return JsonResponse({"html": render_to_string("core/_prewarn.html", {"prewarn": gate}), "token": gate.token,
                             "field": next((w.field for w in gate.warns if w.field), "")})

    def process_view(self, request, view, args, kwargs):
        if getattr(request, "prewarn_check", False):
            from django.http import JsonResponse
            from .prewarn_registry import REGISTRY, USES
            m = request.resolver_match
            if REGISTRY.get(m.view_name) != USES:            # a form without warnings: nothing to run
                return JsonResponse({})
        return None

    def process_exception(self, request, exc):
        if not isinstance(exc, Held):
            return None
        self._quiet(request)
        from django.http import HttpResponse
        if getattr(request, "prewarn_check", False):
            response = HttpResponse()
        else:
            from django.shortcuts import render
            keep = [(k, v) for k, vals in request.POST.lists() if k not in ("csrfmiddlewaretoken", "warn_ok") for v in vals]
            response = render(request, "core/prewarn_page.html", {
                "prewarn": exc.gate, "keep": keep, "files": bool(request.FILES), "action": request.get_full_path(),
                "back": self._back(request)})
        response.prewarn_gate = exc.gate
        return response

    @staticmethod
    def _back(request):
        from django.utils.http import url_has_allowed_host_and_scheme
        ref = request.META.get("HTTP_REFERER", "")
        return ref if url_has_allowed_host_and_scheme(ref, {request.get_host()}) else request.get_full_path()

    @staticmethod
    def _quiet(request):
        """Nothing was saved: no message of the undone work is shown, and messages of earlier pages are not used up."""
        store = getattr(request, "_messages", None)
        if store is not None:
            store._queued_messages, store.used, store.added_new = [], False, False
        request._dorin_warned = set()


PLAIN = {"amount_far": "مبلغ خیلی دور از همیشه بود.", "balance": "بیشتر از موجودی منبع بود.",
         "old_day": "تاریخ خیلی قدیمی بود.", "duplicate": "احتمال تکراری بودن.",
         "stock_negative": "موجودی منفی می‌شد.", "qty_far": "مقدار خیلی بیشتر از همیشه بود.",
         "price_far": "قیمت خیلی دور از قیمت قبلی بود.", "over_debt": "بیشتر از بدهی بود.",
         "staff": "بیشتر از حقوق قابل پرداخت بود یا مانده‌ی حقوق کم می‌شد.", "side": "طرف بدهکار عوض شد.",
         "size_far": "اندازه خیلی دور از قبل بود یا عوض شد.", "below_cost": "قیمت فروش کمتر از قیمت خرید بود.",
         "count_far": "شمارش با موجودی خیلی فرق داشت.", "dish_row": "مقدار یک ردیف غذا عجیب بود.",
         "pack_row": "مقدار یک ردیف کیسه و ظرف عجیب بود.", "similar": "نام مشابه از قبل بود.", "from_central": "همین کالا از مرکزی هم آمده بود.", "cash_far": "کل صندوق و کل فیش خیلی فرق داشت."}


# ------------------------------------------------------------------ the owner's line and the row mark

def _seen_upto():
    """Everything up to this id was seen with the one «دیدم» of the whole list (until T-111)."""
    from apps.core.models import AuditLog
    last = AuditLog.objects.filter(action=SEEN, object_type="").order_by("-id").first()
    return int((last.after or {}).get("upto", 0)) if last else 0


def _marked():
    """«دیدم» of this one item (T-111): a `warning.seen` line whose object is the warning's own log line."""
    from django.db.models import CharField, Exists, OuterRef
    from django.db.models.functions import Cast
    from apps.core.models import AuditLog
    return Exists(AuditLog.objects.filter(action=SEEN, object_type="AuditLog", object_id=Cast(OuterRef("pk"), CharField())))


def unseen():
    from apps.core.models import AuditLog
    return AuditLog.objects.filter(~_marked(), action=ACCEPTED, id__gt=_seen_upto()).order_by("-id")


def seen():
    """The history: the items the owner has seen, newest first."""
    from django.db.models import Q
    from apps.core.models import AuditLog
    return AuditLog.objects.filter(Q(id__lte=_seen_upto()) | Q(_marked()), action=ACCEPTED).order_by("-id")


def unseen_count() -> int:
    return unseen().count()


def mark_seen(request, log):
    """«درست است، دیدم» (owner) of ONE item: it leaves «منتظر شما» and stays in the history. Changes no figure."""
    if unseen().filter(pk=log.pk).exists():
        audit.log(request, SEEN, obj=log, location=log.location, summary="هشدار ثبت‌شده دیده شد")


def warned_ids(object_type) -> set:
    """ids (str) of the records of `object_type` (the model class name, as audit.log stores it) saved in spite of a
    warning (for the small mark on their row)."""
    from apps.core.models import AuditLog
    return set(AuditLog.objects.filter(action=ACCEPTED, object_type=object_type).values_list("object_id", flat=True))
