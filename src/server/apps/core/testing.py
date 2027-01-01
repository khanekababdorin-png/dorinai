"""Test helpers shared by the apps (T-107d). Not used by the app itself."""
REAL_HASH = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]        # the app's own setting (the runner puts a fast one first)


def data_editor():
    """T-111: a schema editor for calling the function of a DATA migration again inside a test. Like the real one it can
    `execute` (the migrations end with SET CONSTRAINTS ALL IMMEDIATE on PostgreSQL), on the test's own connection."""
    from types import SimpleNamespace
    from django.db import connection

    def execute(sql, params=None):
        with connection.cursor() as c:
            c.execute(sql, params)
    return SimpleNamespace(connection=connection, execute=execute)


def window(response):
    """The sentences of the warning window in `response` (core.prewarn), or [] when the form was saved without one."""
    gate = getattr(response, "prewarn_gate", None)
    return [w.text for w in gate.warns] if gate is not None else []


def ask_then_confirm(client, url, data, **kw):
    """Post; the window must open; post again with «ثبت با همین مقدار». Returns (sentences, final response)."""
    first = client.post(url, data)
    said = window(first)
    assert said, f"no warning window: {first.status_code} {url}"
    return said, client.post(url, {**data, "warn_ok": first.prewarn_gate.token}, **kw)
