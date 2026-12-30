"""Multi-criteria routing via weighted scalarization and Pareto-optimal path filtering."""

from typing import Callable
import networkx as nx

from graph_loader import EdgeAttrs, distance_cost, eco_cost, money_cost, time_cost
from router import path_cost


def weighted_cost(attrs: EdgeAttrs, a: float = 1.0, b: float = 0.0, c: float = 0.0) -> float:
    """Weighted sum objective: alpha*time_sec + beta*distance_km + gamma*tolls."""
    return a * time_cost(attrs) + b * (distance_cost(attrs) / 1000.0) + c * money_cost(attrs)


def route_weighted(G: nx.DiGraph, src: str, dst: str, a: float = 1.0, b: float = 0.2, c: float = 5.0) -> list[str]:
    """Compute shortest path under a weighted multi-criteria cost function."""
    weight_fn = lambda u, v, attrs: weighted_cost(attrs, a, b, c)
    return nx.shortest_path(G, src, dst, weight=weight_fn)


def k_shortest_paths(
    G: nx.DiGraph,
    src: str,
    dst: str,
    k: int = 5,
    weight_fn: Callable[[str, str, EdgeAttrs], float] | None = None,
) -> list[list[str]]:
    """Return up to k simple shortest paths ordered by weight_fn."""
    w = weight_fn or (lambda u, v, attrs: time_cost(attrs))
    paths: list[list[str]] = []
    for path in nx.shortest_simple_paths(G, src, dst, weight=w):
        paths.append(path)
        if len(paths) >= k:
            break
    return paths


def pareto_routes(
    G: nx.DiGraph,
    src: str,
    dst: str,
    k: int = 8,
) -> list[tuple[list[str], tuple[float, float, float]]]:
    """Find non-dominated Pareto routes across (time_sec, distance_m, tolls)."""
    candidates: list[list[str]] = []
    seen_paths: set[tuple[str, ...]] = set()

    def collect(weight_fn: Callable[[str, str, EdgeAttrs], float], limit: int) -> None:
        try:
            for p in k_shortest_paths(G, src, dst, k=limit, weight_fn=weight_fn):
                key = tuple(p)
                if key not in seen_paths:
                    seen_paths.add(key)
                    candidates.append(p)
        except nx.NetworkXNoPath:
            return

    # Combine time-ranked and toll-penalized candidates so non-toll trade-offs appear
    collect(lambda u, v, attrs: time_cost(attrs), k)
    collect(lambda u, v, attrs: weighted_cost(attrs, a=1.0, b=0.0, c=40.0), max(3, k // 2))
    collect(lambda u, v, attrs: distance_cost(attrs), max(3, k // 2))

    scored: list[tuple[list[str], tuple[float, float, float]]] = []
    for p in candidates:
        t = path_cost(G, p, time_cost)
        d = path_cost(G, p, distance_cost)
        m = path_cost(G, p, money_cost)
        scored.append((p, (t, d, m)))

    pareto: list[tuple[list[str], tuple[float, float, float]]] = []
    for p, vec in scored:
        dominated = any(
            q != p
            and all(vq <= v + 1e-9 for vq, v in zip(vecq, vec))
            and any(vq < v - 1e-9 for vq, v in zip(vecq, vec))
            for q, vecq in scored
        )
        if not dominated:
            pareto.append((p, vec))

    pareto.sort(key=lambda item: (item[1][0], item[1][2], item[1][1]))
    return pareto[:k]


def route_metrics(G: nx.DiGraph, path: list[str]) -> dict[str, float | int]:
    """Compute time, distance, tolls, and eco score for a route."""
    return {
        "eta_sec": round(path_cost(G, path, time_cost), 2),
        "distance_m": round(path_cost(G, path, distance_cost), 2),
        "tolls": int(round(path_cost(G, path, money_cost))),
        "eco_score": round(path_cost(G, path, eco_cost), 2),
    }
