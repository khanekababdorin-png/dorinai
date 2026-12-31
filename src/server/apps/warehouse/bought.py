"""T-110 part A (owner, D-130) — «ثبت فاکتور خرید» of a BRANCH: THE rules of the goods a branch buys itself.

* Separate records (models_bought): central's stock, prices, yields and lists read PurchaseLine and never see these rows.
* STOCK: the live rows with an item enter that branch's stock on the invoice date (warehouse.stock._bought_moves), read
  live, once. A row without an item («کالای بیرون از فهرست») never blocks; it counts from the invoice date once the owner
  connects it (connect_line).
* MONEY, ONCE — `state_of` (read live, never stored):
    LINKED   belongs to a record that already existed (a plain expense, or an INVOICE entry of the branch's supplier
             account). Linking changes nothing in that record; voiding the invoice only unlinks.
    PAID     the invoice made ONE expense (`made`), its «شرح» = the supplier's name only (one title in «جمع هر هزینه»)
    UNPAID   the invoice made ONE INVOICE entry on the supplier's branch account (`made`)
    WAITING  no money record (what the accountant saves when none is found), or the linked record was voided
  Money that was MADE and the invoice are ONE document: edit, void, «حذف مالک» and its restore move both; the expense /
  entry pages lead here. After an ACCOUNTANT's edit of such an invoice the money stays until the manager or the owner
  confirms again (`needs_confirm`: the made figure differs from the invoice).
  A supplier PAYMENT or a «پوز» row is never linked: the account still needs the invoice.
* NEVER TWICE: same branch + supplier + number (number_key) is refused under the branch lock, also against typed INVOICE
  entries of the supplier account. Other likeness is a warning (warehouse.prechecks.branch_invoice).
* WHO: can_enter (owner switch per branch), can_change (own records only), can_decide (money: manager / owner)."""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from difflib import SequenceMatcher

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali, once
from apps.core.db import lock_location
from apps.core.models import Location
from apps.core.money import format_amount
from apps.core.names import named
from apps.core.suggest import normalize
from . import pricing
from .models import BranchInvoice, BranchInvoiceLine, BranchInvoiceSetting, Item, ItemGroup

NEAR = 3                       # days: «نزدیک» for a money record, a double invoice and goods that came from central
VOID, LINKED, PAID, UNPAID, WAITING = "void", "linked", "paid", "unpaid", "waiting"
STATE_TEXT = {VOID: "باطل‌شده", LINKED: "وصل به ثبت مدیر", PAID: "پرداخت شد", UNPAID: "هنوز پرداخت نشده", WAITING: "منتظر پول"}
STATE_CSS = {VOID: "pill--quiet", LINKED: "pill--good", PAID: "pill--good", UNPAID: "pill--warn", WAITING: "pill--bad"}
MADE_MSG = "این مورد از «فاکتور خرید» شعبه آمده است؛ پول و کالا با هم فقط در صفحه‌ی همان فاکتور اصلاح یا باطل می‌شوند."
NO_ACCOUNT_MSG = ("این فروشنده در این شعبه حساب ندارد، پس بدهی‌اش جایی ثبت نمی‌شود. مالک باید اول برایش در همین شعبه "
                  "حساب باز کند؛ تا آن وقت فاکتور «منتظر پول» می‌ماند.")


class SameInvoice(BusinessError):
    """The one hard block: this paper is already recorded. `url` = the existing one."""
    def __init__(self, text, url):
        super().__init__(text)
        self.url = url


# ------------------------------------------------------------------ keys

def number_key(raw) -> str:
    """Persian / Latin digits, spaces and leading zeros make no difference."""
    s = normalize(raw).replace(" ", "")
    return (s.lstrip("0") or "0") if s else ""


def name_key(raw) -> str:
    return normalize(raw).replace(" ", "")


def alike(name, text) -> bool:
    """Does the text of a money record point to this supplier? (the name, one of its words, or nearly the name)"""
    a, b = name_key(name), name_key(text)
    if not a or not b:
        return False
    if a in b or (len(b) > 2 and b in a) or SequenceMatcher(None, a, b).ratio() >= 0.75:
        return True
    words = {w for w in normalize(name).split() if len(w) > 2}
    return bool(words & set(normalize(text).split()))


# ------------------------------------------------------------------ who

def branches():
    return list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))


def branches_for(user):
    """Whose invoices this user may look at: owner, partner (look only), accountant = every live branch; a manager = the
    own one; the central manager = none."""
    if user.is_owner or user.is_partner or user.is_accountant:
        return branches()
    if user.is_branch_manager:
        return [b for b in branches() if b.pk == user.location_id]
    return []


def _manages(user, loc) -> bool:
    return user.is_branch_manager and user.location_id == loc.pk          # never the partner (looks only)


def setting(loc):
    return BranchInvoiceSetting.objects.filter(location=loc).first() or BranchInvoiceSetting(location=loc)


def can_enter(user, loc, who=None) -> bool:
    """New invoices, by the owner's switch of the branch («مدیر و حسابدار / فقط مدیر / فقط حسابدار»)."""
    W = BranchInvoiceSetting.Who
    if user.is_owner:
        return True
    if not (user.is_accountant or _manages(user, loc)):
        return False
    who = who or setting(loc).who
    return who == W.BOTH or who == (W.ACCOUNTANT if user.is_accountant else W.MANAGER)


def can_decide(user, loc) -> bool:
    """The money of an invoice: that branch's manager or the owner. Never the accountant, never the partner."""
    return user.is_owner or _manages(user, loc)


def can_change(user, inv) -> bool:
    """Edit / void: the accountant and the manager only their OWN invoices (the manager in the edit window); owner all."""
    from apps.branch.services import can_edit_day
    if inv.is_void:
        return False
    if user.is_owner:
        return True
    if inv.created_by_id != user.pk:
        return False
    return user.is_accountant or (_manages(user, inv.location) and can_edit_day(user, inv.location, inv.invoice_date))


