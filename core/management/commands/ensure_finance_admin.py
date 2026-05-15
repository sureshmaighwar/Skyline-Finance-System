from __future__ import annotations

from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import User, UsersProfile, UserType


@dataclass
class ProfileDefaults:
    phone: str
    avatar: str = ""
    currency_preference: str = "EGP"
    language: str = "en"
    bio: str = ""
    timezone_name: str = "UTC"


class Command(BaseCommand):
    help = "Create or update a finance-system super-admin account backed by users + users_profile."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--email", required=True)
        parser.add_argument("--password", required=True)
        parser.add_argument("--first-name", default="Finance")
        parser.add_argument("--last-name", default="Admin")
        parser.add_argument("--mobile", default="+200000000000")

    def handle(self, *args, **options) -> None:
        email = str(options["email"]).strip().lower()
        password = str(options["password"])
        first_name = str(options["first_name"]).strip()[:100] or "Finance"
        last_name = str(options["last_name"]).strip()[:100] or "Admin"
        mobile = str(options["mobile"]).strip()[:20] or "+200000000000"

        if not email:
            raise CommandError("Email is required.")
        if not password:
            raise CommandError("Password is required.")

        user_type = self._pick_admin_user_type()
        username = self._build_username(email)
        now = timezone.now()
        profile_defaults = ProfileDefaults(phone=mobile)

        with transaction.atomic():
            user = User.objects.filter(email__iexact=email).first()
            created = user is None

            if created:
                user = User(
                    email=email,
                    firstname=first_name,
                    lastname=last_name,
                    middlename=None,
                    nationality=None,
                    preferred_language="en",
                    mobile=mobile,
                    username=username,
                    is_active=True,
                    is_verified=True,
                    auth_provider="email",
                    product_announcement_opt_in=False,
                    user_type=user_type,
                )
                user.last_login = now
            else:
                user.firstname = first_name
                user.lastname = last_name
                user.mobile = mobile
                user.is_active = True
                user.is_verified = True
                user.auth_provider = "email"
                user.preferred_language = user.preferred_language or "en"
                user.product_announcement_opt_in = bool(user.product_announcement_opt_in)
                user.user_type = user_type or user.user_type
                if not user.username:
                    user.username = username

            user.set_password(password)
            user.save()

            profile, profile_created = UsersProfile.objects.get_or_create(
                user=user,
                defaults={
                    "phone": profile_defaults.phone,
                    "avatar": profile_defaults.avatar,
                    "currency_preference": profile_defaults.currency_preference,
                    "language": profile_defaults.language,
                    "bio": profile_defaults.bio,
                    "timezone": profile_defaults.timezone_name,
                    "created_at": now,
                    "updated_at": now,
                    "role": "admin",
                },
            )
            if not profile_created:
                profile.phone = mobile
                profile.currency_preference = profile.currency_preference or "EGP"
                profile.language = profile.language or "en"
                profile.timezone = profile.timezone or "UTC"
                profile.role = "admin"
                profile.updated_at = now
                profile.save(update_fields=["phone", "currency_preference", "language", "timezone", "role", "updated_at"])

        user_type_label = user_type.type if user_type is not None else "None"
        verb = "created" if created else "updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"Finance admin {verb}: id={user.id}, email={user.email}, role=admin, user_type={user_type_label}"
            )
        )

    def _pick_admin_user_type(self) -> UserType | None:
        preferred_exact = ["Super Admin", "Admin", "Administrator", "SuperAdmin"]
        for label in preferred_exact:
            match = UserType.objects.filter(type__iexact=label).order_by("id").first()
            if match is not None:
                return match

        contains_admin = UserType.objects.filter(type__icontains="admin").order_by("id").first()
        if contains_admin is not None:
            return contains_admin

        return UserType.objects.order_by("id").first()

    def _build_username(self, email: str) -> str:
        base = email.split("@", 1)[0][:150] or "finance.admin"
        if not User.objects.filter(username=base).exclude(email__iexact=email).exists():
            return base

        counter = 2
        while True:
            candidate = f"{base[:145]}{counter}"
            if not User.objects.filter(username=candidate).exclude(email__iexact=email).exists():
                return candidate
            counter += 1
