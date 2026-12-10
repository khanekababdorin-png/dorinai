"""Rial amounts: parsing user input and formatting for display. Amounts are integers (rial)."""
from .jalali import to_ascii_digits, to_fa_digits

MAX_AMOUNT = 10 ** 15  # one quadrillion rial — a sanity limit against typing mistakes
_SEPARATORS = ",٬، _'٬‌ "
_MINUS = "-−‐–−"


def parse_amount(value, allow_negative=False, allow_zero=True) -> int:
    """Accepts Persian/Arabic/Latin digits and thousands separators. Raises ValueError (Persian)."""
    s = to_ascii_digits(str(value if value is not None else "")).strip()
    for ch in _SEPARATORS:
        s = s.replace(ch, "")
    if not s:
        raise ValueError("مبلغ وارد نشده است.")
    negative = s[0] in _MINUS
    if negative:
        s = s[1:]
    if not s.isdigit():
        raise ValueError("مبلغ فقط باید عدد صحیح (ریال) باشد.")
    n = int(s)
    if negative:
        if not allow_negative:
            raise ValueError("مبلغ منفی برای این مورد مجاز نیست.")
        n = -n
    if n == 0 and not allow_zero:
        raise ValueError("مبلغ باید بیشتر از صفر باشد.")
    if abs(n) >= MAX_AMOUNT:
        raise ValueError("مبلغ بیش از حد بزرگ است؛ لطفاً بررسی کنید.")
    return n


def format_amount(n) -> str:
    """1234567 -> '۱٬۲۳۴٬۵۶۷'; -5000 -> '−۵٬۰۰۰'. The caller wraps it in an LTR-isolated element."""
    n = int(n)
    body = to_fa_digits(f"{abs(n):,}").replace(",", "٬")
    return ("−" if n < 0 else "") + body