def can_mark(user, loc) -> bool:
    """«همین است» (paper arrived) and «نیاز به اصلاح»: everyone who works with the invoices (not the partner)."""
    return user.is_owner or user.is_accountant or _manages(user, loc)


def _need(ok):
    if not ok:
        raise PermissionDenied


# ------------------------------------------------------------------ suppliers and goods of the form

def supplier_accounts(loc):
    from apps.parties.services import branch_accounts
    return list(branch_accounts(loc, include_inactive=False).order_by("counterparty__name"))


def resolve_supplier(loc, account_id, typed):
    """(account, typed name). A typed name of an account of THIS branch is that account; a supplier that has only a
    central account is refused; any other name stays a typed name (paid on the spot)."""
    from apps.parties.models import PartyAccount
    typed = " ".join((typed or "").split())[:100]
    if account_id:
        acc = next((a for a in supplier_accounts(loc) if a.pk == account_id), None)
        if acc is None:
            raise BusinessError("تأمین‌کننده را از فهرست همین شعبه انتخاب کنید.")
        return acc, ""
    if not typed:
        raise BusinessError("تأمین‌کننده را انتخاب کنید یا نامش را بنویسید.")
    key, central = name_key(typed), False
    for a in PartyAccount.objects.filter(Q(location=loc) | Q(location__isnull=True)).select_related("counterparty", "location"):
        if name_key(a.counterparty.name) == key:
            if a.location_id is not None:
                return a, ""
            central = True
    if central:
        raise BusinessError("این تأمین‌کننده فقط با مرکزی حساب دارد؛ کالای او را مرکزی می‌خرد و با فاکتور مرکزی به شعبه می‌رسد.")
    return None, typed


def offered_items():
    """Goods a branch may buy: never cold storage (bought by central only), never an additive."""
    return (Item.objects.filter(is_active=True, group__is_active=True)
            .exclude(group__in=(ItemGroup.COLD, ItemGroup.ADDITIVE)).order_by("group__sort_order", "sort_order", "id"))


def catalog(loc) -> list:
    """The goods of the form, this branch's most used first, each with THIS branch's own last price only (never central's
    or the owner's price)."""
    items = list(offered_items())
    used, last = {}, {}
    since = timezone.localdate() - timedelta(days=180)
    for l in (BranchInvoiceLine.live().filter(invoice__location=loc, item__in=items, invoice__invoice_date__gte=since)
              .order_by("invoice__invoice_date", "invoice_id", "id")
              .values("item_id", "price", "price_per", "pack_content")):
        used[l["item_id"]] = used.get(l["item_id"], 0) + 1
        last[l["item_id"]] = l
    show = lambda x: "" if x is None else format(Decimal(x).normalize(), "f")     # noqa: E731
    out = [{"id": i.pk, "name": i.name, "unit": i.unit_word, "pack": i.pack_name if i.packaged else "",
            "content": show(i.pack_content) if i.packaged else "",
            "last": last[i.pk]["price"] if i.pk in last else "", "per": last[i.pk]["price_per"] if i.pk in last else ""}
           for i in items]
    return sorted(out, key=lambda c: -used.get(c["id"], 0))


# ------------------------------------------------------------------ rows and total

@dataclass
class RowIn:
    item_id: int | None = None
    name: str = ""
    packs: int | None = None
    content: Decimal | None = None
    loose: Decimal | None = None
    price: int | None = None
    per: str = "unit"


def plan(rows, old_lines=()):
    """([unsaved BranchInvoiceLine], [error]). `old_lines` = the rows before an edit: their goods stay allowed, and a
    name the owner already connected stays connected."""
    P = BranchInvoiceLine.Per
    items = {i.pk: i for i in offered_items()}
    items.update({l.item_id: l.item for l in old_lines if l.item_id and not l.typed_name})
    by_name = {name_key(i.name): i for i in items.values()}
    known = {name_key(l.typed_name): l for l in old_lines if l.typed_name and l.item_id}
    out, errors = [], []
    for n, r in enumerate(rows, 1):
        at = f"ردیف {jalali.to_fa_digits(n)}: "
        name, item, line = " ".join((r.name or "").split())[:100], None, BranchInvoiceLine(sort_order=n)
        if r.item_id:
            item = items.get(r.item_id)
            if item is None:
                errors.append(at + "این کالا در فهرست خرید شعبه نیست (گوشت و مرغ را فقط مرکزی می‌خرد).")
                continue
        elif name:
            item = by_name.get(name_key(name))
            if item is None and name_key(name) in known:
                was = known[name_key(name)]
                item, line.typed_name = was.item, name
                line.resolved_by, line.resolved_at = was.resolved_by, was.resolved_at
            elif item is None:
                line.typed_name = name
        else:
            errors.append(at + "کالا را انتخاب کنید یا نامش را بنویسید.")
            continue
        content, packs, loose = r.content, r.packs or 0, r.loose or Decimal(0)
        if packs and not content and item is not None and item.packaged:
            content = item.pack_content
        if packs and not content:
            errors.append(at + "بنویسید هر بسته چند تاست.")
            continue
        qty = Decimal(packs) * Decimal(content or 0) + loose
        if qty <= 0:
            errors.append(at + "مقدار را بنویسید.")
            continue
        if item is not None and item.is_piece and (qty != qty.to_integral_value() or loose != loose.to_integral_value()):
            errors.append(at + f"تعداد «{item.name}» باید عدد صحیح باشد.")
            continue
        if r.price is None:
            errors.append(at + "قیمت را بنویسید.")
            continue
        per = P.PACK if r.per == P.PACK and content else P.UNIT
        if per == P.PACK:
            from .purchases import package_amount
            line.amount = package_amount(packs, loose, content, r.price)
        else:
            line.amount = pricing.rial(qty * r.price)
        line.item, line.unit = item, item.unit if item is not None else ""
        if packs:
            line.pack_name = (item.pack_name if item is not None and item.packaged else "") or "بسته"
        line.packs, line.pack_content, line.loose = packs or None, content if packs or per == P.PACK else None, loose or None
        line.qty, line.price, line.price_per = qty, r.price, per
        out.append(line)
    return out, errors


