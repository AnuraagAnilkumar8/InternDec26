from django.apps import AppConfig


class NeonConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'neon'
    verbose_name = 'Neon frontend (quest log & achievements)'

    def ready(self):
        from . import signals  # noqa: F401
