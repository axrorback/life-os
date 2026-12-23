from rest_framework import serializers

from . import services
from .models import Goal, Habit, HabitEntry


class HabitSerializer(serializers.ModelSerializer):
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7
    )

    class Meta:
        model = Habit
        exclude = ["user"]

    def validate(self, attrs):
        def value(name):
            return attrs.get(name, getattr(self.instance or Habit(), name))

        if value("frequency") == Habit.Frequency.WEEKDAYS and not value("weekdays"):
            raise serializers.ValidationError({"weekdays": "Choose at least one weekday."})
        if value("frequency") == Habit.Frequency.WEEKLY and not value("times_per_week"):
            raise serializers.ValidationError({"times_per_week": "Choose how many times per week."})
        if value("tracking") == Habit.Tracking.BOOLEAN:
            attrs["target"] = 1
        elif value("tracking") == Habit.Tracking.DURATION:
            attrs["unit"] = "min"
        elif not value("unit"):
            raise serializers.ValidationError({"unit": "Enter a unit, such as pages or glasses."})
        return attrs


class HabitEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = HabitEntry
        fields = ["id", "habit", "date", "value", "is_completed", "note"]


class LogHabitSerializer(serializers.Serializer):
    date = serializers.DateField(required=False, help_text="Defaults to today.")
    value = serializers.DecimalField(max_digits=9, decimal_places=2, min_value=0, required=False)
    increment = serializers.DecimalField(max_digits=9, decimal_places=2, required=False)
    completed = serializers.BooleanField(required=False, help_text="Shortcut: the full target, or nothing.")
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)

    def validate(self, attrs):
        if sum(key in attrs for key in ("value", "increment", "completed")) != 1:
            raise serializers.ValidationError("Pass exactly one of value, increment or completed.")
        return attrs


class CompletionSerializer(serializers.Serializer):
    done = serializers.IntegerField()
    expected = serializers.IntegerField()
    rate = serializers.IntegerField(allow_null=True)


class StreakSerializer(serializers.Serializer):
    current = serializers.IntegerField()
    longest = serializers.IntegerField()
    last_date = serializers.DateField(allow_null=True)


class HabitStatsSerializer(serializers.Serializer):
    streak = StreakSerializer()
    streak_unit = serializers.ChoiceField(choices=["days", "weeks"])
    week = CompletionSerializer()
    month = CompletionSerializer()
    overall = CompletionSerializer()
    total_completions = serializers.IntegerField()


class HabitWithStatsSerializer(HabitSerializer):
    stats = serializers.SerializerMethodField()

    def get_stats(self, habit) -> HabitStatsSerializer:
        done = self.context["history"].done[habit.id]
        return HabitStatsSerializer(services.statistics(habit, done, self.context["today"])).data


class HabitDaySerializer(serializers.Serializer):
    habit = HabitSerializer()
    value = serializers.DecimalField(max_digits=9, decimal_places=2)
    is_completed = serializers.BooleanField()
    note = serializers.CharField(allow_blank=True)
    current_streak = serializers.IntegerField()


class GoalSerializer(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Goal
        exclude = ["user"]
        read_only_fields = ["achieved_at"]

    def get_progress(self, goal) -> int:
        return min(100, int(100 * goal.current / goal.target))

    def create(self, validated_data):
        return services.save_goal(Goal(**validated_data))

    def update(self, instance, validated_data):
        for name, value in validated_data.items():
            setattr(instance, name, value)
        return services.save_goal(instance)
