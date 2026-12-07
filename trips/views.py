from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import DomainError
from trips.serializers import TripQuerySerializer, trip_payload
from trips.services import plan_trip


class RoutePlanView(APIView):
    def get(self, request: Request) -> Response:
        serializer = TripQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        query = serializer.validated_data
        plan = plan_trip(query["start"], query["finish"])
        return Response(trip_payload(plan, _map_url(request, query)))


def route_map(request: HttpRequest) -> HttpResponse:
    serializer = TripQuerySerializer(data=request.GET)
    if not serializer.is_valid():
        return _map_error(request, "Pass both `start` and `finish` query parameters.", 400)
    query = serializer.validated_data
    try:
        plan = plan_trip(query["start"], query["finish"])
    except DomainError as exc:
        return _map_error(request, str(exc), exc.status_code)
    trip = trip_payload(plan, _map_url(request, query))
    return render(request, "trips/map.html", {"trip": trip})


def _map_url(request: HttpRequest, query: dict) -> str:
    return request.build_absolute_uri(f"{reverse('route-map')}?{urlencode(query)}")


def _map_error(request: HttpRequest, message: str, status: int) -> HttpResponse:
    return render(request, "trips/map.html", {"error": message}, status=status)
