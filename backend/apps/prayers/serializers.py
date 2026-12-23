from datetime import time

from rest_framework import serializers

from apps.habits.serializers import StreakSerializer

from .models import Prayer, PrayerRecord, PrayerSettings, QazoEntry
from .times import KEYS, prayer_times


class PrayerSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrayerSettings
        exclude = ["id", "user", "created_at", "updated_at"]

    def validate_offsets(self, value):
        if not isinstance(value, dict) or not set(value) <= set(KEYS):
            raise serializers.ValidationError(f"Allowed keys: {', '.join(KEYS)}.")
        if any(type(v) is not int or abs(v) > 120 for v in value.values()):
            raise serializers.ValidationError("Offsets are whole minutes between -120 and 120.")
        return value

    def validate_manual_times(self, value):
        if not isinstance(value, dict) or not set(value) <= set(KEYS):
            raise serializers.ValidationError(f"Allowed keys: {', '.join(KEYS)}.")
        try:
            return {key: time.fromisoformat(moment).strftime("%H:%M") for key, moment in value.items()}
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError("Times use the HH:MM format.") from exc

    def validate(self, attrs):
        # Compute a day with the new values, so an impossible combination is refused on save.
        candidate = PrayerSettings(user=self.context["request"].user)
        for field in self.fields:
            setattr(candidate, field, attrs.get(field, getattr(self.instance, field)))
        prayer_times(candidate.user, self.context["today"], candidate)
        return attrs


class PrayerRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrayerRecord
        exclude = ["user"]


class RecordPrayerSerializer(serializers.Serializer):
    prayer = serializers.ChoiceField(choices=Prayer.choices)
    date = serializers.DateField(required=False, help_text="Defaults to today.")
    status = serializers.ChoiceField(choices=PrayerRecord.Status.choices)
    completed_at = serializers.DateTimeField(required=False, allow_null=True)
    timeliness = serializers.ChoiceField(
        choices=PrayerRecord.Timeliness.choices,
        required=False,
        allow_null=True,
        help_text="Overrides the automatic check, for prayers logged afterwards.",
    )
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class ClearPrayerSerializer(serializers.Serializer):
    prayer = serializers.ChoiceField(choices=Prayer.choices)
    date = serializers.DateField()


class PrayerSlotSerializer(serializers.Serializer):
    prayer = serializers.ChoiceField(choices=Prayer.choices)
    label = serializers.CharField()
    time = serializers.DateTimeField()
    has_started = serializers.BooleanField()
    record = PrayerRecordSerializer(allow_null=True)


class PrayerDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    sunrise = serializers.DateTimeField()
    prayers = PrayerSlotSerializer(many=True)
    completed = serializers.IntegerField()
    rate = serializers.IntegerField()
    next_prayer = serializers.ChoiceField(choices=Prayer.choices, allow_null=True)


class PrayerStatSerializer(serializers.Serializer):
    prayer = serializers.ChoiceField(choices=Prayer.choices)
    label = serializers.CharField()
    completed = serializers.IntegerField()
    on_time = serializers.IntegerField()
    late = serializers.IntegerField()
    missed = serializers.IntegerField()
    unrecorded = serializers.IntegerField()
    expected = serializers.IntegerField()
    rate = serializers.IntegerField(allow_null=True)


class PrayerDailySerializer(serializers.Serializer):
    date = serializers.DateField()
    completed = serializers.IntegerField()


class PrayerStatisticsSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    completed = serializers.IntegerField()
    expected = serializers.IntegerField()
    rate = serializers.IntegerField(allow_null=True)
    on_time = serializers.IntegerField()
    prayers = PrayerStatSerializer(many=True)
    daily = PrayerDailySerializer(many=True)


class PrayerStreaksSerializer(serializers.Serializer):
    bomdod = StreakSerializer()
    peshin = StreakSerializer()
    asr = StreakSerializer()
    shom = StreakSerializer()
    xufton = StreakSerializer()


class QazoCountSerializer(serializers.Serializer):
    owed = serializers.IntegerField()
    completed = serializers.IntegerField()
    balance = serializers.IntegerField()


class QazoBalanceSerializer(serializers.Serializer):
    bomdod = QazoCountSerializer()
    peshin = QazoCountSerializer()
    asr = QazoCountSerializer()
    shom = QazoCountSerializer()
    xufton = QazoCountSerializer()


class QazoEntrySerializer(serializers.ModelSerializer):
    date = serializers.DateField(required=False)
    is_linked = serializers.BooleanField(source="record_id", read_only=True)

    class Meta:
        model = QazoEntry
        fields = ["id", "prayer", "kind", "count", "date", "note", "is_linked", "created_at"]
