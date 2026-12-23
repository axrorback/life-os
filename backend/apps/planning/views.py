from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.services import audit
from apps.core.api import OwnedModelViewSet, OwnedQuerysetMixin

from . import serializers as s
from . import services
from .models import Plan, PlanItem, PlanSection, PlanTemplate


class PlanViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """POST returns the plan for a date, creating it when it does not exist yet."""

    queryset = Plan.objects.prefetch_related("sections", "items__task__project")
    serializer_class = s.PlanSerializer
    filterset_fields = {"kind": ["exact"], "date": ["exact", "gte", "lte"]}

    def _respond(self, plan):
        return Response(self.get_serializer(self.get_queryset().get(pk=plan.pk)).data)

    def _validated(self, serializer_class):
        data = serializer_class(data=self.request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        return data.validated_data

    def create(self, request):
        data = self._validated(s.PlanSerializer)
        return self._respond(services.ensure_plan(request.user, data["date"], data.get("kind", Plan.Kind.DAILY)))

    def perform_destroy(self, instance):
        audit(self.request, "planning.plan.delete", instance, date=str(instance.date))
        instance.delete()

    @extend_schema(responses=s.SectionSuggestionSerializer(many=True))
    @action(detail=False, filter_backends=[], pagination_class=None, url_path="section-suggestions")
    def section_suggestions(self, request):
        return Response([{"key": key, "title": title} for key, title in services.DEFAULT_SECTIONS])

    @extend_schema(request=s.ReviewSerializer, responses=s.PlanSerializer)
    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        plan = services.review(self.get_object(), **self._validated(s.ReviewSerializer))
        audit(request, "planning.review", plan, date=str(plan.date))
        return self._respond(plan)

    @extend_schema(request=s.ReorderSerializer, responses=s.PlanSerializer)
    @action(detail=True, methods=["post"], url_path="reorder-sections")
    def reorder_sections(self, request, pk=None):
        plan = self.get_object()
        services.reorder(plan.sections.all(), self._validated(s.ReorderSerializer)["ids"])
        return self._respond(plan)

    @extend_schema(request=s.ReorderSerializer, responses=s.PlanSerializer)
    @action(detail=True, methods=["post"], url_path="reorder-items")
    def reorder_items(self, request, pk=None):
        plan = self.get_object()
        services.reorder(plan.items.all(), self._validated(s.ReorderSerializer)["ids"])
        return self._respond(plan)

    @extend_schema(request=s.ApplyTemplateSerializer, responses=s.PlanSerializer)
    @action(detail=True, methods=["post"], url_path="apply-template")
    def apply_template(self, request, pk=None):
        plan = self.get_object()
        return self._respond(services.apply_template(plan, self._validated(s.ApplyTemplateSerializer)["template"]))

    @extend_schema(request=s.TemplateNameSerializer, responses=s.PlanTemplateSerializer)
    @action(detail=True, methods=["post"], url_path="save-as-template")
    def save_as_template(self, request, pk=None):
        template = services.save_as_template(self.get_object(), self._validated(s.TemplateNameSerializer)["name"])
        return Response(s.PlanTemplateSerializer(template).data, status=201)


class PlanSectionViewSet(OwnedModelViewSet):
    queryset = PlanSection.objects.all()
    serializer_class = s.PlanSectionSerializer
    owner_field = "plan__user"
    filterset_fields = ["plan"]


class PlanItemViewSet(OwnedModelViewSet):
    queryset = PlanItem.objects.select_related("task__project", "plan")
    serializer_class = s.PlanItemSerializer
    owner_field = "plan__user"
    filterset_fields = ["plan", "status"]

    @extend_schema(request=s.ItemStatusSerializer, responses=s.PlanItemSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        data = s.ItemStatusSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = services.set_item_status(self.get_object(), data.validated_data["status"])
        return Response(self.get_serializer(item).data)

    @extend_schema(request=s.MoveItemSerializer, responses=s.PlanItemSerializer)
    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        data = s.MoveItemSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = services.move_item(self.get_object(), data.validated_data.get("date"))
        return Response(self.get_serializer(item).data)


class PlanTemplateViewSet(OwnedModelViewSet):
    queryset = PlanTemplate.objects.all()
    serializer_class = s.PlanTemplateSerializer
    filterset_fields = ["kind"]
