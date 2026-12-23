from celery import shared_task

from apps.accounts.models import User

from .services import generate_recurring


@shared_task(name="tasks.generate_recurring")
def generate_recurring_tasks():
    for user in User.objects.filter(is_active=True):
        generate_recurring(user)
