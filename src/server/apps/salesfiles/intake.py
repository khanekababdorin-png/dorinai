"""T-107c part 1 (owner, D-128): what an uploaded sales file IS — decided by its CONTENT, never by its name or type.

`unwrap(f)` gives the bytes of the ONE workbook and a clean name («….xlsx»), or raises `Refused` with a clear Persian
sentence and a short code (the owner's log of refused uploads: SalesUploadRefusal).

* a healthy xlsx workbook under any name (phones and messengers rename: «a.xlsx.zip», «a.zip», no extension, «a.xlsx (1)»,
  an invisible direction mark at the end) → accepted
* a zip that holds exactly ONE healthy xlsx → that one, with the same size limits (counted while unpacking)
* empty or half copied → «ناقص»: send it again; an old .xls, a PDF, a picture, a zip of other files, a workbook with
  macros or a password → each its own sentence
The limits of the reader (salesfiles.xlsx: parts, unpacked size, rows, no DTD) stay as they were and run afterwards."""
import io
import os
import re
import unicodedata
import zipfile

from django.conf import settings

from apps.branch.services import BusinessError
from apps.core import jalali
from . import xlsx

MAX_INNER = 50                          # entries looked at in a zip that is not a workbook
MAX_NAME = 255


class Refused(BusinessError):
    """A refused upload: the sentence for the person, `code` and `kind` for the owner's log."""

    def __init__(self, code, message, kind=""):
        super().__init__(message)
        self.code, self.kind = code, kind


NOTHING = " چیزی ثبت نشد."
MESSAGES = {
    "empty": "فایل ناقص رسیده است (خالی است)؛ آن را دوباره روی گوشی بفرستید و بعد این‌جا انتخاب کنید." + NOTHING,
    "incomplete": "فایل ناقص رسیده است؛ آن را دوباره روی گوشی بفرستید و بعد این‌جا انتخاب کنید." + NOTHING,
    "xls": "این فایل قالب قدیمی اکسل (xls) یا فایل رمزدار است. آن را در اکسل باز کنید و با قالب xlsx و بدون رمز ذخیره کنید."
           + NOTHING,
    "pdf": "این فایل PDF است، نه اکسل. خروجی اکسل سپیدز را بفرستید." + NOTHING,
    "picture": "این فایل عکس است، نه اکسل. خروجی اکسل سپیدز را بفرستید." + NOTHING,
    "zip_other": "در این فایل زیپ، فایل اکسل سالمی نیست. خود فایل اکسل را بفرستید." + NOTHING,
    "zip_many": "در این فایل زیپ بیش از یک فایل اکسل هست. هر فایل را جدا بفرستید." + NOTHING,
    "macro": "این فایل اکسل ماکرو دارد. آن را با قالب xlsx معمولی ذخیره کنید." + NOTHING,
    "not_excel": "این فایل اکسل (xlsx) نیست. خروجی اکسل سپیدز را بفرستید." + NOTHING,
    # said by the phone itself (the file never left it); the page tells the server, for the owner's log
    "unreadable": "فایل روی گوشی کامل نیست؛ اول آن را در گوشی ذخیره کنید و دوباره انتخاب کنید.",
}


def too_large_message():
    return f"حجم فایل بیشتر از {jalali.to_fa_digits(settings.UPLOAD_MAX_MB)} مگابایت است." + NOTHING


def refuse(code, kind=""):
    return Refused(code, too_large_message() if code == "too_large" else MESSAGES[code], kind)


def max_bytes():
    return settings.UPLOAD_MAX_MB * 1024 * 1024


# ------------------------------------------------------------------ the first bytes

def kind_of(head: bytes) -> str:
    """The type the first bytes show (a short label for the log, never content of the file)."""
    if not head:
        return "خالی"
    if head[:4] == b"PK\x03\x04" or head[:4] == b"PK\x05\x06":
        return "zip / xlsx"
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "xls"
    if head[:4] == b"%PDF":
        return "PDF"
    if (head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or head[:4] == b"GIF8"
            or (head[:2] == b"BM" and head[6:10] == b"\x00" * 4)
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
            or (head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"avif"))):
        return "عکس"
    if not head.strip(b"\x00"):
        return "صفر (کپی ناتمام)"
    return f"ناشناخته {head[:4].hex()}"


