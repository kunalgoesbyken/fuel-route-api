from urllib.parse import urlencode

from django.urls import reverse
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from trips.payloads import trip_payload
from trips.serializers import TripQuerySerializer
from trips.services import plan_trip

MAP_TEMPLATE = "trips/map.html"


class RoutePlanView(APIView):
    def get(self, request: Request) -> Response:
        return Response(_planned_trip(request))


class RouteMapView(APIView):
    renderer_classes = [TemplateHTMLRenderer]

    def get(self, request: Request) -> Response:
        return Response({"trip": _planned_trip(request)}, template_name=MAP_TEMPLATE)

    def handle_exception(self, exc: Exception) -> Response:
        response = super().handle_exception(exc)
        return Response(
            {"error": response.data["detail"]},
            status=response.status_code,
            template_name=MAP_TEMPLATE,
            headers=dict(response.items()),
        )


def _planned_trip(request: Request) -> dict:
    serializer = TripQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    query = serializer.validated_data
    plan = plan_trip(query["start"], query["finish"])
    map_url = request.build_absolute_uri(f"{reverse('route-map')}?{urlencode(query)}")
    return trip_payload(plan, map_url)
