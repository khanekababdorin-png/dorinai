"""
T-028 (owner, ui-redesign-v2.md §2 item 1): «گزارش صندوق» — ONE box per branch and day, laid out like the paper form
docs/forms/cash.jpg: rows = the branch's cash-closing fields (source rows, one row per «پوز X» of the «اشخاص»,
وجه مانده, پرداختی وجه مانده, فیش مرجوعی, کل صندوق, بعد از مرجوعی, کل فیش, کسر و اضافه), columns = ناهار (شیفت اول) /
شام (شیفت دوم) / جمع (کل شیفت). The T-024 cumulative rule is unchanged (a column is calculated, never typed, when the
other two exist). Grid code reused from the paused T-026 («صفحه‌ی روزانه», section A).

T-107c (owner, D-128): when nobody typed «کل فیش» of a day, the total of the day's counted sales file is read live as «کل
فیش» of the whole day (`_use_file_slips`, the one rule); nothing is stored, no report is created, no split is invented.
T-107d (owner, D-129): the same when it is typed for ONE shift only; typed for the whole day it must be exactly the file's.

NO new money rule. Every figure is read from the ONE existing function (branch.services.closing_figures) and every
write goes through branch.services.save_closing (one report per shift, rows superseded, receivables, automatic
barats, audit). «ثبت نهایی» is display only (owner, T-028): it writes an audit row and locks nothing.
Nothing is stored as a running total, so editing a past day changes every later figure on read.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction

from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.money import format_amount, parse_amount
from . import services
from .models import CashClosing, CashFieldDef

K = CashFieldDef.Kind
R = CashFieldDef.Role
FULL = CashClosing.Shift.FULL
SPLIT = services.SPLIT
COLS = (CashClosing.Shift.FIRST, CashClosing.Shift.SECOND, FULL)
COL_LABELS = {CashClosing.Shift.FIRST: "ناهار", CashClosing.Shift.SECOND: "شام", FULL: "جمع"}


# ------------------------------------------------------------------ A) cash report grid

def _day_closings(loc, day):
    return {c.shift: c for c in CashClosing.objects.filter(location=loc, business_date=day, is_void=False)}


def main_closing(loc, day):
    """The report that stands for the day («کل شیفت», else dinner, else lunch)."""
    closings = _day_closings(loc, day)
    return next((closings[s] for s in (FULL, *reversed(SPLIT)) if s in closings), None)


def _persons(loc, closings):
    """Active «پوز X» of the branch plus any already used on the day's reports (kept so an edit never loses them)."""
    from apps.parties.services import suppliers_with_both      # local import: parties imports branch
    people = {p.pk: p for p in services.active_persons(loc)}
    for c in closings.values():
        for l in services.current_person_lines(c):
            people.setdefault(l.person_id, l.person)
    people = sorted(people.values(), key=lambda p: (p.sort_order, p.pk))
    both = suppliers_with_both(loc, {p.counterparty_id for p in people})
    return people, both


def _line_key(line, both):
    """Grid row of one «اشخاص» row: per «پوز X»; a supplier with BOTH accounts has one row per account (T-014a)."""
    if line.person.counterparty_id in both:
        return (line.person_id, "central" if line.account_id and line.account.is_central else "branch")
    return (line.person_id, "")


def _person_sums(closing, both):
    out = {}
    for l in services.current_person_lines(closing):
        k = _line_key(l, both)
        out[k] = out.get(k, 0) + l.amount
    return out


def _col_state(closings):
    """Which column is calculated (never typed): with «کل شیفت» + one shift the other shift (T-024 derived_shift);
    with both shifts and no «کل شیفت» the total column (= شیفت اول + شیفت دوم, the day-sales rule)."""
    derived = None
    if FULL in closings and len(set(SPLIT) & set(closings)) == 1:
        derived = (set(SPLIT) - set(closings)).pop()
    sum_total = FULL not in closings and all(s in closings for s in SPLIT)
    return derived, sum_total


GROUP_LABELS = {"branch": "پوز طرف‌حساب شعبه", "central": "پوز طرف‌حساب مرکزی"}


def _own_accounts(loc, people):
    """T-109: {person id: the account a new row of this «پوز X» would get} (parties.resolve_account, else the POS's own),
    read once for all the people of the grid."""
    from django.db.models import prefetch_related_objects
    from apps.parties.services import resolve_accounts      # local import: parties imports branch
    prefetch_related_objects(people, "counterparty", "account")
    found = resolve_accounts([p.counterparty for p in people if p.counterparty_id], loc)
    return {p.pk: found.get(p.counterparty_id) or (p.account if p.account_id else None) for p in people}


def _person_group(own, person, target, stored_lines):
    """T-036 (owner, display only): which group a «پوز X» row is listed under = the account its amounts go to: the
    chosen one for a supplier with both accounts; else the account the day's stored rows are on (a row keeps its
    account, T-029a); else the account a new row would get (`own` = _own_accounts)."""
    if target:
        return target
    if stored_lines:
        return _target_of(stored_lines[0])
    acc = own[person.pk]
    return "central" if acc is not None and acc.is_central else "branch"


def _grouped(person_rows):
    """T-036: person rows in two groups (شعبه, then مرکزی), each led by a header row holding its picker options.
    Order inside a group is unchanged. Only display: the save reads the same person rows as before.
    T-049 (owner): both groups are always listed; the picker offers ONLY defined counterparties — a «پوز X» of an
    active counterparty with an active account of that group (branch.services.active_persons); a row kept only
    because an earlier report holds it is listed, never offered for a new amount."""
    out = []
    for g in ("branch", "central"):
        rows = [r for r in person_rows if r.group == g]
        # T-056 (owner): the group label is NOT an extra row — it is listed only while the group has no row of its
        # own (then it is that inflow's one row); the picker «+» moves into the group's first row (app.js)
        out.append(GridRow(kind="group", label=GROUP_LABELS[g], role="", key=f"g_{g}", group=g,
                           shown=not any(r.shown for r in rows),
                           options=[{"key": r.key, "label": r.label, "shown": r.shown}
                                    for r in rows if r.selectable]))
        out += rows
    return out


