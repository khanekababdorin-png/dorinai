"""T-107b part 5 (owner, D-127): «تسویه کامل نرم» — closing the small remainder of OUR debt to a counterparty without a
payment. THE ONE place of the rule: who, how much, which direction, the managers' limit and the owner's line.

It is services.write_off's entry (kind writeoff_down, `soft=True`): no source, no card, no cash, never a payment, an
invoice or an expense. ONE direction, for every role (the owner too): only what WE owe. The account stays active. The old
owner-only write-off together with deactivating (services.write_off_and_deactivate, both directions) is not touched."""
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError, check_edit_day, check_future_day
from apps.core import appsettings, audit, once
from apps.core.db import lock_location
from apps.core.money import format_amount
from apps.core.names import named
from . import services
from .models import CounterpartyEntry, PartyAccount

LIMIT_KEY = appsettings.SOFT_SETTLE_LIMIT
DEFAULT_LIMIT = 10_000_000                       # rial = 1,000,000 toman (owner, D-127)
CREATED, SEEN = "soft_settle.create", "soft_settle.seen"


class StaleBalance(BusinessError):
    """The balance is no longer the one the user saw: nothing was saved."""


# ------------------------------------------------------------------ the managers' limit (one for all branches)

def manager_limit() -> int:
    """The largest remaining debt (rial) a branch manager may close; 0 = managers may not. Read live."""
    return int(appsettings.get(LIMIT_KEY, DEFAULT_LIMIT))


@transaction.atomic
def set_manager_limit(request, amount):
    """Owner only; at once for new soft settlements, earlier ones are never touched. Returns True when changed."""
    from apps.core.models import AppSetting
    services._require_owner(request.user)
    if amount is None or amount < 0 or amount % 10:
        raise BusinessError("سقف را به تومان و بدون خرده بنویسید (۰ = مدیران اجازه ندارند).")
    old = manager_limit()
    if amount == old:
        return False
    obj, _ = AppSetting.objects.update_or_create(key=LIMIT_KEY, defaults={"value": str(amount), "updated_by": request.user})
    audit.log(request, "soft_settle.limit", obj=obj, before={"limit": old}, after={"limit": amount},
              summary=f"سقف تسویه نرم مدیران شعبه: {format_amount(old // 10)} ← {format_amount(amount // 10)} تومان")
    return True


# ------------------------------------------------------------------ who

def may_use(user, acc) -> bool:
    """The role part only: owner and partners on every account, a branch manager on the own branch's accounts. The central
    manager, the accountant and other branches' managers never."""
    if user.is_owner or user.is_partner:
        return True
    return bool(not acc.is_central and user.is_branch_manager and user.manages_branch(acc.location))


def refusal(user, acc, balance) -> str:
    """Why this user may not close `balance` of `acc` softly now; "" = allowed. Used by the button AND by saving."""
    if not may_use(user, acc):
        return named("تسویه نرم این حساب برای شما مجاز نیست.")
    if not acc.is_active or not acc.counterparty.is_active:
        return "این حساب غیرفعال است."
    if balance is None:
        return f"{acc}: {services.NO_OPENING_MSG}."
    if balance == 0:
        return "این حساب تسویه است؛ چیزی برای بستن نمانده است."
    if balance < 0:
        return "طرف‌حساب به ما بدهکار است؛ تسویه نرم فقط بدهی خودمان را می‌بندد و این طلب روی حساب می‌ماند."
    if not (user.is_owner or user.is_partner):
        limit = manager_limit()
        if not limit:
            return named("تسویه نرم برای مدیران شعبه بسته است.")
        if balance > limit:
            return f"مانده از سقف شما ({format_amount(limit // 10)} تومان) بیشتر است."
    return ""


def offer_after_payment(user, acc):
    """Part 5b: the Account when only a SMALL debt of ours is left after a payment and this user may close it, else None.
    Small = within the managers' limit (also for owner / partner, who have no limit of their own)."""
    if not may_use(user, acc):
        return None
    a = services.account(acc)
    return a if not refusal(user, acc, a.balance) and a.balance <= (manager_limit() or DEFAULT_LIMIT) else None


