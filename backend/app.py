"""FastAPI routing service exposing /route, /alternatives, /graph, and /health."""

from pathlib import Path
import sys
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import networkx as nx
from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from data_builder import write_grid
from dynamics import _turn_angle_deg, apply_traffic, close_road, route_with_turn_penalties
from graph_loader import distance_cost, eco_cost, load_graph, money_cost, time_cost
from multicriteria import pareto_routes, route_metrics, route_weighted, weighted_cost
from router import COST_MAP, shortest_path_with_stats

CSV_PATH = BACKEND_DIR / "roads.csv"
if not CSV_PATH.exists():
    write_grid(output_path=CSV_PATH)

app = FastAPI(
    title="Intelligent Route Planner API",
    version="1.0.0",
    description="Graph-based multi-objective routing service with live traffic, closures, and turn penalties.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

G = load_graph(CSV_PATH)


class RouteReq(BaseModel):
    src: str
    dst: str
    objective: Literal["time", "distance", "money", "eco", "weighted"] = "time"
    algorithm: Literal["auto", "dijkstra", "astar"] = "auto"
    alpha: float = Field(default=1.0, ge=0.0)
    beta: float = Field(default=0.2, ge=0.0)
    gamma: float = Field(default=5.0, ge=0.0)
    traffic_edges: list[tuple[str, str]] = Field(default_factory=list)
    traffic_factor: float = Field(default=1.5, ge=0.1, le=10.0)
    close_edges: list[tuple[str, str]] = Field(default_factory=list)
    turn_penalty_sec: float = Field(default=0.0, ge=0.0, le=120.0)
    avoid_tolls: bool = False


def path_to_geojson(graph: nx.DiGraph, path: list[str]) -> dict[str, object]:
    """Convert a node path into a GeoJSON Feature (LineString or Point if single node)."""
    if not path:
        return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": []}}
    if len(path) == 1:
        node = graph.nodes[path[0]]
        return {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [node["lon"], node["lat"]]},
        }
    coords = []
    for u, v in zip(path[:-1], path[1:]):
        e = graph[u][v]
        coords.append([e["lon_u"], e["lat_u"]])
    last = graph[path[-2]][path[-1]]
    coords.append([last["lon_v"], last["lat_v"]])
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coords},
    }


def _count_turns_and_penalty(graph: nx.DiGraph, path: list[str], turn_penalty_sec: float) -> tuple[int, float]:
    if len(path) < 3 or turn_penalty_sec <= 0.0:
        turns = sum(
            1
            for a, b, c in zip(path[:-2], path[1:-1], path[2:])
            if _turn_angle_deg(graph, a, b, c) >= 25.0
        ) if len(path) >= 3 else 0
        return turns, 0.0

    turns = 0
    total_penalty = 0.0
    for a, b, c in zip(path[:-2], path[1:-1], path[2:]):
        angle = _turn_angle_deg(graph, a, b, c)
        if angle >= 25.0:
            turns += 1
            total_penalty += turn_penalty_sec * (1.5 if angle >= 150.0 else 1.0)
    return turns, total_penalty


def _build_segments(graph: nx.DiGraph, path: list[str]) -> list[dict[str, object]]:
    segments = []
    for u, v in zip(path[:-1], path[1:]):
        e = graph[u][v]
        segments.append(
            {
                "u": u,
                "v": v,
                "distance_m": round(e["distance_m"], 1),
                "speed_kph": e["speed_kph"],
                "traffic_factor": round(e.get("traffic_factor", 1.0), 2),
                "time_sec": round(time_cost(e), 2),
                "toll": e["toll"],
                "one_way": bool(e["one_way"]),
                "road_class": e["road_class"],
            }
        )
    return segments


@app.get("/health")
def health() -> dict[str, object]:
    """Return service health and graph size."""
    return {
        "status": "ok",
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
    }