# T-056 (owner, strict — second request): the fixed order of «گزارش صندوق»: the branch's own POS, deposits («واریزی»),
# cash, counterparty POS of the branches, counterparty POS of central, «وجه مانده», «پرداختی وجه مانده», then the rest
# (their own sort order). Display only — every figure and the save are unchanged.
ROW_ORDER = {R.POS: 0, R.DEPOSIT: 1, R.CASH: 2, "g_branch": 3, "g_central": 4, R.RECEIVABLE_CREATED: 5,
             R.RECEIVABLE_PAID: 6}


def _row_rank(row):
    if row.kind in ("group", "person"):
        return ROW_ORDER[f"g_{row.group or 'branch'}"]
    return ROW_ORDER.get(row.role, len(ROW_ORDER))


def _ordered(rows):
    """Rows in the fixed order above; a stable sort keeps each part's own order (fields by sort order, a group's
    label row before its counterparty rows)."""
    return sorted(rows, key=_row_rank)


def _key_name(col, key):
    pid, target = key
    return f"c{col}_p_{pid}_{target or 'x'}"


@dataclass
class Cell:
    col: int
    editable: bool
    name: str = ""
    raw: str = ""
    value: int | None = None
    error: str = ""
    closing_pk: int = 0         # the saved report of this column (owner pencil on calculated figures)
    open: bool = False          # T-037: input shown directly (editable column with no saved report yet)
    file_total: int | None = None   # T-107c: «کل فیش» of the sales file for the whole day (column «جمع» only) …
    from_file: bool = False         # … and whether it is used now (the whole day is entered)


@dataclass
class GridRow:
    kind: str                  # field / person / recv / calc / info
    label: str
    role: str
    code: str = ""
    key: str = ""               # T-028: the row's id for its own edit button
    allow_negative: bool = False
    field_pk: int = 0
    cells: list = field(default_factory=list)
    group: str = ""             # T-036: person rows — "branch" / "central" counterparty POS
    shown: bool = True          # T-036: a person row is listed only when added or holding an amount
    removable: bool = True      # T-036: «✕ حذف» offered (no amount in a non-editable column)
    options: list = field(default_factory=list)   # T-036: group header — the group's person rows for the picker
    selectable: bool = True     # T-049: person row of a defined (active) counterparty account — offered by the picker
    counterparty_id: int = 0    # T-092b: person rows — whose central debt may be shown (ticked accounts only)
    debt_text: str = ""         # T-092b: set by the view, only for a TICKED central counterparty of a branch manager


@dataclass
class CashGrid:
    day: date
    closings: dict
    derived: int | None
    sum_total: bool
    columns: list
    rows: list
    persons: list
    both: set
    open_receivables: list
    errors: list = field(default_factory=list)
    rc_lines: list = field(default_factory=list)
    rp_lines: list = field(default_factory=list)
    total: "DayTotal | None" = None         # T-107c: the day's figures («کل فیش» typed / from the file, the difference)

    @property
    def empty(self):
        """No report yet for the day: every row opens for entry at once (no edit button needed)."""
        return not self.closings

    @staticmethod
    def _typed(lines, heads):
        return any(any((l.get(h) or "").strip() for h in heads) or any(c["raw"].strip() for c in l["cells"])
                   for l in lines)

    @property
    def rc_open(self):
        """T-056: the «وجه مانده» entry lines open by themselves only when something was typed in them (form error)."""
        return self._typed(self.rc_lines, ("name", "phone"))

    @property
    def rp_open(self):
        return self._typed(self.rp_lines, ("receivable", "name"))

    @property
    def editable_cols(self):
        return [c for c in self.columns if c["editable"]]

    @property
    def default_col(self):
        """Column shown first on a phone (T-028): the last entered column (جمع, else شام, else ناهار); lunch on an
        empty day."""
        for col in (FULL, SPLIT[1], SPLIT[0]):
            if col in self.closings:
                return col
        return SPLIT[0]


