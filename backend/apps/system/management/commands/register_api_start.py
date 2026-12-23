from django.conf import settings
from django.core.management.base import BaseCommand

from apps.system.models import ServiceName
from apps.system.services import INSTANCE_ID, register_heartbeat


class Command(BaseCommand):
    help = "Record that the API container started. Run by the entrypoint before gunicorn."

    def handle(self, *args, **options):
        register_heartbeat(ServiceName.API, INSTANCE_ID, version=settings.APP_VERSION)
