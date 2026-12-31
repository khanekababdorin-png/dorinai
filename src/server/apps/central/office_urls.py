from django.urls import path

from apps.parties import quick

from . import office_views as v

app_name = "office"
urlpatterns = [
    path("", v.home, name="home"),
    # T-075 (owner): central purchase invoices (before «<code>/» so «purchases» is never read as a branch code)
    path("purchases/", v.purchases, name="purchases"),
    path("more/", v.more, name="more"),
    path("purchases/amount/", v.purchase_amount, name="purchase_amount"),            # T-099: «فاکتور بدون کالا»
    path("purchases/return/", v.purchase_return, name="purchase_return"),            # T-099: «برگشت به تأمین‌کننده»                                              # T-099 (owner)
    path("purchases/party/quick/", quick.central_party, name="quick_party"),          # T-107b part 9 (owner only)
    path("purchases/return/price/", v.return_price, name="return_price"),            # T-107b part 7 (D-127)
    path("purchases/prices/", v.prices, name="purchase_prices"),                     # T-107b part 8
    path("purchases/<int:pk>/edit/", v.purchase_edit, name="purchase_edit"),
    path("purchases/<int:pk>/void/", v.purchase_void, name="purchase_void"),
    # T-107b (D-127): «تسویه کامل نرم» of a central counterparty — owner and partners only (never the central manager)
    path("purchases/party/<int:pk>/soft/", v.soft_settle, name="soft_settle"),
    path("purchases/soft/<int:pk>/void/", v.soft_void, name="soft_void"),
    # T-093a (owner): «ثبت خرید» — goods purchases (the form itself is on «purchases/»)
    path("purchases/goods/calc/", v.goods_calc, name="goods_calc"),
    path("purchases/goods/<int:pk>/edit/", v.goods_edit, name="goods_edit"),
    path("purchases/goods/<int:pk>/void/", v.goods_void, name="goods_void"),
    path("<slug:code>/", v.branch, name="branch"),
    path("<slug:code>/invoices/<int:pk>/edit/", v.invoice_edit, name="invoice_edit"),
    path("<slug:code>/invoices/<int:pk>/void/", v.invoice_void, name="invoice_void"),
    path("<slug:code>/invoices/<int:pk>/confirm/", v.invoice_confirm, name="invoice_confirm"),
    path("<slug:code>/invoices/<int:pk>/reject/", v.invoice_reject, name="invoice_reject"),
    path("<slug:code>/invoice-changes/<int:pk>/approve/", v.change_approve, name="change_approve"),  # T-066 (D-084)
    path("<slug:code>/invoice-changes/<int:pk>/reject/", v.change_reject, name="change_reject"),
]
