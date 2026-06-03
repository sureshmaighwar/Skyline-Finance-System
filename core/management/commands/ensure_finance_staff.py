from __future__ import annotations

from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import User, UsersProfile, UserType


@dataclass(frozen=True)
class StaffSpec:
    role: str
    email: str
    first_name: str
    last_name: str
    mobile: str
    user_type_labels: tuple[str, ...]


STAFF_SPECS: tuple[StaffSpec, ...] = (
    StaffSpec("ceo", "ceo@skylinefinance.com", "CEO", "Executive", "+200000000001", ()),
    StaffSpec(
        "admin",
        "admin@skylinefinance.com",
        "System",
        "Admin",
        "+200000000002",
        ("Super Admin", "Admin", "Administrator"),
    ),
    StaffSpec(
        "accounting_head",
        "accounting.head@skylinefinance.com",
        "Accounting",
        "Head",
        "+200000000003",
        ("Manager", "Staff"),
    ),
    StaffSpec(
        "accounting_team",
        "accounting.team@skylinefinance.com",
        "Accounting",
        "Team",
        "+200000000004",
        ("Staff", "Manager"),
    ),
    StaffSpec(
        "receptionist",
        "receptionist@skylinefinance.com",
        "Front",
        "Desk",
        "+200000000005",
        ("Receptionist", "Staff"),
    ),
)


@dataclass
class ProfileDefaults:
    phone: str
    avatar: str = ""
    currency_preference: str = "EGP"
    language: str = "en"
    bio: str = ""
    timezone_name: str = "UTC"


class Command(BaseCommand):
    help = "Create or update finance staff accounts (CEO, admin, accounting_head, accounting_team, receptionist)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--password",
            required=True,
            help="Password applied to every staff account (min 10 chars; use a strong production secret).",
        )
        parser.add_argument(
            "--only",
            action="append",
            dest="only_roles",
            metavar="ROLE",
            help="Limit to role(s): ceo, admin, accounting_head, accounting_team, receptionist. Repeatable.",
        )

    def handle(self, *args, **options) -> None:
        password = str(options["password"])
        if len(password) < 10:
            raise CommandError("Password must be at least 10 characters.")

        only = {str(r).strip().lower() for r in (options.get("only_roles") or []) if str(r).strip()}
        specs = [s for s in STAFF_SPECS if not only or s.role in only]
        if not specs:
            raise CommandError(
                "No matching roles. Use --only with ceo, admin, accounting_head, accounting_team, receptionist."
            )

        fallback_user_type = UserType.objects.order_by("id").first()
        now = timezone.now()

        for spec in specs:
            user_type = self._pick_user_type(spec.user_type_labels) or fallback_user_type
            self._upsert_staff(spec=spec, password=password, user_type=user_type, now=now)

    def _pick_user_type(self, labels: tuple[str, ...]) -> UserType | None:
        for label in labels:
            match = UserType.objects.filter(type__iexact=label).order_by("id").first()
            if match is not None:
                return match
        return None

    def _upsert_staff(self, *, spec: StaffSpec, password: str, user_type: UserType | None, now) -> None:
        email = spec.email.strip().lower()
        username = self._build_username(email)
        profile_defaults = ProfileDefaults(phone=spec.mobile)

        with transaction.atomic():
            user = User.objects.filter(email__iexact=email).first()
            created = user is None

            if created:
                user = User(
                    email=email,
                    firstname=spec.first_name,
                    lastname=spec.last_name,
                    middlename=None,
                    nationality=None,
                    preferred_language="en",
                    mobile=spec.mobile,
                    username=username,
                    is_active=True,
                    is_verified=True,
                    auth_provider="email",
                    product_announcement_opt_in=False,
                    user_type=user_type,
                )
                user.last_login = now
            else:
                user.firstname = spec.first_name
                user.lastname = spec.last_name
                user.mobile = spec.mobile
                user.is_active = True
                user.is_verified = True
                user.auth_provider = "email"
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
                    "role": spec.role,
                },
            )
            if not profile_created:
                profile.phone = spec.mobile
                profile.role = spec.role
                profile.updated_at = now
                profile.save(update_fields=["phone", "role", "updated_at"])

        verb = "created" if created else "updated"
        self.stdout.write(self.style.SUCCESS(f"{spec.role} {verb}: id={user.id}, email={user.email}"))

    def _build_username(self, email: str) -> str:
        base = email.split("@", 1)[0][:150] or "finance.user"
        if not User.objects.filter(username=base).exclude(email__iexact=email).exists():
            return base
        counter = 2
        while True:
            candidate = f"{base[:145]}{counter}"
            if not User.objects.filter(username=candidate).exclude(email__iexact=email).exists():
                return candidate
            counter += 1
