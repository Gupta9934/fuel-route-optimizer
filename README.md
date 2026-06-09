<div align="center">

# ⛽ FuelRoute Optimizer

### Cost-optimal fuel-stop planner for any US driving route

_One routing call — complete route, cheapest fuel stops, and total fuel cost._

**Django 6 · Django REST Framework · OSRM · Leaflet · Three.js**

</div>

---

## 1. Overview

Given two US locations (start and finish), the app does the following:

1. **Calculates a route** using a free routing API (OSRM) exactly **1 external call**.
2. **Finds optimal fuel stops** along that route to **minimize total fuel cost**.
3. Assumes a vehicle with a **maximum range of 500 miles** and **fuel efficiency of 10 miles/gallon** so longer routes display **multiple fuel stops**.
4. **Calculates the total cost** of fuel for the trip using retail prices from the provided CSV file.
5. Renders everything on a **stunning, interactive map UI** (Three.js globe + Leaflet dark map).

> **Design goal:** The API must be fast and must not make repeated calls to the routing service. Every trip results in exactly **1 OSRM call** (cached thereafter), while station matching and optimization happen entirely **locally zero additional map calls**.

---

## 2. How It Works (Approach & Algorithm)

```
  start, finish (text)
        │
        ▼
 ┌──────────────┐   offline us_cities.csv (fast path)  ┌─────────────────┐
 │  Geocoding   │ ───────────────────────────────────▶ │  lat / lon      │
 │  (cached)    │   fallback → Nominatim (free)         │  USA bbox check │
 └──────────────┘                                       └─────────────────┘
        │
        ▼
 ┌──────────────┐   EXACTLY 1 GET call (cached)
 │  OSRM route  │ ──────────────────────────────▶ full polyline + distance
 └──────────────┘
        │
        ▼
 ┌────────────────────┐   in-memory numpy, NO API
 │ Station matching   │   bounding-box prefilter + vectorized haversine
 │ (corridor ≤ 8 mi)  │ ───────────────────────────────▶ candidate stations on route
 └────────────────────┘
        │
        ▼
 ┌────────────────────┐   capacity-constrained greedy (optimal)
 │  Fuel optimizer    │ ───────────────────────────────▶ stops + gallons + total cost
 └────────────────────┘
        │
        ▼
        JSON  →  Leaflet map + Three.js arc + cost summary
```

### a) Geocoding (Offline-First)

To convert start/finish locations to latitude and longitude, the app first tries the **bundled `data/us_cities.csv`** (~29,700 US cities, **99.8% coverage**) no network required. If no match is found, it falls back to **Nominatim** (free, no API key required). Both are cached.

### b) Routing — Exactly 1 Call

The app uses the **OSRM public demo server** (`router.project-osrm.org`) free, no API key needed. A single GET request returns the complete route geometry and distance. The result is **cached by coordinate key**, so repeat queries result in **0 additional calls**.

### c) Station Matching — Fully Local

Since the CSV contains only city/state (no lat/lon), all stations are **offline-geocoded at load time** and stored in the database with their coordinates. At request time, all stations are loaded into **in-memory NumPy arrays** (singleton). For each station, a **bounding-box prefilter** followed by **vectorized Haversine distance calculation** identifies candidates within an 8-mile corridor of the route. **No map API calls are made.**

### d) Optimizer — Classic Look-Ahead Greedy (Optimal)

This is the standard optimal greedy solution for the **capacity-constrained gas station problem**:

- Total fuel required = `distance / 10` gallons (at 10 mpg).
- **Initial fill:** Fill the tank at the cheapest station within 500 miles of the origin.
- At each stop: if a **cheaper** station exists within range ahead, buy only enough fuel to reach it. Otherwise, **fill the tank completely** and drive to the cheapest reachable station.
- If the gap between two consecutive reachable stations exceeds **500 miles**, the route is declared **infeasible** and the API returns a clear error.

The greedy strategy of "always defer buying fuel to the cheapest reachable station" is provably cost-minimal when fuel prices vary by location.

**Performance:** End-to-end matching and optimization across ~6,600 stations runs in approximately **3 ms** (NumPy vectorized).

---

## 3. Folder Structure

