# Fuel Route API

A Django API that takes a start and a finish anywhere in the USA. It returns the driving route, the cheapest places to buy fuel along it, and the total fuel bill. The truck has a 500-mile range and gets 10 miles per gallon.

![Chicago to Los Angeles](docs/map.png)

- **One external call per trip.** City names are looked up in a local gazetteer, and station coordinates are worked out ahead of time. That leaves one call to the routing service. Repeat trips are served from cache with no external call at all.
- **Fast.** A coast-to-coast plan takes about 100 ms once the route is cached. The first call is usually 0.2 to 2 s, most of it spent waiting on the routing service.
- **Exact optimizer.** The fuel plan is the true minimum, not a heuristic. A test checks it against brute force on 1,500 random routes.

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/) (or plain pip, see below).

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py load_places      # 330k US place names, ~15 s
uv run python manage.py load_stations    # geocodes the 8,151-row price file, ~2 s
uv run python manage.py runserver
```

With pip: `python -m venv .venv`, activate it, then `pip install "django>=6.1,<6.2" "djangorestframework>=3.18,<3.19" numpy requests` and run the same `manage.py` commands.

Then open:

- JSON: <http://127.0.0.1:8000/api/v1/route/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA>
- Map: <http://127.0.0.1:8000/api/v1/route/map/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA>

A Postman collection is in [`postman/`](postman/fuel-route-api.postman_collection.json). Every successful request draws the route on a map in Postman's **Visualize** tab.

## API

### `GET /api/v1/route/?start=…&finish=…`

`start` and `finish` each accept:

| Input | Example | Resolved by |
| --- | --- | --- |
| City, state code | `Chicago, IL` | local gazetteer (no network) |
| Coordinates | `40.7128,-74.0060` | checked against the gazetteer to make sure the point is in the USA |
| Anything else (street address, landmark) | `1600 Pennsylvania Ave NW, Washington, DC` | Nominatim, limited to the USA, then cached |

The response (trimmed):

```json
{
  "start":  { "query": "Chicago, IL", "label": "Chicago, IL", "latitude": 41.85003, "longitude": -87.65005, "source": "gazetteer" },
  "finish": { "query": "Los Angeles, CA", "label": "Los Angeles, CA", "latitude": 34.05223, "longitude": -118.24368, "source": "gazetteer" },
  "route":  { "distance_miles": 2015.9, "duration_hours": 35.41, "source": "osrm" },
  "vehicle": { "range_miles": 500.0, "miles_per_gallon": 10.0, "tank_gallons": 50.0 },
  "planning": { "starts_with_empty_tank": true, "corridor_miles": 10.0, "planning_range_miles": 480.0, "stop_overhead_dollars": 25.0 },
  "fuel_stops": [
    { "number": 1, "opis_id": 73127, "name": "Gas N Wash", "address": "I-55, EXIT 285", "city": "Chicago", "state": "IL",
      "latitude": 41.85003, "longitude": -87.65005, "price_per_gallon": 3.399,
      "route_mile": 0.0, "off_route_miles": 0.0, "gallons": 32.2, "cost": 109.45 },
    { "number": 2, "opis_id": 70333, "name": "KWIK STAR #932", "address": "I-80, EXIT 143 & CR-S14", "city": "Altoona", "state": "IA",
      "latitude": 41.64416, "longitude": -93.46466, "price_per_gallon": 2.959,
      "route_mile": 322.0, "off_route_miles": 1.5, "gallons": 48.0, "cost": 142.03 }
  ],
  "totals": { "stops": 5, "gallons": 201.59, "fuel_cost": 643.01, "average_price_per_gallon": 3.19 },
  "map": {
    "url": "http://127.0.0.1:8000/api/v1/route/map/?start=Chicago%2C+IL&finish=Los+Angeles%2C+CA",
    "geojson": { "type": "FeatureCollection", "features": ["route LineString", "start, finish and fuel stop Points"] }
  }
}
```

`route.source` is `osrm` when the routing service was called and `cache` when it was not. `start.source` and `finish.source` show how each location was resolved. `planning` lists the assumptions behind the plan. Each stop's `cost` is `gallons × price_per_gallon`, using the pump price to a tenth of a cent, and `fuel_cost` is the sum of the stops.

The map comes back in two forms: `map.geojson`, ready for any map library, and `map.url`, a Leaflet page with the route, numbered stops and a summary.

### Errors

Errors have the shape `{ "error": "<code>", "detail": "<message>" }`.

| Status | `error` | When |
| --- | --- | --- |
| 400 | field errors | `start` or `finish` is missing or blank |
| 422 | `location_not_found` | nothing in the USA matches the text |
| 422 | `location_outside_usa` | coordinates outside the USA, or a non-US region code such as `Toronto, ON` |
| 422 | `route_not_found` | no road route exists, for example from Honolulu |
| 422 | `fuel_unreachable` | no station near the start, or a stretch longer than the planning range with no station |
| 429 | throttled | more than `API_RATE_LIMIT` requests (default 60 per minute per IP) |
| 503 | `upstream_unavailable` | the routing or geocoding service is down or rate-limiting |

## How it works

```
start, finish ──► resolve_location ──► fetch_route (OSRM, cached) ──► resample path every 1 mile
                                                                              │
     stations near the path (bounding box ─► grid prefilter ─► nearest path point) ◄─┘
                                                                              │
                              plan_purchases (exact minimum cost) ──► JSON + GeoJSON + map page
