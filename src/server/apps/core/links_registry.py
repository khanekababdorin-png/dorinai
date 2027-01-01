"""T-101 PART C (owner, D-119): «one event — one source record». THE ONE registry of how every model that holds an
amount, a quantity or a business date reaches the related places. Each entry is one of:

    LIVE   other places read this record live (nothing copied; a change shows everywhere at once)
    SYNC   a copy is unavoidable: ONE sync function keeps it in step in the same transaction on every path
    FIXED  a figure fixed on purpose (it must NOT follow later changes) — with the reason

apps/core/tests_t101.py fails when a model with such a field, or a model of the ✎ editor's registry, is missing here:
a new page or table cannot be added without deciding this. Rules: docs/DEVELOPER_GUIDE.md «یک رویداد، یک منبع»."""

LIVE, SYNC, FIXED = "live", "sync", "fixed"

LINKS = {
    # ---- branch: cash and cards
    "branch.cashclosing": (SYNC, "its date → automatic settlement, hand-made central payments, customer debts / payments: "
                                 "branch.services.refresh_day → parties.services.sync_closing_barats + _follow_report_date"),
    "branch.cashclosingvalue": (LIVE, "card / cash totals read the values (finance.services, branch.cash)"),
    "branch.cashclosingpersonline": (SYNC, "rows «بابت حساب مرکزی» → automatic barat + central payment: "
                                           "parties.services.sync_closing_barats"),
    "branch.cashdaynote": (LIVE, "a note only"),
    "branch.cashshortagealert": (SYNC, "recomputed from the day: branch.services.refresh_shortage_alert"),
    "branch.charcoalusage": (LIVE, "quantity of the day, read where shown; T-105: the branch stock of «زغال» reads it live"),
    "branch.closingoverride": (FIXED, "an owner figure typed over a computed one (owner, T-024)"),
    "branch.expense": (SYNC, "its central payments / supplier barat follow it both ways: central.services.expense_links "
                             "+ sync_auto_payment / sync_auto_expense; staff link: personnel.services.link_expense; "
                             "card, salary, branch ↔ central read it live"),
    "branch.receivable": (SYNC, "created by a cash report: date = the report's (branch.services._follow_report_date)"),
    "branch.receivablepayment": (SYNC, "created by a cash report: date = the report's (branch.services._follow_report_date)"),
    "branch.shortageallowance": (LIVE, "a limit read by the shortage alert"),
    # ---- central
    "central.centralinvoice": (LIVE, "branch ↔ central balance and stock read it; an edit waiting for the other side "
                                     "keeps the confirmed figures (FIXED until approval, D-084)"),
    "central.centralinvoicechange": (FIXED, "a proposal: counts only when approved; closed by any owner edit / void"),
    "central.centralinvoiceline": (FIXED, "the price on an issued invoice line never follows a later price (D-108)"),
    "central.centralopening": (FIXED, "an opening amount and its date («شروع از این موجودی»)"),
    "central.centralpayment": (SYNC, "with its expense / barat: central.services.sync_auto_payment / sync_auto_expense; "
                                     "with its cash report: parties.services.sync_closing_barats"),
    "central.centralreturn": (LIVE, "branch ↔ central balance and both stocks (warehouse.stock._back_moves)"),
    # ---- finance
    "finance.goodsexit": (FIXED, "the value once priced never follows a later price; an exit «بدون قیمت» takes the price "
                                 "once valid (finance.goods.fill_unpriced); stock reads it live"),
    "finance.shareopening": (FIXED, "an opening amount and its date"),
    "finance.sourceexit": (LIVE, "card, partners' exits, branch ↔ central («خروج مرکزی») read it"),
    "finance.sourceopening": (FIXED, "an opening amount and its date"),
    "finance.sourcerealbalance": (FIXED, "a recorded real card balance (D-105)"),
    # ---- home
    "home.contestmonthsales": (FIXED, "an announced contest result / an owner figure typed over a computed one"),
    # ---- loans
    "loans.goodsloan": (LIVE, "with an item: both stocks read the approved loan (warehouse.stock._loan_moves); an edit "
                              "waits for the other side"),
    "loans.goodsloanreturn": (LIVE, "with an item: both stocks read the approved return (warehouse.stock._loan_moves)"),
    # ---- parties
    "parties.barat": (SYNC, "one document with its central payment (and a supplier payment's expense): "
                            "central.services._follow_barat / sync_auto_expense, owner.record_edit._after_edit"),
    "parties.counterpartyentry": (LIVE, "supplier ledgers, cards and stock (goods purchase / return) read it; a goods "
                                        "entry changes only with its rows (warehouse.purchases)"),
    "parties.counterpartyopening": (FIXED, "an opening amount and its date"),
    # ---- personnel
    "personnel.attendance": (LIVE, "salary reads it"),
    "personnel.attendanceday": (LIVE, "salary reads it"),
    "personnel.employee": (SYNC, "hire date → first period (owner.record_edit._after_edit); end of work only through "
                                 "personnel.services.deactivate_employee / resign_employee (closes the period); T-106: "
                                 "monthly_salary = a copy of the latest SalaryRate row, written only by "
                                 "personnel.services._sync_salary_copy (set_salary / correct_salary_history)"),
    "personnel.employeeopening": (FIXED, "an opening amount and its date"),
    "personnel.employmentperiod": (LIVE, "salary reads it"),
    "personnel.rolechange": (LIVE, "salary / role read it"),
    "personnel.salaryadjustment": (LIVE, "salary reads it"),
    "personnel.salaryrate": (LIVE, "T-106 (D-124): every month's pay reads the salary OF THAT MONTH live "
                                   "(personnel.services.salary_for); a change counts from the 1st of its month on"),
    "personnel.salaryreview": (FIXED, "T-106: the owner's decision on correcting earlier months (no figure is read from it)"),
    # ---- sales files
    "salesfiles.salesfile": (LIVE, "T-107c: its night total is read live as «کل فیش» when none is typed (branch.cash.day_total); a replaced / voided file leaves the stock use at once (warehouse.use)"),
    "salesfiles.salesrow": (LIVE, "stock use and dish figures read the live file"),
    # ---- warehouse
    "warehouse.backwaste": (LIVE, "central stock reads it"),
    "accountant.check": (FIXED, "T-110 part C (D-130): a mark with a fingerprint; compared with the live figures, nothing calculates with it"),
    "accountant.question": (LIVE, "a message about a record; the state is read from the conversation"),
    "salesfiles.salesitemsum": (LIVE, "T-110 part D5: sums of a file whose rows never change; written with them (salesfiles.sums), checked by sales_sums"),
    "salesfiles.salesreceiptsum": (LIVE, "T-110 part D5: the same, per receipt"),
    "salesfiles.gapanswer": (LIVE, "T-110 part B: counts only while its number is missing in a counted night file (salesfiles.gaps.in_force)"),
    "salesfiles.gapdish": (LIVE, "«پخته و برگشت خورد»: read with the night's sold dishes (warehouse.use.moves)"),
    "warehouse.branchinvoice": (LIVE, "T-110 (D-130): that branch's stock reads its rows; money it MADE (expense / supplier entry) "
                                      "is one document with it (warehouse.bought._follow_money / _void_made), LINKED money is only read"),
    "warehouse.branchinvoiceline": (LIVE, "the branch stock reads the live rows (warehouse.stock._bought_moves)"),
    "warehouse.branchinvoicesetting": (FIXED, "«فاکتورها تا تاریخ … کامل است»: a date said by the accountant; only a label reads it"),
    "warehouse.dishrow": (FIXED, "dish analysis «از امروز به بعد»: earlier days keep the earlier analysis"),
    "warehouse.packversion": (FIXED, "T-110 part F: «از امروز به بعد» keeps the earlier days; «از اول» is read again live (warehouse.packs)"),
    "warehouse.packrow": (FIXED, "T-110 part F: the same"),
    "warehouse.dishversion": (FIXED, "dish analysis «از امروز به بعد»: earlier days keep the earlier analysis"),
    "warehouse.item": (LIVE, "read where counted"),
    "warehouse.itemversion": (FIXED, "a price version from its date; earlier invoice lines keep their price"),
    "warehouse.koobidehrow": (FIXED, "versioned from its date (owner only)"),
    "warehouse.koobidehversion": (FIXED, "versioned from its date (owner only)"),
    "warehouse.purchasedraft": (FIXED, "a request: nothing counts until approved; closed when its purchase changes "
                                       "(warehouse.purchases.close_stale_drafts)"),
    "warehouse.purchaseline": (LIVE, "central stock and the supplier entry (amount = Σ rows) change together"),
    "warehouse.stockcount": (FIXED, "a recorded real count"),
    "warehouse.stockstart": (FIXED, "«شروع از این موجودی» and its date"),
    "warehouse.stockwaste": (LIVE, "stock reads it"),
    "warehouse.swapmember": (LIVE, "stock judgement reads the group shares"),
    "warehouse.versionadditive": (FIXED, "part of a price version from its date"),
    # ---- ✎ editor only (no money field, registered there)
    "branch.personaccount": (LIVE, "«پوز X»: its rows are read live"),
    "parties.counterparty": (LIVE, "a name; accounts read it"),
    "files.attachment": (LIVE, "a file linked to a record"),
}

# THE fixed-on-purpose list (owner, T-101): these do not follow later changes.
FIXED_ON_PURPOSE = [
    "the price on an issued invoice line (a later purchase price or price version never changes it)",
    "the value of a goods exit once it has a price",
    "a recorded real count and a recorded real card balance",
    "«شروع از این موجودی» and every other opening amount and its date",
    "an edit that waits for the other side: the confirmed figures count until approval",
    "dish analysis «از امروز به بعد» (earlier days keep the earlier analysis)",
    "an announced contest result, and an owner figure typed over a computed one",
]
