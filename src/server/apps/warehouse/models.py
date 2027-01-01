"""T-092 (owner, D-108) — warehouse stage 1: items, prices, «شروع رسمی». No stock yet.

* Item            one good (name, unit kg / piece, active). Added, edited and deactivated by the owner (no code).
* ItemVersion     every change of the price data is a NEW version with an effective date (null = «از ابتدا»); a
                  version is never edited or deleted. An invoice line keeps the version it was priced with, so a new
                  version (or a new pack weight) never changes an old invoice (central.CentralInvoiceLine).
* WarehouseSetting one row: the owner-only switch «شروع رسمی» (off until the owner turns it on).

Every field of a version may be empty: an empty field never blocks saving, the item then simply has no computed price
(warehouse.pricing says which field is missing). No recipe, ingredient or real price is written in code, tests, docs or
logs: the owner enters every price himself.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

USER = settings.AUTH_USER_MODEL


class ItemGroup(models.Model):
    """T-093g (owner): the groups of the warehouse, managed by the owner only (warehouse.groups). Two groups exist from
    the start and keep every rule they had: «سردخانه» (code `cold`: yield, additives list, second output, packs from the
    yield) and «افزودنی‌ها» (code `additive`: bought by Central, priced into cold items, owner only, never sold, never
    stocked). They can be renamed, never switched off or deleted. Every other group is a simple goods group (sold to the
    branches, stocked and counted at Central like cold storage). Each group has its count method and count rhythm; the
    method an old count was typed with is kept on the count itself (StockCount.method), so a change applies to later
    counts only. Switched off = hidden from entry forms; old records stay. Only an empty group may be deleted."""
    COLD, ADDITIVE = "cold", "additive"
    SYSTEM = (COLD, ADDITIVE)

    class Method(models.TextChoices):
        PACKS = "packs", "بستهٔ کامل + بستهٔ نیمه‌کاره"
        NUMBER = "number", "فقط تعداد"
        WEIGHT = "weight", "فقط وزن"

    class Rhythm(models.TextChoices):
        WEEKLY = "weekly", "هفتگی"
        MONTH_END = "month_end", "پایان هر ماه شمسی"

    code = models.SlugField("کد", max_length=40, unique=True)
    name = models.CharField("نام گروه", max_length=60)
    sort_order = models.PositiveIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("روشن", default=True)
    count_method = models.CharField("روش شمارش", max_length=8, choices=Method.choices, default=Method.PACKS)
    count_rhythm = models.CharField("زمان شمارش", max_length=10, choices=Rhythm.choices, default=Rhythm.WEEKLY)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name

    @property
    def is_system(self):
        return self.code in self.SYSTEM

    @property
    def is_cold(self):
        return self.code == self.COLD

    @property
    def is_additive(self):
        return self.code == self.ADDITIVE

    @property
    def is_goods(self):
        """Sold to the branches, stocked and counted (every group but the additives)."""
        return self.code != self.ADDITIVE

    @property
    def fixed_unit(self):
        """«فقط تعداد» → every item of the group is counted in pieces, «فقط وزن» → in kg; packs: the item chooses."""
        return {self.Method.NUMBER: "piece", self.Method.WEIGHT: "kg"}.get(self.count_method)

    @property
    def single_total(self):
        return self.count_method != self.Method.PACKS

    def snapshot(self):
        return {"code": self.code, "name": self.name, "sort_order": self.sort_order, "is_active": self.is_active,
                "count_method": self.count_method, "count_rhythm": self.count_rhythm}


class Item(models.Model):
    class Unit(models.TextChoices):
        KG = "kg", "کیلو"
        PIECE = "piece", "عدد"
        LITER = "liter", "لیتر"          # T-105 (owner, D-122): oils, dish soap — counted with decimals like kg

    class Group:                               # T-093a codes; T-093g: the groups themselves are ItemGroup rows
        COLD = ItemGroup.COLD
        ADDITIVE = ItemGroup.ADDITIVE

    class BuyUnit(models.TextChoices):        # T-093a: the unit the central side BUYS in (quantity of a purchase row)
        KG = "kg", "کیلو"
        PIECE = "piece", "عدد"
        LITER = "liter", "لیتر"
        PACK = "pack", "بسته"

    key = models.SlugField("کلید", max_length=40, unique=True)       # address of the item's preview pages
    name = models.CharField("نام کالا", max_length=100)
    unit = models.CharField("واحد", max_length=8, choices=Unit.choices, default=Unit.KG)
    # T-093a (owner): group and buying unit. ONLY «سردخانه» items appear in «فروش به شعبه», the branch pages and the
    # cold-storage lists; «افزودنی» items are bought by Central and priced into the cold items (owner only).
    # T-093g: a link to the owner's groups by their code (the column and its values stay exactly as before).
    group = models.ForeignKey(ItemGroup, to_field="code", db_column="group", on_delete=models.PROTECT,
                              related_name="items", default=ItemGroup.COLD, verbose_name="گروه")
    buy_unit = models.CharField("واحد خرید", max_length=8, choices=BuyUnit.choices, default=BuyUnit.KG)
    # T-093a (owner): a general «second output» link set by the owner: when THIS item is bought, part of the raw kg may
    # go to the other item (one raw price for both; each item has its own yield, additives and packs).
    second_output = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                      verbose_name="خروجی دوم")
    is_active = models.BooleanField("فعال", default=True)
    sort_order = models.PositiveIntegerField("ترتیب", default=0)
    # T-094 (owner): «سیخ از هر کیلوی آماده» — how many skewers one ready kg gives. Used for skewer rows of «آنالیز
    # غذاها» and for skewers counted in a branch fridge. Owner only (warehouse.dishes); empty = skewers are not converted.
    skewers_per_kg = models.DecimalField("سیخ از هر کیلوی آماده", max_digits=8, decimal_places=3, null=True, blank=True)
    # T-105 (owner, D-122): the BUYING PACKAGE of a goods item (not cold storage: its packs stay on the versions) — a
    # name (کارتون، بسته، حلب …) and its USUAL content in the item's unit. Only a starting value: each purchase line
    # keeps the content it was bought with (PurchaseLine.pack_content); a change here never touches an old record.
    pack_name = models.CharField("نام بستهٔ خرید", max_length=20, blank=True)
    pack_content = models.DecimalField("محتوای معمول هر بسته", max_digits=12, decimal_places=3, null=True, blank=True)
    # grams in one liter (liter item) or one bottle / piece — optional, for «آنالیز غذاها» in grams (empty = not known)
    grams_per_unit = models.DecimalField("گرم در هر واحد", max_digits=10, decimal_places=3, null=True, blank=True)
    todo = models.CharField("نیاز به تکمیل", max_length=300, blank=True)   # what the owner still has to fill / confirm
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_active", "sort_order", "id"]
        constraints = [models.CheckConstraint(name="wh_item_skewers_positive",
                                              condition=Q(skewers_per_kg__isnull=True) | Q(skewers_per_kg__gt=0)),
                       models.CheckConstraint(name="wh_item_pack_content_positive",
                                              condition=Q(pack_content__isnull=True) | Q(pack_content__gt=0)),
                       models.CheckConstraint(name="wh_item_grams_positive",
                                              condition=Q(grams_per_unit__isnull=True) | Q(grams_per_unit__gt=0))]

    @property
    def unit_word(self):
        return self.get_unit_display()

    @property
    def packaged(self):
        """T-105: bought in packages whose content may change per purchase (goods item, bought in its own unit)."""
        return bool(self.pack_name) and not self.is_cold and self.buy_unit == self.unit

    def __str__(self):
        return self.name

    @property
    def is_piece(self):
        return self.unit == self.Unit.PIECE

    @property
    def is_additive(self):
        return self.group_id == ItemGroup.ADDITIVE

    @property
    def is_cold(self):
        """Cold storage only: yield, additives list, second output, packs from the yield (T-093a)."""
        return self.group_id == ItemGroup.COLD

    @property
    def is_goods(self):
        """T-093g: sold to the branches, stocked and counted — every group but the additives."""
        return self.group_id != ItemGroup.ADDITIVE

    def snapshot(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"key": self.key, "name": self.name, "unit": self.unit, "is_active": self.is_active,
                "sort_order": self.sort_order, "group": self.group_id, "buy_unit": self.buy_unit,
                "second_output": self.second_output_id, "pack_name": self.pack_name,
                "pack_content": s(self.pack_content), "grams_per_unit": s(self.grams_per_unit), "todo": self.todo}


class ItemVersion(models.Model):
    """The price data of one item from `effective_date` on. Never edited: a change = a new version."""

    class PriceType(models.TextChoices):
        FIXED = "fixed", "ثابت"
        DAILY = "daily", "روز"

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="versions")
    effective_date = models.DateField("از تاریخ", null=True, blank=True, db_index=True)   # null = from the start
    price_type = models.CharField("نوع قیمت", max_length=8, choices=PriceType.choices, blank=True)
    purchase_price = models.BigIntegerField("قیمت خرید هر کیلو (ریال)", null=True, blank=True)
    yield_kg = models.DecimalField("کیلوی آماده از ۱۰۰ کیلو خرید", max_digits=8, decimal_places=3, null=True, blank=True)
    additives_cost = models.BigIntegerField("هزینهٔ افزودنی‌ها برای ۱۰۰ کیلو خرید (ریال)", null=True, blank=True)
    pack_kg = models.DecimalField("وزن هر بسته (کیلو)", max_digits=8, decimal_places=3, null=True, blank=True)
    pack_pieces = models.PositiveIntegerField("تعداد در هر بسته", null=True, blank=True)
    piece_kg = models.DecimalField("وزن معمول یک عدد (کیلو)", max_digits=8, decimal_places=3, null=True, blank=True)
    overhead = models.BigIntegerField("سهم هزینهٔ مرکزی هر کیلو آماده (ریال)", null=True, blank=True)
    screw_percent = models.DecimalField("پیچ تنظیم (درصد)", max_digits=6, decimal_places=2, null=True, blank=True)
    note = models.CharField("توضیح", max_length=300, blank=True)
    # T-093g: the price rule of this version — True = made while the item was in a simple group (an empty yield /
    # additives cost has no effect). Kept on the version, so a later group move never re-prices an old invoice line.
    simple = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    PRICE_FIELDS = ("purchase_price", "yield_kg", "additives_cost", "overhead", "screw_percent")
    DATA_FIELDS = ("price_type", "purchase_price", "yield_kg", "additives_cost", "pack_kg", "pack_pieces", "piece_kg",
                   "overhead", "screw_percent")

    class Meta:
        ordering = ["item", "effective_date", "id"]
        constraints = [
            models.CheckConstraint(name="wh_version_yield_positive", condition=Q(yield_kg__isnull=True) | Q(yield_kg__gt=0)),
            models.CheckConstraint(name="wh_version_pack_kg_positive", condition=Q(pack_kg__isnull=True) | Q(pack_kg__gt=0)),
            models.CheckConstraint(name="wh_version_piece_kg_positive",
                                   condition=Q(piece_kg__isnull=True) | Q(piece_kg__gt=0)),
            models.CheckConstraint(name="wh_version_money_not_negative", condition=(
                (Q(purchase_price__isnull=True) | Q(purchase_price__gte=0)) &
                (Q(additives_cost__isnull=True) | Q(additives_cost__gte=0)) &
                (Q(overhead__isnull=True) | Q(overhead__gte=0)))),
            models.CheckConstraint(name="wh_version_screw_above_minus_100",
                                   condition=Q(screw_percent__isnull=True) | Q(screw_percent__gt=-100)),
        ]

    def snapshot(self):
        def v(x):
            return str(x) if x is not None and not isinstance(x, (int, str)) else x
        return {"item": self.item_id, "effective_date": self.effective_date.isoformat() if self.effective_date else None,
                **{f: v(getattr(self, f)) for f in self.DATA_FIELDS}, "note": self.note}


class WarehouseSetting(models.Model):
    """ONE row (pk=1): «شروع رسمی». Off: the central manager may type the final amount of an item invoice. On: nobody
    types an amount for an item invoice any more (also not the owner); mistakes are corrected only by item / packs.
    T-094 (owner): «دسترسی باز پایلوت» (`pilot_open`, owner only, on): the 25 % price lock warns instead of refusing
    (the purchase is saved and listed for the owner), and the central manager may set the purchase price of «ثابت»
    items, add an item and set pack sizes (later records only, logged). docs/PILOT_RELAXATIONS.md E1–E2."""
    official_start = models.BooleanField("شروع رسمی", default=False)
    pilot_open = models.BooleanField("دسترسی باز پایلوت", default=True)
    changed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    def snapshot(self):
        return {"official_start": self.official_start, "pilot_open": self.pilot_open}


class VersionAdditive(models.Model):
    """T-093a (owner): ONE row of a cold item's additives list — additive + amount (in the additive's buying unit) for
    100 kg bought. Belongs to ONE price version (a change of the rows = a new version, like every price data). No price
    is stored here: each row takes the latest purchase price of that additive (warehouse.pricing.additives_cost_for).
    OWNER ONLY: never sent to the central manager, branches, partners or the accountant; the audit log writes only
    «changed» for these rows, never their content."""
    version = models.ForeignKey(ItemVersion, on_delete=models.PROTECT, related_name="additive_rows")
    additive = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField("مقدار برای ۱۰۰ کیلو خرید", max_digits=10, decimal_places=3)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["version", "sort_order", "id"]
        constraints = [
            models.CheckConstraint(name="wh_additive_amount_positive", condition=Q(amount__gt=0)),
            models.UniqueConstraint(fields=["version", "additive"], name="wh_additive_once_per_version"),
        ]


class Purchase(models.Model):
    """T-093a (owner) — «ثبت خرید»: one central purchase of goods. It owns exactly ONE supplier invoice entry
    (parties.CounterpartyEntry, kind invoice, on the supplier's CENTRAL account), created / corrected / voided in the
    same transaction through parties.services.save_entry / void_entry. That entry stays THE ONLY record of the debt;
    its amount is the sum of the rows. The purchase itself has no money and no state of its own: voided / deleted /
    restored with its entry (entry.is_void). NEVER a payment."""
    entry = models.OneToOneField("parties.CounterpartyEntry", on_delete=models.PROTECT, related_name="goods")
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def current_lines(self):
        return (self.lines.filter(superseded_at__isnull=True).select_related("item", "parent")
                .order_by("sort_order", "id"))

    @property
    def is_void(self):
        return self.entry.is_void


class PurchaseLine(models.Model):
    """T-093a: one row of a purchase. `parent` set = the «second output» part of the parent row (raw kg that go to the
    other item): same raw price, amount 0 (the money is on the parent row), its own yield and packs. An item that is not
    in the list: `item` empty + `typed_name` (counts in the debt; the owner defines or connects it later).
    Stage 3 (stock, T-093b) reads the LIVE lines: current lines of a not-void entry (`live()`): item, quantity bought,
    raw kg to this product, ready kg, the computed and the real (corrected) packs / pieces. An edit replaces the lines
    (old ones superseded, never deleted)."""

    class PriceKind(models.TextChoices):
        FIXED = "fixed", "قیمت مالک (ثابت)"
        TYPED = "typed", "تایپ‌شده"

    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, related_name="lines")
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_lines")
    typed_name = models.CharField("نام کالای تازه", max_length=100, blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    version = models.ForeignKey(ItemVersion, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    buy_unit = models.CharField("واحد خرید", max_length=8)
    qty = models.DecimalField("مقدار خرید", max_digits=12, decimal_places=3)
    price = models.BigIntegerField("قیمت هر واحد خرید (ریال)")
    amount = models.BigIntegerField("مبلغ ردیف (ریال)")              # parent rows only; a second-output row = 0
    price_kind = models.CharField(max_length=8, choices=PriceKind.choices)
    owner_price_missing = models.BooleanField(default=False)     # «ثابت» without the owner's price: typed (notice)
    special_price = models.BooleanField(default=False)           # beyond the 25 % lock, approved by the owner
    # T-094 (pilot, «دسترسی باز پایلوت»): beyond the 25 % lock, saved by the central side with a warning; the owner sees it
    lock_warned = models.BooleanField(default=False)
    lock_seen_at = models.DateTimeField(null=True, blank=True)
    reference_price = models.BigIntegerField(null=True, blank=True)    # what the 25 % lock compared with (info)
    output_qty = models.DecimalField("کیلوی خام این محصول", max_digits=12, decimal_places=3, null=True, blank=True)
    yield_kg = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)       # used (owner only)
    ready_kg = models.DecimalField("کیلوی آماده", max_digits=14, decimal_places=3, null=True, blank=True)
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    piece_kg = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    calc_full_packs = models.PositiveIntegerField(null=True, blank=True)
    calc_partial = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)   # kg, or pieces
    real_full_packs = models.PositiveIntegerField(null=True, blank=True)
    real_partial = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    # T-105 (owner, D-122): bought in packages — the package name and content OF THIS LINE (prefilled from the item,
    # changeable for this line only), the number of packages and loose units. Then `qty` = packs × content + loose
    # (item's unit), `price` = the price of ONE package as typed, `amount` = the exact line total for the supplier debt.
    pack_name = models.CharField("بسته", max_length=20, blank=True)
    pack_content = models.DecimalField("محتوای هر بسته", max_digits=12, decimal_places=3, null=True, blank=True)
    packs = models.PositiveIntegerField("تعداد بسته", null=True, blank=True)
    loose = models.DecimalField("تکی", max_digits=12, decimal_places=3, null=True, blank=True)
    notice_seen_at = models.DateTimeField(null=True, blank=True)        # owner saw «ثابت بدون قیمت» / connected
    resolved_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["purchase", "sort_order", "id"]
        constraints = [
            models.CheckConstraint(name="wh_pline_qty_positive", condition=Q(qty__gt=0)),
            models.CheckConstraint(name="wh_pline_money_not_negative", condition=Q(price__gte=0) & Q(amount__gte=0)),
            models.CheckConstraint(name="wh_pline_item_or_name", condition=Q(item__isnull=False) | ~Q(typed_name="")),
            models.CheckConstraint(name="wh_pline_pack_content_positive",
                                   condition=Q(pack_content__isnull=True) | Q(pack_content__gt=0)),
        ]

    def base_money(self):
        """T-105: the line's money for a per-unit price: a package line = its exact amount; else qty × price (as
        before, so the old lines read exactly as before)."""
        from decimal import Decimal
        return Decimal(self.amount) if self.pack_content else Decimal(self.qty) * self.price

    @classmethod
    def live(cls):
        return cls.objects.filter(superseded_at__isnull=True, purchase__entry__is_void=False)

    @property
    def name(self):
        return self.item.name if self.item_id else self.typed_name

    @property
    def is_corrected(self):
        return (self.real_full_packs, self.real_partial) != (self.calc_full_packs, self.calc_partial) and (
            self.real_full_packs is not None or self.real_partial is not None)

    def snapshot(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"item": self.item_id, "typed_name": self.typed_name, "parent": self.parent_id, "qty": s(self.qty),
                "price": self.price, "amount": self.amount, "price_kind": self.price_kind,
                "special_price": self.special_price, "output_qty": s(self.output_qty),
                "pack": [self.pack_name, s(self.pack_content), self.packs, s(self.loose)] if self.pack_content else None,
                "calc": [self.calc_full_packs, s(self.calc_partial)], "real": [self.real_full_packs, s(self.real_partial)]}


class PurchaseDraft(models.Model):
    """T-093a (owner): a purchase the central manager could NOT save because a «روز» / additive price differs by more
    than 25 % from the last purchase day (or the owner's starting price), sent to the owner instead. It is NOT in any
    debt or stock until the owner approves it (approve = the purchase is recorded then, through the same service);
    rejected = nothing is recorded. Never deleted."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار مالک"
        APPROVED = "approved", "تأیید و ثبت شد"
        REJECTED = "rejected", "رد شد"

    account = models.ForeignKey("parties.PartyAccount", on_delete=models.PROTECT, related_name="+")
    purchase_date = models.DateField("تاریخ خرید")
    payload = models.JSONField()                 # the rows as typed (item, name, qty, price, second, real counts)
    external_ref = models.CharField(max_length=60, blank=True)
    message = models.CharField("پیام برای مالک", max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    purchase = models.ForeignKey(Purchase, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    edit_of = models.ForeignKey(Purchase, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-id"]

    def snapshot(self):
        return {"account": self.account_id, "date": self.purchase_date.isoformat(), "status": self.status,
                "purchase": self.purchase_id, "edit_of": self.edit_of_id, "rows": len(self.payload or [])}


# ------------------------------------------------------------------ T-093b (owner, D-112): central stock
# Stock itself is NEVER stored: warehouse.stock reads it from the records below + PurchaseLine, the branch invoice
# lines and «مرجوعی بار» with an item (parties.CounterpartyEntry.stock_item). Nothing here creates or changes money.

class StockAmount(models.Model):
    """The raw numbers as typed: `packs` = [[pack size, full packs or null], …] — packs of different sizes of one item
    are kept apart — and `partial` = the partial pack in the item's unit (kg or pieces). null = left empty."""
    location = models.ForeignKey("core.Location", on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="+")
    day = models.DateField("تاریخ", db_index=True)
    unit = models.CharField("واحد", max_length=8, choices=Item.Unit.choices)
    packs = models.JSONField("بسته‌های کامل", default=list)
    partial = models.DecimalField("بستهٔ نیمه‌کاره", max_digits=12, decimal_places=3, null=True, blank=True)
    # T-093g: the count method of the group when this was typed (packs: packs + partial; number / weight: `packs` is
    # empty and `partial` is the whole amount). Kept, so a later change of the group's method never changes its meaning.
    method = models.CharField("روش شمارش", max_length=8, choices=ItemGroup.Method.choices, default=ItemGroup.Method.PACKS)
    # T-094 (owner): a branch's cold storage is also counted in the bain-marie (kg) and as skewers in the fridge. Raw
    # numbers as typed (null = the field was not shown); `skewer_factor` = the «سیخ از هر کیلو» used when the skewers
    # were typed, so a later change of the factor never changes a typed count.
    bain_kg = models.DecimalField("کیلو در بن‌ماری", max_digits=12, decimal_places=3, null=True, blank=True)
    skewers = models.DecimalField("سیخ در یخچال", max_digits=12, decimal_places=3, null=True, blank=True)
    skewer_factor = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    extras = models.BooleanField(default=False)          # True = the two extra fields were asked (a branch's cold item)

    class Meta:
        abstract = True

    def _amount_snapshot(self):
        s = lambda x: None if x is None else str(x)      # noqa: E731
        out = {"item": self.item_id, "location": self.location_id, "day": self.day.isoformat(), "unit": self.unit,
               "packs": self.packs, "partial": s(self.partial), "method": self.method}
        if self.extras:
            out.update({"bain_kg": s(self.bain_kg), "skewers": s(self.skewers), "skewer_factor": s(self.skewer_factor)})
        return out


class StockVoidable(models.Model):
    """Never deleted: the owner's «حذف» voids it (apps.owner.delete, restorable). Edits keep their old values in the
    audit log (seen by the owner only)."""
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    is_void = models.BooleanField(default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        abstract = True


class StockCount(StockAmount, StockVoidable):
    """The REAL stock of one item at the END of one day, as typed (like a card's «موجودی واقعی»). It is the base of the
    following days. One live count per item and day."""

    class Meta:
        ordering = ["-day", "item__sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["location", "item", "day"], condition=Q(is_void=False),
                                               name="wh_one_live_count_per_day")]

    def snapshot(self):
        return {**self._amount_snapshot(), "is_void": self.is_void, "void_reason": self.void_reason}


class StockWaste(StockVoidable):
    """«ضایعات»: lowers the stock of one item. `qty` in the item's unit (kg or pieces). No money."""
    location = models.ForeignKey("core.Location", on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="+")
    day = models.DateField("تاریخ", db_index=True)
    unit = models.CharField("واحد", max_length=8, choices=Item.Unit.choices)
    qty = models.DecimalField("مقدار", max_digits=12, decimal_places=3)
    reason = models.CharField("علت", max_length=300)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-day", "-id"]
        constraints = [models.CheckConstraint(name="wh_waste_qty_positive", condition=Q(qty__gt=0))]

    def snapshot(self):
        return {"item": self.item_id, "location": self.location_id, "day": self.day.isoformat(), "unit": self.unit,
                "qty": str(self.qty), "reason": self.reason, "is_void": self.is_void, "void_reason": self.void_reason}


class StockStart(StockAmount):
    """OWNER ONLY — «شروع از این موجودی» of an item: its stock at the END of `day` (zero or a given amount). Everything
    up to that day is inside it (older records stay visible). A new start supersedes the old one; an undo writes the
    previous one again (`is_undo`) or leaves none. `batch` = started together for the whole place."""
    batch = models.CharField(max_length=32, blank=True, db_index=True)
    note = models.CharField("توضیح", max_length=300, blank=True)
    previous = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_undo = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["location", "item"], condition=Q(superseded_at__isnull=True),
                                               name="wh_one_current_start")]

    def snapshot(self):
        return {**self._amount_snapshot(), "batch": self.batch, "note": self.note, "is_undo": self.is_undo}


# ------------------------------------------------------------------ T-094 (owner): branch stock

class PlaceSwitch(models.Model):
    """OWNER ONLY — is the stock / count / waste of this place live? One row per place (warehouse.parts.is_on). Without a
    row: Central on (as since T-093b), a branch off (the T-091 preview). Migration warehouse/0007: Central and Fatemi on,
    Shahin and Shahrara off until the owner switches them on."""
    location = models.OneToOneField("core.Location", on_delete=models.PROTECT, related_name="wh_switch")
    stock_on = models.BooleanField("انبار روشن", default=False)
    changed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    def snapshot(self):
        return {"location": self.location_id, "stock_on": self.stock_on}



from .models_dishes import (Dish, DishRow, DishVersion, KoobidehRow, KoobidehSize,  # noqa: E402,F401  T-094 part B
                            KoobidehVersion, Unit3)
from .models_swap import BackWaste, SwapGroup, SwapMember  # noqa: E402,F401  T-095 part D
from .models_bought import BranchInvoice, BranchInvoiceLine, BranchInvoiceSetting  # noqa: E402,F401  T-110 part A
from .models_packs import PackRow, PackVersion  # noqa: E402,F401  T-110 part F
