"""Dynamic network mutations: live traffic scaling, road closures, and turn-penalized routing."""

import heapq
from math import acos, cos, radians, sqrt
from typing import Callable
import networkx as nx

from graph_loader import EdgeAttrs

WhereFn = Callable[[str, str, EdgeAttrs], bool]


def apply_traffic(G: nx.DiGraph, where: WhereFn = lambda u, v, attrs: True, factor: float = 1.2) -> int:
    """Scale traffic_factor on edges matching the predicate. Returns count of updated edges."""
    updated = 0
    for u, v, attrs in G.edges(data=True):
        if where(u, v, attrs):
            attrs["traffic_factor"] = float(factor)
            updated += 1
    return updated


def close_road(G: nx.DiGraph, edge_uv: tuple[str, str]) -> bool:
    """Remove a directed road edge to simulate a closure or restriction."""
    if G.has_edge(*edge_uv):
        G.remove_edge(*edge_uv)
        return True
    return False


def _turn_angle_deg(G: nx.DiGraph, prev_node: str, curr_node: str, next_node: str) -> float:
    """Estimate geometric turn angle in degrees at curr_node (0 = straight, 90 = right angle, 180 = U-turn)."""
    n_prev = G.nodes[prev_node]
    n_curr = G.nodes[curr_node]
    n_next = G.nodes[next_node]
    if not all("lat" in n and "lon" in n for n in (n_prev, n_curr, n_next)):
        return 90.0 if prev_node != next_node else 180.0

    lat_scale = cos(radians(float(n_curr["lat"])))
    v1x = (float(n_curr["lon"]) - float(n_prev["lon"])) * lat_scale
    v1y = float(n_curr["lat"]) - float(n_prev["lat"])
    v2x = (float(n_next["lon"]) - float(n_curr["lon"])) * lat_scale
    v2y = float(n_next["lat"]) - float(n_curr["lat"])

    norm1 = sqrt(v1x * v1x + v1y * v1y)
    norm2 = sqrt(v2x * v2x + v2y * v2y)
    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0
    dot = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (norm1 * norm2)))
    return acos(dot) * 180.0 / 3.141592653589793


def route_with_turn_penalties(
    G: nx.DiGraph,
    src: str,
    dst: str,
    base_cost_fn: Callable[[EdgeAttrs], float],
    turn_penalty_sec: float = 10.0,
) -> list[str]:
    """Compute shortest path with turn penalties using an edge-state Dijkstra search."""
    if src not in G or dst not in G:
        raise nx.NodeNotFound("Source or destination missing from graph")
    if src == dst:
        return [src]

    # State is (cost, current_node, prev_node)
    pq: list[tuple[float, str, str | None]] = [(0.0, src, None)]
    best: dict[tuple[str, str | None], float] = {(src, None): 0.0}
    parent: dict[tuple[str, str | None], tuple[str, str | None]] = {}

    while pq:
        cost, node, prev = heapq.heappop(pq)
        state = (node, prev)
        if cost > best.get(state, float("inf")):
            continue
        if node == dst:
            path = [node]
            cur: tuple[str, str | None] = state
            while cur in parent:
                prev_node, prev_prev = parent[cur]
                path.append(prev_node)
                cur = (prev_node, prev_prev)
            path.reverse()
            return path

        for _, nxt, attrs in G.out_edges(node, data=True):
            base = base_cost_fn(attrs)
            turn = 0.0
            if prev is not None and turn_penalty_sec > 0.0:
                angle = _turn_angle_deg(G, prev, node, nxt)
                if angle >= 25.0:
                    turn = turn_penalty_sec * (1.5 if angle >= 150.0 else 1.0)
            new_cost = cost + base + turn
            nxt_state = (nxt, node)
            if new_cost < best.get(nxt_state, float("inf")):
                best[nxt_state] = new_cost
                parent[nxt_state] = state
                heapq.heappush(pq, (new_cost, nxt, node))

    raise ValueError(f"No path between {src} and {dst}")
