from django import template
from django.utils.html import format_html

from apps.salesfiles.analysis import fmt_qty

register = template.Library()


@register.simple_tag
def bar(css, width):
    """One horizontal bar (percent), starting on the right. SVG, because the page allows no inline style."""
    return format_html('<svg class="sf-bar" viewBox="0 0 100 4" preserveAspectRatio="none" focusable="false">'
                       '<rect class="chart__bar--{}" x="{}" y="0" width="{}" height="4"/></svg>', css, 100 - width, width)


@register.filter
def qty(value):
    """A quantity in Persian digits: whole numbers without decimals, otherwise up to two decimals."""
    return "" if value is None else format_html('<span class="num" dir="ltr">{}</span>', fmt_qty(value))


@register.filter
def under(row, head):
    """T-110 part D: the cells of a row with their column titles (a phone shows them as lines)."""
    return list(zip(head, row))
