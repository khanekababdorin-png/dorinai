"""T-109: ONE invented data set for the speed and «same figures» tests — 3 branches + central, every role, `days` days.
Test databases only; every name and amount is made up. Used by tests_t109*.py (and by the before / after comparison of
the task). Most records go through the real services; plain rows (expenses, night files) are written in bulk.

Covers: voided records, a full-day report over a shift report, missing nights, write-offs, returns with goods, no-charge
goods, openings with a later start date, accounts without an opening, inactive counterparties and employees, a full
settlement, rounding, goods loans, exits, goods exits, swap groups, incomplete counts, late records."""
import datetime
from decimal import Decimal as D

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ExitAccess, Role, User
from apps.branch import services as bs
from apps.branch.models import (CashClosing, CashFieldDef, CharcoalUsage, Expense, PaymentSource, Receivable)
from apps.central import services as cs
from apps.core.models import Location
from apps.finance import goods as fgoods, services as fs
from apps.finance.models import SourceRealBalance
from apps.home import contest
from apps.loans import services as ls
from apps.loans.models import GoodsLoan, GoodsLoanReturn, Status as LS
from apps.parties import services as ps
from apps.parties.models import CounterpartyEntry as CE
from apps.personnel import services as hr
from apps.personnel.models import AttendanceDay, SalaryAdjustment
from apps.salesfiles.models import Kind, Layout, SalesFile, SalesRow
from apps.warehouse import dishes, parts, purchases as wp, services as ws, stock, swap
from apps.warehouse.models import Item, StockStart
from apps.warehouse.models_dishes import Dish, KoobidehSize
from apps.warehouse.models_swap import BackWaste

PW = "Dorin-Test-Pass-109!"
BRANCHES = ("shahrara", "fatemi", "shahin")
M = 1_000_000


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Data:
    """The built objects a test needs."""


