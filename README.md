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
uv run python manage.py load_places      # 343k US place names, ~15 s
uv run python manage.py load_stations    # geocodes the 8,151-row price file, ~2 s
uv run python manage.py runserver
```

With pip: `python -m venv .venv`, activate it, then `pip install "django>=6.1,<6.2" "djangorestframework>=3.18,<3.19" numpy requests gunicorn` and run the same `manage.py` commands.

Then open:

- JSON: <http://127.0.0.1:8000/api/v1/route/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA>
- Map: <http://127.0.0.1:8000/api/v1/route/map/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA>

A Postman collection is in [`postman/`](postman/fuel-route-api.postman_collection.json) with 11 requests, including every error case. Every successful request draws the route on a map in Postman's **Visualize** tab, and each request checks the response: the fuel cost adds up, and errors carry a code and a message.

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
  "starting_fuel": null,
  "fuel_stops": [
    { "number": 1, "opis_id": 73127, "name": "Gas N Wash", "address": "I-55, EXIT 285", "city": "Chicago", "state": "IL",
      "latitude": 41.85003, "longitude": -87.65005, "price_per_gallon": 3.399, "route_mile": 0.0, "off_route_miles": 0.0,
      "location_precision": "city_center", "gallons": 32.2, "cost": 109.45 },
    { "number": 2, "opis_id": 70333, "name": "KWIK STAR #932", "address": "I-80, EXIT 143 & CR-S14", "city": "Altoona", "state": "IA",
      "latitude": 41.64416, "longitude": -93.46466, "price_per_gallon": 2.959, "route_mile": 322.0, "off_route_miles": 1.5,
      "location_precision": "city_center", "gallons": 48.0, "cost": 142.03 }
  ],
  "totals": { "stops": 5, "gallons": 201.59, "fuel_cost": 643.01, "average_price_per_gallon": 3.19 },
  "map": {
    "url": "http://127.0.0.1:8000/api/v1/route/map/?start=Chicago%2C+IL&finish=Los+Angeles%2C+CA",
    "geojson": { "type": "FeatureCollection", "features": ["route LineString", "start, finish and fuel stop Points"] }
  }
}
```

`route.source` is `osrm` when the routing service was called and `cache` when it was not. `start.source` and `finish.source` show how each location was resolved. `planning` lists the assumptions behind the plan. Each stop's `cost` is exactly `gallons × price_per_gallon` (gallons to 0.01, pump price to 0.001), rounded to the cent. `fuel_cost` is the starting fuel (if any) plus the stops.

`starting_fuel` is `null` when a station sits within the corridor of the start. Otherwise the truck leaves with fuel already in the tank, and that fuel is priced at the average of the 5 stations nearest the start, so `fuel_cost` still covers every mile:

```json
"starting_fuel": { "gallons": 37.21, "price_per_gallon": 4.857, "cost": 180.73, "priced_from_stations": 5, "farthest_station_miles": 173.0 }
```

The map comes back in two forms: `map.geojson`, ready for any map library, and `map.url`, a Leaflet page with the route, numbered stops and a summary.

### Errors

Every error has the shape `{ "error": "<code>", "detail": "<message>" }`. Input errors add `fields` with the message for each parameter. The map page shows the same message as an HTML page with the same status.

| Status | `error` | When |
| --- | --- | --- |
| 400 | `invalid_input` | `start` or `finish` is missing, blank or longer than 200 characters |
| 422 | `location_not_found` | nothing in the USA matches the text |
| 422 | `location_outside_usa` | coordinates outside the USA, or a non-US region code such as `Toronto, ON` |
| 422 | `route_not_found` | no road route exists, for example from Honolulu |
| 422 | `fuel_unreachable` | a stretch of the route longer than the planning range has no station in the price file, for example San Francisco to Seattle |
| 405 | `method_not_allowed` | anything but GET |
| 429 | `throttled` | more than `API_RATE_LIMIT` requests (default 60 per minute per IP) |
| 503 | `upstream_unavailable` | the routing or geocoding service is down, rate-limiting, or busy for longer than `UPSTREAM_QUEUE_SECONDS` |

## How it works

```
start, finish ──► resolve_location ──► fetch_route (OSRM, cached) ──► resample path every 1 mile
                                                                              │
     stations near the path (bounding box ─► grid prefilter ─► nearest path point) ◄─┘
                                                                              │
                              plan_purchases (exact minimum cost) ──► JSON + GeoJSON + map page
```

