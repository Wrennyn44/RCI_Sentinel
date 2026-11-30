import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Gumawa o mag-update ng admin gamit ang environment variables"

    def handle(self, *args, **options):
        User = get_user_model()
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")

        if not username or not password:
            self.stdout.write("Walang DJANGO_SUPERUSER_USERNAME o PASSWORD, skip.")
            return

        field = User.USERNAME_FIELD
        user, created = User.objects.get_or_create(**{field: username})

        if email and field != "email" and hasattr(user, "email"):
            user.email = email

        if hasattr(user, "role"):
            user.role = User.Role.ADMIN

        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()

        self.stdout.write(
            f"Admin '{username}' {'ginawa' if created else 'na-update'} "
            f"(role={getattr(user, 'role', None)})."
        )