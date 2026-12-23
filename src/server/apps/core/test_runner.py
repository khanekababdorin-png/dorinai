"""T-083 (owner, 1405/10/03): ONE shared place that makes the tests independent of the hour they run at.

The home / dashboard shows yesterday before 15:00 Tehran time (T-084, `apps.home.services.report_day`). Many tests open
the home without a date and expect today's figures, so they failed at night. During tests ONLY, the switch hour is 0
(= the home always shows today). The tests of the 15:00 rule itself switch the real hour back on with
`real_report_hour()` (before / after 15:00 and just after midnight). The app itself is not changed.
Used by `manage.py test` (settings.TEST_RUNNER), also in every `--parallel` worker."""
from contextlib import contextmanager
from unittest import mock

from django.test.runner import DiscoverRunner, ParallelTestSuite

_real = {}                   # the app's own REPORT_HOUR, kept before the tests change it


def real_hour():
    from apps.home import services
    return _real.get("hour", services.REPORT_HOUR)


def any_hour_setup(*args):
    import django
    django.setup()                                   # a --parallel worker calls this hook BEFORE django.setup()
    from apps.home import services
    _real.setdefault("hour", services.REPORT_HOUR)
    services.REPORT_HOUR = 0


@contextmanager
def real_report_hour():
    """The real 15:00 rule inside the block (for the tests of the rule itself)."""
    from apps.home import services
    with mock.patch.object(services, "REPORT_HOUR", real_hour()):
        yield


class AnyHourParallelSuite(ParallelTestSuite):
    process_setup = any_hour_setup                   # runs in each worker process


class DorinTestRunner(DiscoverRunner):
    parallel_test_suite = AnyHourParallelSuite

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        any_hour_setup()                             # the main process (no --parallel, or a single worker)
