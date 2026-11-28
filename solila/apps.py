from django.apps import AppConfig


class SolilaConfig(AppConfig):
    name = "solila"

    def ready(self):
        from juntagrico.templatetags.juntagrico.common import register
        from solila.templatetags.solila_common import richtext

        # Apply the site renderer to every upstream use of the common library.
        register.filter("richtext", richtext)
