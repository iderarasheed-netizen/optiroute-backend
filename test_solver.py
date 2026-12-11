from fastapi.testclient import TestClient
from main import LAGOS_PRESET_NODES, app
from solver import DeliveryNode, haversine_km, solve_cvrptw

client = TestClient(app)

def test_haversine_symmetry_and_zero():
    assert haversine_km(6.6018, 3.3515, 6.6018, 3.3515) == 0.0
    d1 = haversine_km(6.6018, 3.3515, 6.4281, 3.4219)
    d2 = haversine_km(6.4281, 3.4219, 6.6018, 3.3515)
    assert abs(d1 - d2) < 1e-9

def test_cvrptw_invariants_and_completeness():
    nodes = [DeliveryNode(**n.model_dump()) for n in LAGOS_PRESET_NODES]
    result = solve_cvrptw(nodes=nodes, vehicle_capacity=100, num_vehicles=3, iterations=1500)

    opt = result["optimized"]
    base = result["baseline"]

    assert opt["objective_energy"] <= base["objective_energy"]

    visited_ids = []
    for route in opt["routes"]:
        assert route["total_load"] <= route["capacity"]
        customer_stops = [s["node_id"] for s in route["stops"][1:-1]]
        visited_ids.extend(customer_stops)

    expected_ids = {n.id for n in nodes[1:]}
    assert len(visited_ids) == len(expected_ids)
    assert set(visited_ids) == expected_ids

def test_api_optimize_endpoint():
    preset = client.get("/preset/lagos").json()
    res = client.post("/optimize", json={**preset, "iterations": 800})
    assert res.status_code == 200
    body = res.json()
    assert "baseline" in body and "optimized" in body and "savings" in body