def total_of(lines, discount=0, delivery=0) -> int:
    """THE total of a branch invoice = Σ rows − discount + delivery."""
    return sum(l.amount for l in lines) - (discount or 0) + (delivery or 0)


# ------------------------------------------------------------------ money: reading

def money_of(inv):
    """The invoice's live money record (expense or entry), else None."""
    rec = inv.expense if inv.expense_id else inv.entry if inv.entry_id else None
    if inv.entry_id and not inv.expense_id and rec.kind != "invoice":
        return None                            # a linked entry that was turned into a payment is no invoice any more
    return rec if rec is not None and not rec.is_void else None


def state_of(inv) -> str:
    if inv.is_void:
        return VOID
    rec = money_of(inv)
    if rec is None:
        return WAITING
    return LINKED if not inv.made else PAID if inv.expense_id else UNPAID


def money_day(inv):
    """The date of the money the invoice makes: the payment day of an expense, else the invoice date."""
    return inv.paid_on if inv.paid_on and not inv.entry_id else inv.invoice_date


def needs_confirm(inv) -> bool:
    """MADE money that is not the invoice's figure any more (an accountant's edit): waits for the manager / the owner."""
    rec = money_of(inv)
    if inv.is_void or not inv.made or rec is None:
        return False
    if inv.entry_id and rec.external_ref != inv.number:
        return True
    return (rec.amount, getattr(rec, "expense_date", None) or rec.entry_date) != (inv.total, money_day(inv))


def _covered(expense_ids, exclude=None) -> dict:
    """{expense id: Σ of the live invoices linked to it}."""
    out = {}
    for pk, n in (BranchInvoice.objects.filter(expense__in=expense_ids, is_void=False).exclude(pk=exclude)
                  .values_list("expense_id", "total")):
        out[pk] = out.get(pk, 0) + n
    return out


def linked_diff(inv) -> int:
    """LINKED only: the money record − the invoices on it (0 = equal). Nobody's figure is changed by it."""
    rec = money_of(inv)
    if rec is None or inv.made:
        return 0
    return rec.amount - (_covered([rec.pk])[rec.pk] if inv.expense_id else inv.total)


def waiting_q():
    """The invoices that wait for the manager / the owner: no live money, or made money that differs (needs_confirm)."""
    none = (Q(expense__isnull=True) | Q(expense__is_void=True)) & (Q(entry__isnull=True) | Q(entry__is_void=True) | ~Q(entry__kind="invoice"))
    moved = Q(made=True) & (
        (Q(entry__isnull=False) & (~Q(entry__amount=F("total")) | ~Q(entry__entry_date=F("invoice_date"))
                                        | ~Q(entry__external_ref=F("number"))))
        | (Q(expense__isnull=False) & (~Q(expense__amount=F("total"))
                                       | (Q(paid_on__isnull=True) & ~Q(expense__expense_date=F("invoice_date")))
                                       | (Q(paid_on__isnull=False) & ~Q(expense__expense_date=F("paid_on"))))))
    return Q(is_void=False) & (none | moved)


def joined(qs):
    return qs.select_related("location", "account__counterparty", "account__location", "expense__payment_source",
                             "entry__account", "created_by", "money_by", "paper_by", "fix_by")


def waiting(loc) -> list:
    return list(joined(BranchInvoice.objects.filter(waiting_q(), location=loc)))


def waiting_counts(locs) -> dict:
    return dict(BranchInvoice.objects.filter(waiting_q(), location__in=[b.pk for b in locs]).order_by()
                .values("location").annotate(n=Count("id")).values_list("location", "n"))


def old_waiting(locs, days=3) -> int:
    """T-110 part C3: the owner's line — waiting invoices recorded more than `days` days ago."""
    return BranchInvoice.objects.filter(waiting_q(), location__in=locs, created_at__lt=timezone.now() - timedelta(days=days)).count()


@dataclass
class Cand:
    """A money record that may be the invoice's. `left` = what it has free for this invoice."""
    key: str
    obj: object
    kind: str
    day: object
    amount: int
    left: int
    text: str
    same_amount: bool
    same_name: bool
    near: int = 0

    @property
    def exact(self):
        return self.same_amount and self.same_name


def eligible(loc, day, account, *, exclude=None, near=NEAR):
    """[(expense or INVOICE entry, free amount)] an invoice of this branch may be linked to. Never a salary, a payment to
    a central supplier, a supplier PAYMENT, or money another invoice made."""
    from apps.branch.models import Expense
    from apps.central.models import CentralPayment
    from apps.parties.models import Barat, CounterpartyEntry
    span = (day - timedelta(days=near), day + timedelta(days=near))
    expenses = list(Expense.objects.filter(location=loc, is_void=False, expense_date__range=span, employee__isnull=True,
                                           employee_kind="").select_related("payment_source").order_by("-expense_date", "-id"))
    ids = [e.pk for e in expenses]
    taken = set(CentralPayment.objects.filter(expense__in=ids, is_void=False).values_list("expense_id", flat=True))
    taken |= set(Barat.objects.filter(expense__in=ids, is_void=False).values_list("expense_id", flat=True))
    taken |= set(BranchInvoice.objects.filter(expense__in=ids, is_void=False, made=True).exclude(pk=exclude)
                 .values_list("expense_id", flat=True))
    used = _covered(ids, exclude)
    out = [(e, e.amount - used.get(e.pk, 0)) for e in expenses if e.pk not in taken]
    if account is not None:
        entries = list(CounterpartyEntry.objects.filter(account=account, kind=CounterpartyEntry.Kind.INVOICE, is_void=False,
                                                        entry_date__range=span).order_by("-entry_date", "-id"))
        busy = set(BranchInvoice.objects.filter(entry__in=entries, is_void=False).exclude(pk=exclude)
                   .values_list("entry_id", flat=True))
        out += [(e, e.amount) for e in entries if e.pk not in busy]
    return out


