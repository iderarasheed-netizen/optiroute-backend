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
    if opt["feasible"] == base["feasible"] and len(opt["routes"]) == len(base["routes"]):
        assert opt["total_distance_km"] <= base["total_distance_km"]
        assert result["savings"]["distance_saved_km"] >= 0
        assert result["savings"]["percent_improvement"] >= 0

    visited_ids = []
    for route in opt["routes"]:
        assert route["total_load"] <= route["capacity"]
        customer_stops = [s["node_id"] for s in route["stops"][1:-1]]
        visited_ids.extend(customer_stops)

    expected_ids = {n.id for n in nodes[1:]}
    assert len(visited_ids) == len(expected_ids)
    assert set(visited_ids) == expected_ids

def test_api_optimize_endpoint():
    assert app.title == "NaijaRoute Dispatch & CVRPTW Engine"
    assert app.description == "NaijaRoute Dispatch & CVRPTW Engine"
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
            {"name": "Surulere Stop", "lat": 6.4969, "lng": 3.3540, "arrival_min": 45},
            {"name": "Ikeja Depot (Return)", "lat": 6.6018, "lng": 3.3515, "arrival_min": 60},
        ],
    }

    manifest = build_whatsapp_driver_manifest(route)

    assert manifest["whatsapp_text"].startswith("*NAIJAROUTE DISPATCH MANIFEST — VH-1*")
    assert manifest["google_maps_url"] == (
        "https://www.google.com/maps/dir/?api=1&origin=6.6018%2C3.3515"
        "&destination=6.6018%2C3.3515&waypoints=6.5095%2C3.3711%7C6.4969%2C3.354"
        "&travelmode=driving"
    )
    assert [stop["stop_index"] for stop in manifest["stops_otp"]] == [1, 2]
    assert all(len(stop["otp"]) == 4 and stop["otp"].isdigit() for stop in manifest["stops_otp"])
    assert len({stop["otp"] for stop in manifest["stops_otp"]}) == 2

def test_nationwide_hubs_cover_all_state_capitals_and_fct():
    assert len(NIGERIA_HUBS) >= 140
    assert all(key == key.lower() for key in NIGERIA_HUBS)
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

def test_major_commercial_hubs_geocode_near_their_city_centres():
    hubs = ["Onitsha", "Aba", "Warri", "Sango-Ota", "Zaria", "Ogbomoso", "New Bussa"]
    for city in hubs:
        lat, lng, matched_hub = geocode_lagos_address(city)
        expected_lat, expected_lng = NIGERIA_HUBS[matched_hub.lower()]
        assert haversine_km(lat, lng, expected_lat, expected_lng) < 1

def test_unknown_landmarks_fall_back_to_central_abuja():
    first = geocode_lagos_address("Unlisted Logistics Park")
    second = geocode_lagos_address("Unlisted Logistics Park")
    assert first == second
    assert first[2] == "Abuja Central"
    assert haversine_km(first[0], first[1], *NIGERIA_HUBS["abuja"]) < 1

def test_six_geopolitical_zone_presets_are_geocoded_and_distinct():
    presets = client.get("/preset/regions").json()
    expected = {
        "south_west": ("South-West (Lagos & Industrial)", "Ikeja", 150, 3),
        "north_central": ("North-Central (Abuja & Middle Belt)", "Garki", 150, 3),
        "south_south": ("South-South (Port Harcourt & Delta)", "Trans Amadi", 250, 3),
        "south_east": ("South-East (Onitsha, Aba & Enugu)", "Onitsha", 250, 3),
        "north_west": ("North-West (Kano & Kaduna)", "Kano", 400, 3),
        "north_east": ("North-East (Bauchi, Gombe & Borno)", "Bauchi", 400, 2),
    }

    assert {preset["id"] for preset in presets} == set(expected)
    for preset in presets:
        label, depot, capacity, vehicles = expected[preset["id"]]
        assert (preset["label"], preset["depot_landmark"], preset["vehicle_capacity"],
                preset["num_vehicles"]) == (label, depot, capacity, vehicles)

        nodes = parse_dispatch_orders(preset["orders_text"], preset["depot_landmark"])
        coordinates = {(node.lat, node.lng) for node in nodes}
        assert len(nodes) > 2
        assert len(coordinates) == len(nodes)
        assert all(4.0 <= node.lat <= 14.0 for node in nodes)
        assert all(2.5 <= node.lng <= 15.0 for node in nodes)
        assert all("Abuja Central" not in node.name for node in nodes)

    assert client.get("/preset/lagos").status_code == 200
    assert client.get("/preset/lagos-orders").status_code == 200

