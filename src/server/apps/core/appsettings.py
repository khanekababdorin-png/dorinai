"""T-107a (D-126): the one read of `core.AppSetting`. Keys:
- SALARY_ROUNDING_SINCE: the moment rounding came into use (written once by migration core/0010). Salary months already
  settled by payments recorded before it keep their unrounded figure (personnel.services.settled_before_rounding).
- SOFT_SETTLE_LIMIT (T-107b, D-127): rial; the largest debt a branch manager may close with «تسویه نرم» (parties.soft).
- FILE_SLIPS_SINCE (T-107c, D-128): ISO date; the first day whose «کل فیش» may be read from the sales file (the day the
  update ran, written once by a data migration). Earlier days are never filled.
- accountant_check_start (T-110 part C, D-130): ISO date; the accountant's first check day (accountant.checks).
- SALES_SECTIONS_OFF / SALES_BIG_ORDER (T-110 part D, D-130): the sections of «تحلیل فروش» that are off (comma separated keys; a
  missing key = on) and the limit of a big order in rial (the module `report` of the sales files)."""
from .models import AppSetting

SALARY_ROUNDING_SINCE = "salary_rounding_since"
SOFT_SETTLE_LIMIT = "soft_settle_manager_limit"
FILE_SLIPS_SINCE = "file_slips_since"
SALES_SECTIONS_OFF = "sales_sections_off"
SALES_BIG_ORDER = "sales_big_order_limit"


def get(key, default=None):
    v = AppSetting.objects.filter(key=key).values_list("value", flat=True).first()
    return default if v is None else v
