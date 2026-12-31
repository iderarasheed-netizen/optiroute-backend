from fastapi.testclient import TestClient
from main import LAGOS_PRESET_NODES, app
from lagos_dispatch import (
    LAGOS_LANDMARKS,
    NIGERIA_HUBS,
    build_whatsapp_driver_manifest,
    geocode_lagos_address,
    parse_dispatch_orders,
)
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

def test_whatsapp_manifest_google_maps_url():
    route = {
        "vehicle_id": "VH-1",
        "total_load": 30,
        "capacity": 100,
        "distance_km": 12.5,
        "stops": [
            {"name": "Ikeja Depot", "lat": 6.6018, "lng": 3.3515, "arrival_min": 0},
            {"name": "Yaba Stop", "lat": 6.5095, "lng": 3.3711, "arrival_min": 30},
        ],
    }

    manifest = build_whatsapp_driver_manifest(route)

    assert manifest["google_maps_url"] == (
        "https://www.google.com/maps/dir/?api=1&origin=6.6018%2C3.3515"
        "&destination=6.5095%2C3.3711&waypoints=&travelmode=driving"
    )

def test_nationwide_hubs_cover_all_state_capitals_and_fct():
    assert len(NIGERIA_HUBS) >= 80
    assert LAGOS_LANDMARKS is NIGERIA_HUBS

    capitals = [
        "Umuahia", "Yola", "Uyo", "Awka", "Bauchi", "Yenagoa", "Makurdi",
        "Maiduguri", "Calabar", "Asaba", "Abakaliki", "Benin City", "Ado Ekiti",
        "Enugu", "Gombe", "Owerri", "Dutse", "Kaduna", "Kano", "Katsina",
        "Birnin Kebbi", "Lokoja", "Ilorin", "Ikeja", "Lafia", "Minna", "Abeokuta",
        "Akure", "Osogbo", "Ibadan", "Jos", "Port Harcourt", "Sokoto", "Jalingo",
        "Damaturu", "Gusau", "Abuja",
    ]
    for capital in capitals:
        _, _, matched_hub = geocode_lagos_address(capital)
        assert matched_hub.lower() == capital.lower()

def test_regional_presets_are_ready_to_dispatch():
    presets = client.get("/preset/regions").json()
    assert [preset["id"] for preset in presets] == ["lagos", "abuja", "interstate"]
    assert [(preset["depot_landmark"], preset["vehicle_capacity"], preset["num_vehicles"])
            for preset in presets] == [("Ikeja", 100, 3), ("Garki", 120, 3), ("Ikeja", 500, 2)]
    assert all(len(preset["orders_text"].splitlines()) >= 3 for preset in presets)

def test_interstate_dispatch_applies_linehaul_and_traffic_calibration():
    preset = next(item for item in client.get("/preset/regions").json() if item["id"] == "interstate")
    iterations = 100
    traffic_factor = 1.45
    raw_result = solve_cvrptw(
        nodes=parse_dispatch_orders(preset["orders_text"], preset["depot_landmark"]),
        vehicle_capacity=preset["vehicle_capacity"],
        num_vehicles=preset["num_vehicles"],
        iterations=iterations,
    )

    response = client.post(
        "/optimize-dispatch",
        json={
            "orders_text": preset["orders_text"],
            "depot_landmark": preset["depot_landmark"],
            "vehicle_capacity": preset["vehicle_capacity"],
            "num_vehicles": preset["num_vehicles"],
            "iterations": iterations,
            "traffic_factor": traffic_factor,
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["optimized"]["total_distance_km"] > 80
    assert result["interstate_calibration_factor"] == 0.42
    assert result["optimized"]["total_duration_min"] == round(
        raw_result["optimized"]["total_duration_min"] * 0.42 * traffic_factor, 1
    )
