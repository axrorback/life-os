import os

from django.core.management.base import BaseCommand

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Create the owner from OWNER_EMAIL / OWNER_PASSWORD if no user exists yet."

    def handle(self, *args, **options):
        if User.objects.exists():
            return
        email, password = os.environ.get("OWNER_EMAIL", ""), os.environ.get("OWNER_PASSWORD", "")
        if not (email and password):
            self.stderr.write("No user exists. Set OWNER_EMAIL and OWNER_PASSWORD, or run createsuperuser.")
            return
        User.objects.create_superuser(email, password)
        self.stdout.write("Owner account created.")