```

1. **Data prep, done once.** The price file has no coordinates. Its addresses are highway exits ("I-44, EXIT 283 & US-69"), so the only usable location is city + state. `load_stations` keeps one row per OPIS ID (the cheapest, since 597 IDs are listed more than once with different prices), drops the 112 Canadian rows, and places each station at its city center using the GeoNames gazetteer. Station names are matched with spelling variants ("Mc Lean" = "McLean", "Saint Louis" = "St. Louis"). The result: 6,615 stations geocoded, 11 skipped because their towns are not in GeoNames.
2. **Route.** One OSRM call returns the full road geometry. It is cached for 7 days, keyed by the rounded start and finish coordinates.
3. **Stations near the route.** The route is resampled to one point per mile. A station counts as on the route if it lies within `FUEL_CORRIDOR_MILES` (10) of it, and its position is the route mile of the nearest point. A coarse grid prefilter and a flat-earth nearest-point search keep this at about 30 ms for a coast-to-coast trip with 5,500 stations in the bounding box.
4. **Fuel plan.** See below.

### The fuel optimizer

The truck leaves with an **empty tank**, so the total covers every mile of the trip. Stations within the corridor distance of the start count as being at the start.

A station can sit up to 10 miles off the route, so reaching it and getting back can add up to 20 miles. To make sure the truck never runs dry, the plan keeps legs to the range minus twice the corridor: 480 of the 500 miles.

Buying only on price gives the cheapest bill, but in practice it means a lot of stops. On Chicago to Los Angeles it stops 19 times, sometimes for 0.1 gallons to save 2 cents. So every stop also carries a fixed cost, `FUEL_STOP_OVERHEAD_DOLLARS` (default $25, standing for the time and detour of pulling off the highway). The plan minimizes the total of fuel plus stop costs. With the default, Chicago to Los Angeles takes 5 stops and costs $643.01. With 0, it takes 19 stops and costs $612.38. The overhead only shapes the plan: the `fuel_cost` returned is the money spent on fuel.

The solver is exact. It rests on a known property of this problem ([Khuller, Malekian, Mestre, *To fill or not to fill*, 2007](https://doi.org/10.1007/978-3-540-75520-3_48)): between two stops in an optimal plan, you either fill the tank (when the next stop is pricier) or buy just enough to arrive at the next stop empty (when it is cheaper). That means the fuel left on arrival can only take a few values, so a dynamic program over stations finds the true minimum. `trips/tests/test_fuel_plan.py` checks the result against brute force on 1,500 random routes with different ranges, prices and stop costs.

## Project structure

The code is organized by domain, not by layer. Views stay thin, business logic lives in plain functions, and database reads live in selectors (following the [HackSoft Django Styleguide](https://github.com/HackSoftware/Django-Styleguide)).

```
config/            settings (all tunables come from env vars), urls
core/              DomainError (plain Python) and the shared HTTP client with timeout and User-Agent
places/            US gazetteer: Place model, selectors, resolve_location (coordinates / gazetteer / Nominatim)
  management/commands/build_places.py   GeoNames US.zip -> data/us_places.csv.gz
  management/commands/load_places.py    data/us_places.csv.gz -> database