def cash_grid(loc, day, post=None, errors=None, window=None) -> CashGrid:
    """The grid of section A. `post` (a submitted form with errors) refills the typed values. T-107c (D-128): «کل فیش» of
    the day's sales file is shown and used in the column «جمع» only, marked, and is never put into an input."""
    closings = _day_closings(loc, day)
    derived, sum_total = _col_state(closings)
    people, both = _persons(loc, closings)
    fields = services.closing_fields(loc)
    codes = {f.code for f in fields}
    for c in closings.values():            # a deactivated source's field stays visible on the reports that hold it
        for f in services.closing_fields_for(c):
            if f.code not in codes:
                fields.append(f)
                codes.add(f.code)
    fields.sort(key=lambda f: (f.sort_order, f.id))
    person_field = next((f for f in fields if f.kind == K.PERSON_LINES and f.is_active), None)

    figs = {s: services.closing_figures(c)[0] for s, c in closings.items()}
    psum = {s: _person_sums(c, both) for s, c in closings.items()}
    if derived:
        entered = (set(SPLIT) & set(closings)).pop()
        figs[derived] = {k: (v - figs[entered].get(k)) if v is not None and figs[entered].get(k) is not None else None
                         for k, v in figs[FULL].items()}
        keys = set(psum[FULL]) | set(psum[entered])
        psum[derived] = {k: psum[FULL].get(k, 0) - psum[entered].get(k, 0) for k in keys}
    if sum_total:
        a, b = figs[SPLIT[0]], figs[SPLIT[1]]
        figs[FULL] = {k: (a.get(k) + b.get(k)) if a.get(k) is not None and b.get(k) is not None else None
                      for k in set(a) | set(b)}
        keys = set(psum[SPLIT[0]]) | set(psum[SPLIT[1]])
        psum[FULL] = {k: psum[SPLIT[0]].get(k, 0) + psum[SPLIT[1]].get(k, 0) for k in keys}

    total = day_total(loc, day, window)                       # T-107c (D-128)
    if total.file_open or total.slips_unknown:
        for col, amounts in figs.items():
            if total.keeps_typed(col):
                continue                                      # the shifts keep what was typed on them
            ov = services.current_overrides(closings[col]) if col in closings else ()
            whole = col == FULL and sum_total and total.over_short is not None
            _file_figures(amounts, fields, col, total, ov)
            if whole:                                         # ناهار + شام, incl. an owner's own figures
                amounts.update({f.code: total.over_short for f in fields if f.role == R.OVER_SHORT})

    def editable(col):
        return col != derived and not (col == FULL and sum_total)

    columns = [{"col": col, "label": COL_LABELS[col], "editable": editable(col), "closing": closings.get(col),
                "calc": col == derived or (col == FULL and sum_total)} for col in COLS]
    errors = errors or {}

    def input_cell(col, name, stored, show_zero):
        c = Cell(col=col, editable=editable(col), name=name if editable(col) else "",
                 open=editable(col) and col not in closings)
        if post is not None and editable(col):
            c.raw = post.get(name, "")
        elif stored is not None and (stored or show_zero):
            c.raw = format_amount(stored)
        c.value = stored if col in figs else None
        c.error = errors.get(name, "")
        return c

    person_rows = []
    opened = set(post.getlist("open_row")) if post is not None else set()
    stored_by_key = {}
    for c in closings.values():
        for l in services.current_person_lines(c):
            stored_by_key.setdefault(_line_key(l, both), []).append(l)
    if person_field is not None or any(psum.values()):
        selectable = {p.pk for p in services.active_persons(loc)} if person_field is not None else set()
        own = _own_accounts(loc, people)
        for p in people:
            targets = ("branch", "central") if p.counterparty_id in both else ("",)
            for t in targets:
                key = (p.pk, t)
                label = p.pos_label + {"branch": " — بابت حساب شعبه", "central": " — بابت حساب مرکزی"}.get(t, "")
                row = GridRow(kind="person", label=label, role=person_field.role if person_field else R.DEPOSIT,
                              key=f"p_{p.pk}_{t or 'x'}",
                              group=_person_group(own, p, t, stored_by_key.get(key, [])),
                              selectable=p.pk in selectable, counterparty_id=p.counterparty_id or 0)
                for col in COLS:
                    stored = psum[col].get(key, 0) if col in psum else None
                    row.cells.append(input_cell(col, _key_name(col, key), stored, False))
                # T-036 (owner): only rows with a saved amount, a typed amount or opened by the picker are listed
                row.shown = (any(c.value for c in row.cells) or any(c.raw.strip() for c in row.cells)
                             or row.key in opened or any(c.error for c in row.cells))
                # «✕ حذف» unless a SAVED column that cannot be edited holds an amount (T-036 WARN, refined in T-037:
                # a calculated column holds no saved amount — it follows the others — so it never blocks removal)
                row.removable = not any(c.value and not c.editable and c.col in closings for c in row.cells)
                person_rows.append(row)
        person_rows = _grouped(person_rows)

    rows = []
    for f in fields:
        if f.kind == K.PERSON_LINES:
            continue
        if f.kind == K.MANUAL:
            kind = "field" if f.is_active else "info"
        elif f.kind == K.COMPUTED:
            kind = "calc"
        else:
            kind = "recv"
        # T-029 (owner): a row that feeds a main source is named after it («پوز GF», «واریزی BH», «نقدی»); the
        # cards pages call the same source «کارت GF» (PaymentSource.cash_label / card_label, display only).
        label = f.source.cash_label if f.source_id and f.source else f.label
        row = GridRow(kind=kind, label=label, role=f.role, code=f.code, allow_negative=f.allow_negative,
                      field_pk=f.pk, key=f"f_{f.code}")
        for col in COLS:
            stored = figs[col].get(f.code) if col in figs else None
            if kind == "field":
                # T-053 (owner): a report AUTO-created by a POS payment to central (T-029a) holds 0 in every field the
                # branch never typed — shown empty, not as a guessed «۰» (stored value unchanged; empty saves as 0)
                auto = col in closings and closings[col].auto_created
                file_slips = total.file_open and f.role == R.TOTAL_SLIPS and not total.keeps_typed(col)
                cell = input_cell(col, f"c{col}_f_{f.code}", None if file_slips else stored, not auto)
                if file_slips and col == FULL:
                    cell.file_total, cell.from_file = total.file_total, total.from_file
                row.cells.append(cell)
            else:
                row.cells.append(Cell(col=col, editable=False, value=stored,
                                      closing_pk=closings[col].pk if col in closings else 0))
        rows.append(row)
    rows = _ordered(rows + person_rows)

    grid = CashGrid(total=total, day=day, closings=closings, derived=derived, sum_total=sum_total, columns=columns, rows=rows,
                    persons=people, both=both, open_receivables=services.open_receivables(loc),
                    errors=[v for k, v in errors.items() if k.startswith(("rc", "rp", "__"))])
    if post is not None:
        grid.rc_lines = [{"name": n, "phone": ph, "cells": _line_cells(grid, post, "rc", i)}
                         for i, (n, ph) in enumerate(zip(post.getlist("rc_name"), post.getlist("rc_phone")))]
        names = post.getlist("rp_name")
        grid.rp_lines = [{"receivable": r, "name": names[i] if i < len(names) else "",
                          "cells": _line_cells(grid, post, "rp", i)}
                         for i, r in enumerate(post.getlist("rp_receivable"))]
    grid.rc_lines = grid.rc_lines or [{"name": "", "phone": "", "cells": _line_cells(grid, None, "rc", 0)}]
    grid.rp_lines = grid.rp_lines or [{"receivable": "", "name": "", "cells": _line_cells(grid, None, "rp", 0)}]
    return grid


def _line_cells(grid, post, prefix, i):
    """T-037 (owner): «وجه مانده» / «پرداختی وجه مانده» are rows of the table — one amount per column
    (`rc_a1` … `rc_a3`, aligned by row). A column that cannot take entries posts an empty hidden value."""
    out = []
    for c in grid.columns:
        vals = post.getlist(f"{prefix}_a{c['col']}") if post is not None else []
        out.append({"col": c["col"], "name": f"{prefix}_a{c['col']}", "editable": c["editable"],
                    "raw": vals[i] if i < len(vals) else ""})
    return out


def _posted_lines(post, prefix, keys):
    """[(row index, {key: value}, col, raw amount)] of the posted rc / rp table rows: one item per filled column."""
    cols = {col: post.getlist(f"{prefix}_a{col}") for col in COLS}
    heads = list(zip(*[post.getlist(f"{prefix}_{k}") for k in keys])) if keys else []
    out = []
    for i, head in enumerate(heads):
        head = dict(zip(keys, head))
        filled = [(col, (cols[col][i] if i < len(cols[col]) else "").strip()) for col in COLS]
        filled = [(col, raw) for col, raw in filled if raw]
        if not filled:
            out.append((i, head, None, ""))
        for col, raw in filled:
            out.append((i, head, col, raw))
    return out


