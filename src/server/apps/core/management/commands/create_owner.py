"""Create the single owner account. Run once on each installation:

    python manage.py create_owner

The password is typed interactively (never passed on the command line, never stored in plain text).
"""
import getpass

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Role, User
from apps.core import audit


class Command(BaseCommand):
    help = "ایجاد حساب مالک (فقط یک بار)"

    def add_arguments(self, parser):
        parser.add_argument("--username", default="owner")

    def handle(self, *args, username, **opts):
        if User.objects.filter(role=Role.OWNER).exists():
            raise CommandError("Owner account already exists. Change its password from the website.")
        if User.objects.filter(username__iexact=username).exists():
            raise CommandError("Username already taken.")
        user = User(username=username, role=Role.OWNER, display_name="مالک")
        while True:
            p1 = getpass.getpass("Password: ")
            p2 = getpass.getpass("Repeat password: ")
            if p1 != p2:
                self.stderr.write("Passwords do not match.")
                continue
            try:
                password_validation.validate_password(p1, user)
            except ValidationError as e:
                self.stderr.write(" ".join(e.messages))
                continue
            break
        user.set_password(p1)
        user.save()
        audit.log(None, "user.create", obj=user, actor=user, summary=f"حساب مالک {username} از خط فرمان ایجاد شد.")
        self.stdout.write(self.style.SUCCESS(f"Owner account '{username}' created."))
