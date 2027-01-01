"""T-084 (owner): the new home page («داشبورد») of the owner, the partners and the branch managers — DISPLAY ONLY.

Every figure comes from the existing service functions (cash report, «حساب با مرکزی», counterparty accounts, the T-074
exit rules, the T-060 card strip). Nothing is calculated here except WHICH day is shown (`report_day`, owner's rule)
and WHO sees WHICH window (`home_locations` + the role checks below). Data of a branch the user may not see is never
read, so it can never reach the page.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.utils import timezone

from apps.core import jalali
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
    limited: bool = False                # T-092b: a manager's ticked central counterparties — name + debt only


def build(user, *, now: datetime | None = None) -> dict:
    """T-102 (owner, D-120): the dashboard ALWAYS shows the current state — it never reads a chosen day (core.dayselect
    skips its two addresses, render_home reads no «date»). Two days, one rule each:
      today       (`now`'s calendar day): «خروج‌ها» (1st of this month … today), «حساب با مرکزی», «هزینه‌های مرکزی از …»,
                  «بدهی به طرف‌حساب‌ها»;
      report_day  (the 15:00 rule): branch sales, contest / target, charts, the monthly shortage / surplus with its card
                  warnings and the daily expenses in «سایر».
    `now` exists for tests only (default: the real time)."""
    from apps.branch.cash import STRIP_DAYS, cash_windows, day_total, past_days
    from apps.central.services import branches_debt
    from apps.finance.services import home_exits
    from apps.parties.services import branches_supplier_debts, central_supplier_debts, largest_debt_first

    day = report_day(now)
    today = timezone.localtime(now).date()
    # T-092 / T-102: the «حساب با مرکزی» tiles use TODAY (a start dated today shows at once); no chosen date any more.
    # The balance itself is THE ONE central.services.balance (unchanged).
    debt_day = today
    boss = user.is_owner or user.is_partner
    locs = home_locations(user)

    # one cash window per branch: the sales history, and (owner / partner) the month strip of the card warnings
    # T-085: for the owner / partner the same window also covers the contest, the charts and the targets' history
    rng = _part2_range(user, locs, day, today)
    # T-109: a manager's target also needs the other branches' days (rng["all_locs"]): every window is read together
    spans = [(loc, min(day - timedelta(days=STRIP_DAYS if boss else HISTORY_DAYS - 1), rng["first"].get(loc.pk, day)),
              day if boss else max(day, rng["last"])) for loc in locs]
    mine = {loc.pk for loc in locs}
    spans += [(loc, rng["first"][loc.pk], rng["last"]) for loc in rng["all_locs"]
              if loc.pk not in mine and rng["first"][loc.pk] <= rng["last"]]
    windows = cash_windows(spans)
    sales = [SalesTile(loc, day_total(loc, day, windows[loc.pk]), past_days(loc, day, HISTORY_DAYS, windows[loc.pk]))
             for loc in locs]
    slips_wrong = [                                                  # T-107d (D-129): the last days of the sales history
        {"loc": s.location, "day": t.day, "diff": t.slips_diff} for s in sales for t in s.history if t.slips_diff]
    accounts = branches_debt(locs, debt_day).rows                  # [(Location, Balance)] as of debt_day (T-092)

    lists = []
    if boss:
        lists.append(PartyList("central", "مرکزی", largest_debt_first(central_supplier_debts(today).rows),
                               statement=user.is_owner))
    debts = branches_supplier_debts(locs, with_inactive_balances=user.is_owner)
    for loc in locs:
        lists.append(PartyList(loc.code, loc.name, largest_debt_first(debts[loc.pk].rows)))
    if not boss and locs:
        # T-092b (owner): a branch manager — central's debt to ONLY the counterparties the owner ticked (name + debt)
        from apps.parties.services import manager_central_debts
        ticked = manager_central_debts(user, locs[0])
        if ticked:
            lists.append(PartyList("central", "بدهی مرکزی", largest_debt_first(list(ticked.values())),
                                   statement=False, limited=True))

    ctx = {"day": day, "today": today, "is_today": day == today, "yesterday": today - timedelta(days=1),
           "boss": boss, "locations": locs,
           "sales": sales, "slips_wrong": slips_wrong, "accounts": accounts, "debt_day": debt_day, "party_lists": lists,
           "exits": home_exits(user, today, locs), "card_alerts": [], "mtd_rows": []}     # T-102: up to today

    if user.sees_shortage_alerts and locs:              # owner + partners only (D-084a / D-085); managers never
        from apps.finance.cards import card_sources
        from apps.finance.services import card_mtd_alerts, ledgers_for, month_to_date
        ledgers = ledgers_for([s for loc in locs for s in card_sources(loc)])        # T-109: every card in one read
        ctx["mtd_rows"] = [(loc, month_to_date(loc, day, ledgers, windows[loc.pk])) for loc in locs]
        ctx["card_alerts"] = card_mtd_alerts(ctx["mtd_rows"])

    if boss:                                            # T-087 (D-102): owner + partners only; managers never
        from apps.branch.expense_flags import week_flags
        ctx["expense_flags"] = week_flags(locs, today, user)

    from .stage import build as stage                   # T-110 part H: the 3D display, the same figures as the tiles
    ctx["stage"] = stage(day, day == today, locs, windows, boss)
    ctx.update(_part2(user, locs, day, today, windows, rng))           # T-085: contest / targets, charts, central expenses

    if locs and not boss:                               # T-110 (D-130): goods invoices that wait for this manager's answer
        from apps.warehouse.bought import waiting_counts
        ctx["bought_wait"] = waiting_counts(locs).get(locs[0].pk, 0)
        from apps.accountant.questions import waiting_for
        ctx["asked"] = waiting_for(user)
    if locs and not boss:                               # T-093c (D-111): a neutral reminder, own branch only
        from apps.salesfiles.services import missing_nights
        ctx["sales_missing"] = len(missing_nights(locs[0], today))

    if user.is_owner:
        from apps.core.disk import free_space
        ctx.update(_owner_extras(day, locs, windows))
        ctx["disk"] = free_space()                      # T-093c (item 14)
    return ctx


# ------------------------------------------------------------------ T-085 (owner, D-100): part 2 of the home page

@dataclass
class ChartSet:
    location: Location | None        # None = the owner's / partners' combined set (every branch)
    charts: list
    key: str = ""                    # "all" or the branch code (element ids)

    @property
    def windows(self):
        """The charts per window: charts with the same `switch` share one window (shown one at a time)."""
        out = []
        for ch in self.charts:
            if ch.switch and out and out[-1][0].switch == ch.switch:
                out[-1].append(ch)
            else:
                out.append([ch])
        return out


def _part2_range(user, locs, day, today) -> dict:
    """Which branches and days part 2 reads (one place, so the page's cash window can cover them at once)."""
    from . import charts as CH, contest as C
    boss = user.is_owner or user.is_partner
    period = C.open_period()
    entered = C.entered_sales(period)
    jy, jm = C.month_of(day)
    # a manager: own branch + (server-side only, period open) the other branches for the bar of the target
    all_locs = C.contest_locations() if (period is not None and locs) else list(locs)
    months = []
    if boss:
        first_m = (period.first_jy, period.first_jm) if period else C.shift_month(jy, jm, -3)
        if C.month_key(*first_m) < C.month_key(*C.shift_month(jy, jm, -CH.MONTHS_BACK)):
            first_m = C.shift_month(jy, jm, -CH.MONTHS_BACK)
        months = C.months_between(first_m, (jy, jm))
    # per branch: the contest month(s) + base months without the owner's number; the user's own branches also the
    # charts (last month, 8 weeks) and — a manager — the 8 weeks before the month for the weekday pattern. The other
    # branches of a manager are read only for this month's growth (never shown).
    cm = [(jy, jm)] if boss else sorted({C.month_of(today + timedelta(days=k)) for k in (-1, 0, 1)}, key=lambda m: C.month_key(*m))
    own = {l.pk for l in locs}
    chart_first = min([C.month_bounds(*C.shift_month(jy, jm, -1))[0], day - timedelta(days=C.PATTERN_DAYS)]
                      + ([C.month_bounds(*months[0])[0]] if months else []))
    first = {}
    for loc in all_locs:
        f = C.needed_start(period, loc, entered, cm, pattern=(not boss and loc.pk in own)) if period else chart_first
        first[loc.pk] = min(f, chart_first) if loc.pk in own else f
    last = day if boss else max(today, day)        # boss: as of the shown day (the page's cash window)
    return {"period": period, "entered": entered, "all_locs": all_locs, "months": months, "first": first,
            "last": last, "jy": jy, "jm": jm}


def _part2(user, locs, day, today, windows, rng) -> dict:
    """Contest (owner / partners: the live percentages) or the manager's own targets — never both; the charts; the
    central-expenses window (owner / partners). A manager's context never holds another branch's figure or any
    percentage: the other branches are read on the server only to work out this branch's target amount."""
    from apps.branch.services import daily_expenses_many
    from . import charts as CH, contest as C

    boss = user.is_owner or user.is_partner
    period, entered, all_locs, months = rng["period"], rng["entered"], rng["all_locs"], rng["months"]
    jy, jm, first, last = rng["jy"], rng["jm"], rng["first"], rng["last"]
    dailies = C.load_dailies(period, all_locs, first, last, windows)

    out = {"contest": None, "target": None, "announced": None, "chart_sets": [], "central_costs": []}
    ann = C.latest_announcement(jy, jm)
    if ann is not None:
        rows = C.announced_rows(ann)
        if not boss:                 # a manager gets only what is shown: name, percentage, winner (no rial averages)
            rows = [{"name": r["name"], "growth": r["growth"], "pct_fa": r["pct_fa"], "winner": r["winner"]}
                    for r in rows]
        out["announced"] = {"ann": ann, "label": C.month_label(ann.jy, ann.jm), "rows": rows,
                            "winners": [r["name"] for r in rows if r["winner"]],
                            "podium": CH.podium([(r["name"], r["growth"], r["winner"]) for r in rows])}

    if period is not None and boss:
        live = C.is_contest_month(period, jy, jm)
        st = C.ranked(C.standings_for(period, all_locs, jy, jm, day, dailies, entered, open_day=today)) if live else []
        pending = [m for m in C.finished_months(period, today) if C.announcement(period, *m) is None]
        out["contest"] = {"period": period, "live": live, "label": C.month_label(jy, jm), "rows": st,
                          "provisional": jalali.to_jalali(day)[2] <= C.PROVISIONAL_UNTIL,
                          "start_label": C.month_label(period.start_jy, period.start_jm),
                          "pending": [C.month_label(*m) for m in pending], "upto": day,
                          "podium": CH.podium([(x.location.name, x.percent, False) for x in st])}
    elif period is not None and locs:
        loc = locs[0]
        t0 = C.first_target_night(dailies[loc.pk], today)
        plan = C.plan_for(loc, period, all_locs, dailies, entered, t0)
        last_night = t0 - timedelta(days=1)
        target, sales, met = C.night_result(loc, period, all_locs, dailies, entered, last_night)
        out["target"] = {"plan": plan, "nights": plan.nights[:C.SHOW_NIGHTS], "prize": period.prize,
                         "last": {"day": last_night, "target": target, "sales": sales, "met": met},
                         "streak": C.streak(loc, period, all_locs, dailies, entered, last_night) if met else 0}

    expenses = daily_expenses_many(locs, C.month_bounds(*months[0])[0], day) if boss else {}
    # charts: only the user's own branches (`locs`; a manager = their own branch — the other branches' dailies read
    # above for the target never reach a chart). T-092b (owner): owner / partners = ONE set, the three branches in
    # one chart; every branch keeps its fixed colour (charts.branch_css).
    css = CH.branch_css(locs)
    series = [(loc, CH.Series(loc.name, css[loc.pk])) for loc in locs]
    if locs:
        cs = [CH.weekday_chart([(s, dailies.get(loc.pk) or {}) for loc, s in series], day)]   # T-088: no daily chart
        if boss:
            cs += CH.money_charts([(s, CH.month_rows(dailies.get(loc.pk) or {}, expenses.get(loc.pk, {}), months, day))
                                   for loc, s in series])
        out["chart_sets"].append(ChartSet(None if boss else locs[0], cs, "all" if boss else locs[0].code))
    if boss:
        out["central_costs"] = central_costs(today, locs)          # T-102 (D-120): up to today, not the 15:00 day
    return out


@dataclass
class CentralCosts:
    location: Location
    total: int                       # month so far (1st … shown day)
    days: list                       # [(date, rial)] newest first, only days with a cost
    learning: bool                   # True = no usual level yet (no full month, or nothing in them): no comparison
    usual: int | None = None         # usual total up to the same day of the month
    warn: bool = False               # more than 20% above the usual level

    @property
    def above_percent(self):
        if not self.usual:
            return None
        return round((self.total / self.usual - 1) * 100)


CC_WARN = 1.2                        # owner: warning when more than 20% above the usual level
CC_MONTHS = 3                        # the usual level = average of up to the last 3 full months


def central_costs(day, locs) -> list:
    """T-085 (owner): «هزینه‌های مرکزی از <شعبه>». T-100 (owner): EVERY central expense the branch paid — «خروج مرکزی»,
    central staff, and central costs paid from an ordinary expense (rent, bills, «متفرقه» …) — read from THE ONE list
    central.services.paid_central_costs (the same records that lower the branch's debt to central; each once). A branch
    is shown when it has the «خروج مرکزی» title or any such cost in the period. Usual level = the average, over up to 3
    full months (months whose 1st is not before the branch's first cash report), of the total up to the same day of
    the month. Display only."""
    from django.db.models import Min
    from apps.branch.models import CashClosing
    from apps.central.services import paid_central_costs
    from apps.finance.models import SourceExit
    from apps.finance.services import exit_titles
    from . import contest as C

    jy, jm, jd = jalali.to_jalali(day)
    m_start = C.month_bounds(jy, jm)[0]
    first = C.month_bounds(*C.shift_month(jy, jm, -CC_MONTHS))[0]
    out = []
    for loc in locs:
        per_day = {}
        for d, v, _kind in paid_central_costs(loc, first, day):
            per_day[d] = per_day.get(d, 0) + v
        has_title = any(c in SourceExit.CENTRAL_EXPENSE_TITLES for c, _ in exit_titles(loc))
        if not has_title and not per_day:
            continue
        began = CashClosing.objects.filter(location=loc, is_void=False).aggregate(d=Min("business_date"))["d"]
        full = []
        for k in range(1, CC_MONTHS + 1):
            py, pm = C.shift_month(jy, jm, -k)
            s, e = C.month_bounds(py, pm)
            if began is not None and began <= s:
                upto = s + timedelta(days=min(jd, C.month_days(py, pm)) - 1)
                full.append(sum(v for d, v in per_day.items() if s <= d <= upto))
        total = sum(v for d, v in per_day.items() if d >= m_start)
        days = sorted(((d, v) for d, v in per_day.items() if d >= m_start), reverse=True)
        # T-093e (owner's screenshot): full months without any such cost are no history to compare with either
        cc = CentralCosts(loc, total, days, learning=not sum(full))
        if not cc.learning:
            cc.usual = round(sum(full) / len(full))
            cc.warn = total > cc.usual * CC_WARN
        out.append(cc)
    return out


def _owner_extras(day, locs, windows) -> dict:
    """The owner only: «منتظر شما» (everything that waits for an owner action) and the closed «سایر» part (old
    dashboard items that have no window yet — nothing is lost)."""
    from apps.branch import services as branch
    from apps.central.services import mismatched_documents, pending_changes, pending_invoices
    from apps.personnel import salary_fix
    from apps.personnel.services import pending_bonuses
    from apps.salesfiles.services import owner_waiting
    from apps.sitefeed.services import unseen_count
    from apps.core import prewarn

    waiting = {
        "bonuses": pending_bonuses(),                 # T-073 (D-092)
        "invoices": pending_invoices(),               # T-042
        "changes": pending_changes(),                 # T-066 (D-084)
        "site": unseen_count(),                       # T-081 (D-098): database only, never a fetch here
        "shortages": branch.open_shortage_alerts(),   # T-054 (D-065): until «دیدم»
        "links": mismatched_documents(),              # T-101 (D-119): old documents whose three records differ
        "sales": owner_waiting(),                     # T-105 (D-121): sales files whose date waits for the owner
        "warned": prewarn.unseen_count(),             # T-104 3e (D-123): records saved in spite of a warning
        "salary_fix": salary_fix.waiting_count(),     # T-106 (D-124): earlier months to correct, per person
    }
    from apps.warehouse import bought
    waiting["bought"] = bought.old_waiting(locs)         # T-110 (D-130): goods invoices without money for 3 days or more
    from apps.accountant import questions
    waiting["questions"] = len(questions.late())         # T-110 part C: no answer for 2 days
    from apps.parties import soft
    waiting["soft"] = soft.unseen().count()           # T-107b (D-127): soft settlements made by others
    waiting["any"] = any(waiting.values())
    waiting["invoice_count"] = len(waiting["invoices"]) + len(waiting["changes"])     # a count of items, not money
    return {
        "waiting": waiting,
        "expenses": [(loc, branch.day_summary(loc, day, windows[loc.pk])) for loc in locs],    }
