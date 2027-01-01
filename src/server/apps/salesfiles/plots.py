"""T-110 part D (D-130): the drawings of «تحلیل فروش» — inline SVG numbers only, the look of home.charts (same viewBox, colours
of the branches, amounts axis in its own column, right to left). No calculation of a figure is done here."""
from dataclasses import dataclass, field

from apps.core import jalali
from apps.home.charts import CHAR, H, PAD_B, PAD_L, PAD_T, STAGGER, UNIT, W, _million, _nice, _nice_units


def fa(text):
    return jalali.to_fa_digits(str(text))


@dataclass
class Columns:
    """Vertical bars: one slot per night, one bar per series; `marks` = the thin comparison lines."""
    title: str
    unit: str = UNIT
    unit_x: float = 0
    w: int = W
    h: int = H
    plot_l: float = PAD_L
    plot_r: float = W
    axis_x: float = W
    base_y: int = H - PAD_B
    ticks: list = field(default_factory=list)
    xlabels: list = field(default_factory=list)
    bars: list = field(default_factory=list)
    marks: list = field(default_factory=list)


def columns(title, labels, series, *, money=True, unit=None, marks=None):
    """labels = [text]; series = [(css, name, [value or None])]; marks = the same shape or None. None = a gap, never zero."""
    values = [v for rows in (series, marks or []) for _, _, vs in rows for v in vs if v is not None]
    if not values:
        return None
    top = _nice(max(values)) if money else max(_nice_units(float(max(values))), 4)
    show = _million if money else (lambda v: fa(f"{round(v):,}").replace(",", "٬"))
    ch = Columns(title, unit=unit or (UNIT if money else "تعداد"))
    ch.unit_x = round(W - len(ch.unit) * CHAR * 0.8 / 2 - 2, 1)
    ticks = [show(top * k / 4) for k in range(5)]
    wide = max(max(len(t) for t in ticks) * CHAR + 12, 40)
    ch.plot_r, ch.axis_x = round(W - wide, 1), round(W - wide / 2, 1)
    y = lambda v: round(PAD_T + (H - PAD_B - PAD_T) * (1 - max(float(v), 0) / top), 1)
    ch.ticks = [(y(top * k / 4), t) for k, t in enumerate(ticks)]
    n, k = len(labels), len(series)
    span = (ch.plot_r - PAD_L) / n
    step = 1 if n <= 7 else 5
    shown = [t if i % step == 0 else "" for i, t in enumerate(labels)]
    low = any(len(t) * CHAR > span * step - 6 for t in shown)
    ch.h = H + (STAGGER if low else 0)
    gap = 2 if span > 24 else 0.4
    bw = min(32, span * 0.55) if k == 1 else min(20, (span * 0.86 - gap * (k - 1)) / k)
    for i in range(n):
        x = ch.plot_r - span * (i + 0.5)
        if shown[i]:
            ch.xlabels.append((round(x, 1), H - PAD_B + 24 + (STAGGER if low and (i // step) % 2 else 0), shown[i]))
        right = x + (k * bw + gap * (k - 1)) / 2
        for j, (css, name, vs) in enumerate(series):
            left = round(right - (j + 1) * bw - j * gap, 1)
            if vs[i] is not None:
                ch.bars.append((css, left, y(vs[i]), round(bw, 1), round(H - PAD_B - y(vs[i]), 1), f"{name}، {labels[i]}: {show(vs[i])} {ch.unit}"))
            if marks and marks[j][2][i] is not None:
                my = y(marks[j][2][i])
                ch.marks.append((round(left - 1, 1), round(left + bw + 1, 1), my))
    return ch


def stack(parts):
    """One stacked bar: [(css, value, name)] → [(css, x, width, name)] in percent, first part on the right."""
    whole, out, used = sum(max(v, 0) for _, v, _ in parts), [], 0.0
    for css, v, name in parts:
        if v > 0 and whole:
            w = 100 * float(v) / float(whole)
            out.append((css, round(100 - used - w, 2), round(w, 2), name))
            used += w
    return out


def ranges(rows):
    """[(css, low, average, high)] → positions in percent on ONE scale, from the right."""
    top = float(max([hi for _, _, _, hi in rows] or [0])) or 1.0
    at = lambda v: round(100 - 96 * float(v) / top, 2)
    return [{"css": css, "x": at(hi), "w": round(max(at(lo) - at(hi), 1), 2), "avg": at(avg)} for css, lo, avg, hi in rows]


CELLS = 16                       # squares in one line: each keeps a readable sign on a phone


def squares(states):
    """[(state, title)] of one branch, right to left, in lines of CELLS. State: in / none / wait."""
    size = 360 / CELLS
    sign = {"in": "✓", "none": "×", "wait": "؟"}
    out = [(s, round(360 - (i % CELLS + 1) * size + 1, 1), round(i // CELLS * size + 1, 1), round(size - 2, 1),
            round(360 - (i % CELLS + 0.5) * size, 1), round((i // CELLS + 0.5) * size, 1), sign[s], t) for i, (s, t) in enumerate(states)]
    return {"h": round(((len(states) - 1) // CELLS + 1) * size, 1), "cells": out}
