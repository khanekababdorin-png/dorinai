"""
Jalali (Persian/Shamsi) calendar conversion — pure Python, no dependencies.

Algorithm: the widely used arithmetic conversion (jdf). Valid for 1300–1500 AP and beyond.
Covered by tests in apps/core/tests.py.
"""
import datetime

MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه"]  # Python weekday() order

_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TO_ASCII = str.maketrans(_FA + _AR, "0123456789" * 2)
_TO_FA = str.maketrans("0123456789", _FA)


def to_ascii_digits(s: str) -> str:
    return str(s).translate(_TO_ASCII)


def to_fa_digits(s) -> str:
    return str(s).translate(_TO_FA)


def gregorian_to_jalali(gy: int, gm: int, gd: int):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 + gd + g_d_m[gm - 1])
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_to_gregorian(jy: int, jm: int, jd: int):
    jy += 1595
    days = (-355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd
            + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186))
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 12 and gd > month_days[gm]:
        gd -= month_days[gm]
        gm += 1
    return gy, gm + 1, gd


def to_jalali(d: datetime.date):
    return gregorian_to_jalali(d.year, d.month, d.day)


def format_date(d: datetime.date, with_weekday=False) -> str:
    """'۱۸ آذر ۱۴۰۵' (optionally prefixed by weekday)."""
    jy, jm, jd = to_jalali(d)
    s = f"{to_fa_digits(jd)} {MONTHS[jm - 1]} {to_fa_digits(jy)}"
    return f"{WEEKDAYS[d.weekday()]} {s}" if with_weekday else s


def format_input(d: datetime.date) -> str:
    """'1405/09/18' in Persian digits — the format used in date inputs."""
    jy, jm, jd = to_jalali(d)
    return to_fa_digits(f"{jy:04d}/{jm:02d}/{jd:02d}")


def parse(value: str) -> datetime.date:
    """Parse 'YYYY/MM/DD' Jalali (Persian, Arabic or Latin digits; '/', '-' or '.').
    Raises ValueError with a Persian message when invalid."""
    s = to_ascii_digits(str(value or "").strip()).replace("-", "/").replace(".", "/")
    parts = s.split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError("تاریخ را به شکل ۱۴۰۵/۰۹/۱۸ وارد کنید.")
    jy, jm, jd = (int(p) for p in parts)
    if not (1300 <= jy <= 1500 and 1 <= jm <= 12 and 1 <= jd <= 31):
        raise ValueError("تاریخ واردشده معتبر نیست.")
    if jm > 6 and jd > 30:
        raise ValueError("ماه‌های مهر تا اسفند حداکثر ۳۰ روز دارند.")
    g = datetime.date(*jalali_to_gregorian(jy, jm, jd))
    if gregorian_to_jalali(g.year, g.month, g.day) != (jy, jm, jd):  # e.g. 30 Esfand in a non-leap year
        raise ValueError("این روز در تقویم وجود ندارد.")
    return g


def month_start(d: datetime.date) -> datetime.date:
    """First day (Gregorian date) of the Jalali month that contains `d` (T-016: the one shared helper)."""
    jy, jm, _ = gregorian_to_jalali(d.year, d.month, d.day)
    return datetime.date(*jalali_to_gregorian(jy, jm, 1))
