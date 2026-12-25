"""T-091 (owner): the «انبار» window — PREVIEW, LOOK ONLY. Every page is built in its final shape, but nothing is
recorded: no model, no migration, no money logic, and no server path accepts warehouse data while its part is off.

THE ONE PLACE of the switches: each later stage turns on ONLY its own part here (and adds that part's model, migration,
service function and POST handler in the same task). While a part is False:
  * every input and button of that part is shown switched off (templates read `enter`, see access.can_enter);
  * every number of that part is a dash «—» (never an invented number);
  * every non-GET request to that part's pages is refused on the server (views.warehouse_view)."""

PARTS = {
    "items": False,      # کالاها و قیمت‌ها (owner only)
    "stock": False,      # موجودی (central and each branch) + each item's history
    "count": False,      # شمارش هفتگی
    "waste": False,      # ضایعات
    "compare": False,    # مقایسه‌ی شعبه‌ها (owner only)
    "dishes": False,     # آنالیز غذاها (owner only)
    "purchase": False,   # central shortcut «خرید کالا» → the existing central purchase page (office:purchases)
    "sale": False,       # central shortcut «فروش به شعبه» → the existing branch invoice page (office:branch)
}


def is_on(part):
    """True only when the owner-approved stage switched this part on (all False in T-091)."""
    return bool(PARTS.get(part, False))


# The goods of the warehouse (owner, T-091): NAMES ONLY — no recipe, weight or price is written anywhere.
# The key is only the address of the item's page.
ITEMS = [
    ("breast-marinated", "سینهٔ مرینیت‌شده"),
    ("breast-plain", "سینهٔ ساده"),
    ("thigh-boneless", "ران بی‌استخوان"),
    ("chicken-bone", "مرغ با استخوان"),
    ("chicken-zereshk", "مرغ زرشک‌پلو"),
    ("loin", "راسته"),
    ("wing", "بال"),
    ("shoulder", "کتف"),
    ("stew-meat", "گوشت خورشتی"),
    ("fish", "ماهی"),
    ("veal", "گوشت گوساله"),
    ("lamb", "گوشت گوسفندی"),
]
ITEM_NAMES = dict(ITEMS)


def item_list():
    return [{"key": k, "name": n} for k, n in ITEMS]