@transaction.atomic
def build(days=40, central_parties=14, branch_parties=8, employees=5, passwords=True) -> Data:
    x = Data()
    x.today = today = timezone.localdate()
    x.days = [today - datetime.timedelta(days=n) for n in range(days)]          # x.days[3] = three days ago
    first = x.days[-1]
    x.br = {c: Location.objects.get(code=c) for c in BRANCHES}
    x.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)

    def user(name, role, loc=None, **kw):
        u = User(username=name, role=role, location=loc, **kw)
        u.set_password(PW) if passwords else u.set_unusable_password()
        u.save()
        return u
    x.owner = user("t109_owner", Role.OWNER, is_superuser=False)
    x.partner = user("t109_partner", Role.PARTNER, exit_letter="F")
    x.cm = user("t109_cm", Role.CENTRAL_MANAGER)
    x.acct = user("t109_acct", Role.ACCOUNTANT)
    x.mgr = {"fatemi": user("t109_fatemi", Role.BRANCH_MANAGER, x.br["fatemi"], exit_access=ExitAccess.OWN, exit_letter="H"),
             "shahin": user("t109_shahin", Role.BRANCH_MANAGER, x.br["shahin"], exit_access=ExitAccess.OWN, exit_letter="O"),
             "shahrara": user("t109_shahrara", Role.BRANCH_MANAGER, x.br["shahrara"], exit_access=ExitAccess.NONE)}
    x.users = {"owner": x.owner, "partner": x.partner, "cm": x.cm, "acct": x.acct, **x.mgr}
    o, cm = req(x.owner), req(x.cm)
    n = [0]

    def token():
        n[0] += 1
        return f"t109-{n[0]}"

    # ---------------------------------------------------------------- places, openings, cards
    parts.set_place_on(o, x.br["shahin"], True)                      # fatemi on by default, shahrara stays the preview
    x.src = {}
    for i, (c, loc) in enumerate(x.br.items()):
        cs.set_opening(o, location=loc, direction=("branch_owes", "central_owes", "settled")[i], amount=(9, 4, 0)[i] * M,
                       start_date=first + datetime.timedelta(days=i * 2), note="آزمون")
        x.src[c] = [s for s in PaymentSource.objects.filter(location=loc, is_active=True).order_by("sort_order", "id")]
        for k, s in enumerate(x.src[c]):
            fs.set_opening(o, source=s, amount=(k + 3) * 10 * M, start_date=first, note="آزمون")

    # ---------------------------------------------------------------- counterparties (central and branch accounts)
    x.central_accs = [a for a in ps.PartyAccount.objects.filter(location__isnull=True).order_by("id")]
    for i in range(central_parties):
        cp = ps.create_counterparty(o, name=f"تأمین‌کننده‌ی مرکزی {i + 1}", scope="central")
        x.central_accs.append(ps.central_account(cp))
    x.branch_accs = {c: list(ps.branch_accounts(loc)) for c, loc in x.br.items()}
    for c, loc in x.br.items():
        for i in range(branch_parties):
            cp = ps.create_counterparty(o, name=f"طرف‌حساب {loc.name} {i + 1}", scope="branch", location=loc)
            x.branch_accs[c].append(ps.branch_accounts(loc).get(counterparty=cp))
    for i, a in enumerate([*x.central_accs, *(a for v in x.branch_accs.values() for a in v)]):
        if i % 9 == 4:
            continue                                                 # no opening: the balance is unknown, never zero
        ps.set_opening(o, acc=a, direction=("we_owe", "we_owe", "party_owes", "settled")[i % 4],
                       amount=0 if i % 4 == 3 else (i % 7 + 1) * M + i, note="آزمون",
                       start_date=first + datetime.timedelta(days=(0, 0, 9, 3)[i % 4]))
    ps.set_opening(o, acc=x.central_accs[0], direction="we_owe", amount=33 * M, start_date=x.days[days // 2], note="دوباره")
    entry = CE.Kind
    for i, a in enumerate(x.central_accs):
        for k in range(4):
            ps.save_entry(o, acc=a, kind=entry.INVOICE, entry_date=x.days[(i * 3 + k * 9) % days], amount=(k + 2) * M + i,
                          description=f"خرید {k}")
        if i % 3 == 0:                   # an old direct payment (no longer offered by the pages, still counted)
            CE.objects.create(counterparty=a.counterparty, account=a, kind=entry.PAYMENT, amount=M + i, created_by=x.owner,
                              entry_date=x.days[(i * 5) % days], description="نقد", is_void=bool(i % 2))
        if i % 4 == 1:
            ps.save_entry(cm, acc=a, kind=entry.SUPPLIER_RETURN, entry_date=x.days[i % 6], amount=300_000 + i,
                          weight_kg=D("4.5"))
    for c, accs in x.branch_accs.items():
        for i, a in enumerate(accs):
            for k in range(3):
                ps.save_entry(o, acc=a, kind=entry.INVOICE, entry_date=x.days[(i * 4 + k * 11) % days],
                              amount=(k + 1) * M + i, description=f"فاکتور {k}")
            e = ps.save_entry(req(x.mgr[c]), acc=a, kind=entry.PAYMENT, entry_date=x.days[i % days], amount=700_000 + i,
                              payment_source=x.src[c][0], description="پرداخت بانکی")
            if i % 5 == 0:
                ps.void_entry(o, e, "تکراری")
    for a, kind, amount in ((x.central_accs[1], entry.WRITEOFF_DOWN, 1_234), (x.branch_accs["fatemi"][1], entry.WRITEOFF_UP, 777),
                            (x.branch_accs["shahin"][2], entry.WRITEOFF_DOWN, 999)):
        CE.objects.create(counterparty=a.counterparty, account=a, kind=kind, location=a.location, entry_date=x.days[2],
                          amount=amount, description="حذف اختلاف", created_by=x.owner)
    for a in (x.central_accs[6], x.branch_accs["shahrara"][3]):       # inactive, one of them still with a balance
        type(a).objects.filter(pk=a.pk).update(is_active=False)
    inactive_cp = x.branch_accs["fatemi"][4].counterparty
    type(inactive_cp).objects.filter(pk=inactive_cp.pk).update(is_active=False)
    x.mgr["fatemi"].central_debt_accounts.add(*x.central_accs[:3])

    # ---------------------------------------------------------------- cash reports: every branch, every night but some
    x.closings = []
    for bi, (c, loc) in enumerate(x.br.items()):
        fields = list(CashFieldDef.objects.filter(location=loc, is_active=True, kind=CashFieldDef.Kind.MANUAL).order_by("id"))
        people = sorted((p for p in bs.active_persons(loc) if p.account_id), key=lambda p: p.pk)
        for k, day in enumerate(x.days):
            if k in (5 + bi, 23):
                continue                                             # a missing night
            shifts = (1, 2) if k % 6 == 2 else ((1, 3) if k % 13 == 4 else (3,))       # (1, 3): the shift is inside the day
            for sh in shifts:
                vals = {f.code: (20 + (k * 7 + j * 3 + bi) % 17) * M // (2 if len(shifts) == 2 else 1)
                        if f.role in ("pos", "deposit", "cash") else 0 for j, f in enumerate(fields)}
                slips = next(f.code for f in fields if f.role == "total_slips")
                lines = [bs.PersonLine(people[(k + j) % len(people)].pk, (j + 2) * M) for j in range(2)] if k % 3 == 0 else []
                vals[slips] = sum(vals.values()) + sum(l.amount for l in lines) + (k % 4 - 1) * 900_000
                cl = bs.save_closing(req(x.mgr[c]), location=loc, closing=None, business_date=day, shift=sh,
                                     manual_values=vals, new_receivables=[], payments=[], note="", person_lines=lines)
                x.closings.append(cl)
        bs.void_closing(o, CashClosing.objects.filter(location=loc, business_date=x.days[11], is_void=False).first(), "آزمون")
        for k in (1, 8, 15):
            CharcoalUsage.objects.create(location=loc, business_date=x.days[k], total_kg=D(9 + k), created_by=x.mgr[c])
        Receivable.objects.create(location=loc, customer_name="مشتری آزمون", amount=2 * M, created_on=x.days[9],
                                  origin=Receivable.Origin.LEGACY, created_by=x.mgr[c])

    # ---------------------------------------------------------------- expenses, exits, payments to suppliers, staff
    names = ("نان", "سبزی", "یخ", "تعمیر یخچال", "پیک", "نایلون", "آب معدنی", "شوینده", "متفرقه")
    x.staff = {}
    for bi, (c, loc) in enumerate(x.br.items()):
        cards = [s for s in x.src[c] if s.kind != PaymentSource.Kind.OTHER]
        rows = []
        for k, day in enumerate(x.days):
            for j in range(4):
                rows.append(Expense(location=loc, expense_date=day, expense_time=datetime.time(9 + j), created_by=x.mgr[c],
                                    amount=(((k * 5 + j * 11 + bi) % 13) + 1) * 150_000 * (12 if (k, j) == (3, 1) else 1),
                                    description=names[(k + j * 2) % len(names)], payment_source=cards[j % len(cards)],
                                    is_void=(k + j) % 17 == 0))
        Expense.objects.bulk_create(rows)
        for k in (2, 6, 14, 30):
            if k < days:
                ps.pay_supplier(req(x.mgr[c]), location=loc, source=cards[0], counterparty=x.central_accs[k % 4].counterparty,
                                target="central", day=x.days[k], amount=(k + 1) * 100_000, note="", client_token=token())
        for k, title in ((1, "A"), (4, "F"), (9, "M"), (20, "A")):
            if k < days:
                fs.save_exit(o, location=loc, source=cards[0], day=x.days[k], title=title, amount=(k + 1) * 200_000)
        for s in cards[:2]:
            SourceRealBalance.objects.create(source=s, day=x.days[days // 3], amount=60 * M + bi, created_by=x.owner)
        x.staff[c] = []
        for i in range(employees):
            hire = today - datetime.timedelta(days=100 + i * 11)
            e = hr.create_employee(o, location=loc, data={
                "first_name": f"نام{i}", "last_name": f"کارمند {loc.name} {i}", "nationality": "foreign", "doc_type": "other", "doc_number": token(), "hire_date": hire,
                "monthly_salary": (150 + i * 7) * M + 12_345, "role": "صندوقدار" if i == 0 else "سالن"})
            x.staff[c].append(e)
            hr.record_staff_payment(o, location=loc, employee=e, kind="advance", source=cards[0], day=x.days[3 + i],
                                    amount=(i + 1) * 2 * M)
            AttendanceDay.objects.create(employee=e, day=x.days[7 + i], kind="off", created_by=x.owner)
            SalaryAdjustment.objects.create(employee=e, kind=("bonus", "penalty")[i % 2], day=x.days[4], created_by=x.owner,
                                            salary_jyear=hr.month_of(x.days[4])[0], salary_jmonth=hr.month_of(x.days[4])[1],
                                            amount=500_000 + i, description="آزمون",
                                            approval="pending" if i == 2 else "approved")
        jy, jm = hr.month_of(today)
        py, pm = hr.shift_month(jy, jm, -1)
        q = hr.full_settlement(x.staff[c][0], x.days[2], (py, pm))
        if q.amount:
            hr.record_staff_payment(o, location=loc, employee=x.staff[c][0], kind="settlement_full", source=cards[0],
                                    day=x.days[2], amount=q.amount, salary_month=(py, pm))
        hr.set_salary(o, employee=x.staff[c][1], amount=199 * M)       # an edit-log change for «اصلاح حقوق»
        hr.resign_employee(o, employee=x.staff[c][employees - 1], last_day=x.days[1], reason="آزمون")
    fcards = [s for s in x.src["fatemi"] if s.kind != PaymentSource.Kind.OTHER]
    fs.save_exit(o, location=x.br["fatemi"], source=fcards[0], day=x.days[2], title="C", amount=3 * M)
    fs.save_exit(req(x.mgr["fatemi"]), location=x.br["fatemi"], source=fcards[0], day=x.days[3], title="H", amount=2 * M)
    fs.save_exit(req(x.mgr["shahin"]), location=x.br["shahin"], source=x.src["shahin"][0], day=x.days[3], title="O", amount=M)
    x.kstaff = [hr.create_employee(o, location=x.kitchen, data={
        "first_name": "آشپز", "last_name": f"مرکزی {i}", "nationality": "foreign", "doc_type": "other", "doc_number": token(), "monthly_salary": 210 * M,
        "hire_date": today - datetime.timedelta(days=90), "role": "آشپز"}) for i in range(3)]
    hr.record_staff_payment(o, location=x.br["fatemi"], employee=x.kstaff[0], kind="advance", source=fcards[0],
                            day=x.days[4], amount=5 * M)
    _warehouse(x, o, cm, days, token)
    _contest(x, o)
    return x


VERSION = {"price_type": "daily", "purchase_price": 1_000_000, "yield_kg": D("50"), "additives_cost": 5000, "overhead": 100,
           "screw_percent": D("10"), "pack_kg": D("10"), "pack_pieces": None, "piece_kg": None}


def _warehouse(x, o, cm, days, token):
    first = x.days[-1]
    x.items = items = {k: Item.objects.get(key=k) for k in ("breast-plain", "breast-marinated", "thigh-boneless", "loin", "wing")}
    chicken = Item.objects.get(key="chicken-bone")
    additive = ws.save_item(o, None, name="افزودنی آزمون", unit="kg", group=Item.Group.ADDITIVE, buy_unit="kg")
    ws.add_version(o, additive, effective_date=first, additive_rows=None, data={
        **{f: None for f in ws.ItemVersion.DATA_FIELDS}, "purchase_price": 90_000, "price_type": ""})
    for i, it in enumerate(items.values()):
        ws.add_version(o, it, effective_date=first, data={**VERSION, "purchase_price": (i + 2) * 300_000},
                       additive_rows=[(additive, D(3))] if i == 0 else None)
    ws.add_version(o, items["wing"], effective_date=x.days[5], data={**VERSION, "purchase_price": 990_000, "pack_kg": D("5")},
                   additive_rows=None)
    ws.add_version(o, chicken, effective_date=first, additive_rows=None, data={
        **VERSION, "pack_kg": None, "pack_pieces": 15, "piece_kg": D("1.2")})
    plain, breast, thigh, loin, wing = items.values()
    R, L = wp.RowInput, cs.LineInput
    group = swap.save_group(o, name="گروه آزمون", members=[(plain, D(60)), (breast, D(40))])
    swap.link_back_waste(o, group)
    x.swap = group
    for i, (code, n) in enumerate((("drinks", 2), ("packaging", 3))):                             # not counted yet
        some = Item.objects.filter(group__code=code, unit="piece", is_active=True).order_by("sort_order", "id")[:n]
        swap.save_group(o, name=f"گروه آزمون {i + 2}", members=[(it, None) for it in some])
    for code, it, kg in (("9001", plain, "0.300"), ("9002", thigh, "0.250"), ("9003", loin, "0.200"), ("9004", wing, "0.400")):
        dishes.save_dish(o, code, name=f"غذای آزمون {code}", rows=[dishes.RowIn(item=it, unit="gram", qty=D(kg) * 1000)])
    for size in KoobidehSize.objects.all():
        dishes.save_koob(o, size, rows=[dishes.RowIn(item=Item.objects.get(key="veal"), unit="gram", qty=D(90))])
    dishes.DishVersion.objects.update(effective_from=None)
    dishes.KoobidehVersion.objects.update(effective_from=None)

    def packs(full, partial, size="10.000"):
        return stock.Typed(packs=[(D(size), full)], partial=D(partial))
    # the base of every place, then records after (and before) it
    for place in (x.kitchen, x.br["fatemi"], x.br["shahin"]):
        big = 90 if place.pk == x.kitchen.pk else 30
        stock.start_from(o, place, x.days[-2], {it: packs(big + i, "2.5") for i, it in enumerate((plain, breast, thigh))}, "آزمون")
        stock.save_counts(o, place, x.days[-1], {loin: packs(big, "1")})
    x.purchases, x.sales = [], []
    for k in range(0, days, 3):
        acc = x.central_accs[k % 5]
        x.purchases.append(wp.save_purchase(cm, account=acc, day=x.days[k], rows=[
            R(item_id=plain.pk, qty=D(60 + k), price=700_000), R(item_id=thigh.pk, qty=D(40), price=900_000 + k * 1000),
            R(item_id=(chicken if k % 2 else wing).pk, qty=D(30), price=800_000)]))
    parties_void = x.purchases[4]
    wp.void_purchase(o, parties_void, "آزمون")
    for bi, (c, loc) in enumerate(x.br.items()):
        for k in range(0, days, 2):
            inv = cs.save_item_invoice(cm, location=loc, invoice_date=x.days[k], typed_amount=None, lines=[
                L(plain.pk, 1 + k % 3, D("1.5")), L(thigh.pk, 1, None), L(loin.pk, 1, D("0.5"))])
            x.sales.append(inv)
            if k > 2 or bi == 1:
                cs.confirm_invoice(req(x.mgr[c]), inv)
        cs.void_invoice(o, x.sales[-1], "آزمون")
        free = cs.save_item_invoice(o, location=loc, invoice_date=x.days[3], typed_amount=None, no_charge=True,
                                    lines=[L(wing.pk, 1, None)])
        x.sales.append(free)
        for k in (1, 12):
            cs.save_invoice(o, location=loc, invoice=None, data={
                "invoice_date": x.days[k], "category": "store", "description": "ظروف", "amount": (k + 1) * M, "note": "",
                "external_ref": ""})
        cs.save_return(req(x.mgr[c]), location=loc, ret=None, data={
            "return_date": x.days[2], "category": "cold", "description": "برگشت", "amount": 400_000, "external_ref": "",
            "note": "", "stock_item": thigh, "stock_qty": D("2")})
    x.waste = [stock.save_waste(cm, x.kitchen, item=plain, day=x.days[1], qty=D("1.2"), reason="آزمون"),
               stock.save_waste(req(x.mgr["fatemi"]), x.br["fatemi"], item=thigh, day=x.days[2], qty=D("0.7"), reason="آزمون")]
    gone = stock.save_waste(cm, x.kitchen, item=thigh, day=x.days[6], qty=D("3"), reason="آزمون")
    type(gone).objects.filter(pk=gone.pk).update(is_void=True)
    ps.save_entry(cm, acc=x.central_accs[2], kind=CE.Kind.SUPPLIER_RETURN, entry_date=x.days[3], amount=900_000,
                  weight_kg=D("6"), stock_item=thigh)
    from apps.finance.models import GoodsExit
    GoodsExit.objects.create(location=x.kitchen, title="A", item=plain, exit_date=x.days[4], unit="kg", qty=D("2"),
                             unit_price=700_000, value=1_400_000, created_by=x.owner)
    GoodsExit.objects.create(location=x.br["fatemi"], title="H", item=thigh, exit_date=x.days[4], unit="kg", qty=D("1"),
                             created_by=x.mgr["fatemi"])
    BackWaste.objects.create(location=x.br["fatemi"], day=x.days[3], kg=D("1.4"), created_by=x.mgr["fatemi"])
    # goods loans: approved with an item + a return, a pending one
    loan = GoodsLoan.objects.create(lender=x.br["fatemi"], borrower=x.br["shahin"], loan_date=x.days[8], goods=thigh.name,
                                    quantity=D("5"), unit="کیلو", stock_item=thigh, status=LS.APPROVED,
                                    created_by=x.mgr["fatemi"])
    GoodsLoanReturn.objects.create(loan=loan, return_date=x.days[2], quantity=D("2"), status=LS.APPROVED,
                                   created_by=x.mgr["shahin"])
    GoodsLoan.objects.create(lender=x.kitchen, borrower=x.br["fatemi"], loan_date=x.days[1], goods="ظرف", quantity=D("3"),
                             unit="عدد", created_by=x.cm)
    # night files of the two switched-on branches, some nights missing; one month file (never counts)
    rows = []
    for c in ("fatemi", "shahin"):
        for k, day in enumerate(x.days):
            if k == 0 or k in (7, 19):
                continue
            f = SalesFile.objects.create(location=x.br[c], kind=Kind.DAY, period_start=day, original_name=f"{c}-{k}.xlsx",
                                         size=100, layout=Layout.INVOICE,
                                         row_count=6, invoice_count=5, total=30 * M, created_by=x.owner, file="sales/none.xlsx",
                                         is_live=k != 9)
            for j, code in enumerate(("9001", "9002", "9003", "9004", "211", "100")):
                q = D((k + j * 2) % 7 + 1)
                rows.append(SalesRow(file=f, line=j + 1, code=code, name=f"غذای آزمون {code}", invoice_no=str(j + 1),
                                     unit_price=M, quantity=q, amount=int(q) * M, discount=0, service=0, tax=0,
                                     total=int(q) * M, is_free=False))
    if days > 25:
        for f in SalesFile.objects.filter(period_start=x.days[20], kind=Kind.DAY):
            rows.append(SalesRow(file=f, line=9, code="77777", name="غذای بی‌آنالیز", unit_price=M, quantity=D(1), amount=M,
                                 discount=0, service=0, tax=0, total=M))
    SalesRow.objects.bulk_create(rows)
    # later counts: complete, incomplete, and one of a swap group
    for place, u in ((x.kitchen, x.cm), (x.br["fatemi"], x.mgr["fatemi"]), (x.br["shahin"], x.mgr["shahin"])):
        r = req(u)
        stock.save_counts(r, place, x.days[10], {plain: packs(20, "3"), breast: packs(18, "2"), thigh: packs(25, "1.5")})
        stock.save_counts(r, place, x.days[4], {thigh: packs(24, "4"), loin: packs(9, "2"),
                                                plain: stock.Typed(packs=[(D("10.000"), 4)], partial=None)})


def _contest(x, o):
    jy, jm = contest.month_of(x.today)
    contest.start_period(o, contest.shift_month(jy, jm, -3), (jy, jm))
    period = contest.open_period()
    for i, loc in enumerate(x.br.values()):
        for k in (3, 2):
            contest.set_month_sales(o, period, loc, *contest.shift_month(jy, jm, -k), (900 + i * 40 + k) * M)
