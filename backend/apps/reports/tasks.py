import logging

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.notifications.services import notify

from .models import Report
from .services import STUCK_AFTER, build, create_scheduled

logger = logging.getLogger(__name__)


@shared_task(name="reports.generate", soft_time_limit=600, time_limit=660)
def generate(report_id: str):
    # Claiming with an UPDATE means a redelivered message cannot build the same report twice.
    if not Report.objects.filter(pk=report_id, status=Report.Status.PENDING).update(
        status=Report.Status.PROCESSING, started_at=timezone.now()
    ):
        return
    report = Report.objects.select_related("user").get(pk=report_id)
    period = f"{report.start}" if report.start == report.end else f"{report.start} to {report.end}"
    try:
        build(report)
    except Exception as exc:
        logger.exception("Report %s failed", report_id)
        report.status, report.error = Report.Status.FAILED, f"{type(exc).__name__}: {exc}"[:2000]
        report.save()
        notify(
            report.user,
            "report",
            "A report could not be generated",
            f"The {report.type} report for {period} failed. You can retry it on the Reports page.",
            dedupe_key=f"report-failed:{report.pk}:{report.started_at.timestamp()}",
        )
        return
    notify(
        report.user,
        "report",
        "Your report is ready",
        f"{report.type.capitalize()} report for {period}.",
        dedupe_key=f"report:{report.pk}",
        buttons=[[{"text": "📄 Get the PDF", "data": f"report:get:{report.pk}"}]],
    )


@shared_task(name="reports.generate_scheduled")
def generate_scheduled():
    for user in User.objects.filter(is_active=True):
        for report in create_scheduled(user):
            generate.delay(str(report.pk))


@shared_task(name="reports.recover_stuck")
def recover_stuck():
    """Requeue reports whose worker died or whose message was lost."""
    limit = timezone.now() - STUCK_AFTER
    stuck = Report.objects.filter(
        Q(status=Report.Status.PROCESSING, started_at__lt=limit) | Q(status=Report.Status.PENDING, updated_at__lt=limit)
    )
    for report in stuck:
        Report.objects.filter(pk=report.pk).update(status=Report.Status.PENDING, updated_at=timezone.now())
        generate.delay(str(report.pk))
