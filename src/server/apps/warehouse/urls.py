from django.urls import path

from . import quick, views as v

app_name = "warehouse"
urlpatterns = [
    path("", v.home, name="home"),
    path("places/", v.places, name="places"),
    path("all/", v.all_stock, name="all_stock"),                 # T-099: owner, partner, accountant
    path("diffs/", v.diffs, name="diffs"),                       # T-099: «کسری و اضافه»
    path("settings/", v.settings_page, name="settings"),         # T-099: owner only
    path("items/", v.items, name="items"),                       # owner only
    path("items/new/", v.item, name="item_new"),                 # owner only (T-092)
    path("items/<int:pk>/", v.item, name="item"),                # owner only (T-092: by id)
    path("items/changed/", v.changed, name="changed"),           # owner only (T-092)
    path("items/<int:pk>/yield/", v.item_yield, name="item_yield"),     # owner only (T-093a)
    path("items/pending/", v.pending, name="pending"),           # owner only (T-093a)
    path("items/complete/", v.complete, name="complete"),        # owner only (T-105): «نیاز به تکمیل», quick fill
    path("groups/", v.groups_page, name="groups"),               # owner only (T-093g)
    path("groups/<int:pk>/", v.group_page, name="group"),        # owner only (T-093g)
    path("switches/", v.switches, name="switches"),              # owner only (T-094)
    path("goods/", v.cm_items, name="cm_items"),                 # owner + central manager, pilot switch (T-094)
    path("compare/", v.compare, name="compare"),                 # owner only
    path("swaps/", v.swaps, name="swaps"),
    path("items/quick/", quick.endpoint, name="quick_item"),      # T-095: «+ تعریف جدید» (owner; central manager in pilot)                       # owner only (T-095: interchangeable items)
    path("dishes/", v.dishes, name="dishes"),                    # owner only
    path("dishes/new/", v.dish, name="dish_new"),                # owner only (T-094)
    path("dishes/koobideh/", v.koobideh, name="koobideh"),       # owner only (T-094, confidential)
    path("dishes/<str:dish_code>/", v.dish, name="dish"),             # owner only (T-094)
    path("<slug:code>/", v.place, name="place"),
    path("<slug:code>/stock/", v.stock, name="stock"),
    path("<slug:code>/stock/<slug:key>/", v.stock_item, name="stock_item"),
    path("<slug:code>/count/", v.count, name="count"),
    path("<slug:code>/waste/", v.waste, name="waste"),
    path("<slug:code>/waste/<int:pk>/", v.waste_edit, name="waste_edit"),     # T-093b: central (owner, central manager)
    path("<slug:code>/start/", v.start, name="start"),                       # T-093b: owner only, the whole place
    path("<slug:code>/start/<slug:key>/", v.start, name="start_item"),       # T-093b: owner only, one item
]