@app.get("/graph")
def get_graph() -> dict[str, object]:
    """Return full road network nodes and directed edges for map rendering."""
    nodes = [
        {"id": node_id, "lat": attrs["lat"], "lon": attrs["lon"]}
        for node_id, attrs in sorted(G.nodes(data=True))
    ]
    edges = [
        {
            "u": u,
            "v": v,
            "lat_u": attrs["lat_u"],
            "lon_u": attrs["lon_u"],
            "lat_v": attrs["lat_v"],
            "lon_v": attrs["lon_v"],
            "distance_m": attrs["distance_m"],
            "speed_kph": attrs["speed_kph"],
            "toll": attrs["toll"],
            "one_way": attrs["one_way"],
            "road_class": attrs["road_class"],
            "base_sec": round(attrs["base_sec"], 2),
        }
        for u, v, attrs in G.edges(data=True)
    ]
    return {"nodes": nodes, "edges": edges}


@app.post("/route")
def route(req: RouteReq) -> dict[str, object]:
    """Compute optimal route with dynamic traffic, road closures, tolls, and turn penalties."""
    t0 = time.perf_counter()
    if req.src not in G or req.dst not in G:
        raise HTTPException(status_code=404, detail="Source or destination node not found in graph")

    H = G.copy()

    for uv in req.traffic_edges:
        edge_tuple = tuple(uv)
        apply_traffic(H, where=lambda u, v, a, target=edge_tuple: (u, v) == target, factor=req.traffic_factor)

    for uv in req.close_edges:
        close_road(H, tuple(uv))

    if req.avoid_tolls:
        toll_edges = [(u, v) for u, v, attrs in H.edges(data=True) if attrs.get("toll", 0) > 0]
        for edge_uv in toll_edges:
            close_road(H, edge_uv)

    try:
        if req.turn_penalty_sec > 0.0:
            if req.objective == "weighted":
                base_fn = lambda attrs: weighted_cost(attrs, req.alpha, req.beta, req.gamma)
            else:
                base_fn = COST_MAP[req.objective]
            path = route_with_turn_penalties(H, req.src, req.dst, base_fn, turn_penalty_sec=req.turn_penalty_sec)
            algo_stats: dict[str, object] = {"algorithm": "turn-aware-dijkstra", "nodes_explored": len(path)}
        elif req.objective == "weighted":
            path = route_weighted(H, req.src, req.dst, req.alpha, req.beta, req.gamma)
            algo_stats = {"algorithm": "weighted-dijkstra", "nodes_explored": len(path)}
        else:
            path, algo_stats = shortest_path_with_stats(H, req.src, req.dst, req.objective, algorithm=req.algorithm)
    except (nx.NetworkXNoPath, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"No feasible route found: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    metrics = route_metrics(H, path)
    turns_count, turn_penalty_total = _count_turns_and_penalty(H, path, req.turn_penalty_sec)
    eta_with_turns = round(float(metrics["eta_sec"]) + turn_penalty_total, 1)

    return {
        "path": path,
        "eta_sec": eta_with_turns,
        "base_eta_sec": round(float(metrics["eta_sec"]), 1),
        "turn_penalty_total_sec": round(turn_penalty_total, 1),
        "turns_count": turns_count,
        "distance_m": round(float(metrics["distance_m"]), 1),
        "tolls": int(metrics["tolls"]),
        "eco_score": round(float(metrics["eco_score"]), 1),
        "geojson": path_to_geojson(H, path),
        "segments": _build_segments(H, path),
        "stats": {
            **algo_stats,
            "compute_ms": elapsed_ms,
        },
    }


@app.get("/alternatives")
def alternatives(
    src: str = Query(..., description="Origin node ID"),
    dst: str = Query(..., description="Destination node ID"),
    k: int = Query(5, ge=1, le=12, description="Max Pareto alternatives"),
) -> list[dict[str, object]]:
    """Return Pareto-optimal route alternatives trading off time, distance, and tolls."""
    if src not in G or dst not in G:
        raise HTTPException(status_code=404, detail="Source or destination node not found in graph")
    pareto = pareto_routes(G, src, dst, k=k)
    return [
        {
            "path": p,
            "time_sec": round(t, 1),
            "dist_m": round(d, 1),
            "tolls": int(m),
            "eco_score": round(route_metrics(G, p)["eco_score"], 1),
            "geojson": path_to_geojson(G, p),
        }
        for p, (t, d, m) in pareto
    ]
