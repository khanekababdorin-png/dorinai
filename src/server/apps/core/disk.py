"""T-093c item 14 (owner): the free space of the server, one small line on the owner's dashboard. Look only."""
import shutil
from pathlib import Path

from django.conf import settings

from . import jalali

GB = 1024 ** 3
LOW_BYTES = 5 * GB                    # low = less than 5 GB, or less than 10 % of the disk
LOW_SHARE = 0.10


def free_space():
    """{"text": «۴۲ گیگابایت», "low": bool} of the disk that holds the uploaded files; None when it cannot be read."""
    path = Path(settings.MEDIA_ROOT)
    while not path.exists() and path != path.parent:
        path = path.parent
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return None
    gb = u.free / GB
    number = f"{gb:.0f}" if gb >= 10 else f"{gb:.1f}".replace(".", "٫")
    return {"text": f"{jalali.to_fa_digits(number)} گیگابایت", "low": u.free < LOW_BYTES or u.free < u.total * LOW_SHARE}
