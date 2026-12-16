"""T-041: {% asset 'css/app.css' %} → static URL + ?v=<content hash> (apps/core/assets.py)."""
from django import template

from apps.core.assets import asset_url

register = template.Library()


@register.simple_tag
def asset(path):
    return asset_url(path)