def candidates(loc, day, total, account, name, *, exclude=None, wide=False) -> list:
    """The records that may already hold this invoice's money, best first. `wide` (the manager's own list) = every
    record of the near days; else only the ones with the same amount or a similar name."""
    out = []
    for e, left in eligible(loc, day, account, exclude=exclude):
        entry = hasattr(e, "entry_date")
        when = e.entry_date if entry else e.expense_date
        text = (f"فاکتور در حساب «{e.account.counterparty.name}»" + (f" — شماره {e.external_ref}" if e.external_ref else "")) \
            if entry else f"{e.description or e.category} — {e.payment_source.card_label}"
        c = Cand(f"{'entry' if entry else 'expense'}:{e.pk}", e, "فاکتور تأمین‌کننده" if entry else "هزینه", when, e.amount, left,
                 text, left == total, entry or alike(name, f"{e.description} {e.category}"), abs((when - day).days))
        if left > 0 and (wide or c.same_amount or c.same_name):
            out.append(c)
    return sorted(out, key=lambda c: (not c.exact, not c.same_amount, not c.same_name, c.near, c.key))


def preselected(cands, *, best=False):
    """The key that is already chosen: only ONE exact match; `best` (manager's «قبلاً ثبت کرده‌ام») = the first one."""
    exact = [c for c in cands if c.exact]
    if len(exact) == 1:
        return exact[0].key
    return cands[0].key if best and cands else ""


# ------------------------------------------------------------------ never twice

def _same_supplier(inv, account, typed):
    if account is not None and inv.account_id:
        return inv.account_id == account.pk
    return name_key(inv.supplier) == name_key(account.counterparty.name if account is not None else typed)


def recent_of(loc, account, typed, day=None, limit=8, exclude=None) -> list:
    """This branch's live invoices of the supplier around `day` (newest first), shown while the form is filled."""
    qs = joined(BranchInvoice.objects.filter(location=loc, is_void=False).exclude(pk=exclude))
    if day is not None:
        qs = qs.filter(invoice_date__range=(day - timedelta(days=30), day + timedelta(days=30)))
    return [i for i in qs[:300] if _same_supplier(i, account, typed)][:limit]


def url_of(inv) -> str:
    return reverse("warehouse:bought_one", args=[inv.location.code, inv.pk])


def check_number(loc, account, typed, number, *, exclude=None, link="", own_entry=None):
    """THE hard block: this branch already has this number of this supplier (an invoice, or a typed INVOICE entry of the
    supplier's account — unless that entry is the money record being linked)."""
    key = number_key(number)
    if not key:
        return
    for inv in joined(BranchInvoice.objects.filter(location=loc, is_void=False, number_key=key).exclude(pk=exclude)):
        if _same_supplier(inv, account, typed):
            raise SameInvoice(f"فاکتور شماره‌ی «{inv.number}» از «{inv.supplier}» قبلاً ثبت شده است "
                              f"({jalali.format_date(inv.invoice_date)}، {format_amount(inv.total)} ریال). دوباره ثبت نمی‌شود.",
                              url_of(inv))
    if account is None:
        return
    from apps.parties.models import CounterpartyEntry
    for e in CounterpartyEntry.objects.filter(account=account, kind=CounterpartyEntry.Kind.INVOICE, is_void=False).exclude(external_ref=""):
        if number_key(e.external_ref) == key and e.pk != own_entry and link != f"entry:{e.pk}":
            holder = BranchInvoice.objects.filter(entry=e, is_void=False).select_related("location").first()
            url = url_of(holder) if holder else reverse("parties:supplier", args=[loc.code, account.pk])
            raise SameInvoice(f"این شماره در حساب «{account.counterparty.name}» قبلاً ثبت شده است ({jalali.format_date(e.entry_date)}، "
                              f"{format_amount(e.amount)} ریال). اگر همان است، در بخش پول همان ثبت را انتخاب کنید.", url)


def check_entry_number(acc, external_ref, entry=None):
    """The other way round: a typed INVOICE entry whose number is an invoice of this supplier that already HAS its money
    would double the debt. A waiting invoice is no block: the page offers to link it."""
    key = number_key(external_ref)
    if not key or acc.location_id is None or (entry is not None and number_key(entry.external_ref) == key):
        return
    for inv in joined(BranchInvoice.objects.filter(location=acc.location, account=acc, is_void=False, number_key=key)):
        if money_of(inv) is not None and (entry is None or inv.entry_id != entry.pk):
            raise BusinessError(f"فاکتور شماره‌ی «{inv.number}» این تأمین‌کننده قبلاً در «فاکتورهای خرید» ثبت شده و پولش هم حساب شده "
                                f"است ({jalali.format_date(inv.invoice_date)})؛ دوباره ثبت نمی‌شود.")


# ------------------------------------------------------------------ writing

def _lines_snapshot(inv):
    return [l.snapshot() for l in inv.current_lines()]


def _write_lines(request, inv, lines):
    BranchInvoiceLine.objects.filter(invoice=inv, superseded_at__isnull=True).update(
        superseded_at=timezone.now(), superseded_by=request.user)
    for l in lines:
        l.invoice, l.created_by = inv, request.user
        l.save()


def _locked(inv):
    """The branch first, then the invoice: the lock order of every writer."""
    lock_location(inv.location)
    return joined(BranchInvoice.objects.filter(pk=inv.pk).select_for_update(of=("self",))).get()


def _touch(request, inv):
    inv.updated_by, inv.updated_at = request.user, timezone.now()


