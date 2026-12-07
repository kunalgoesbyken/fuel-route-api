from urllib.parse import urlencode

from django.urls import reverse
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import DomainError
from trips.payloads import trip_payload
from trips.serializers import TripQuerySerializer
from trips.services import plan_trip

MAP_TEMPLATE = "trips/map.html"


class RoutePlanView(APIView):
    def get(self, request: Request) -> Response:
        query = _validated_query(request)
        plan = plan_trip(query["start"], query["finish"])
        return Response(trip_payload(plan, _map_url(request, query)))


class RouteMapView(APIView):
    renderer_classes = [TemplateHTMLRenderer]

    def get(self, request: Request) -> Response:
        serializer = TripQuerySerializer(data=request.query_params)
        if not serializer.is_valid():
            return _map_error("Pass both `start` and `finish` query parameters.", 400)
        query = serializer.validated_data
        try:
            plan = plan_trip(query["start"], query["finish"])
        except DomainError as exc:
            return _map_error(str(exc), exc.status_code)
        trip = trip_payload(plan, _map_url(request, query))
        return Response({"trip": trip}, template_name=MAP_TEMPLATE)


def _validated_query(request: Request) -> dict:
    serializer = TripQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _map_url(request: Request, query: dict) -> str:
    return request.build_absolute_uri(f"{reverse('route-map')}?{urlencode(query)}")


def _map_error(message: str, status: int) -> Response:
    return Response({"error": message}, status=status, template_name=MAP_TEMPLATE)
