"""Sources that send data to us. Each account is a key that we create, see incoming.py."""

from apps.activity.models import Activity

from .base import Provider, register


class PushProvider(Provider):
    connect_method = "generated"
    source: Activity.Source

    def steps(self, connection):
        return []


@register
class WebhookProvider(PushProvider):
    key = "webhook"
    name = "Webhook and API keys"
    description = "Your phone, scripts and other services send activities themselves."
    source = Activity.Source.WEBHOOK


@register
class BrowserExtensionProvider(PushProvider):
    key = "browser_extension"
    name = "Browser extension"
    description = "Time spent on the sites you allow. Page addresses and contents are never sent."
    source = Activity.Source.EXTENSION
