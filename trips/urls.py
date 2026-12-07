from django.urls import path

from trips.views import RoutePlanView, route_map

urlpatterns = [
    path("route/", RoutePlanView.as_view(), name="route-plan"),
    path("route/map/", route_map, name="route-map"),
]
