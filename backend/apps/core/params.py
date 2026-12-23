from datetime import date

from rest_framework import serializers

from .dates import user_today


class _DateQuery(serializers.Serializer):
    date = serializers.DateField(required=False)


def date_param(request) -> date:
    """The ?date= query parameter, defaulting to the user's today."""
    query = _DateQuery(data=request.query_params)
    query.is_valid(raise_exception=True)
    return query.validated_data.get("date") or user_today(request.user)