@transaction.atomic
def save(request, loc, *, inv=None, account_id=None, typed="", day, number="", discount=0, delivery=0, rows, choice="",
         source=None, paid_on=None, client_token=None, form_hash=""):
    """Create or correct an invoice with its rows and its money (see the module text). `choice` of a new one: «paid» +
    `source`, «unpaid», «link:<key>», or "" (accountant only = waiting)."""
    user = request.user
    if inv is None:
        lock_location(loc)
        _need(can_enter(user, loc))
        done = once.first_record(BranchInvoice, client_token, user, lambda x: x.form_hash == form_hash)
        if done is not None:
            return done
    else:
        inv = _locked(inv)
        _need(can_change(user, inv))
    if day is None:
        raise BusinessError("تاریخ فاکتور را انتخاب کنید.")
    if day > timezone.localdate() or (paid_on and paid_on > timezone.localdate()):
        raise BusinessError("تاریخ آینده ثبت نمی‌شود؛ تاریخ خود فاکتور را بنویسید.")
    if not user.is_accountant:
        from apps.branch.services import check_edit_day
        check_edit_day(user, loc, day)
    old = list(inv.current_lines()) if inv is not None else []
    if not rows:
        raise BusinessError("دست‌کم یک کالا بنویسید.")
    lines, errors = plan(rows, old)
    if errors:
        raise BusinessError(" ".join(errors))
    discount, delivery = discount or 0, delivery or 0
    total = total_of(lines, discount, delivery)
    if total <= 0:
        raise BusinessError("جمع فاکتور باید بیشتر از صفر باشد.")
    account, typed = resolve_supplier(loc, account_id, typed) if inv is None or account_id != inv.account_id or not account_id \
        else (inv.account, "")
    number = " ".join((number or "").split())[:60]
    link = choice[5:] if choice.startswith("link:") else ""
    check_number(loc, account, typed, number, exclude=inv.pk if inv else None, link=link,
                 own_entry=inv.entry_id if inv else None)
    if inv is None:
        inv = BranchInvoice(location=loc, created_by=user, client_token=once.clean(client_token), form_hash=form_hash)
        before, action = None, "branch_invoice.create"
    else:
        before, action = {**inv.snapshot(), "lines": _lines_snapshot(inv)}, "branch_invoice.update"
        same = (inv.account_id, name_key(inv.typed_name)) == (account.pk if account else None, name_key(typed))
        if not same and state_of(inv) != WAITING:
            raise BusinessError("پول این فاکتور ثبت شده است؛ تأمین‌کننده عوض نمی‌شود. فاکتور را باطل و دوباره ثبت کنید.")
        _touch(request, inv)
        inv.fix_note, inv.fix_by, inv.fix_at = "", None, None                  # the asked correction was made
    inv.account, inv.typed_name, inv.invoice_date = account, typed, day
    inv.number, inv.number_key = number, number_key(number)
    inv.discount, inv.delivery, inv.total = discount, delivery, total
    if before is not None and inv.made and inv.expense_id and not user.is_accountant:
        inv.paid_on = paid_on if paid_on and paid_on != day else None
    inv.save()
    _write_lines(request, inv, lines)
    if before is None:
        _first_money(request, inv, choice, source, paid_on)
    elif inv.made and money_of(inv) is not None and not user.is_accountant:
        _follow_money(request, inv, source)
    audit.log(request, action, obj=inv, location=loc, before=before, after={**inv.snapshot(), "lines": _lines_snapshot(inv)},
              summary=f"{'فاکتور خرید شعبه' if before is None else 'اصلاح فاکتور خرید شعبه'} {inv.supplier} — "
                      f"{jalali.format_date(day)} — {format_amount(total)} ریال")
    return inv


def _first_money(request, inv, choice, source, paid_on):
    if choice.startswith("link:") and choice[5:]:
        _link(request, inv, choice[5:])
    elif request.user.is_accountant:
        if choice not in ("", "link:"):
            raise PermissionDenied                    # the accountant never makes an expense or a debt
    else:
        _make(request, inv, choice, source, paid_on)


def _make(request, inv, choice, source, paid_on):
    """The ONE money record of the invoice (manager / owner). The number is checked again here: a waiting invoice's paper
    may have been typed on the supplier's account meanwhile (then it is linked, never made a second time)."""
    if choice in ("paid", "unpaid"):
        check_number(inv.location, inv.account, inv.typed_name, inv.number, exclude=inv.pk)
    if choice == "paid":
        if source is None or source.location_id != inv.location_id or not source.is_active:
            raise BusinessError("بنویسید از کدام منبع پرداخت شد.")
        from apps.finance.cards import create_expense
        inv.paid_on = paid_on if paid_on and paid_on != inv.invoice_date else None
        inv.entry = None
        # «شرح» = the supplier's name only: one supplier stays one title in «جمع هر هزینه در ماه» (D-129)
        inv.expense = create_expense(request, inv.location, source=source, day=money_day(inv), amount=inv.total, category="",
                                     description=inv.supplier, note="فاکتور خرید")
        if inv.expense.employee_id:                  # a supplier called «مساعده …» would become a salary payment
            raise BusinessError("نام این فروشنده شبیه پرداخت پرسنل است؛ نام دیگری بنویسید.")
    elif choice == "unpaid":
        if inv.account_id is None:
            raise BusinessError(named(NO_ACCOUNT_MSG))
        from apps.parties.services import save_entry
        inv.expense, inv.paid_on = None, None
        inv.entry = save_entry(request, acc=inv.account, kind="invoice", entry_date=inv.invoice_date, amount=inv.total,
                               description="فاکتور کالا", external_ref=inv.number, goods=True)
    else:
        raise BusinessError("بگویید پول این فاکتور چه شد: پرداخت شد، هنوز پرداخت نشده، یا قبلاً ثبت کرده‌اید.")
    inv.made, inv.money_by, inv.money_at = True, request.user, timezone.now()
    inv.save()