_BY_KIND = {"خالی": "empty", "xls": "xls", "PDF": "pdf", "عکس": "picture", "صفر (کپی ناتمام)": "incomplete"}


# ------------------------------------------------------------------ the name

_TAIL = re.compile(r"(?:\.(?:xlsx|xlsm|xls|zip|bin|dat|tmp)|\s*\(\d+\)|\s+)$", re.I)


def clean_name(name) -> str:
    """«a.xlsx (1)», «a.xlsx.zip», «a» … → «a.xlsx»: the words and dates of the name stay (they help to find the sales
    date), only the endings a phone or messenger adds go. «sales (2).xlsx» keeps its «(2)»."""
    name = os.path.basename(str(name or "").replace("\\", "/"))
    name = "".join(ch for ch in name if unicodedata.category(ch) not in ("Cc", "Cf") or ch == "\u200c").strip(" \u200c")
    if name.lower().endswith(".xlsx"):
        stem = name[:-5]
    else:
        stem = name
        while (m := _TAIL.search(stem)) and m.start() > 0:
            cut = m.group().lower()
            stem = stem[:m.start()]
            if cut == ".xlsx":
                break
        if stem.lower() in (".xlsx", ".zip", ".xls"):
            stem = ""
    return (stem.strip()[:MAX_NAME - 5] or "sales") + ".xlsx"


# ------------------------------------------------------------------ the workbook

def _book_state(data: bytes) -> str:
    """"book", "macro", "locked", "zip" (another zip) or "broken" (not complete)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
            if any(i.flag_bits & 1 for i in infos):
                return "locked"
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, EOFError):
        return "broken"
    if "xl/vbaProject.bin" in names:
        return "macro"
    return "book" if "xl/workbook.xml" in names else "zip"


def _healthy(data) -> bool:
    if _book_state(data) != "book":
        return False
    try:
        xlsx.read_sheets(io.BytesIO(data))
    except xlsx.BadWorkbook:
        return False
    return True


def _inner(data, kind):
    """The ONE healthy workbook inside an ordinary zip: (bytes, name). Every byte is counted while unpacking."""
    cap, left, found = max_bytes(), max_bytes() * 2, []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
        if len(infos) > MAX_INNER:
            raise refuse("zip_other", kind)
        for i in infos:
            try:
                with zf.open(i) as f:
                    head = f.read(4)
                    if head != b"PK\x03\x04":
                        continue
                    body = head + f.read(cap + 1 - len(head))
            except Exception:                    # noqa: BLE001 — a damaged entry is simply not a healthy workbook
                continue
            left -= len(body)
            if len(body) > cap or left < 0:
                raise refuse("too_large", kind)
            if _healthy(body):
                found.append((body, i.filename))
                if len(found) > 1:
                    raise refuse("zip_many", kind)
    if not found:
        raise refuse("zip_other", kind)
    return found[0]


def _has_date(name):
    from .dating import name_clues
    return any(name_clues(name))


def unwrap(f):
    """(bytes of the workbook, clean name). Raises Refused."""
    if f.size > max_bytes():
        f.seek(0)
        raise refuse("too_large", kind_of(f.read(16)))
    f.seek(0)
    data = f.read()
    kind = kind_of(data[:16])
    if kind != "zip / xlsx":
        raise refuse(_BY_KIND.get(kind, "not_excel"), kind)
    name, state = clean_name(f.name), _book_state(data)
    if state == "broken":
        raise refuse("incomplete", kind)
    if state == "locked":
        raise refuse("xls", kind)
    if state == "macro":
        raise refuse("macro", kind)
    if state == "zip":
        data, inside = _inner(data, kind)
        inside = clean_name(inside)
        # the name of the workbook itself; the outer one only when that is the one with a date
        name = inside if _has_date(inside) or not _has_date(name) else name
    return data, name
