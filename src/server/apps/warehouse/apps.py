from django.apps import AppConfig


class WarehouseConfig(AppConfig):
    name = "apps.warehouse"
    verbose_name = "انبار"

    def skewers(self):
        """T-110 part D: the counter of koobideh skewers for «تحلیل فروش» (numbers of skewers only; see skewers.py). The sales
        files import no other app, so they ask here."""
        from .skewers import Skewers
        return Skewers()