def paid_already(inv) -> str:
    """Said before «پرداخت شد»: the supplier's account already has a payment of the same amount near this day; a new expense
    would lower the card twice (the answer is then «هنوز پرداخت نشده»: the debt that payment has already lowered)."""
    if inv.account_id is None:
        return ""
    from apps.parties.models import CounterpartyEntry
    day = money_day(inv)
    e = (CounterpartyEntry.objects.filter(account=inv.account, kind=CounterpartyEntry.Kind.PAYMENT, is_void=False, amount=inv.total,
                                          entry_date__range=(day - timedelta(days=NEAR), day + timedelta(days=NEAR))).order_by("pk").first())
    if e is None:
        return ""
    return (f"در حساب «{inv.supplier}» همین مبلغ در {jalali.format_date(e.entry_date)} پرداخت شده است. اگر پول همین فاکتور است، "
            f"«هنوز پرداخت نشده» را بزنید تا دو بار از کارت کم نشود.")


def _follow_money(request, inv, source=None):
    """MADE money takes the invoice's figure, day and number (one document)."""
    if inv.entry_id:
        from apps.parties.services import save_entry
        save_entry(request, acc=inv.account, entry=inv.entry, kind="invoice", entry_date=inv.invoice_date, amount=inv.total,
                   description=inv.entry.description, external_ref=inv.number, goods=True)
        return
    from apps.branch import review
    from apps.branch.models import Expense
    from apps.branch.services import check_edit_day
    from apps.central import services as central
    e, day = Expense.objects.select_for_update(of=("self",)).select_related("payment_source").get(pk=inv.expense_id), money_day(inv)
    source = source or e.payment_source
    if source.location_id != inv.location_id:
        raise BusinessError("منبع پرداخت باید از همین شعبه باشد.")
    if (e.amount, e.expense_date, e.payment_source_id) == (inv.total, day, source.pk):
        return
    for d in {e.expense_date, day}:
        check_edit_day(request.user, inv.location, d)
    central.check_expense_change(e, new_amount=inv.total, new_date=day, user=request.user, by_invoice=True)
    before, was = e.snapshot(), e.amount
    e.amount, e.expense_date, e.payment_source = inv.total, day, source
    e.updated_by, e.updated_at = request.user, timezone.now()
    e.save()
    inv.expense = e
    audit.log(request, "expense.update", obj=e, location=inv.location, before=before, after=e.snapshot(),
              summary=f"هم‌گام با فاکتور خرید «{inv.supplier}»")
    review.on_expense_saved(request, e)
    central.sync_auto_payment(request, e, old_amount=was)


def _link(request, inv, key):
    """The invoice belongs to a record that already exists; that record is only read. An expense may cover several
    invoices up to its amount (the first one may differ: the difference is shown)."""
    found = {f"{'entry' if hasattr(e, 'entry_date') else 'expense'}:{e.pk}": (e, left)
             for e, left in eligible(inv.location, inv.invoice_date, inv.account, exclude=inv.pk)}
    if key not in found:
        raise BusinessError("این ثبت دیگر قابل انتخاب نیست (باطل شده، تاریخش دور است یا مال فاکتور دیگری است).")
    e, left = found[key]
    if left < e.amount and inv.total > left:
        raise BusinessError(f"این هزینه فاکتور دیگری هم دارد و فقط {format_amount(max(left, 0))} ریال از آن مانده است؛ این فاکتور در "
                            f"آن جا نمی‌شود.")
    entry = hasattr(e, "entry_date")
    inv.expense, inv.entry = (None, e) if entry else (e, None)
    inv.made, inv.paid_on = False, None
    inv.money_by, inv.money_at = request.user, timezone.now()
    inv.save()


@transaction.atomic
def decide(request, inv, choice, *, source=None, paid_on=None):
    """«فاکتورهای منتظر شما»: the manager / the owner answers for a waiting invoice («paid», «unpaid», «link:<key>») or
    confirms the new figure of an edited one («again»). A second tap changes nothing (one debt)."""
    _need(can_decide(request.user, inv.location))
    inv = _locked(inv)
    if inv.is_void:
        raise BusinessError("این فاکتور باطل شده است.")
    if needs_confirm(inv):
        if choice != "again":
            raise BusinessError("پول این فاکتور قبلاً ثبت شده؛ فقط مبلغ یا تاریخ تازه را تأیید کنید.")
        before = inv.snapshot()
        _follow_money(request, inv)
        inv.money_by, inv.money_at = request.user, timezone.now()
        inv.save(update_fields=["money_by", "money_at"])
        what = "تأیید مبلغ تازه‌ی فاکتور خرید"
    elif state_of(inv) != WAITING:
        inv.is_repeat = True
        return inv
    else:
        if paid_on and paid_on > timezone.localdate():
            raise BusinessError("تاریخ پرداخت در آینده است.")
        before = inv.snapshot()
        if choice.startswith("link:"):
            _link(request, inv, choice[5:])
        else:
            _make(request, inv, choice, source, paid_on)
        what = "پول فاکتور خرید"
    audit.log(request, "branch_invoice.money", obj=inv, location=inv.location, before=before, after=inv.snapshot(),
              summary=f"{what} {inv.supplier}: {STATE_TEXT[state_of(inv)]} — {format_amount(inv.total)} ریال")
    return inv


@transaction.atomic
def link_own(request, inv, key):
    """The accountant links an OWN waiting invoice to the manager's record (found later)."""
    inv = _locked(inv)
    _need(request.user.is_accountant and can_change(request.user, inv))
    if state_of(inv) != WAITING:
        raise BusinessError("پول این فاکتور مشخص شده است.")
    before = inv.snapshot()
    _link(request, inv, key)
    audit.log(request, "branch_invoice.money", obj=inv, location=inv.location, before=before, after=inv.snapshot(),
              summary=f"فاکتور خرید {inv.supplier} به ثبت مدیر وصل شد")
    return inv