def _amount(raw, allow_negative=False):
    raw = (raw or "").strip()
    return parse_amount(raw, allow_negative=allow_negative) if raw else 0     # empty = 0 (owner 1405/09/21)


def save_cash_grid(request, loc, day, post):
    """Saves every column that was typed into, each through services.save_closing (one report per shift, rows
    superseded, receivables, automatic barats, audit). All columns or none (one transaction).
    Returns {name: error}; empty = saved."""
    grid = cash_grid(loc, day)
    errors = {}
    active_manual = [f for f in services.closing_fields(loc) if f.kind == K.MANUAL]
    plans = {}
    for colinfo in grid.editable_cols:
        col = colinfo["col"]
        closing = colinfo["closing"]
        manual, persons, typed = {}, {}, False
        for f in active_manual:
            name = f"c{col}_f_{f.code}"
            try:
                manual[f.code] = _amount(post.get(name), f.allow_negative)
            except ValueError as e:
                errors[name] = str(e)
                continue
            typed = typed or manual[f.code] != 0
        for row in grid.rows:
            if row.kind != "person":
                continue
            cell = next(c for c in row.cells if c.col == col)
            try:
                v = _amount(post.get(cell.name))
            except ValueError as e:
                errors[cell.name] = str(e)
                continue
            if v and not row.selectable and v != (cell.value or 0):
                # T-049: only defined counterparties take a NEW amount; a kept row (inactive) may only keep its own
                errors[cell.name] = "این طرف‌حساب دیگر تعریف‌شده / فعال نیست؛ مبلغ جدید ثبت نمی‌شود."
                continue
            if v:
                pid, target = cell.name.split("_p_")[1].rsplit("_", 1)
                persons[(int(pid), "" if target == "x" else target)] = v
                typed = True
        plans[col] = {"closing": closing, "manual": manual, "persons": persons, "typed": typed, "rc": [], "rp": []}

    # T-037 (owner): each «وجه مانده» / «پرداختی وجه مانده» row of the table has one amount per column
    for i, head, col, amount in _posted_lines(post, "rc", ("name", "phone")):
        name, phone = head["name"].strip()[:120], head["phone"].strip()[:30]
        n = jalali.to_fa_digits(i + 1)
        if col is None:
            if name or phone:
                errors[f"rc_{i}"] = f"وجه مانده، ردیف {n}: مبلغ را در ستون ناهار، شام یا جمع بنویسید."
            continue
        plan = plans.get(col)
        if plan is None:
            errors[f"rc_{i}"] = f"وجه مانده، ردیف {n}: این ستون خودکار است؛ مبلغ را در ستون دیگری بنویسید."
            continue
        try:
            plan["rc"].append(services.NewReceivableLine(name, phone, parse_amount(amount, allow_zero=False)))
        except ValueError as e:
            errors[f"rc_{i}"] = f"وجه مانده، ردیف {n}: {e}"
    rp_names = post.getlist("rp_name")          # T-040: name of a customer with no earlier «وجه مانده» (optional)
    for i, head, col, amount in _posted_lines(post, "rp", ("receivable",)):
        rid = head["receivable"].strip()
        if col is None or _is_zero(amount):
            continue
        n = jalali.to_fa_digits(i + 1)
        plan = plans.get(col)
        if plan is None:
            errors[f"rp_{i}"] = f"پرداختی وجه مانده، ردیف {n}: این ستون خودکار است؛ مبلغ را در ستون دیگری بنویسید."
            continue
        # T-040 (owner, D-050): no earlier «وجه مانده» chosen = still saved (a warning only); the service makes the
        # matching «طلب قبلی». A chosen debt that is already settled is accepted too (over-payment warning).
        name = rp_names[i].strip() if i < len(rp_names) else ""
        try:
            plan["rp"].append(services.PaymentLine(int(rid) if rid.isdigit() else None,
                                                   parse_amount(amount, allow_zero=False), name))
        except ValueError as e:
            errors[f"rp_{i}"] = f"پرداختی وجه مانده، ردیف {n}: {e}"
    for plan in plans.values():
        merged = {}
        for p in plan["rp"]:
            if p.receivable_id is not None:
                merged[p.receivable_id] = merged.get(p.receivable_id, 0) + p.amount
        plan["rp"] = [services.PaymentLine(k, v) for k, v in merged.items()] + \
                     [p for p in plan["rp"] if p.receivable_id is None]     # T-040: each new customer its own row
    full_live = FULL in grid.closings or (FULL in plans and plans[FULL]["typed"])
    live = {col for col in COLS if col in grid.closings or (col in plans and plans[col]["typed"])}
    # T-037 (owner): ناهار + شام = جمع — any two are entered, the third is calculated. A legacy day that already has all
    # three reports (T-024: the shift reports covered by «کل شیفت») stays editable (finance-reviewer W1).
    # T-038 (owner, D-048): all three typed AND ناهار + شام = جمع (every field and «پوز X» row) = accepted; the matching
    # shift column is then not stored (it equals جمع − the other shift, T-024 derived), so nothing is counted twice.
    if len(live) == 3 and not set(COLS) <= set(grid.closings):
        drop, message = _three_columns_match(plans, {f.code: f.label for f in active_manual})
        if drop is not None:
            del plans[drop]
        else:
            errors["__three"] = message
    for col, plan in plans.items():
        if (plan["rc"] or plan["rp"]) and col in SPLIT and full_live:
            errors["__covered"] = ("وقتی ستون «جمع» ثبت شده، ستون‌های ناهار و شام داخل آن حساب می‌شوند؛ وجه مانده / "
                                   "پرداختی را در ستون «جمع» ثبت کنید تا یک بار شمرده شود.")
    for plan in plans.values():
        if (plan["rc"] or plan["rp"]) and plan["closing"] is None and not plan["typed"]:
            errors["__lines"] = ("وجه مانده / پرداختی فقط در ستونی ثبت می‌شود که گزارش آن ثبت شده یا مبالغش "
                                 "در همین فرم وارد شده است.")
    if errors:
        return errors

    saved = 0
    try:
        with transaction.atomic():
            for col in COLS:
                plan = plans.get(col)
                if plan is None:
                    continue
                closing = plan["closing"]
                if closing is None and not plan["typed"] and not plan["rc"] and not plan["rp"]:
                    continue                      # nothing typed in an empty column: no report
                lines = _person_lines(closing, plan["persons"], grid.both)
                if closing is not None and not plan["rc"] and not plan["rp"] and lines is None \
                        and _same_manual(closing, plan["manual"]) and not closing.auto_created:
                    continue                      # unchanged report: no new version, no audit noise
                # (T-029a: an auto-created report saved here as it is = confirmed by the branch, no longer «ناقص»)
                if lines is None:
                    lines = _keep_lines(closing)
                services.save_closing(request, location=loc, closing=closing, business_date=day, shift=col,
                                      manual_values=plan["manual"], new_receivables=plan["rc"],
                                      payments=plan["rp"], note=closing.note if closing else "",
                                      person_lines=lines)
                saved += 1
    except services.BusinessError as e:
        return {"__all__": str(e)}
    return {"__saved__": saved}