1. **Data prep, done once.** The price file has no coordinates. Its addresses are highway exits ("I-44, EXIT 283 & US-69"), so the only usable location is city + state. `load_stations`:
   - keeps one row per OPIS ID. 678 IDs appear more than once, always with the same address and rack; 597 of them with different prices (median spread 6 cents, max 90 cents). The price used is their mean, so one low outlier row doesn't attract the optimizer.
   - drops the 112 Canadian rows.
   - places each station at its town's center using the GeoNames gazetteer. Names match spelling variants ("Mc Lean" = "McLean"). A town's own name beats a city neighborhood with that name, and both beat old or alternate names, so "Franklin, TX" is the town of Franklin and not El Paso (whose old name was Franklin). When a state has several towns with the name, the station goes to the one closest to the other stations on its fuel rack (`Rack ID`).
   - result: 6,615 stations placed, 11 skipped because their towns are not in GeoNames.
2. **Route.** One OSRM call returns the full road geometry. The route points are cached for 7 days, keyed by the request URL (server and coordinates).
3. **Stations near the route.** The route is resampled to one point per mile. A station counts as on the route if it lies within `FUEL_CORRIDOR_MILES` (10) of it, and its position is the route mile of the nearest point. A coarse grid prefilter and a flat-earth nearest-point search keep this at about 30 ms for a coast-to-coast trip with 5,500 stations in the bounding box.
4. **Fuel plan.** See below.

### The fuel optimizer

The bill covers every mile of the trip: total gallons always equal route miles ÷ 10.

- **Start.** If a station is within the corridor of the start, the truck leaves empty and fills there (it counts as route mile 0). Otherwise it leaves with fuel in the tank, priced at the average of the 5 nearest stations (`starting_fuel`). The price file has stations within 10 miles of only some big cities: Los Angeles, Houston and San Francisco have none.
- **Positions are approximate.** A station's real exit can be up to the corridor width (10 miles) away from where its town center projects onto the route. So the plan keeps every leg to the range minus twice the corridor, 480 of the 500 miles, and a full tank still covers a leg even when both ends are off by the corridor. The plan buys fuel for route miles, not for driving to a town center and back.

Buying only on price gives the cheapest bill, but in practice it means a lot of stops. On Chicago to Los Angeles it stops 19 times, sometimes for 0.1 gallons to save 2 cents. So every stop also carries a fixed cost, `FUEL_STOP_OVERHEAD_DOLLARS` (default $25, standing for the time and detour of pulling off the highway). The plan minimizes the total of fuel plus stop costs. With the default, Chicago to Los Angeles takes 5 stops and costs $643.01. With 0, it takes 19 stops and costs $612.77. The overhead only shapes the plan: the `fuel_cost` returned is the money spent on fuel.

