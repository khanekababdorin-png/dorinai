"""T-083 (owner, 1405/10/03): ONE shared place that makes the tests independent of the hour they run at.

The home / dashboard shows yesterday before 15:00 Tehran time (T-084, `apps.home.services.report_day`). Many tests open
the home without a date and expect today's figures, so they failed at night. During tests ONLY, the switch hour is 0
(= the home always shows today). The tests of the 15:00 rule itself switch the real hour back on with
`real_report_hour()` (before / after 15:00 and just after midnight). The app itself is not changed.
Used by `manage.py test` (settings.TEST_RUNNER), also in every `--parallel` worker."""
import traceback
from contextlib import contextmanager
from unittest import mock

from django.test.runner import DiscoverRunner, ParallelTestSuite, RemoteTestResult, RemoteTestRunner

_real = {}                   # the app's own REPORT_HOUR, kept before the tests change it


FAST_HASH = "django.contrib.auth.hashers.MD5PasswordHasher"


def real_hour():
    from apps.home import services
    return _real.get("hour", services.REPORT_HOUR)


def any_hour_setup(*args):
    import django
    django.setup()                                   # a --parallel worker calls this hook BEFORE django.setup()
    from apps.home import services
    _real.setdefault("hour", services.REPORT_HOUR)
    services.REPORT_HOUR = 0
    # T-107d: invented test users get a fast password hash (most of a test's time was the real one). Tests ONLY: the
    # app's own PASSWORD_HASHERS (dorin/settings.py) is not changed, and it still reads a real hash here.
    from django.conf import settings
    if FAST_HASH not in settings.PASSWORD_HASHERS:
        settings.PASSWORD_HASHERS = [FAST_HASH, *settings.PASSWORD_HASHERS]


@contextmanager
def real_report_hour():
    """The real 15:00 rule inside the block (for the tests of the rule itself)."""
    from apps.home import services
    with mock.patch.object(services, "REPORT_HOUR", real_hour()):
        yield


class _Failed(AssertionError):
    pass


class _Broke(Exception):
    pass


class TextResult(RemoteTestResult):
    """T-107d: one failing test no longer stops a whole --parallel run («cannot pickle traceback»): a worker sends the
    failure as plain text, so every other test still runs and every failure is listed."""
    def _text(self, err):
        kind = _Failed if issubclass(err[0], AssertionError) else _Broke
        return kind, kind("\n" + "".join(traceback.format_exception(*err))[-6000:]), None

    def addError(self, test, err):
        super().addError(test, self._text(err))

    def addFailure(self, test, err):
        super().addFailure(test, self._text(err))

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, self._text(err) if err is not None else None)


class TextRunner(RemoteTestRunner):
    resultclass = TextResult


class AnyHourParallelSuite(ParallelTestSuite):
    runner_class = TextRunner
    process_setup = any_hour_setup                   # runs in each worker process


class DorinTestRunner(DiscoverRunner):
    parallel_test_suite = AnyHourParallelSuite

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        any_hour_setup()                             # the main process (no --parallel, or a single worker)