def _three_columns_match(plans, labels):
    """T-038 (owner, D-048): (shift column to leave unstored, None) when ناهار, شام and جمع are all in this form, the
    shift to drop has no saved report and no «وجه مانده» rows, and ناهار + شام = جمع for every manual field and every
    «پوز X» row; else (None, the Persian error)."""
    def mismatch(where=""):
        return None, ("ناهار + شام با جمع برابر نیست" + (f" (در «{where}»)" if where else "")
                      + "؛ یا اعداد را اصلاح کنید یا فقط دو ستون را وارد کنید تا ستون سوم خودکار حساب شود.")
    first, second = SPLIT
    if not all(c in plans for c in COLS):
        return mismatch()
    p1, p2, pf = plans[first], plans[second], plans[FULL]
    for code in set(p1["manual"]) | set(p2["manual"]) | set(pf["manual"]):
        if p1["manual"].get(code, 0) + p2["manual"].get(code, 0) != pf["manual"].get(code, 0):
            return mismatch(labels.get(code, ""))
    for key in set(p1["persons"]) | set(p2["persons"]) | set(pf["persons"]):
        if p1["persons"].get(key, 0) + p2["persons"].get(key, 0) != pf["persons"].get(key, 0):
            return mismatch("پوز X")
    for col in (second, first):              # leave the shift that has no saved report (dinner first)
        if plans[col]["closing"] is None and not plans[col]["rc"] and not plans[col]["rp"]:
            return col, None
    return None, ("ناهار + شام با جمع برابر است، ولی ستون ناهار و شام هر دو گزارش ثبت‌شده یا وجه مانده دارند؛ یکی از "
                  "آن دو را خالی بگذارید تا خودکار از جمع حساب شود.")


def _is_zero(raw):
    try:
        return parse_amount(raw) == 0
    except ValueError:
        return False


def _same_manual(closing, manual):
    stored = {v.field.code: v.amount for v in closing.values.select_related("field")}
    return all(stored.get(code, 0) == amount for code, amount in manual.items())


def _target_of(line):
    return "central" if line.account_id and line.account.is_central else "branch"


def _keep_lines(closing):
    if closing is None:
        return []
    return [services.PersonLine(l.person_id, l.amount, _target_of(l)) for l in services.current_person_lines(closing)]


def _person_lines(closing, posted, both):
    """None when the «پوز X» amounts are unchanged; otherwise the complete new list of «اشخاص» rows. A row whose
    amount did not change keeps its original rows (and accounts); a changed row becomes one row."""
    current = {}
    by_key = {}
    if closing is not None:
        for l in services.current_person_lines(closing):
            k = _line_key(l, both)
            current[k] = current.get(k, 0) + l.amount
            by_key.setdefault(k, []).append(l)
    if current == posted:
        return None
    out = []
    for k, amount in posted.items():
        if current.get(k) == amount:
            out += [services.PersonLine(l.person_id, l.amount, _target_of(l)) for l in by_key[k]]
        else:
            out.append(services.PersonLine(k[0], amount, k[1]))
    return out



# ------------------------------------------------------------------ T-028: entries, totals per day, final mark, log

def day_entries(loc, day):
    """The day's single entries behind «وجه مانده» and «پرداختی وجه مانده» (each its own row with a link to edit /
    void it): ([receivable], [payment]) of the day's live reports, with the column they belong to."""
    from .models import Receivable, ReceivablePayment
    closings = _day_closings(loc, day)
    ids = [c.pk for c in closings.values()]
    rc = list(Receivable.objects.filter(closing_id__in=ids, is_void=False).select_related("closing").order_by("id"))
    rp = list(ReceivablePayment.objects.filter(closing_id__in=ids, is_void=False)
              .select_related("closing", "receivable").order_by("id"))
    for x in rc + rp:
        x.col_label = COL_LABELS[x.closing.shift]
    return rc, rp


@dataclass
class DayTotal:
    day: date
    register: int | None = None        # «کل صندوق» of the «جمع» column
    over_short: int | None = None      # «کسر و اضافه» of the «جمع» column
    has_report: bool = False
    complete: bool = False             # False = only one shift entered: the figure is not the whole day
    slips: int = 0                     # T-054: «کل فیش» (Sepidz receipt) of the same columns; 0 = not entered
    # T-107c (owner, D-128): «کل فیش» of the whole day read live from the counted sales file when nobody typed one
    typed_slips: int = 0               # what people typed in the same columns (the only proof of a file's date)
    typed: bool = False                # «کل فیش» is typed for the whole day («کل شیفت», or both shifts): the file is not used
    one_shift: int = 0                 # T-107d (D-129): the only shift with a typed «کل فیش» (0: none, or the whole day)
    file_total: int | None = None      # total of the day's sales file (None: no such file, or a day before the update)
    from_file: bool = False            # `slips` and `over_short` above use the file's total
    sales: int | None = None           # T-084: «فروش» = «کل صندوق بعد از مرجوعی» (the same figure as day_summary.sales)


    @property
    def file_open(self):
        """A file total exists and «کل فیش» is not typed for the whole day: a shift without a typed «کل فیش» has no «کل
        فیش» and no «کسر و اضافه» of its own."""
        return self.file_total is not None and not self.typed

    @property
    def slips_unknown(self):
        """«کل فیش» was typed on both shifts that stand inside «کل شیفت» (so the file is not used) and «کل شیفت» has none:
        the day has no «کسر و اضافه» — never a surplus as large as the whole sales."""
        return self.file_total is not None and self.typed and not self.typed_slips

    @property
    def slips_diff(self):
        """T-107d (owner, D-129): typed «کل فیش» of the whole day − total of the file. They must be equal: anything but 0
        is a mistake (typing, an incomplete file, another night's file). None = nothing to compare."""
        return self.slips - self.file_total if self.typed and self.slips and self.file_total is not None else None

    def keeps_typed(self, col):
        """A shift column that shows what was typed on it, whatever the file says."""
        return col == self.one_shift or (self.slips_unknown and col != FULL)