```
fuel-route-optimizer/
│
├── manage.py                     # Django entry point
├── requirements.txt              # pinned dependencies
├── .env.example                  # config sample (copy → .env)
├── .gitignore
├── README.md
│
├── config/                       # project settings
│   ├── settings.py               # DRF, cache, CORS, domain config (range/mpg/urls)
│   ├── urls.py                   # admin/, api/, "" → index.html
│   ├── wsgi.py  /  asgi.py
│   └── __init__.py
│
├── fuelroute/                    # main app
│   ├── models.py                 # FuelStation (opis_id, price, lat, lon, …)
│   ├── serializers.py            # RouteRequestSerializer (start, finish)
│   ├── views.py                  # RouteView (POST /api/route/), health
│   ├── urls.py                   # health/, route/
│   ├── admin.py  /  apps.py
│   ├── tests.py                  # 7 unit tests (optimizer + geo)
│   │
│   ├── services/                 # business logic (framework-independent)
│   │   ├── geo.py                # haversine, downsample (numpy)
│   │   ├── geocoding.py          # offline us_cities + Nominatim fallback
│   │   ├── routing.py            # OSRM single-call client
│   │   ├── station_index.py      # in-memory station index (singleton)
│   │   └── optimizer.py          # capacity-constrained greedy
│   │
│   ├── management/commands/
│   │   └── load_fuel_data.py     # CSV → geocode → DB (bulk_create)
│   │
│   └── migrations/
│       └── 0001_initial.py
│
├── data/
│   ├── fuel-prices-for-be-assessment.csv   # provided price list
│   └── us_cities.csv                       # offline geocoder (bundled)
│
├── frontend/
│   ├── templates/index.html      # hero + search + results
│   └── static/
│       ├── css/styles.css        # "mission-control" dark theme
│       └── js/
│           ├── globe.js          # Three.js animated globe + route arc
│           └── app.js            # fetch + Leaflet map + counters
│
└── postman/
    └── FuelRouteOptimizer.postman_collection.json
```

---

## 4. Setup — VS Code + Windows

