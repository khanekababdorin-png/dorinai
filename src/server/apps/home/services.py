"""T-084 (owner): the new home page («داشبورد») of the owner, the partners and the branch managers — DISPLAY ONLY.

Every figure comes from the existing service functions (cash report, «حساب با مرکزی», counterparty accounts, the T-074
exit rules, the T-060 card strip). Nothing is calculated here except WHICH day is shown (`report_day`, owner's rule)
and WHO sees WHICH window (`home_locations` + the role checks below). Data of a branch the user may not see is never
read, so it can never reach the page.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.utils import timezone

from apps.core.models import Location

REPORT_HOUR = 15        # T-084 (owner): until 15:00 Tehran time the home shows yesterday's report, from 15:00 today's
HISTORY_DAYS = 30       # the sales history behind a tap (date + amount)


def report_day(now: datetime | None = None) -> date:
    """THE ONE rule of the shown day: before 15:00 (Asia/Tehran) = yesterday (also just after midnight), from 15:00 =
    today."""
    now = timezone.localtime(now)
    return now.date() if now.hour >= REPORT_HOUR else now.date() - timedelta(days=1)


def home_locations(user) -> list:
    """The branches whose windows the user sees: owner and partner = every live branch; a branch manager = only their
    own live branch; anyone else = none (central manager / accountant keep their own pages)."""
    live = Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)
    if user.is_owner or user.is_partner:
        return list(live)
    if user.is_branch_manager and user.location_id:
        return list(live.filter(pk=user.location_id))
    return []


def sees_home(user) -> bool:
    return bool(user.is_owner or user.is_partner or (user.is_branch_manager and home_locations(user)))


@dataclass
class SalesTile:
    location: Location
    total: object                        # branch.cash.DayTotal of the shown day
    history: list = field(default_factory=list)       # [DayTotal] newest first (date + sales only on the page)


@dataclass
class PartyList:
    key: str                             # "central" or the branch code
    label: str                           # «مرکزی» / branch name
    rows: list                           # [parties Account], largest debt first
    statement: bool = True               # False: the user has no statement page for these accounts (partner, central)


def build(user, *, day: date | None = None, now: datetime | None = None) -> dict:
    from apps.branch.cash import page_window, CashWindow, day_total, past_days
    from apps.central.services import branches_debt
    from apps.finance.services import home_exits
    from apps.parties.services import branch_supplier_debts, central_supplier_debts, largest_debt_first

    day = day or report_day(now)
    today = timezone.localdate()
    boss = user.is_owner or user.is_partner
    locs = home_locations(user)

    # one cash window per branch: the sales history, and (owner / partner) the month strip of the card warnings
    windows = {loc.pk: (page_window(loc, day) if boss else CashWindow(loc, day - timedelta(days=HISTORY_DAYS - 1), day))
               for loc in locs}
    sales = [SalesTile(loc, day_total(loc, day, windows[loc.pk]), past_days(loc, day, HISTORY_DAYS, windows[loc.pk]))
             for loc in locs]
    accounts = branches_debt(locs, day).rows                       # [(Location, Balance)] as of the shown day

    lists = []
    if boss:
        lists.append(PartyList("central", "مرکزی", largest_debt_first(central_supplier_debts(today).rows),
                               statement=user.is_owner))
    for loc in locs:
        lists.append(PartyList(loc.code, loc.name, largest_debt_first(
            branch_supplier_debts(loc, with_inactive_balances=user.is_owner).rows)))

    ctx = {"day": day, "today": today, "is_today": day == today, "yesterday": today - timedelta(days=1),
           "boss": boss, "locations": locs,
           "sales": sales, "accounts": accounts, "party_lists": lists,
           "exits": home_exits(user, day, locs), "card_alerts": [], "mtd_rows": []}

    if user.sees_shortage_alerts and locs:              # owner + partners only (D-084a / D-085); managers never
        from apps.finance.cards import card_sources
        from apps.finance.services import card_mtd_alerts, ledgers_for, month_to_date
        ledgers = {loc.pk: ledgers_for(card_sources(loc)) for loc in locs}
        ctx["mtd_rows"] = [(loc, month_to_date(loc, day, ledgers[loc.pk], windows[loc.pk])) for loc in locs]
        ctx["card_alerts"] = card_mtd_alerts(ctx["mtd_rows"])
        ctx["_ledgers"] = ledgers

    if user.is_owner:
        ctx.update(_owner_extras(day, locs, windows, ctx.pop("_ledgers", {})))
    ctx.pop("_ledgers", None)
    return ctx


def _owner_extras(day, locs, windows, ledgers) -> dict:
    """The owner only: «منتظر شما» (everything that waits for an owner action) and the closed «سایر» part (old
    dashboard items that have no window yet — nothing is lost)."""
    from apps.branch import services as branch
    from apps.branch.review import pending_count
    from apps.central.services import pending_changes, pending_invoices
    from apps.finance.guess import branch_hints
    from apps.finance.services import central_expense_exits, pending_exit_count
    from apps.personnel.services import pending_bonuses
    from apps.sitefeed.services import unseen_count

    waiting = {
        "bonuses": pending_bonuses(),                 # T-073 (D-092)
        "invoices": pending_invoices(),               # T-042
        "changes": pending_changes(),                 # T-066 (D-084)
        "exits": pending_exit_count(),                # T-005
        "reviews": pending_count(),                   # expenses to review
        "site": unseen_count(),                       # T-081 (D-098): database only, never a fetch here
        "shortages": branch.open_shortage_alerts(),   # T-054 (D-065): until «دیدم»
    }
    waiting["any"] = any(waiting.values())
    waiting["invoice_count"] = len(waiting["invoices"]) + len(waiting["changes"])     # a count of items, not money
    return {
        "waiting": waiting,
        "expenses": [(loc, branch.day_summary(loc, day)) for loc in locs],
        "guess_hints": [h for loc in locs for h in branch_hints(loc, day, ledgers.get(loc.pk), windows[loc.pk])],
        "ce_boxes": central_expense_exits(day, locs),
    }