def _use_file_slips(t, overridden):
    """T-107c (owner, D-128) — THE ONE rule of «کل فیش» from the sales file. `overridden` = for each column that
    makes the day («جمع», or ناهار + شام): did the owner write its «کسر و اضافه» by hand (T-024)?
    * only when «کل فیش» is not typed for the whole day («کل شیفت», or both shifts): that typed figure always wins
    * T-107d (owner, D-129): typed for ONE shift only → the day's figure is the file's, not that one shift's. Until the
      whole day is entered such a day stays that shift's own, marked incomplete, as before
    * only for the WHOLE day (complete report): the file has no lunch / dinner split and none is invented
    * کسر و اضافه = کل صندوق − total of the file, once: identical to typing the same figure by hand
    * an owner's «کسر و اضافه» stays; when it covers only one of the two shifts the day cannot be worked out"""
    if t.slips_unknown and not all(overridden):
        t.over_short = None
    if not t.file_open:
        return
    if t.one_shift and not t.complete and t.typed_slips and len(overridden) == 1:
        return
    if all(overridden):
        t.from_file, t.slips = t.complete, t.file_total if t.complete else 0
        return
    if t.complete and not any(overridden) and t.over_short is not None:
        t.from_file, t.slips, t.over_short = True, t.file_total, t.over_short + t.typed_slips - t.file_total
    else:
        t.over_short = None                  # «داده ثبت نشده», never a surplus as large as the whole sales


class _WindowRead:
    """The records behind the CashWindows of one page. `spans` = [(branch, first day, last day)]; the reports are kept per
    branch and only inside its own days, everything else by the report's id."""

    def __init__(self, spans):
        from collections import defaultdict
        from django.db.models import Sum
        from apps.salesfiles.services import nights_totals        # local import: salesfiles imports branch
        from .models import (CashClosingPersonLine, CashClosingValue, CashFieldDef, ClosingOverride, Receivable,
                             ReceivablePayment)
        span = {loc.pk: (first, last) for loc, first, last in spans}
        low, high = min(f for f, _ in span.values()), max(t for _, t in span.values())
        rng = {"closing__location__in": span, "closing__business_date__gte": low,
               "closing__business_date__lte": high, "closing__is_void": False}
        self.days = {pk: defaultdict(dict) for pk in span}
        for c in CashClosing.objects.filter(location__in=span, business_date__gte=low, business_date__lte=high,
                                            is_void=False):
            first, last = span[c.location_id]
            if first <= c.business_date <= last:
                self.days[c.location_id][c.business_date][c.shift] = c
        self.active, self.values, self.ov = defaultdict(list), defaultdict(list), defaultdict(dict)
        for f in CashFieldDef.objects.filter(location__in=span, is_active=True):          # = services.closing_fields
            self.active[f.location_id].append(f)
        for v in CashClosingValue.objects.filter(**rng).select_related("field"):
            self.values[v.closing_id].append(v)
        for o in ClosingOverride.objects.filter(superseded_at__isnull=True, **rng).select_related("field"):
            self.ov[o.closing_id][o.field.code] = o       # same pick as current_overrides (dict over the default order)

        def sums(qs):
            return dict(qs.filter(**rng).order_by().values("closing_id").annotate(s=Sum("amount"))
                        .values_list("closing_id", "s"))
        self.created = sums(Receivable.objects.filter(is_void=False))
        self.paid = sums(ReceivablePayment.objects.filter(is_void=False))
        self.persons = sums(CashClosingPersonLine.objects.filter(superseded_at__isnull=True))
        self.files = nights_totals(spans)                 # T-107c: {day: total of the counted night file} per branch


def cash_windows(spans) -> dict:
    """T-109: {branch id: CashWindow} for [(branch, first day, last day)], read together."""
    spans = list(spans)
    read = _WindowRead(spans) if spans else None
    return {loc.pk: CashWindow(loc, first, last, read) for loc, first, last in spans}


class CashWindow:
    """T-071 (owner, speed): the live cash reports of one branch for the days first..last, read ONCE (reports, active
    fields, values, receivable / payment / «اشخاص» sums, owner overrides: 7 queries for the whole window instead of
    ≈ 7 per report per day). Figures come from the SAME formula (services.figures_from), so they cannot differ from
    closing_figures. Nothing is stored: built fresh for each page, so it always shows the current records.
    T-109: the windows of several branches are read together (cash_windows): the same queries for one or for all."""

    def __init__(self, loc, first, last, _read=None):
        r = _read or _WindowRead([(loc, first, last)])
        self.first, self.last = first, last
        self._days, self._active, self._files = r.days[loc.pk], r.active.get(loc.pk, []), r.files.get(loc.pk, {})
        self._values, self._ov, self._figs = r.values, r.ov, {}               # by report id
        self._created, self._paid, self._persons = r.created, r.paid, r.persons

    def file_total(self, day):
        return self._files.get(day)

    def overrides(self, c):
        """= services.current_overrides(c)."""
        return self._ov.get(c.pk, {})

    def covers(self, day, last=None):
        """True when `day` (or every day day..last) is inside the window."""
        return self.first <= day and (last or day) <= self.last

    def closings(self, day):
        """= _day_closings(loc, day)."""
        return dict(self._days.get(day, {}))

    def fields_for(self, c):
        """= services.closing_fields_for(c)."""
        return services.closing_fields_for(c, active=self._active, values=self._values.get(c.pk, []))

    def figures(self, c):
        """= services.closing_figures(c)."""
        if c.pk not in self._figs:
            self._figs[c.pk] = services.figures_from(self.fields_for(c), self._values.get(c.pk, []),
                                                     self._created.get(c.pk) or 0, self._paid.get(c.pk) or 0,
                                                     self._persons.get(c.pk) or 0, self._ov.get(c.pk, {}))
        return self._figs[c.pk]


