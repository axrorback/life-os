"""Records that several connected accounts can report, such as a commit both of them see. The record
exists once and has one link per account."""

from collections.abc import Iterable

from django.db.models import Model, QuerySet


def _through(model: type[Model]) -> tuple[type[Model], str]:
    return model.connections.through, f"{model._meta.model_name}_id"


def link(model: type[Model], connection, ids: Iterable) -> None:
    through, column = _through(model)
    through.objects.bulk_create(
        [through(connection_id=connection.pk, **{column: pk}) for pk in ids], ignore_conflicts=True
    )


def only_from(queryset: QuerySet, connection) -> QuerySet:
    """Records this account reported and no other one did."""
    through, column = _through(queryset.model)
    shared = through.objects.exclude(connection_id=connection.pk).values(column)
    return queryset.filter(connections=connection.pk).exclude(pk__in=shared)
