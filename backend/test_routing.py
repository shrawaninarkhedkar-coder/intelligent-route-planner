"""Comprehensive test suite for graph loading, single/multi-objective routing, dynamics, and FastAPI."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import app
from data_builder import write_grid
from dynamics import apply_traffic, close_road, route_with_turn_penalties
from graph_loader import distance_cost, eco_cost, load_graph, money_cost, time_cost
from multicriteria import pareto_routes, route_weighted
from router import path_cost, shortest_path, shortest_path_with_stats


@pytest.fixture(scope="module")
def graph():
    csv_path = BACKEND_DIR / "roads.csv"
    if not csv_path.exists():
        write_grid(output_path=csv_path)
    return load_graph(csv_path)


def test_graph_structure(graph):
    assert graph.number_of_nodes() == 25
    assert graph.has_edge("N0_0", "N1_1")
    assert not graph.has_edge("N1_1", "N0_0")  # one-way shortcut
    assert graph["N2_0"]["N2_1"]["toll"] == 1
    assert graph["N2_0"]["N2_1"]["road_class"] == "primary"


def test_fastest_not_longer_than_shortest_time(graph):
    p_fast = shortest_path(graph, "N0_0", "N4_4", "time")
    p_dist = shortest_path(graph, "N0_0", "N4_4", "distance")
    assert path_cost(graph, p_fast, time_cost) <= path_cost(graph, p_dist, time_cost) + 1e-6


def test_shortest_distance_optimal(graph):
    p_dist = shortest_path(graph, "N0_0", "N4_4", "distance")
    p_fast = shortest_path(graph, "N0_0", "N4_4", "time")
    assert path_cost(graph, p_dist, distance_cost) <= path_cost(graph, p_fast, distance_cost) + 1e-6


def test_lowest_toll_avoids_toll_avenue(graph):
    p_money = shortest_path(graph, "N0_0", "N4_4", "money")
    assert path_cost(graph, p_money, money_cost) == 0


def test_astar_matches_dijkstra_time(graph):
    p_astar, stats_a = shortest_path_with_stats(graph, "N0_0", "N4_4", "time", algorithm="astar")
    p_dijk, stats_d = shortest_path_with_stats(graph, "N0_0", "N4_4", "time", algorithm="dijkstra")
    assert stats_a["algorithm"] == "astar"
    assert stats_d["algorithm"] == "dijkstra"
    assert path_cost(graph, p_astar, time_cost) == pytest.approx(path_cost(graph, p_dijk, time_cost))
    assert stats_a["nodes_explored"] <= stats_d["nodes_explored"]


def test_weighted_balances_toll(graph):
    p_toll_heavy = route_weighted(graph, "N0_0", "N4_4", a=1.0, b=0.1, c=50.0)
    assert isinstance(p_toll_heavy, list) and len(p_toll_heavy) > 1
    assert path_cost(graph, p_toll_heavy, money_cost) == 0


def test_pareto_routes_non_dominated(graph):
    pareto = pareto_routes(graph, "N0_0", "N4_4", k=6)
    assert len(pareto) >= 2
    vecs = [vec for _, vec in pareto]
    for i, vi in enumerate(vecs):
        for j, vj in enumerate(vecs):
            if i != j:
                assert not (all(vj[d] <= vi[d] for d in range(3)) and any(vj[d] < vi[d] for d in range(3)))


def test_dynamics_traffic_and_closure(graph):
    H = graph.copy()
    base_path = shortest_path(H, "N0_0", "N1_1", "time")
    assert base_path == ["N0_0", "N1_1"]

    apply_traffic(H, where=lambda u, v, a: (u, v) == ("N0_0", "N1_1"), factor=5.0)
    rerouted = shortest_path(H, "N0_0", "N1_1", "time")
    assert len(rerouted) > 2

    H2 = graph.copy()
    assert close_road(H2, ("N0_0", "N1_1"))
    detour = shortest_path(H2, "N0_0", "N1_1", "distance")
    assert len(detour) == 3


def test_turn_penalty_routing(graph):
    path_no_turn = route_with_turn_penalties(graph, "N0_0", "N0_4", time_cost, turn_penalty_sec=0.0)
    path_with_turn = route_with_turn_penalties(graph, "N0_0", "N4_4", time_cost, turn_penalty_sec=25.0)
    assert path_no_turn[0] == "N0_0" and path_no_turn[-1] == "N0_4"
    assert path_with_turn[0] == "N0_0" and path_with_turn[-1] == "N4_4"


def test_fastapi_endpoints():
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["nodes"] == 25

    graph_res = client.get("/graph")
    assert graph_res.status_code == 200
    assert len(graph_res.json()["nodes"]) == 25

    route_res = client.post(
        "/route",
        json={
            "src": "N0_0",
            "dst": "N4_4",
            "objective": "time",
            "traffic_edges": [["N2_0", "N2_1"]],
            "traffic_factor": 2.0,
            "turn_penalty_sec": 5.0,
        },
    )
    assert route_res.status_code == 200
    data = route_res.json()
    assert data["path"][0] == "N0_0"
    assert data["path"][-1] == "N4_4"
    assert data["geojson"]["geometry"]["type"] == "LineString"
    assert data["eta_sec"] > 0

    alt_res = client.get("/alternatives", params={"src": "N0_0", "dst": "N4_4", "k": 5})
    assert alt_res.status_code == 200
    assert len(alt_res.json()) >= 1
