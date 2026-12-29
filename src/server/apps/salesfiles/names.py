"""T-105 (owner, D-121): the ONE place that gives a stored sales file its name on disk.

    live file ........ sales/<branch>/<Jalali sales date>.xlsx      e.g. sales/shahin/1405-10-02.xlsx (month: 1405-08.xlsx)
    second live file . sales/<branch>/1405-10-02-2.xlsx             (same branch and date; the counted file keeps the plain name)
    replaced / voided  sales/<branch>/old/1405-10-02_f<id>.xlsx     (never the name of a live file)

Rules
* Only names and folders change, never the bytes (a move on the same disk).
* The database path and the file on disk always agree: every move is written in a Journal; the caller runs its database
  change and `place` inside ONE transaction and calls `journal.undo()` when anything fails (also the commit itself), so
  the files go back to where the database still points. A crash between a move and the commit is repaired by
  `manage.py sales_files_tidy` (`repair`: finds the file by its SHA-256 inside the branch folder).
* Never overwrites: a strange file already lying on a target name is moved aside to sales-stray/ (kept, never deleted).
"""
import hashlib
import os
import uuid

from django.core.files.storage import default_storage
from django.db.models import Q
from django.utils import timezone

from .models import SalesFile, old_name, sales_name

STRAY = "sales-stray"          # outside sales/: kept and backed up in uploads.tar.gz, but not in the tidy sales folders


class Journal:
    """The moves done so far (absolute paths), undone in reverse order."""

    def __init__(self):
        self.moves = []

    def move(self, src, dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            raise FileExistsError(dst)
        os.rename(src, dst)
        self.moves.append((src, dst))

    def undo(self):
        for src, dst in reversed(self.moves):
            try:
                if os.path.exists(dst) and not os.path.exists(src):
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    os.rename(dst, src)
            except OSError:
                pass                      # left for `sales_files_tidy` (repair) — never deleted
        self.moves = []


def _abs(name):
    return default_storage.path(name)


def ext_of(s):
    return os.path.splitext(s.file.name or "")[1].lower() or ".xlsx"


def targets(loc, kind=None, start=None, extra=()):
    """{pk: wanted name} for every file of the group(s) touched: all live files of `loc` with this kind and date
    (the counted file first = the plain name; files waiting for the owner -2, -3 … by id) and the files in `extra`
    (replaced / voided → old/)."""
    want = {}
    groups = set()
    if kind is not None and start is not None:
        groups.add((kind, start))
    files = list(SalesFile.objects.filter(pk__in=[s.pk for s in extra]).select_related("location"))
    for s in files:
        if s.is_live:
            groups.add((s.kind, s.period_start))
        else:
            want[s.pk] = old_name(s.location.code, s.kind, s.period_start, s.pk, ext_of(s))
    for k, d in groups:
        live = sorted(SalesFile.objects.filter(location=loc, kind=k, period_start=d, is_live=True),
                      key=lambda s: (s.held, s.pk))
        for n, s in enumerate(live, start=1):
            want[s.pk] = sales_name(loc.code, k, d, n, ext_of(s))
    return want


def place(loc, journal, *, kind=None, start=None, files=()):
    """Moves every touched file to its wanted name (two steps, so two files can swap names) and points the records to
    it. Call inside the caller's transaction, after its database change. Returns {pk: (old, new)} of what moved."""
    want = targets(loc, kind, start, files)
    recs = {s.pk: s for s in SalesFile.objects.filter(pk__in=list(want))}
    todo = {pk: (recs[pk].file.name, name) for pk, name in want.items() if recs[pk].file.name != name}
    if not todo:
        return {}
    parked = {}
    for pk, (old, new) in todo.items():                       # step 1: out of the way (a unique hidden name)
        tmp = f"sales/{loc.code}/.moving/{pk}-{uuid.uuid4().hex[:8]}{os.path.splitext(old)[1] or '.xlsx'}"
        journal.move(_abs(old), _abs(tmp))
        parked[pk] = tmp
    for pk, (old, new) in todo.items():                       # step 2: the wanted name (a stray file is kept aside)
        dst = _abs(new)
        if os.path.exists(dst):
            journal.move(dst, _abs(f"{STRAY}/{timezone.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}/{new}"))
        journal.move(_abs(parked[pk]), dst)
        SalesFile.objects.filter(pk=pk).update(file=new)
    return todo


def is_tidy(s):
    """True when the record already has its wanted name."""
    return targets(s.location, files=[s]).get(s.pk) == s.file.name


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def repair(s):
    """A record whose file is not at its path (a crash between a move and the commit): the file with its SHA-256 inside
    sales/<branch>/ (or a leftover .new / .moving name). Returns the name found, or None. Never moves anything."""
    if not s.sha256:
        return None
    root = _abs(f"sales/{s.location.code}")
    for folder, _dirs, names in os.walk(root):
        for n in names:
            p = os.path.join(folder, n)
            if digest(p) == s.sha256:
                rel = os.path.relpath(p, _abs("")).replace(os.sep, "/")
                if not SalesFile.objects.filter(file=rel).exclude(pk=s.pk).exists():
                    return rel
    return None


def referenced():
    return set(SalesFile.objects.exclude(Q(file="") | Q(file__isnull=True)).values_list("file", flat=True))
