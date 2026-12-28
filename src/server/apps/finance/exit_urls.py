"""T-100 (owner): «خروج کالا» and «سهم خروج‌ها» (rules: finance.goods, finance.shares)."""
from django.urls import path

from . import exit_views as views

app_name = "exits"
urlpatterns = [
    path("goods/", views.goods_page, name="goods"),
    path("goods/<int:pk>/void/", views.goods_void, name="goods_void"),
    path("shares/", views.shares_page, name="shares"),
    path("shares/<slug:code>/settings/", views.share_settings, name="share_settings"),
    path("shares/<slug:code>/preview/", views.share_preview, name="share_preview"),      # T-102: owner only
]
