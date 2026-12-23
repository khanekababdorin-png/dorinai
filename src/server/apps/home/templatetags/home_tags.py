"""T-085: display helpers of the home page only."""
from django import template

from apps.core import jalali

register = template.Library()


@register.filter
def toman_words(rial):
    """1_000_000_000 rial → «۱۰۰ میلیون تومان» (toman = rial ÷ 10, display only)."""
    if rial in (None, ""):
        return ""
    t = int(rial) // 10
    for size, word in ((1_000_000_000, "میلیارد"), (1_000_000, "میلیون"), (1_000, "هزار")):
        if t >= size and t % (size // 1000 or 1) == 0:
            v = t / size
            txt = f"{v:.3f}".rstrip("0").rstrip(".")
            return f"{jalali.to_fa_digits(txt).replace('.', '٫')} {word} تومان"
    return f"{jalali.to_fa_digits(f'{t:,}').replace(',', '٬')} تومان"


@register.filter
def weekday(day):
    """date → «جمعه»."""
    return jalali.WEEKDAYS[day.weekday()] if day else ""