STRIP_DAYS = 31        # the month strip starts on the 1st of the Jalali month: at most 30 days before the shown day


def page_window(loc, day, upto=None, past=45):
    """T-071: ONE CashWindow for a page that shows `day` (month strip: from the 1st of the month) and, on the cash
    report, the past-days list ending at `upto` (`past` days)."""
    first, last = day - timedelta(days=STRIP_DAYS), day
    if upto is not None:
        first, last = min(first, upto - timedelta(days=past - 1)), max(last, upto)
    return CashWindow(loc, first, last)


def _day_parts(closings):
    """The reports a day is summed from: «کل شیفت» when entered (the shifts are inside it, T-024), else the shifts."""
    return [closings[FULL]] if FULL in closings else [closings[s] for s in SPLIT if s in closings]


def day_complete(closings) -> bool:
    """THE ONE rule of a complete day ({shift: live report}): «کل شیفت» or both shifts, none of them auto-created by a
    POS payment to central (T-029a)."""
    parts = _day_parts(closings)
    return (FULL in closings or len(parts) == 2) and not any(c.auto_created for c in parts)


def day_total(loc, day, window: CashWindow | None = None) -> DayTotal:
    """«جمع» column of one day, the same way the grid shows it: «کل شیفت» when entered (the shifts are inside it,
    T-024), else شیفت اول + شیفت دوم; with one shift only, that shift's figure marked incomplete (never as whole).
    T-071: `window` = the days already read once (past-days list, month strip); same figures."""
    if window is not None and not window.covers(day):
        window = None
    closings = window.closings(day) if window is not None else _day_closings(loc, day)
    t = DayTotal(day=day, has_report=bool(closings))
    if window is not None:
        t.file_total = window.file_total(day)
    else:
        from apps.salesfiles.services import night_totals        # local import: salesfiles imports branch
        t.file_total = night_totals(loc, day, day).get(day)
    if not closings:
        return t
    parts, t.complete = _day_parts(closings), day_complete(closings)
    if window is not None:
        full = [window.figures(c) for c in parts]
        fields_for = window.fields_for
    else:
        full = [services.closing_figures(c) for c in parts]
        fields_for = services.closing_fields_for
    figs = [f[1] for f in full]
    t.slips = sum(a.get(f.code) or 0 for c, (a, _) in zip(parts, full)            # T-054
                  for f in fields_for(c) if f.role == R.TOTAL_SLIPS)
    for key, attr in (("total_register", "register"), ("over_short", "over_short"), ("sales", "sales")):
        vals = [f.get(key) for f in figs]
        setattr(t, attr, None if any(v is None for v in vals) else sum(vals))
    t.typed_slips, t.typed = t.slips, bool(t.slips)
    if t.file_total is not None:                                                 # T-107c (D-128)
        figures = window.figures if window is not None else services.closing_figures
        others = [c for c in closings.values() if c not in parts]               # a shift inside «کل شیفت»
        on = {c.shift for c, a in [(c, a) for c, (a, _) in zip(parts, full)] + [(c, figures(c)[0]) for c in others]
              if any(a.get(f.code) for f in fields_for(c) if f.role == R.TOTAL_SLIPS)}
        t.typed = FULL in on or on >= set(SPLIT)                                 # T-107d (D-129)
        t.one_shift = on.pop() if len(on) == 1 and not t.typed else 0
        overrides = window.overrides if window is not None else services.current_overrides
        _use_file_slips(t, [any(f.role == R.OVER_SHORT and f.code in overrides(c) for f in fields_for(c)) for c in parts])
    return t


def closing_view(closing, calculated_only=False):
    """T-107c: the figures of ONE report as the pages show them = services.closing_figures (what is recorded) with
    «کل فیش» of the day's sales file where it is used: on «کل شیفت» the file's figure; on a shift «کل فیش» and «کسر و
    اضافه» are not known (None), the file has no split. Display only: a record or a form never takes these figures."""
    amounts, totals = services.closing_figures(closing, calculated_only=calculated_only)
    if closing.is_void:
        return amounts, totals
    t = day_total(closing.location, closing.business_date)
    if (t.file_open or t.slips_unknown) and not t.keeps_typed(closing.shift):
        fields = services.closing_fields_for(closing)
        ov = {} if calculated_only else services.current_overrides(closing)
        _file_figures(amounts, fields, closing.shift, t, ov)
        over = next((f.code for f in fields if f.role == R.OVER_SHORT), None)
        totals = {**totals, "over_short": amounts.get(over)}
    return amounts, totals


def file_slips_for_form(loc, day, closing=None):
    """T-107c: the total of the day's sales file for the live figures of the old one-shift form, or None when there is no
    such file or the other reports of the day already hold a «کل فیش» for the whole day (the form knows its own)."""
    if day is None:
        return None
    t = day_total(loc, day)
    if t.file_total is None or not t.typed:
        return t.file_total
    own = closing is not None and any(services.closing_figures(closing)[0].get(f.code)
                                      for f in services.closing_fields_for(closing) if f.role == R.TOTAL_SLIPS)
    return t.file_total if own else None


def _file_figures(amounts, fields, shift, t, overridden=()):
    """Puts the day's file figure into the figures of ONE column (see closing_view)."""
    whole = shift == FULL and t.from_file
    register = next((amounts.get(f.code) for f in fields if f.role == R.TOTAL_REGISTER), None)
    for f in fields:
        if f.role == R.TOTAL_SLIPS:
            amounts[f.code] = t.file_total if whole else None
        elif f.role == R.OVER_SHORT and f.code not in overridden:
            amounts[f.code] = register - t.file_total if whole and register is not None else None