> **Prerequisite:** Python 3.11+ must be installed ([python.org](https://www.python.org/downloads/), make sure to check "Add to PATH"). An internet connection is required for OSRM routing and map tiles.

Open the project folder in VS Code → **Terminal → New Terminal** (PowerShell), then run:

```powershell
# 1) Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# (If PowerShell blocks script execution, run this once first:)
#   Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned

# 2) Install dependencies
pip install -r requirements.txt

# 3) (Optional) Copy config — the default values work out of the box
copy .env.example .env

# 4) Run database migrations
python manage.py migrate

# 5) Load fuel data (CSV → geocode → DB). Takes ~10–20 seconds on first run.
python manage.py load_fuel_data --clear

# 6) Start the development server
python manage.py runserver
```

Open your browser and navigate to 👉 **http://127.0.0.1:8000/**

> **Note:** `load_fuel_data` uses `data/fuel-prices-for-be-assessment.csv` by default. To use a custom CSV file, run: `python manage.py load_fuel_data --csv path\to\file.csv --clear`

### macOS / Linux

The steps are identical — only the activation command differs: use `source .venv/bin/activate` instead.

---

## 5. API Documentation

Base URL: `http://127.0.0.1:8000`

### `GET /api/health/`

Liveness check -> returns server status and the number of stations loaded.

```json
{
  "status": "ok",
  "stations_loaded": 6614,
  "vehicle": { "range_miles": 500, "mpg": 10 }
}
```

### `POST /api/route/`

**Request body:**

```json
{ "start": "New York, NY", "finish": "Chicago, IL" }
```

**Response (200) trimmed:**

```json
{
  "request": { "start": "New York, NY", "finish": "Chicago, IL" },
  "endpoints": {
    "start": { "lat": 40.71, "lon": -74.0, "label": "New York, NY" },
    "finish": { "lat": 41.85, "lon": -87.65, "label": "Chicago, IL" }
  },
  "route": {
    "geometry": { "type": "LineString", "coordinates": [[-74.0, 40.71], "…"] },
    "bbox": [-87.65, 40.71, -74.0, 41.85],
    "distance_miles": 790.6,
    "duration_seconds": 43200
  },
  "summary": {
    "feasible": true,
    "total_distance_miles": 790.6,
    "total_gallons": 79.06,
    "total_cost_usd": 246.31,
    "num_fuel_stops": 2,
    "stops": [
      {
        "name": "…",
        "city": "…",
        "state": "OH",
        "latitude": 41.1,
        "longitude": -81.5,
        "price_per_gallon": 3.099,
        "gallons_purchased": 50.0,
        "cost_usd": 154.95,
        "distance_along_miles": 410.2,
        "is_initial_fill": false
      }
    ],
    "currency": "USD",
    "vehicle": { "range_miles": 500, "mpg": 10 },
    "stations_considered": 127
  },
  "assumptions": ["…"],
  "timings_ms": {
    "geocode_ms": 0.4,
    "routing_ms": 380.2,
    "station_match_ms": 2.7,
    "optimize_ms": 0.3,
    "total_ms": 383.6
  }
}
```

**Error responses:**

| Status | When                                     | Shape                                          |
| ------ | ---------------------------------------- | ---------------------------------------------- |
| `400`  | Missing start/finish or geocoding failed | `{ "error": "…" }`                             |
| `422`  | Route infeasible (gap > 500 miles)       | `{ "error": "…", "largest_gap_miles": 612.0 }` |
| `502`  | Routing service unavailable              | `{ "error": "…" }`                             |

---

## 6. Testing with Postman

1. Open Postman → **Import** → select `postman/FuelRouteOptimizer.postman_collection.json`.
2. The collection variable `base_url` is pre-set to `http://127.0.0.1:8000`.
3. Make sure the server is running (`python manage.py runserver`), then:
   - **Health check** → `GET {{base_url}}/api/health/` → verify `stations_loaded` is non-zero.
   - **Optimize route** → `POST {{base_url}}/api/route/` → add start/finish to the request body and click **Send**.
4. Try different city pairs (NYC → Chicago, LA → Las Vegas, etc.). Example chips are also available in the browser UI.

> Quick test without Postman (PowerShell):
>
> ```powershell
> curl -Method POST http://127.0.0.1:8000/api/route/ -ContentType "application/json" -Body '{"start":"Dallas, TX","finish":"Denver, CO"}'
> ```

---

## 7. Running Tests

```powershell
python manage.py test
```

The 7 test cases cover: the greedy optimizer (cheapest-first selection, full-tank fallback, infeasibility detection) and Haversine/geo math utilities.

---

## 8. Design Decisions

- **Free, key-less services:** OSRM (routing), Nominatim (geocoding fallback), CartoDB dark tiles, and OpenStreetMap. No API keys or billing required.
- **1 routing call guarantee:** Both station matching and optimization run locally. Routing results are cached by coordinate key repeat trips result in 0 additional calls.
- **CSV had no lat/lon data** solved by offline geocoding all stations at load time using `us_cities.csv`, so no geocoding is ever needed at request time.
- **NumPy only (no SciPy)** lighter installation on Windows; vectorized Haversine is fast enough for this dataset.
- **The `services/` layer is framework-independent** easy to test in isolation and maintain.
- **UI:** Three.js animated globe (draws a great-circle arc for the route), Leaflet dark map with price-colored markers (green = cheapest → red = most expensive), animated cost counter, fully responsive layout.

---

## 9. Assumptions

- All fuel is purchased along the route; total fuel required = `distance / mpg`.
- The price for the initial fill is based on the cheapest station within range of the origin.
- A station is considered "on route" only if it lies within 8 miles of the route polyline.
- Only US stations are included (Canadian rows from the CSV are filtered out).
- The tank is assumed to start empty (worst-case, conservative cost estimate).

---

## 10. Troubleshooting

| Problem                          | Fix                                                                                          |
| -------------------------------- | -------------------------------------------------------------------------------------------- |
| PowerShell blocks `Activate.ps1` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and try again                      |
| `stations_loaded: 0`             | Make sure you ran `python manage.py load_fuel_data --clear`                                  |
| Map is blank / route not showing | Check your internet connection (OSRM and map tiles require online access)                    |
| `502` error                      | The OSRM demo server is busy — wait a moment and retry                                       |
| Globe not rendering              | Old GPU or WebGL disabled — the page will still function with a gradient background fallback |

---

<div align="center">

**Built with care.** Django + DRF backend · NumPy optimizer · Three.js + Leaflet frontend.

</div>
