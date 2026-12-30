# Intelligent Route Planner Using Graph Algorithms

A full-stack route planning system that models a road network as a weighted directed graph and computes optimal routes across multiple objectives (**Fastest**, **Shortest**, **Lowest Toll**, **Eco-Friendly**, and **Weighted Multi-Criteria**) with **Pareto alternatives** and live dynamic constraints (**traffic congestion**, **road closures**, and **turn penalties**).

## Architecture

- **Graph Core & Algorithms (`backend/`)**
  - `data_builder.py` — Generates the synthetic 5×5 city grid (`roads.csv`) with residential streets, a high-speed primary toll avenue across row 2 (`N2_0`–`N2_4`), and a one-way diagonal shortcut (`N0_0 → N1_1`).
  - `graph_loader.py` — Loads `roads.csv` into a `networkx.DiGraph` and exposes pluggable edge cost functions (`time_cost`, `distance_cost`, `money_cost`, `eco_cost`).
  - `router.py` — Implements Dijkstra and A* search with an admissible Haversine straight-line time heuristic and search telemetry (`nodes_explored`).
  - `multicriteria.py` — Implements weighted scalarization (`α·time + β·distance_km + γ·tolls`) and Pareto non-dominated filtering over `k`-shortest paths.
  - `dynamics.py` — Supports dynamic traffic scaling, road closures, and geometric turn-angle-aware Dijkstra routing (`route_with_turn_penalties`).
  - `app.py` — FastAPI service exposing `/health`, `/graph`, `/route`, and `/alternatives`.
- **Interactive Map UI (`frontend/`)**
  - React + Vite + Leaflet (`react-leaflet`) interface with interactive node/edge picking, objective switching, multi-criteria weight sliders, live traffic & closure toggles, route telemetry, segment breakdown, and Pareto alternative comparison overlays.

## Quick Start

### 1. Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python data_builder.py
pytest -v
uvicorn app:app --reload --port 8000
```

### 2. Frontend (React + Vite + Leaflet)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/route`, `/alternatives`, `/graph`, and `/health` to `http://127.0.0.1:8000`.

## API Endpoints

- `GET /health` — Service status and graph node/edge counts.
- `GET /graph` — Full node coordinates and directed edge attributes.
- `POST /route` — Compute optimal route with `objective` (`time|distance|money|eco|weighted`), `algorithm` (`auto|astar|dijkstra`), `alpha/beta/gamma`, `traffic_edges`, `traffic_factor`, `close_edges`, `turn_penalty_sec`, and `avoid_tolls`.
- `GET /alternatives?src=N0_0&dst=N4_4&k=5` — Returns Pareto-optimal trade-off routes across `(time_sec, dist_m, tolls)`.

## Production Extensions

1. **Live Traffic Ingestion**: Feed speed tiles or time-of-day profiles into `traffic_factor`.
2. **Turn-Expanded Graphs**: Model strict turn prohibitions and signal timings at complex intersections.
3. **EV Routing**: Track battery state of charge (SoC) and charging station detours via resource-constrained label-setting.
4. **Multimodal Transit**: Support timetable edges with RAPTOR or Time-Dependent Dijkstra.
5. **Real Map Data**: Import OpenStreetMap networks via `osmnx` and snap user clicks to the nearest graph node.