def take_file_slips(request, loc, day, seen):
    """T-107d (owner, D-129): the button «عدد فایل را بگذار» — «کل فیش» of the day becomes the total of the sales file,
    only by this tap. `seen` = the file's total the person saw. On «کل شیفت» the figure is written there; typed on the two
    shifts it is taken off both (the file has no split), so the day reads the file. Through save_closing: edit window,
    audit with the figures before. Returns the total."""
    with transaction.atomic():
        lock_location(loc)
        t = day_total(loc, day)
        if not t.slips_diff:
            raise services.BusinessError("«کل فیش» و فایل فروش این روز دیگر اختلافی ندارند؛ چیزی عوض نشد.")
        if seen != t.file_total:
            raise services.BusinessError("فایل فروش این روز همین حالا عوض شده است؛ عدد تازه را ببینید و دوباره بزنید.")
        fields = [f for f in services.closing_fields(loc) if f.kind == K.MANUAL]
        for c in _day_parts(_day_closings(loc, day)):
            stored = {v.field.code: v.amount for v in c.values.select_related("field")}
            if any(f.code not in stored for f in fields):
                raise services.BusinessError("گزارش این روز ناقص است؛ «کل فیش» را در همین صفحه خودتان بنویسید و ذخیره کنید.")
            manual = {f.code: stored[f.code] if f.role != R.TOTAL_SLIPS else 0 for f in fields}
            if c.shift == FULL:
                manual[next(f.code for f in fields if f.role == R.TOTAL_SLIPS)] = t.file_total
            services.save_closing(request, location=loc, closing=c, business_date=day, shift=c.shift, manual_values=manual,
                                  new_receivables=[], payments=[], note=c.note, person_lines=_keep_lines(c))
        return t.file_total


def past_days(loc, end, n=45, window=None):
    """The scroll list under the box: `n` days ending at `end` (newest first), each with its «جمع» figures.
    T-071: the `n` days are read once (CashWindow; `window` = one already read for the page when it covers them)."""
    first = end - timedelta(days=n - 1)
    w = window if window is not None and window.covers(first, end) else CashWindow(loc, first, end)
    return [day_total(loc, end - timedelta(days=i), w) for i in range(n)]


CashDay = services.CashDay        # the audit-log object of one branch day (T-066: shared with the day tools)


def final_mark(loc, day):
    """The latest «ثبت نهایی» of the day (AuditLog) or None, and whether a report changed after it."""
    from apps.core.models import AuditLog
    mark = (AuditLog.objects.filter(location=loc, action="cash.final", object_type="CashDay",
                                    object_id=day.isoformat()).select_related("actor").first())
    if mark is None:
        return None, False
    ids = [str(pk) for pk in CashClosing.objects.filter(location=loc, business_date=day).values_list("pk", flat=True)]
    later = AuditLog.objects.filter(location=loc, object_type="CashClosing", object_id__in=ids,
                                    created_at__gt=mark.created_at).exists()
    return mark, later


def mark_final(request, loc, day):
    """«ثبت نهایی»: display only — an audit row with the day's «جمع» figures. Nothing is locked: every row stays
    editable by the manager and the owner (owner, T-028)."""
    t = day_total(loc, day)
    return audit.log(request, "cash.final", obj=CashDay(day), location=loc,
                     after={"date": day.isoformat(), "total_register": t.register, "over_short": t.over_short,
                            "complete": t.complete},
                     summary=f"ثبت نهایی گزارش صندوق {jalali.format_date(day)} (فقط نمایشی، قفل نمی‌کند)")


def edit_log(loc, day):
    """Who / when / what for the day's cash report: every audit row of the day's reports (also soft-deleted ones),
    their «وجه مانده» and payments, the owner's values and «ثبت نهایی». Newest first. «what» = changed rows."""
    from apps.core.models import AuditLog
    from django.db.models import Q
    from .models import CharcoalUsage, Receivable, ReceivablePayment
    closings = list(CashClosing.objects.filter(location=loc, business_date=day))
    ids = [c.pk for c in closings]
    rc_ids = [str(pk) for pk in Receivable.objects.filter(closing_id__in=ids).values_list("pk", flat=True)]
    rp_ids = [str(pk) for pk in ReceivablePayment.objects.filter(closing_id__in=ids).values_list("pk", flat=True)]
    q = (Q(object_type="CashClosing", object_id__in=[str(i) for i in ids]) |
         Q(object_type="Receivable", object_id__in=rc_ids) | Q(object_type="ReceivablePayment", object_id__in=rp_ids) |
         Q(object_type="CashDay", object_id=day.isoformat()) |
         Q(object_type="CharcoalUsage", object_id__in=[str(pk) for pk in CharcoalUsage.objects.filter(       # T-068
             location=loc, business_date=day).values_list("pk", flat=True)]))
    labels = {f.code: f.label for f in CashFieldDef.objects.filter(location=loc)}
    shift_of = {str(c.pk): COL_LABELS[c.shift] for c in closings}
    out = []
    for h in AuditLog.objects.filter(q, location=loc).select_related("actor").order_by("-created_at", "-id")[:200]:
        h.col_label = shift_of.get(h.object_id, "") if h.object_type == "CashClosing" else ""
        h.changes = _changes(h, labels)
        out.append(h)
    return out


def _person_totals(snap):
    out = {}
    for l in (snap or {}).get("person_lines") or []:
        out[l.get("person")] = out.get(l.get("person"), 0) + (l.get("amount") or 0)
    return out


def _changes(h, labels):
    """[(row label, before, after)] of one audit row; amounts as rial integers (None = empty)."""
    b, a = h.before or {}, h.after or {}
    if h.action in ("closing.override", "closing.override_clear"):
        return [(labels.get(a.get("field") or b.get("field"), ""), b.get("value"), a.get("value"))]
    if not h.action.startswith("closing.") or "amounts" not in a:
        return []
    ba, aa = b.get("amounts") or {}, a.get("amounts") or {}
    rows = [(labels.get(k, k), ba.get(k), aa.get(k)) for k in sorted(set(ba) | set(aa), key=lambda k: list(labels).index(k) if k in labels else 999)
            if ba.get(k) != aa.get(k)]
    bp, ap = _person_totals(b), _person_totals(a)
    rows += [(f"پوز {p}", bp.get(p), ap.get(p)) for p in sorted(set(bp) | set(ap)) if bp.get(p) != ap.get(p)]
    return rows