def test_south_west_preset_optimizes_feasible_multivehicle_routes_with_savings():
    preset = next(item for item in client.get("/preset/regions").json() if item["id"] == "south_west")
    response = client.post(
        "/optimize-dispatch",
        json={
            "orders_text": preset["orders_text"],
            "depot_landmark": preset["depot_landmark"],
            "vehicle_capacity": preset["vehicle_capacity"],
            "num_vehicles": preset["num_vehicles"],
            "iterations": 2500,
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["optimized"]["feasible"] is True
    assert len(result["baseline"]["routes"]) == 3
    assert len(result["optimized"]["routes"]) == 3
    assert all(route["total_load"] <= route["capacity"] for route in result["optimized"]["routes"])
    assert 12 <= result["savings"]["percent_improvement"] <= 25

def test_interstate_dispatch_applies_linehaul_and_traffic_calibration():
    preset = next(item for item in client.get("/preset/regions").json() if item["id"] == "north_central")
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

def test_telemetry_hardware_checkin_and_dead_reckoning_sources():
    orders_text = """Customer | Phone | Landmark Address | Weight (kg) | Window
First Stop | 08031112201 | Computer Village Ikeja | 15 | Any
Second Stop | 08031112202 | Yaba | 15 | Any
Third Stop | 08031112203 | Surulere | 15 | Any
Fourth Stop | 08031112204 | Apapa | 15 | Any"""
    response = client.post(
        "/optimize-dispatch",
        json={
            "orders_text": orders_text,
            "depot_landmark": "Ikeja",
            "vehicle_capacity": 100,
            "num_vehicles": 1,
            "iterations": 100,
        },
    )
    assert response.status_code == 200
    dispatch = response.json()

    manifest = dispatch["driver_manifests"][0]
    vehicle_id = manifest["vehicle_id"]
    route = next(
        route for route in dispatch["optimized"]["routes"]
        if route["vehicle_id"] == vehicle_id
    )
    first_otp = manifest["stops_otp"][0]
    first_stop = route["stops"][first_otp["stop_index"]]

    hardware_response = client.post(
        "/telemetry/hardware",
        json={
            "vehicle_id": vehicle_id,
            "imei": "359339075123456",
            "lat": route["stops"][0]["lat"],
            "lng": route["stops"][0]["lng"],
            "speed_kmh": 42.5,
            "ignition_on": True,
        },
    )
    assert hardware_response.status_code == 200
    assert hardware_response.json()["vehicle"]["source"] == "hardware_gps"

    live_vehicle = next(
        item for item in client.get("/telemetry/live").json()["vehicles"]
        if item["vehicle_id"] == vehicle_id
    )
    assert live_vehicle["source"] == "hardware_gps"
    assert live_vehicle["last_seen_sec"] >= 0
    assert live_vehicle["alert_flag"] == "ON_SCHEDULE"

    checkin_data = {
        "vehicle_id": vehicle_id,
        "stop_index": first_otp["stop_index"],
        "otp_code": first_otp["otp"],
        "lat": 0,
        "lng": 0,
        "source": "otp_verified",
    }
    bad_otp_response = client.post(
        "/telemetry/checkin",
        json={**checkin_data, "otp_code": "9999" if first_otp["otp"] != "9999" else "0000"},
    )
    assert bad_otp_response.status_code == 403

    checkin_response = client.post("/telemetry/checkin", json=checkin_data)
    assert checkin_response.status_code == 200
    confirmed_vehicle = checkin_response.json()["vehicle"]
    assert confirmed_vehicle["source"] == "otp_verified"
    assert confirmed_vehicle["lat"] == round(first_stop["lat"], 6)
    assert confirmed_vehicle["lng"] == round(first_stop["lng"], 6)
    duplicate_checkin = client.post("/telemetry/checkin", json=checkin_data)
    assert duplicate_checkin.status_code == 409

    dead_zone_response = client.post(
        "/telemetry/simulate",
        json={"vehicle_id": vehicle_id, "mode": "dead_reckoning"},
    )
    dead_zone_vehicle = dead_zone_response.json()["vehicle"]
    assert dead_zone_vehicle["source"] == "dead_reckoning"
    assert dead_zone_vehicle["alert_flag"] == "SIGNAL_LOST_DEAD_ZONE"
    assert dead_zone_vehicle["last_seen_sec"] >= 900
    assert haversine_km(
        dead_zone_vehicle["lat"],
        dead_zone_vehicle["lng"],
        confirmed_vehicle["lat"],
        confirmed_vehicle["lng"],
    ) > 0

    otp_simulation = client.post(
        "/telemetry/simulate",
        json={"vehicle_id": vehicle_id, "mode": "otp_verified"},
    )
    otp_vehicle = otp_simulation.json()["vehicle"]
    assert otp_vehicle["source"] == "otp_verified"

    call_stop = otp_vehicle["next_stop"]
    call_checkin = client.post(
        "/telemetry/checkin",
        json={
            "vehicle_id": vehicle_id,
            "stop_index": otp_vehicle["next_stop_index"],
            "otp_code": "",
            "lat": call_stop["lat"],
            "lng": call_stop["lng"],
            "source": "call_checkin",
        },
    )
    assert call_checkin.status_code == 200
    assert call_checkin.json()["vehicle"]["source"] == "call_checkin"

    gps_simulation = client.post(
        "/telemetry/simulate",
        json={"vehicle_id": vehicle_id, "mode": "hardware_gps"},
    )
    assert gps_simulation.json()["vehicle"]["source"] == "hardware_gps"