# ------------------------------------------------------------------ save / void

@transaction.atomic
def settle(request, *, acc, shown, reason, client_token):
    """Closes our whole remaining debt of `acc` with ONE entry. `shown` = the rial amount the user saw: direction and
    amount are read again under the lock; if either changed nothing is saved (StaleBalance)."""
    user = request.user
    if not may_use(user, acc):
        raise BusinessError(refusal(user, acc, None))
    if acc.location_id:
        lock_location(acc.location)              # payments from this branch's cards wait
    acc = PartyAccount.objects.select_for_update(of=("self",)).select_related("counterparty", "location").get(pk=acc.pk)
    if not once.clean(client_token):
        raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
    first = once.first_record(CounterpartyEntry, client_token, user,
                              lambda e: e.soft and e.account_id == acc.pk and e.amount == shown)
    if first is not None:
        return first
    a = services.account(acc)
    problem = refusal(user, acc, a.balance)
    if problem:
        raise StaleBalance(problem)
    if shown != a.balance:
        raise StaleBalance("مانده در این فاصله عوض شده است؛ چیزی ذخیره نشد. مبلغ تازه را ببینید و دوباره تأیید کنید.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل را کوتاه بنویسید.")
    day = max(timezone.localdate(), a.opening.start_date)
    check_future_day(user, day)
    e = services.writeoff_entry(request, a, reason, day=day, soft=True, client_token=once.clean(client_token))
    audit.log(request, CREATED, obj=e, location=acc.location, after=e.snapshot(),
              summary=f"تسویه نرم {acc}: {format_amount(e.amount)} ریال از بدهی ما بدون پرداخت بسته شد. دلیل: {reason}")
    return e


def check_void(user, entry):
    """The owner always; a partner / manager only their OWN one, inside today's edit window."""
    if user.is_owner:
        return
    if not may_use(user, entry.account) or entry.created_by_id != user.pk:
        raise BusinessError(named("هر کس فقط تسویه نرم خودش را باطل می‌کند."))
    if entry.account.is_central:
        from apps.central.services import can_edit_invoice_day
        user.acting_as = "central"
        check_future_day(user, entry.entry_date)
        if not can_edit_invoice_day(user, None, entry.entry_date):
            raise BusinessError(services.edit_window_message())
    else:
        check_edit_day(user, entry.account.location, entry.entry_date)


def can_void(user, entry) -> bool:
    if entry.is_void:
        return False
    if user.is_owner:
        return True
    if not may_use(user, entry.account) or entry.created_by_id != user.pk:
        return False
    from apps.branch.services import can_edit_day
    from apps.central.services import can_edit_invoice_day
    if entry.account.is_central:
        user.acting_as = "central"
        return can_edit_invoice_day(user, None, entry.entry_date)
    return can_edit_day(user, entry.account.location, entry.entry_date)


# ------------------------------------------------------------------ lists

def rows(qs=None):
    qs = CounterpartyEntry.objects.filter(soft=True) if qs is None else qs
    return qs.select_related("account__counterparty", "account__location", "created_by", "voided_by").order_by("-id")


def recent_central(limit=20):
    """For the owner / partner page «خرید مرکزی»: the last soft settlements of central's counterparties."""
    return list(rows(CounterpartyEntry.objects.filter(soft=True, account__location__isnull=True))[:limit])


def by_others():
    """Every soft settlement not made by an owner (partners too)."""
    from apps.accounts.models import Role
    return rows().exclude(created_by__role=Role.OWNER)


def _seen_upto():
    from apps.core.models import AuditLog
    last = AuditLog.objects.filter(action=SEEN).order_by("-id").first()
    return int((last.after or {}).get("upto", 0)) if last else 0


def unseen():
    return by_others().filter(pk__gt=_seen_upto())


def mark_seen(request, upto):
    """«دیدم»: only what was on the owner's page (upto) leaves the home line."""
    services._require_owner(request.user)
    audit.log(request, SEEN, after={"upto": max(int(upto), _seen_upto())}, summary="تسویه‌های نرم دیده شد")
