"""Loads the road network CSV into a weighted directed NetworkX graph and defines edge cost functions."""

import csv
from pathlib import Path
from typing import Any
import networkx as nx

EdgeAttrs = dict[str, Any]


def resolve_csv_path(csv_path: str | Path = "roads.csv") -> Path:
    """Resolve CSV path directly or relative to the backend directory."""
    path = Path(csv_path)
    if path.exists():
        return path
    local_path = Path(__file__).resolve().parent / path
    if local_path.exists():
        return local_path
    raise FileNotFoundError(f"Road network CSV not found: {csv_path}")


def load_graph(csv_path: str | Path = "roads.csv") -> nx.DiGraph:
    """Load directed road graph from CSV with node coordinates and edge attributes."""
    resolved = resolve_csv_path(csv_path)
    G = nx.DiGraph()
    with resolved.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            u, v = row["u"], row["v"]
            lat_u, lon_u = float(row["lat_u"]), float(row["lon_u"])
            lat_v, lon_v = float(row["lat_v"]), float(row["lon_v"])
            distance_m = float(row["distance_m"])
            speed_kph = float(row["speed_kph"])
            attrs: EdgeAttrs = {
                "lat_u": lat_u,
                "lon_u": lon_u,
                "lat_v": lat_v,
                "lon_v": lon_v,
                "distance_m": distance_m,
                "speed_kph": speed_kph,
                "toll": int(row["toll"]),
                "one_way": int(row["one_way"]),
                "road_class": row["road_class"],
                "traffic_factor": 1.0,
                "base_sec": distance_m / (speed_kph * 1000.0 / 3600.0),
            }
            G.add_node(u, lat=lat_u, lon=lon_u)
            G.add_node(v, lat=lat_v, lon=lon_v)
            G.add_edge(u, v, **attrs)
    return G


def time_cost(e: EdgeAttrs) -> float:
    """Dynamic travel time in seconds scaled by traffic_factor."""
    return float(e["base_sec"]) * float(e.get("traffic_factor", 1.0))


def distance_cost(e: EdgeAttrs) -> float:
    """Edge length in meters."""
    return float(e["distance_m"])


def money_cost(e: EdgeAttrs) -> float:
    """Toll gate count / monetary proxy."""
    return float(e["toll"])


def eco_cost(e: EdgeAttrs) -> float:
    """Eco-friendly proxy: travel time weighted by road-class efficiency factor."""
    factor = 0.9 if e.get("road_class") == "primary" else 1.0
    return time_cost(e) * factor