stations/          FuelStation model, selectors, load_stations (dedupe + geocode the price file)
routing/           OSRM client with cache, path geometry (resample, corridor search)
trips/             the API
  services.py      plan_trip: resolve -> route -> stations near the route -> optimizer
  fuel_plan.py     the optimizer, pure Python with no Django imports
  serializers.py   request validation; payloads.py builds the response
  views.py         JSON view and map view (both DRF, GET only, throttled); exceptions.py maps DomainError to JSON
  templates/       Leaflet map page
  tests/
data/              the provided price file and the prepared gazetteer
postman/           Postman collection with a map visualizer
```

## Configuration

| Env var | Default | Meaning |
| --- | --- | --- |
| `VEHICLE_RANGE_MILES` | `500` | miles on a full tank |
| `VEHICLE_MILES_PER_GALLON` | `10` | fuel economy |
| `FUEL_STOP_OVERHEAD_DOLLARS` | `25` | cost of one stop; `0` = cheapest fuel bill regardless of stops |
| `FUEL_CORRIDOR_MILES` | `10` | how far from the route a station may be |
| `ROUTE_SAMPLE_MILES` | `1` | spacing of route points |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | point at your own OSRM for production use |
| `NOMINATIM_BASE_URL` | `https://nominatim.openstreetmap.org` | geocoding fallback |
| `EXTERNAL_CACHE_SECONDS` | `604800` | cache lifetime for routes and geocodes |
| `API_RATE_LIMIT` | `60/minute` | per-IP throttle, protecting the free routing and geocoding services |
| `TRUSTED_PROXY_COUNT` | `0` | reverse proxies in front of the app; the throttle trusts only that many `X-Forwarded-For` hops |
| `DJANGO_DEBUG` | `false` | set to `true` for Django debug pages |
| `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | dev key, `localhost,127.0.0.1` | set these for any real deployment (the app has no sessions or auth, so the key signs nothing) |

## Tests

```bash
uv run python manage.py test
uv run ruff check . && uv run ruff format --check .
```

The tests cover the optimizer (known cases, unreachable routes, and the brute-force comparison) and the API contract (a full plan with its map page, plus the error cases), with the routing service stubbed out. CI runs them on every push.

## Limits and trade-offs

- **Stations sit at city centers.** The price file only gives a city, so `off_route_miles` is approximate, and every station in a town shares one point. A geocoder could place each exit exactly, but that means one-time calls for about 3,900 towns, and the plan would barely change.
- **The fuel bill ignores detours.** The fuel used driving to a station off the route is not added to the bill. The 480-mile planning range keeps the truck safe, and the corridor limit keeps the extra fuel small.
- **The public OSRM and Nominatim servers are best-effort demo services.** The cache keeps traffic low. For production, run your own OSRM instance (`OSRM_BASE_URL`).
- **Alaska and Hawaii.** Hawaii has no road connection, and the price file has no Alaska stations, so those trips return clear 422 errors.

## Data and credits

- Fuel prices: the provided OPIS file (`data/fuel-prices.csv`).
- Place names: [GeoNames](https://www.geonames.org/) (CC BY 4.0), prepared with `build_places`.
- Routing: [OSRM](https://project-osrm.org/) on OpenStreetMap data. Geocoding fallback: [Nominatim](https://nominatim.org/). Map tiles: © OpenStreetMap contributors.