def _void_made(request, inv, reason):
    """The money the invoice made goes with it."""
    if inv.entry_id:
        from apps.parties.services import void_entry
        void_entry(request, inv.entry, reason, goods=True)
        return
    from apps.branch.models import Expense
    from apps.branch.services import can_edit_day
    from apps.central import services as central
    e = Expense.objects.select_for_update(of=("self",)).select_related("payment_source").get(pk=inv.expense_id)
    if not can_edit_day(request.user, inv.location, e.expense_date):
        raise BusinessError("تاریخ این پرداخت بیرون از بازه‌ی مجاز ویرایش است.")
    central.check_expense_change(e, voiding=True, user=request.user, by_invoice=True)
    before = e.snapshot()
    e.is_void, e.voided_by, e.voided_at, e.void_reason = True, request.user, timezone.now(), reason[:300]
    e.save()
    inv.expense = e
    audit.log(request, "expense.void", obj=e, location=inv.location, before=before, after=e.snapshot(),
              summary=f"ابطال هزینه {format_amount(e.amount)} ریال همراه فاکتور خرید. دلیل: {reason}")
    central.sync_auto_payment(request, e)


@transaction.atomic
def undo_money(request, inv):
    """The answer about the money was wrong: made money is voided, linked money only unlinked; the invoice waits again.
    The accountant only for an own invoice that was LINKED (nothing of anybody else is touched)."""
    inv = _locked(inv)
    state = state_of(inv)
    own_link = request.user.is_accountant and state == LINKED and can_change(request.user, inv)
    _need(own_link or can_decide(request.user, inv.location))
    if state not in (PAID, UNPAID, LINKED):
        raise BusinessError("پول این فاکتور هنوز ثبت نشده است.")
    before = inv.snapshot()
    if inv.made:
        _void_made(request, inv, "برگشت پول فاکتور خرید")
    inv.expense, inv.entry, inv.made, inv.paid_on, inv.money_by, inv.money_at = None, None, False, None, None, None
    inv.save()
    audit.log(request, "branch_invoice.money_undo", obj=inv, location=inv.location, before=before, after=inv.snapshot(),
              summary=f"پول فاکتور خرید {inv.supplier} برداشته شد؛ دوباره «منتظر پول» است")
    return inv


@transaction.atomic
def void(request, inv, reason):
    inv = _locked(inv)
    _need(can_change(request.user, inv))
    reason = " ".join((reason or "").split())[:300]
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    made = inv.made and money_of(inv) is not None
    if made and request.user.is_accountant:
        raise BusinessError("پول این فاکتور را مدیر تأیید کرده است و مال شما نیست. از مدیر بخواهید اول «برگشت پول» را بزند، بعد باطلش کنید.")
    before = inv.snapshot()
    if made:
        _void_made(request, inv, reason)
    inv.is_void, inv.voided_by, inv.voided_at, inv.void_reason = True, request.user, timezone.now(), reason
    inv.save()
    audit.log(request, "branch_invoice.void", obj=inv, location=inv.location, before=before, after=inv.snapshot(),
              summary=f"ابطال فاکتور خرید {inv.supplier} — {format_amount(inv.total)} ریال. دلیل: {reason}")
    return inv


def check_restore(inv):
    """«برگشت حذف»: the same paper may have been recorded again, and its linked record may be taken meanwhile."""
    check_number(inv.location, inv.account, inv.typed_name, inv.number, exclude=inv.pk, own_entry=inv.entry_id)
    if inv.made:
        return
    if inv.entry_id and BranchInvoice.objects.filter(entry=inv.entry_id, is_void=False).exclude(pk=inv.pk).exists():
        inv.entry = None
    if inv.expense_id:
        used = _covered([inv.expense_id], inv.pk).get(inv.expense_id, 0)
        if used and used + inv.total > inv.expense.amount:
            inv.expense = None
    inv.save(update_fields=["entry", "expense"])


@transaction.atomic
def mark_paper(request, inv):
    """«همین است»: the paper of an existing invoice arrived. Nothing else of the record changes."""
    _need(can_mark(request.user, inv.location))
    inv = _locked(inv)
    if inv.is_void or inv.paper_at:
        return inv
    inv.paper_by, inv.paper_at = request.user, timezone.now()
    inv.save(update_fields=["paper_by", "paper_at"])
    audit.log(request, "branch_invoice.paper", obj=inv, location=inv.location, summary=f"کاغذ فاکتور {inv.supplier} رسید")
    return inv


@transaction.atomic
def ask_fix(request, inv, note):
    """«نیاز به اصلاح» with a short reason, on an invoice somebody else recorded. No figure changes."""
    _need(can_mark(request.user, inv.location))
    inv = _locked(inv)
    note = " ".join((note or "").split())[:200]
    if not note:
        raise BusinessError("دلیل را کوتاه بنویسید.")
    if inv.is_void or inv.created_by_id == request.user.pk:
        raise BusinessError("این فاکتور را خودتان ثبت کرده‌اید؛ همان را اصلاح کنید.")
    inv.fix_note, inv.fix_by, inv.fix_at = note, request.user, timezone.now()
    inv.save(update_fields=["fix_note", "fix_by", "fix_at"])
    audit.log(request, "branch_invoice.fix", obj=inv, location=inv.location, after={"note": note},
              summary=f"فاکتور خرید {inv.supplier} نیاز به اصلاح دارد: {note}")
    return inv


# ------------------------------------------------------------------ owner's switch, «کامل تا تاریخ»

def _setting_row(loc):
    BranchInvoiceSetting.objects.get_or_create(location=loc)
    return BranchInvoiceSetting.objects.select_for_update().get(location=loc)


