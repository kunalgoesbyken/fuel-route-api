from decimal import Decimal
from unittest.mock import patch

import numpy as np
from django.test import TestCase
from django.urls import reverse

from core.errors import UpstreamUnavailable
from places.models import Place
from routing.osrm import Route, RouteSource
from stations.models import FuelStation

CHICAGO = (41.85003, -87.65005)
DENVER = (39.73915, -104.9847)
BOISE = (43.6135, -116.20345)


def straight_route(origin: tuple[float, float], destination: tuple[float, float]) -> Route:
    points = np.linspace(origin, destination, 400)
    return Route(points, 36000.0, RouteSource.OSRM)


@patch("trips.services.fetch_route", straight_route)
@patch("places.services.geocode_us", lambda query: None)
class RoutePlanApiTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        Place.objects.create(
            key="chicago", state="IL", name="Chicago", latitude=CHICAGO[0], longitude=CHICAGO[1]
        )
        Place.objects.create(
            key="denver", state="CO", name="Denver", latitude=DENVER[0], longitude=DENVER[1]
        )
        Place.objects.create(
            key="boise", state="ID", name="Boise", latitude=BOISE[0], longitude=BOISE[1]
        )
        stations = [(1, "Start Fuel", CHICAGO, "3.50"), (2, "Midway Fuel", (40.8, -96.2), "2.90")]
        for opis_id, name, (latitude, longitude), price in stations:
            FuelStation.objects.create(
                opis_id=opis_id,
                name=name,
                address="I-80",
                city="Town",
                state="NE",
                rack_id=1,
                price_per_gallon=Decimal(price),
                latitude=latitude,
                longitude=longitude,
            )

    def test_plans_cheapest_stops_with_map(self) -> None:
        response = self.client.get(
            reverse("route-plan"), {"start": "Chicago, IL", "finish": "Denver, CO"}
        )
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [stop["name"] for stop in body["fuel_stops"]], ["Start Fuel", "Midway Fuel"]
        )
        self.assertAlmostEqual(
            body["totals"]["gallons"], body["route"]["distance_miles"] / 10, places=1
        )
        self.assertAlmostEqual(
            body["totals"]["fuel_cost"], sum(stop["cost"] for stop in body["fuel_stops"])
        )
        self.assertEqual(body["map"]["geojson"]["features"][0]["geometry"]["type"], "LineString")
        map_page = self.client.get(body["map"]["url"])
        self.assertContains(map_page, "Midway Fuel")

    def test_rejects_bad_input(self) -> None:
        cases = [
            ({"start": "Chicago, IL"}, 400, "invalid_input"),
            ({"start": "Atlantis, IL", "finish": "Denver, CO"}, 422, "location_not_found"),
            ({"start": "Toronto, ON", "finish": "Denver, CO"}, 422, "location_outside_usa"),
            ({"start": "51.5, -0.12", "finish": "Denver, CO"}, 422, "location_outside_usa"),
        ]
        for params, status, error in cases:
            with self.subTest(params=params):
                response = self.client.get(reverse("route-plan"), params)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"], error)

    def test_prices_fuel_already_in_the_tank_when_no_station_is_near_the_start(self) -> None:
        response = self.client.get(
            reverse("route-plan"), {"start": "Denver, CO", "finish": "Chicago, IL"}
        )
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(body["planning"]["starts_with_empty_tank"])
        self.assertEqual(body["starting_fuel"]["price_per_gallon"], 3.2)
        self.assertEqual([stop["name"] for stop in body["fuel_stops"]], ["Midway Fuel"])
        self.assertAlmostEqual(
            body["totals"]["gallons"], body["route"]["distance_miles"] / 10, places=1
        )
        self.assertAlmostEqual(
            body["totals"]["fuel_cost"],
            body["starting_fuel"]["cost"] + sum(stop["cost"] for stop in body["fuel_stops"]),
        )

    def test_reports_gaps_longer_than_the_range(self) -> None:
        response = self.client.get(
            reverse("route-plan"), {"start": "Denver, CO", "finish": "Boise, ID"}
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"], "fuel_unreachable")

    def test_upstream_outage_returns_503(self) -> None:
        def outage(origin, destination):
            raise UpstreamUnavailable("OSRM routing service could not be reached")

        with patch("trips.services.fetch_route", outage):
            response = self.client.get(
                reverse("route-plan"), {"start": "Chicago, IL", "finish": "Denver, CO"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {
                "error": "upstream_unavailable",
                "detail": "OSRM routing service could not be reached",
            },
        )

    def test_map_page_renders_errors_as_html(self) -> None:
        missing = self.client.get(reverse("route-map"), {"start": "Chicago, IL"})
        self.assertContains(missing, "Missing or invalid query parameters: finish", status_code=400)
        wrong_method = self.client.post(reverse("route-map"))
        self.assertContains(wrong_method, "Could not plan this trip", status_code=405)
        self.assertEqual(wrong_method["Allow"], "GET, HEAD, OPTIONS")
