from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self) -> None:
        from django.db import OperationalError, ProgrammingError

        from core.bank_services import seed_bank_defaults

        try:
            seed_bank_defaults()
        except (OperationalError, ProgrammingError):
            pass

        from core.model_history import register_model_history

        register_model_history()
