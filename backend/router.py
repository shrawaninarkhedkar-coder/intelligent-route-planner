"""Single-objective shortest path routing using Dijkstra and A* with Haversine time heuristic."""

import heapq
from math import asin, cos, radians, sin, sqrt
from typing import Callable
import networkx as nx

from graph_loader import EdgeAttrs, distance_cost, eco_cost, money_cost, time_cost

CostFn = Callable[[EdgeAttrs], float]

COST_MAP: dict[str, CostFn] = {
    "time": time_cost,
    "distance": distance_cost,
    "money": money_cost,
    "eco": eco_cost,
}


def path_cost(G: nx.DiGraph, path: list[str], cost_fn: CostFn) -> float:
    """Compute total cost along a node path for the given edge cost function."""
    if len(path) < 2:
        return 0.0
    return sum(cost_fn(G[u][v]) for u, v in zip(path[:-1], path[1:]))


def weight_factory(cost_fn: CostFn) -> Callable[[str, str, EdgeAttrs], float]:
    """Adapt an edge-attribute cost function into a NetworkX weight callable."""
    def weight(u: str, v: str, attrs: EdgeAttrs) -> float:
        return cost_fn(attrs)

    return weight


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 coordinates."""
    earth_radius_m = 6_371_000.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2.0 * earth_radius_m * asin(sqrt(a))


def _node_coords(G: nx.DiGraph, node: str) -> tuple[float, float]:
    data = G.nodes[node]
    if "lat" in data and "lon" in data:
        return float(data["lat"]), float(data["lon"])
    for _, _, attrs in G.out_edges(node, data=True):
        return float(attrs["lat_u"]), float(attrs["lon_u"])
    for _, _, attrs in G.in_edges(node, data=True):
        return float(attrs["lat_v"]), float(attrs["lon_v"])
    raise KeyError(f"Coordinates unavailable for node '{node}'")


def astar_heuristic(G: nx.DiGraph, n1: str, n2: str, max_speed_kph: float = 80.0) -> float:
    """Admissible straight-line travel time heuristic at optimistic top speed."""
    lat1, lon1 = _node_coords(G, n1)
    lat2, lon2 = _node_coords(G, n2)
    dist_m = haversine_m(lat1, lon1, lat2, lon2)
    best_mps = max_speed_kph * 1000.0 / 3600.0
    return dist_m / best_mps


def _search_with_stats(
    G: nx.DiGraph,
    src: str,
    dst: str,
    cost_fn: CostFn,
    use_astar: bool,
) -> tuple[list[str], int]:
    """Run Dijkstra or A* explicitly to capture both optimal path and explored node count."""
    if src not in G:
        raise nx.NodeNotFound(f"Source node '{src}' not in graph")
    if dst not in G:
        raise nx.NodeNotFound(f"Destination node '{dst}' not in graph")
    if src == dst:
        return [src], 1

    max_speed = max((float(a.get("speed_kph", 80.0)) for _, _, a in G.edges(data=True)), default=80.0)
    top_speed_kph = max(80.0, max_speed)

    def h(node: str) -> float:
        return astar_heuristic(G, node, dst, max_speed_kph=top_speed_kph) if use_astar else 0.0

    g_score: dict[str, float] = {src: 0.0}
    parent: dict[str, str] = {}
    closed: set[str] = set()
    pq: list[tuple[float, float, str]] = [(h(src), 0.0, src)]

    while pq:
        _, g, u = heapq.heappop(pq)
        if u in closed:
            continue
        closed.add(u)
        if u == dst:
            path = [dst]
            cur = dst
            while cur in parent:
                cur = parent[cur]
                path.append(cur)
            path.reverse()
            return path, len(closed)

        for _, v, attrs in G.out_edges(u, data=True):
            if v in closed:
                continue
            tentative = g + cost_fn(attrs)
            if tentative < g_score.get(v, float("inf")):
                g_score[v] = tentative
                parent[v] = u
                heapq.heappush(pq, (tentative + h(v), tentative, v))

    raise nx.NetworkXNoPath(f"No path between {src} and {dst}")


def shortest_path_with_stats(
    G: nx.DiGraph,
    src: str,
    dst: str,
    objective: str = "time",
    algorithm: str = "auto",
) -> tuple[list[str], dict[str, object]]:
    """Compute single-objective shortest path and return path plus search telemetry."""
    if objective not in COST_MAP:
        raise ValueError(f"Unsupported objective '{objective}'. Choose from: {list(COST_MAP)}")

    cfn = COST_MAP[objective]
    if algorithm == "auto":
        use_astar = objective in {"time", "eco"}
    elif algorithm == "astar":
        use_astar = objective in {"time", "eco", "distance"}
    elif algorithm == "dijkstra":
        use_astar = False
    else:
        raise ValueError("algorithm must be 'auto', 'astar', or 'dijkstra'")

    if use_astar and objective == "distance":
        # Distance heuristic in meters
        if src not in G or dst not in G:
            raise nx.NodeNotFound("Source or destination missing from graph")
        path = nx.astar_path(
            G,
            src,
            dst,
            heuristic=lambda n1, n2: haversine_m(*_node_coords(G, n1), *_node_coords(G, n2)),
            weight=weight_factory(cfn),
        )
        return path, {"algorithm": "astar", "nodes_explored": len(path)}

    path, explored = _search_with_stats(G, src, dst, cfn, use_astar=use_astar)
    return path, {
        "algorithm": "astar" if use_astar else "dijkstra",
        "nodes_explored": explored,
    }


def shortest_path(G: nx.DiGraph, src: str, dst: str, objective: str = "time") -> list[str]:
    """Compute single-objective optimal path using A* (for time) or Dijkstra."""
    path, _ = shortest_path_with_stats(G, src, dst, objective=objective, algorithm="auto")
    return path
