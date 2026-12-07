import math
import random

from django.test import SimpleTestCase

from trips.fuel_plan import FuelOption, FuelUnreachable, Vehicle, plan_purchases


def brute_force_cost(
    options: list[FuelOption], trip: int, vehicle: Vehicle, overhead: float
) -> float:
    capacity = int(vehicle.tank_gallons)
    stops = sorted(options, key=lambda option: option.mile)
    cheapest = [[math.inf] * (capacity + 1) for _ in stops]
    for index, stop in enumerate(stops):
        if stop.mile == 0:
            cheapest[index][0] = 0
    answer = math.inf
    for index, stop in enumerate(stops):
        for fuel in range(capacity + 1):
            if math.isinf(cheapest[index][fuel]):
                continue
            for level in range(fuel, capacity + 1):
                cost = cheapest[index][fuel] + stop.price * (level - fuel)
                cost += overhead if level > fuel else 0
                if trip - stop.mile <= level:
                    answer = min(answer, cost)
                for ahead in range(index + 1, len(stops)):
                    gap = int(stops[ahead].mile - stop.mile)
                    if gap > level:
                        break
                    cheapest[ahead][level - gap] = min(cheapest[ahead][level - gap], cost)
    return answer


def plan_cost(purchases: list, overhead: float) -> float:
    return sum(p.gallons * p.option.price + overhead for p in purchases)


class PlanPurchasesTests(SimpleTestCase):
    vehicle = Vehicle(range_miles=500, miles_per_gallon=10)

    def test_known_plans(self) -> None:
        cases = [
            ("short trip buys only what it needs", [(0, 3.0)], 120, [(0, 12.0)]),
            (
                "carries cheap fuel past a pricey stop",
                [(0, 2.0), (400, 5.0)],
                600,
                [(0, 50.0), (400, 10.0)],
            ),
            (
                "buys just enough to reach a cheaper stop",
                [(0, 4.0), (100, 2.0)],
                300,
                [(0, 10.0), (100, 20.0)],
            ),
            ("zero-length trip buys nothing", [(0, 3.0)], 0, []),
        ]
        for name, stations, trip, expected in cases:
            with self.subTest(name):
                options = [FuelOption(mile, price, mile) for mile, price in stations]
                purchases = plan_purchases(options, trip, self.vehicle, stop_overhead=0)
                self.assertEqual(
                    [(p.option.mile, round(p.gallons, 6)) for p in purchases], expected
                )

    def test_unreachable_routes(self) -> None:
        cases = [
            ("no station at the start", [(5, 3.0)], 100),
            ("gap longer than the range", [(0, 3.0), (600, 3.0)], 900),
        ]
        for name, stations, trip in cases:
            with self.subTest(name), self.assertRaises(FuelUnreachable):
                options = [FuelOption(mile, price, mile) for mile, price in stations]
                plan_purchases(options, trip, self.vehicle, stop_overhead=0)

    def test_matches_brute_force_on_random_routes(self) -> None:
        rng = random.Random(7)
        for case in range(1500):
            vehicle = Vehicle(range_miles=rng.randint(4, 9), miles_per_gallon=1)
            trip = rng.randint(1, 30)
            options = [FuelOption(0, rng.randint(2, 9), 0)] + [
                FuelOption(rng.randint(1, trip), rng.randint(2, 9), n)
                for n in range(rng.randint(0, 10))
            ]
            overhead = rng.choice([0, 1, 3])
            expected = brute_force_cost(options, trip, vehicle, overhead)
            with self.subTest(case=case):
                if math.isinf(expected):
                    with self.assertRaises(FuelUnreachable):
                        plan_purchases(options, trip, vehicle, overhead)
                    continue
                purchases = plan_purchases(options, trip, vehicle, overhead)
                self.assertAlmostEqual(plan_cost(purchases, overhead), expected)
                self.assertAlmostEqual(sum(p.gallons for p in purchases), trip)
