from django.urls import path

from . import views as v

app_name = "warehouse"
urlpatterns = [
    path("", v.home, name="home"),
    path("places/", v.places, name="places"),
    path("items/", v.items, name="items"),                       # owner only
    path("items/<slug:key>/", v.item, name="item"),              # owner only
    path("compare/", v.compare, name="compare"),                 # owner only
    path("dishes/", v.dishes, name="dishes"),                    # owner only
    path("<slug:code>/", v.place, name="place"),
    path("<slug:code>/stock/", v.stock, name="stock"),
    path("<slug:code>/stock/<slug:key>/", v.stock_item, name="stock_item"),
    path("<slug:code>/count/", v.count, name="count"),
    path("<slug:code>/waste/", v.waste, name="waste"),
]