@transaction.atomic
def set_who(request, loc, who):
    _need(request.user.is_owner)
    if who not in BranchInvoiceSetting.Who.values:
        raise BusinessError("انتخاب نامعتبر است.")
    row = _setting_row(loc)
    before = row.snapshot()
    row.who, row.who_by, row.who_at = who, request.user, timezone.now()
    row.save()
    audit.log(request, "branch_invoice.who", obj=row, location=loc, before=before, after=row.snapshot(),
              summary=f"ثبت فاکتور کالا در {loc.name}: {row.get_who_display()}")
    return row


@transaction.atomic
def set_upto(request, loc, day):
    """The accountant (or the owner): every paper invoice up to `day` is recorded. May be moved back; None = clear."""
    _need(request.user.is_accountant or request.user.is_owner)
    if day is not None and day > timezone.localdate():
        raise BusinessError("تاریخ آینده ممکن نیست.")
    row = _setting_row(loc)
    before = row.snapshot()
    row.complete_upto, row.upto_by, row.upto_at = day, request.user, timezone.now()
    row.save()
    audit.log(request, "branch_invoice.upto", obj=row, location=loc, before=before, after=row.snapshot(),
              summary=f"فاکتورهای {loc.name} " + (f"تا {jalali.format_date(day)} کامل است" if day else "دیگر کامل اعلام نشده است"))
    return row


@dataclass
class Final:
    """«هنوز نهایی نیست»: is a count of `day` later than the papers of this branch?"""
    on: bool = False
    upto: object = None

    def open(self, day) -> bool:
        return self.on and (self.upto is None or day > self.upto)


def final_of(loc) -> Final:
    """No label without an active accountant, or when only the manager records (no paper is awaited then)."""
    from apps.accounts.models import Role, User
    row = setting(loc)
    if row.who == BranchInvoiceSetting.Who.MANAGER or not User.objects.filter(role=Role.ACCOUNTANT, is_active=True).exists():
        return Final()
    return Final(True, row.complete_upto)


# ------------------------------------------------------------------ the other pages

def made_by(rec):
    """The live invoice that MADE this expense / INVOICE entry (then only the invoice changes it), else None."""
    if rec is None or rec.pk is None:
        return None
    label = rec._meta.label_lower
    field = {"branch.expense": "expense", "parties.counterpartyentry": "entry"}.get(label)
    if field is None:
        return None
    return BranchInvoice.objects.filter(**{field: rec.pk}, made=True, is_void=False).select_related("location").first()


def refuse_made(rec):
    if made_by(rec) is not None:
        raise BusinessError(MADE_MSG)


def match_waiting(rec):
    """The manager just recorded an expense or a supplier INVOICE: the waiting invoice it fits (same amount, near day, not
    another supplier's account), else None."""
    entry = hasattr(rec, "entry_date")
    if (entry and (rec.kind != "invoice" or rec.account.location_id is None)) or (not entry and rec.employee_id):
        return None
    loc, day = rec.location, rec.entry_date if entry else rec.expense_date
    fit = [i for i in joined(BranchInvoice.objects.filter(
        waiting_q(), location=loc, made=False, total=rec.amount,
        invoice_date__range=(day - timedelta(days=NEAR), day + timedelta(days=NEAR))))
        if not entry or i.account_id == rec.account_id]
    fit.sort(key=lambda i: (not (entry or alike(i.supplier, f"{rec.description} {rec.category}")), abs((i.invoice_date - day).days), i.pk))
    return fit[0] if fit else None


def unknown_lines():
    return (BranchInvoiceLine.live().filter(item__isnull=True).select_related("invoice__location", "invoice__account__counterparty")
            .order_by("-invoice__invoice_date", "-id"))


@transaction.atomic
def connect_line(request, line, item):
    """OWNER: a typed name becomes an item; the goods count from the invoice date. No money changes."""
    _need(request.user.is_owner)
    line = BranchInvoiceLine.objects.select_for_update(of=("self",)).select_related("invoice__location").get(pk=line.pk)
    if line.item_id is not None or line.superseded_at is not None or line.invoice.is_void:
        raise BusinessError("این ردیف دیگر در انتظار نیست.")
    if item is None:
        raise BusinessError("کالا را انتخاب کنید.")
    if item.is_piece and line.qty != line.qty.to_integral_value():
        raise BusinessError(f"«{item.name}» عددی شمرده می‌شود ولی مقدار این ردیف کسری دارد؛ وصل نمی‌شود.")
    before = line.snapshot()
    line.item, line.unit, line.resolved_by, line.resolved_at = item, item.unit, request.user, timezone.now()
    line.save(update_fields=["item", "unit", "resolved_by", "resolved_at"])
    audit.log(request, "branch_invoice.connect", obj=line.invoice, location=line.invoice.location, before={"line": before},
              after={"line": line.snapshot()}, summary=f"«{line.typed_name}» در فاکتور خرید به یک کالای فهرست وصل شد")
    return line


def problems(loc) -> list:
    """check_links: read only."""
    from apps.core.link_check import _row
    from apps.central.link_check import last_change
    out = []
    for inv in joined(BranchInvoice.objects.filter(location=loc)).prefetch_related("lines"):
        rec, why = (inv.expense or inv.entry), []
        if inv.made and rec is not None and rec.is_void != inv.is_void:
            why.append("فاکتور و پولی که ساخته با هم باطل / زنده نیستند")
        if not inv.is_void:
            live = [l for l in inv.lines.all() if l.superseded_at is None]
            if total_of(live, inv.discount, inv.delivery) != inv.total:
                why.append("جمع ردیف‌ها با جمع فاکتور برابر نیست")
            if needs_confirm(inv) and (inv.updated_by is None or not inv.updated_by.is_accountant):
                why.append("مبلغ یا تاریخ پولی که فاکتور ساخته با خودش فرق دارد")
            if rec is not None and rec.location_id != inv.location_id:
                why.append("پول فاکتور از شعبه‌ی دیگری است")
        out += [_row(loc.name, inv.invoice_date, "فاکتور خرید شعبه", w, inv.total, last_change(inv), supplier=inv.supplier) for w in why]
    return out