The solver is exact. It rests on a known property of this problem ([Khuller, Malekian, Mestre, *To fill or not to fill*, 2007](https://doi.org/10.1007/978-3-540-75520-3_48)): between two stops in an optimal plan, you either fill the tank (when the next stop is pricier) or buy just enough to arrive at the next stop empty (when it is cheaper). That means the fuel left on arrival can only take a few values, so a dynamic program over stations finds the true minimum. `trips/tests/test_fuel_plan.py` checks the result against brute force on 1,500 random routes with different ranges, prices and stop costs.

## Project structure

The code is organized by domain, not by layer. Views stay thin, business logic lives in plain functions, and database reads live in selectors (following the [HackSoft Django Styleguide](https://github.com/HackSoftware/Django-Styleguide)).

```
config/            settings (all tunables come from env vars), urls
core/              DomainError (plain Python), the DRF exception handler (one error shape for every response),
                   and the one HTTP client: User-Agent, connect/read timeouts, retries on 502/503/504,
                   and at most one request per second per upstream host (their usage policies)
places/            US gazetteer: Place model, selectors, resolve_location (coordinates / gazetteer / Nominatim)
  management/commands/build_places.py   GeoNames US.zip -> data/us_places.csv.gz
  management/commands/load_places.py    data/us_places.csv.gz -> database
stations/          FuelStation model, selectors, load_stations (dedupe + geocode the price file)
routing/           OSRM client with cache, path geometry (resample, corridor search)
trips/             the API
  services.py      plan_trip: resolve -> route -> stations near the route -> optimizer
  fuel_plan.py     the optimizer, pure Python with no Django imports
  serializers.py   request validation; payloads.py builds the response
  views.py         JSON view and map view (both DRF, GET only, throttled, same pipeline)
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
| `EXTERNAL_CACHE_MAX_ENTRIES` | `20000` | routes and geocodes kept before the oldest are culled |
| `CACHE_DIR` | `.cache` | file cache location (`default` for throttle counters, `external` for routes and geocodes) |
| `HTTP_CONNECT_TIMEOUT_SECONDS`, `HTTP_READ_TIMEOUT_SECONDS` | `3.05`, `15` | upstream timeouts |
| `UPSTREAM_MIN_INTERVAL_SECONDS` | `1` | spacing between calls to the same upstream host; `0` for a self-hosted OSRM |
| `UPSTREAM_QUEUE_SECONDS` | `1.5` | how long a request waits for an upstream slot before a 503; short, so a burst of uncached requests cannot hold workers |
| `API_RATE_LIMIT` | `60/minute` | per-IP throttle, protecting the free routing and geocoding services |
| `TRUSTED_PROXY_COUNT` | `0` | reverse proxies in front of the app; the throttle trusts only that many `X-Forwarded-For` hops |
| `DJANGO_DEBUG` | `false` | set to `true` for Django debug pages |
| `DJANGO_SECRET_KEY` | random per process | the app has no sessions, auth or signed data, so a per-process key is safe; set one if you add any |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | comma-separated |
| `DJANGO_BEHIND_TLS_PROXY` | `false` | trust `X-Forwarded-Proto` so `map.url` is `https` behind a TLS proxy |
| `LOG_LEVEL` | `INFO` | upstream failures are logged as warnings |

## Tests

```bash
uv run python manage.py test
uv run ruff check . && uv run ruff format --check .
uv run basedpyright
```

The tests cover the optimizer (known cases, unreachable routes, and the brute-force comparison) and the API end to end with the routing service stubbed out: a full plan with its map page, a start with no station nearby, a gap longer than the range, an upstream outage, every input error, and HTML errors on the map page. basedpyright type-checks the code with the Django and DRF stubs. CI runs all of these on every push.

Run in production with any WSGI server, for example `gunicorn config.wsgi --workers 3`.

## Limits and trade-offs

- **Stations sit at town centers.** The price file only gives a town, so every station in a town shares one point, and each stop says `"location_precision": "city_center"`. Exact exits would need about 3,900 geocoder calls, which Nominatim's policy rules out for bulk use.
- **Same-named towns.** 437 stations are in a town whose name is shared by another town in the same state. The fuel rack picks the right one in 13 of 14 spot checks against the exit in the address; the miss was Holladay, TN, where neither town has a population on record. That is roughly 0.5% of all stations.
- **Stops near the start.** A station up to 10 miles down the route counts as being at the start, so the plan ignores the few miles driven to reach it.
- **Free demo servers.** OSRM's and Nominatim's public servers allow one request per second. The client spaces its calls and caches results for 7 days, so repeat trips cost nothing. That one request per second is shared by all clients, so one client sending many uncached trips can make others get quick 503s. A per-client budget for uncached trips would fix that; a self-hosted OSRM (`OSRM_BASE_URL`, `UPSTREAM_MIN_INTERVAL_SECONDS=0`) removes the limit.
- **One process vs many.** The file cache and DRF's throttle are fine for one server. With several hosts, point `CACHES` at Redis so the throttle, the upstream spacing and the route cache are shared.
- **TLS.** `check --deploy` still flags HSTS and the HTTPS redirect, which belong to whatever terminates TLS in front of the app.
- **Gaps in the price file.** Hawaii has no road connection, Alaska and DC have no stations, and I-5 north of San Francisco has none for 549 miles, so those trips return clear 422 errors.

## Data and credits

- Fuel prices: the provided OPIS file (`data/fuel-prices.csv`).
- Place names: [GeoNames](https://www.geonames.org/) (CC BY 4.0), prepared with `build_places`.
- Routing: [OSRM](https://project-osrm.org/) on OpenStreetMap data. Geocoding fallback: [Nominatim](https://nominatim.org/). Map tiles: © OpenStreetMap contributors.
