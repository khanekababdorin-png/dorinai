"""A small, careful reader for .xlsx files with the standard library only (no package installed, T-093c item 10).

Reads cell VALUES of the sheets, nothing else: no formula is run, no link is followed, no macro, no external file. Limits
against damaged or hostile files: number of parts, unpacked size of every part (counted while unpacking, whatever the zip
header says), rows, columns, and no DTD / entity in any XML part."""
import re
import xml.etree.ElementTree as ET
import zipfile

MAX_PARTS = 500
MAX_XML = 40 * 1024 * 1024          # unpacked bytes of ONE part
MAX_ROWS = 100_000
MAX_COLS = 60
MAX_SHEETS = 5


class BadWorkbook(Exception):
    """The file is not a readable .xlsx (the message is for the log; the user sees one clear sentence)."""


def _part(zf, name):
    try:
        with zf.open(name) as f:
            data = f.read(MAX_XML + 1)
    except KeyError:
        return None
    if len(data) > MAX_XML:
        raise BadWorkbook(f"{name} is too large")
    if b"\x00" in data[:400] or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise BadWorkbook(f"{name}: DTD or unknown encoding")
    return data


def _xml(zf, name, required=True):
    data = _part(zf, name)
    if data is None:
        if required:
            raise BadWorkbook(f"{name} is missing")
        return None
    return ET.fromstring(data)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _texts(el):
    """The text of a string item, without the phonetic (rPh) part."""
    out = []
    for child in el:
        t = _local(child.tag)
        if t == "t":
            out.append(child.text or "")
        elif t == "r":
            out.extend(x.text or "" for x in child if _local(x.tag) == "t")
    return "".join(out)


def _col(ref):
    m = re.match(r"([A-Z]{1,3})\d+$", ref or "")
    if not m:
        return None
    n = 0
    for ch in m.group(1):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _sheet_names(zf):
    """The sheet parts in workbook order."""
    book = _xml(zf, "xl/workbook.xml")
    rels = {r.get("Id"): r.get("Target", "") for r in _xml(zf, "xl/_rels/workbook.xml.rels")
            if r.get("TargetMode") != "External"}
    out = []
    for el in book.iter():
        if _local(el.tag) == "sheet":
            rid = next((v for k, v in el.attrib.items() if _local(k) == "id"), None)
            target = rels.get(rid)
            if target:
                out.append(target.lstrip("/") if target.startswith("/") else "xl/" + target)
    return out[:MAX_SHEETS]


def _rows(zf, name, strings):
    root = _xml(zf, name)
    out = []
    data = next((el for el in root if _local(el.tag) == "sheetData"), None)
    for n, row in enumerate(data if data is not None else (), start=1):
        if len(out) >= MAX_ROWS:
            raise BadWorkbook("too many rows")
        r = row.get("r")
        line = int(r) if r and r.isdigit() else n
        cells, nxt = {}, 0
        for c in row:
            if _local(c.tag) != "c":
                continue
            i = _col(c.get("r"))
            i = nxt if i is None else i
            nxt = i + 1
            if i >= MAX_COLS:
                continue
            kind, value = c.get("t", "n"), None
            for x in c:
                tag = _local(x.tag)
                if tag == "v":
                    value = x.text
                elif tag == "is":
                    value = _texts(x)
            if value is None:
                continue
            if kind == "s":
                try:
                    k = int(value)
                    value = strings[k] if k >= 0 else None
                except (ValueError, IndexError):
                    raise BadWorkbook("bad shared string") from None
            elif kind == "e":
                value = f"#خطا {value}"
            cells[i] = value
        if any(str(v or "").strip() for v in cells.values()):
            out.append((line, cells))
    return out


def read_sheets(f):
    """[[(line number, {column index: text})]] — one list per sheet, empty rows left out. Raises BadWorkbook."""
    try:
        with zipfile.ZipFile(f) as zf:
            if len(zf.infolist()) > MAX_PARTS or any(i.flag_bits & 1 for i in zf.infolist()):
                raise BadWorkbook("too many parts or encrypted")
            names = _sheet_names(zf)
            if not names:
                raise BadWorkbook("no sheet")
            root = _xml(zf, "xl/sharedStrings.xml", required=False)
            strings = [_texts(si) for si in root] if root is not None else []
            return [_rows(zf, n, strings) for n in names]
    except BadWorkbook:
        raise
    except (zipfile.BadZipFile, ET.ParseError, ValueError, KeyError, EOFError, OSError, NotImplementedError,
            RuntimeError, zipfile.LargeZipFile) as e:
        raise BadWorkbook(str(e)) from e
    except Exception as e:                      # zlib.error etc.: any damage = one clear message, never a server error
        raise BadWorkbook(f"{type(e).__name__}: {e}") from e
