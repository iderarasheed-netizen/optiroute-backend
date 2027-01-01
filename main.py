import hmac
import time
from threading import RLock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from lagos_dispatch import build_whatsapp_driver_manifest, parse_dispatch_orders
from solver import DeliveryNode, haversine_km, solve_cvrptw

app = FastAPI(
    title="NaijaRoute Dispatch & CVRPTW Engine",
    description="NaijaRoute Dispatch & CVRPTW Engine",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class NodeInput(BaseModel):
    id: str
    name: str
    lat: float
    lng: float
    demand: int = Field(ge=0)
    window_start: float = Field(ge=0)
    window_end: float = Field(gt=0)
    service_time: float = Field(default=10.0, ge=0)

class OptimizeRequest(BaseModel):
    nodes: list[NodeInput]
    vehicle_capacity: int = Field(default=100, gt=0)
    num_vehicles: int = Field(default=3, ge=1, le=10)
    iterations: int = Field(default=2500, ge=100, le=10000)

class DispatchBatchRequest(BaseModel):
    orders_text: str
    depot_landmark: str = Field(default="Ikeja")
    vehicle_capacity: int = Field(default=100, gt=0)
    num_vehicles: int = Field(default=3, ge=1, le=10)
    iterations: int = Field(default=2500, ge=100, le=10000)
    start_time: str = Field(default="08:00")
    traffic_factor: float = Field(default=1.0, ge=0.7, le=2.5)

class HardwareTelemetryRequest(BaseModel):
    vehicle_id: str
    imei: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(ge=0, le=300)
    ignition_on: bool

class CheckInTelemetryRequest(BaseModel):
    vehicle_id: str
    stop_index: int = Field(ge=1)
    otp_code: str = Field(default="", max_length=4)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    source: Literal["otp_verified", "call_checkin"]

class TelemetrySimulationRequest(BaseModel):
    mode: Literal["hardware_gps", "dead_reckoning", "otp_verified", "call_checkin"] = "hardware_gps"
    vehicle_id: str | None = None

TELEMETRY_STORE: dict[str, dict] = {}
VEHICLE_CHECKPOINTS: dict[str, dict[int, dict]] = {}
TELEMETRY_LOCK = RLock()

LAGOS_PRESET_NODES = [
    NodeInput(id="DEPOT", name="Ikeja Central Depot", lat=6.6018, lng=3.3515, demand=0, window_start=0, window_end=600, service_time=0),
    NodeInput(id="N1", name="Maryland Hub", lat=6.5768, lng=3.3665, demand=20, window_start=0, window_end=120),
    NodeInput(id="N2", name="Yaba Tech Cluster", lat=6.5095, lng=3.3711, demand=25, window_start=30, window_end=180),
    NodeInput(id="N3", name="Surulere Retail", lat=6.4969, lng=3.3540, demand=30, window_start=45, window_end=210),
    NodeInput(id="N4", name="Apapa Port Zone", lat=6.4488, lng=3.3590, demand=35, window_start=60, window_end=240),
    NodeInput(id="N5", name="Victoria Island HQ", lat=6.4281, lng=3.4219, demand=25, window_start=90, window_end=270),
    NodeInput(id="N6", name="Lekki Phase 1 Drop", lat=6.4478, lng=3.4723, demand=30, window_start=120, window_end=330),
    NodeInput(id="N7", name="Ajah Express Hub", lat=6.4698, lng=3.5852, demand=20, window_start=150, window_end=390),
    NodeInput(id="N8", name="Oshodi Transit Terminal", lat=6.5568, lng=3.3436, demand=25, window_start=15, window_end=150),
    NodeInput(id="N9", name="Festac Town Depot", lat=6.4664, lng=3.2835, demand=30, window_start=60, window_end=260),
    NodeInput(id="N10", name="Kosofe / Ketu Drop", lat=6.5967, lng=3.3881, demand=20, window_start=0, window_end=140),
]

SAMPLE_DISPATCH_ORDERS = """Customer | Phone | Landmark Address | Weight (kg) | Window
Chinedu Electronics | 0803-441-2210 | Computer Village Ikeja | 20 | Morning
Tunde Solar Store | 0812-908-1144 | Allen Avenue Ikeja | 15 | Morning
Amina Fabrics | 0706-332-8891 | Maryland Mall | 25 | Morning
Kemi Pharmacy | 0809-771-5432 | Sabo Yaba | 20 | Any
Bola Supermarket | 0815-220-9910 | Adeniran Ogunsanya Surulere | 30 | Afternoon
Apapa Coldroom | 0802-611-4002 | Creek Road Apapa | 35 | Afternoon
Festac Plaza | 0703-889-1204 | 23 Road Festac | 25 | Afternoon
VI Corporate Hub | 0818-554-7721 | Adeola Odeku Victoria Island | 20 | Afternoon
Lekki Mart | 0805-991-3340 | Admiralty Way Lekki Phase 1 | 30 | Afternoon
Ajah Depot | 0810-442-6618 | Abraham Adesanya Ajah | 25 | Afternoon
Sango-Ota Trade Hub | 0802-111-2200 | Sango-Ota | 20 | Any"""

REGIONAL_PRESETS = [
    {
        "id": "south_west",
        "label": "South-West (Lagos & Industrial)",
        "depot_landmark": "Ikeja",
        "vehicle_capacity": 150,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Sango-Ota Industrial | 0812-222-3300 | Sango-Ota Industrial | 50 | Any
Abeokuta Market | 0706-333-4400 | Abeokuta | 50 | Any
Sagamu Interchange | 0809-444-5500 | Sagamu Interchange | 50 | Any
Akure Industrial | 0802-777-8800 | Akure Industrial | 50 | Any
Osogbo Trade Hub | 0703-666-7700 | Osogbo | 50 | Any
Computer Village Drop | 0803-111-2200 | Computer Village Ikeja | 50 | Any
Bodija Ibadan | 0815-555-6600 | Bodija Ibadan | 50 | Any""",
    },
    {
        "id": "north_central",
        "label": "North-Central (Abuja & Middle Belt)",
        "depot_landmark": "Garki",
        "vehicle_capacity": 150,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Wuse Zone 4 | 0803-121-2200 | Wuse Zone 4 Abuja | 15 | Morning
Gwarinpa Express | 0812-232-3300 | Gwarinpa Abuja | 15 | Morning
Kubwa Distribution | 0706-343-4400 | Kubwa Abuja | 15 | Any
Suleja Interchange | 0809-454-5500 | Suleja | 15 | Any
Minna Transit Hub | 0815-565-6600 | Minna | 15 | Afternoon
Lafia Market | 0703-676-7700 | Lafia | 15 | Afternoon
Ilorin Trade Hub | 0802-787-8800 | Ilorin | 15 | Any
Lokoja River Port | 0813-898-9900 | Lokoja | 15 | Any""",
    },
    {
        "id": "south_south",
        "label": "South-South (Port Harcourt & Delta)",
        "depot_landmark": "Trans Amadi",
        "vehicle_capacity": 250,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Rumuokoro Port Hub | 0803-131-2200 | Rumuokoro Port Harcourt | 20 | Morning
Warri Industrial | 0812-242-3300 | Warri | 20 | Morning
Sapele Market | 0706-353-4400 | Sapele | 20 | Any
Benin City Wholesale | 0809-464-5500 | Benin City | 20 | Any
Asaba Transit Hub | 0815-575-6600 | Asaba | 20 | Afternoon
Yenagoa Supply Hub | 0703-686-7700 | Yenagoa | 20 | Afternoon
Uyo Distribution | 0802-797-8800 | Uyo | 20 | Any
Calabar Port | 0813-808-9900 | Calabar | 20 | Any""",
    },
    {
        "id": "south_east",
        "label": "South-East (Onitsha, Aba & Enugu)",
        "depot_landmark": "Onitsha",
        "vehicle_capacity": 250,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Nnewi Industrial | 0803-141-2200 | Nnewi Industrial | 20 | Morning
Awka Trade Hub | 0812-252-3300 | Awka | 20 | Morning
Enugu Distribution | 0706-363-4400 | Enugu | 20 | Any
Nsukka Campus Hub | 0809-474-5500 | Nsukka | 20 | Any
Abakaliki Market | 0815-585-6600 | Abakaliki | 20 | Afternoon
Owerri Commercial | 0703-696-7700 | Owerri | 20 | Afternoon
Umuahia Depot | 0802-707-8800 | Umuahia | 20 | Any
Aba Manufacturing | 0813-818-9900 | Aba | 20 | Any""",
    },
    {
        "id": "north_west",
        "label": "North-West (Kano & Kaduna)",
        "depot_landmark": "Kano",
        "vehicle_capacity": 400,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Sabon Gari Kano | 0803-151-2200 | Sabon Gari Kano | 30 | Morning
Zaria Trade Hub | 0812-262-3300 | Zaria | 30 | Morning
Kaduna Industrial | 0706-373-4400 | Kaduna | 30 | Any
Funtua Market | 0809-484-5500 | Funtua | 30 | Any
Katsina Wholesale | 0815-595-6600 | Katsina | 30 | Afternoon
Gusau Transit | 0703-606-7700 | Gusau | 30 | Afternoon
Sokoto Supply | 0802-717-8800 | Sokoto | 30 | Any
Birnin Kebbi Trade | 0813-828-9900 | Birnin Kebbi | 30 | Any""",
    },
    {
        "id": "north_east",
        "label": "North-East (Bauchi, Gombe & Borno)",
        "depot_landmark": "Bauchi",
        "vehicle_capacity": 400,
        "num_vehicles": 2,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Azare Market | 0803-161-2200 | Azare | 30 | Morning
Gombe Distribution | 0812-272-3300 | Gombe | 30 | Morning
Potiskum Transit | 0706-383-4400 | Potiskum | 30 | Any
Damaturu Trade Hub | 0809-494-5500 | Damaturu | 30 | Any
Maiduguri Wholesale | 0815-505-6600 | Maiduguri | 30 | Afternoon
Mubi Market | 0703-616-7700 | Mubi | 30 | Afternoon
Yola Supply Hub | 0802-727-8800 | Yola | 30 | Any
Jalingo Distribution | 0813-838-9900 | Jalingo | 30 | Any""",
    },
]


def _next_checkpoint(vehicle_id: str, current_stop_index: int) -> tuple[int, dict] | None:
    checkpoints = VEHICLE_CHECKPOINTS.get(vehicle_id, {})
    for stop_index in sorted(checkpoints):
        if stop_index > current_stop_index:
            checkpoint = checkpoints[stop_index]
            return stop_index, {
                "customer": checkpoint["customer"],
                "lat": checkpoint["lat"],
                "lng": checkpoint["lng"],
            }
    return None


def _dead_reckoned_position(record: dict, now: float) -> tuple[float, float]:
    lat, lng = record["lat"], record["lng"]
    hardware_seen_at = record.get("last_hardware_seen_at")
    if hardware_seen_at is None or not record.get("ignition_on") or record.get("speed_kmh", 0) <= 0:
        return lat, lng

    distance_to_travel = record["speed_kmh"] * max(0.0, now - hardware_seen_at) / 3600
    route_stops = record.get("route_stops", [])
    next_route_index = record.get("current_stop_index", 0) + 1
    for stop in route_stops[next_route_index:]:
        remaining_to_stop = haversine_km(lat, lng, stop["lat"], stop["lng"])
        if remaining_to_stop == 0:
            continue
        if distance_to_travel >= remaining_to_stop:
            lat, lng = stop["lat"], stop["lng"]
            distance_to_travel -= remaining_to_stop
            continue

        progress = distance_to_travel / remaining_to_stop
        return (
            lat + (stop["lat"] - lat) * progress,
            lng + (stop["lng"] - lng) * progress,
        )
    return lat, lng


def _live_vehicle(vehicle_id: str, record: dict, now: float) -> dict:
    hardware_seen_at = record.get("last_hardware_seen_at")
    hardware_age = now - hardware_seen_at if hardware_seen_at is not None else None
    signal_lost = hardware_age is not None and hardware_age > 15 * 60
    source = record.get("source", "dead_reckoning")
    lat, lng = record["lat"], record["lng"]
    if signal_lost and source in {"hardware_gps", "dead_reckoning"}:
        source = "dead_reckoning"
        lat, lng = _dead_reckoned_position(record, now)

    current_stop_index = record.get("current_stop_index", 0)
    next_checkpoint = _next_checkpoint(vehicle_id, current_stop_index)
    next_stop_index, next_stop = next_checkpoint if next_checkpoint else (None, None)
    last_seen_at = record.get("last_seen_at", now)
    last_seen_sec = max(0, int(now - last_seen_at))
    if signal_lost:
        signal_status = "Hardware signal stale; using last route estimate"
    elif source == "hardware_gps":
        signal_status = "Hardware GPS connected"
    else:
        signal_status = "Checkpoint tracking; phone data not required"

    battery_status = (
        "Tracker battery telemetry unavailable"
        if source == "hardware_gps"
        else "Feature-phone friendly; battery telemetry unavailable"
    )
    return {
        "vehicle_id": vehicle_id,
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "speed_kmh": record.get("speed_kmh", 0),
        "ignition_on": record.get("ignition_on", False),
        "source": source,
        "last_seen_sec": last_seen_sec,
        "alert_flag": "SIGNAL_LOST_DEAD_ZONE" if signal_lost else "ON_SCHEDULE",
        "signal_status": signal_status,
        "battery_status": battery_status,
        "current_stop_index": current_stop_index,
        "next_stop_index": next_stop_index,
        "next_stop": next_stop,
    }


def _check_in_vehicle(
    vehicle_id: str, stop_index: int, otp_code: str, source: str
) -> dict:
    with TELEMETRY_LOCK:
        record = TELEMETRY_STORE.get(vehicle_id)
        checkpoint = VEHICLE_CHECKPOINTS.get(vehicle_id, {}).get(stop_index)
        if record is None or checkpoint is None:
            raise HTTPException(status_code=404, detail="Vehicle stop checkpoint was not found.")
        if checkpoint.get("checked_in"):
            raise HTTPException(status_code=409, detail="This stop has already been checked in.")
        if source == "otp_verified" and not hmac.compare_digest(
            checkpoint["otp"], otp_code
        ):
            raise HTTPException(status_code=403, detail="Delivery OTP did not match this stop.")

        now = time.time()
        checkpoint["checked_in"] = True
        record.update(
            {
                "lat": checkpoint["lat"],
                "lng": checkpoint["lng"],
                "source": source,
                "last_seen_at": now,
                "current_stop_index": max(record.get("current_stop_index", 0), stop_index),
            }
        )
        return _live_vehicle(vehicle_id, record, now)


def _register_dispatch_telemetry(routes: list[dict], manifests: list[dict]) -> None:
    manifests_by_vehicle = {manifest["vehicle_id"]: manifest for manifest in manifests}
    now = time.time()
    for route in routes:
        vehicle_id = route["vehicle_id"]
        checkpoints = {}
        for otp_stop in manifests_by_vehicle[vehicle_id]["stops_otp"]:
            stop_index = otp_stop["stop_index"]
            stop = route["stops"][stop_index]
            checkpoints[stop_index] = {
                "customer": otp_stop["customer"],
                "lat": stop["lat"],
                "lng": stop["lng"],
                "otp": otp_stop["otp"],
                "checked_in": False,
            }
        VEHICLE_CHECKPOINTS[vehicle_id] = checkpoints
        depot = route["stops"][0]
        TELEMETRY_STORE[vehicle_id] = {
            "lat": depot["lat"],
            "lng": depot["lng"],
            "source": "dead_reckoning",
            "last_seen_at": now,
            "last_hardware_seen_at": None,
            "speed_kmh": 0.0,
            "ignition_on": False,
            "current_stop_index": 0,
            "route_stops": route["stops"],
        }


def _live_telemetry_response() -> dict:
    now = time.time()
    return {
        "vehicles": [
            _live_vehicle(vehicle_id, record, now)
            for vehicle_id, record in TELEMETRY_STORE.items()
        ]
    }


def _record_hardware_ping(
    vehicle_id: str,
    imei: str,
    lat: float,
    lng: float,
    speed_kmh: float,
    ignition_on: bool,
) -> dict:
    now = time.time()
    record = TELEMETRY_STORE.setdefault(
        vehicle_id,
        {
            "current_stop_index": 0,
            "route_stops": [],
        },
    )
    record.update(
        {
            "lat": lat,
            "lng": lng,
            "imei": imei,
            "speed_kmh": speed_kmh,
            "ignition_on": ignition_on,
            "source": "hardware_gps",
            "last_seen_at": now,
            "last_hardware_seen_at": now,
        }
    )
    return _live_vehicle(vehicle_id, record, now)


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "engine": "Nigeria Hub Geocoder + Simulated Annealing CVRPTW"}

@app.get("/preset/lagos")
def get_lagos_preset():
    return {
        "city": "Lagos Metro Logistics Network",
        "vehicle_capacity": 100,
        "num_vehicles": 3,
        "nodes": [n.model_dump() for n in LAGOS_PRESET_NODES],
    }

@app.get("/preset/regions")
def get_regional_presets():
    return REGIONAL_PRESETS

@app.post("/optimize")
def optimize_routes(req: OptimizeRequest):
    if len(req.nodes) < 3:
        raise HTTPException(status_code=400, detail="Provide at least 1 depot and 2 delivery stops.")
    domain_nodes = [DeliveryNode(**n.model_dump()) for n in req.nodes]
    return solve_cvrptw(
        nodes=domain_nodes,
        vehicle_capacity=req.vehicle_capacity,
        num_vehicles=req.num_vehicles,
        iterations=req.iterations,
    )

@app.get("/preset/lagos-orders")
def get_sample_orders():
    return {
        "depot_landmark": "Ikeja",
        "vehicle_capacity": 100,
        "num_vehicles": 3,
        "orders_text": SAMPLE_DISPATCH_ORDERS,
    }

@app.post("/optimize-dispatch")
def optimize_lagos_dispatch(req: DispatchBatchRequest):
    domain_nodes = parse_dispatch_orders(req.orders_text, depot_landmark=req.depot_landmark)
    if len(domain_nodes) < 3:
        raise HTTPException(
            status_code=400,
            detail="Please enter at least 2 delivery orders (Customer | Phone | Landmark | Weight).",
        )

    result = solve_cvrptw(
        nodes=domain_nodes,
        vehicle_capacity=req.vehicle_capacity,
        num_vehicles=req.num_vehicles,
        iterations=req.iterations,
    )

    interstate_factor = (
        0.42 if result["optimized"]["total_distance_km"] > 80 else 1.0
    )
    duration_factor = interstate_factor * req.traffic_factor
    for evaluation in (result["optimized"], result["baseline"]):
        evaluation["total_duration_min"] = round(
            evaluation["total_duration_min"] * duration_factor, 1
        )
        for route in evaluation["routes"]:
            route["duration_min"] = round(route["duration_min"] * duration_factor, 1)
            for stop in route["stops"]:
                stop["arrival_min"] = round(stop["arrival_min"] * duration_factor, 1)

    manifests = [
        build_whatsapp_driver_manifest(
            r, start_time=req.start_time
        )
        for r in result["optimized"]["routes"]
    ]
    _register_dispatch_telemetry(result["optimized"]["routes"], manifests)
    return {
        **result,
        "parsed_nodes_count": len(domain_nodes),
        "fleet_size": req.num_vehicles,
        "interstate_calibration_factor": interstate_factor,
        "driver_manifests": manifests,
    }


@app.post("/telemetry/hardware")
def receive_hardware_telemetry(req: HardwareTelemetryRequest):
    vehicle = _record_hardware_ping(
        req.vehicle_id,
        req.imei,
        req.lat,
        req.lng,
        req.speed_kmh,
        req.ignition_on,
    )
    return {"status": "accepted", "vehicle": vehicle}


@app.post("/telemetry/checkin")
def receive_telemetry_checkin(req: CheckInTelemetryRequest):
    vehicle = _check_in_vehicle(
        req.vehicle_id,
        req.stop_index,
        req.otp_code,
        req.source,
    )
    return {
        "status": "confirmed",
        "vehicle": vehicle,
    }


@app.get("/telemetry/live")
def get_live_telemetry():
    return _live_telemetry_response()


@app.post("/telemetry/simulate")
def simulate_telemetry(req: TelemetrySimulationRequest):
    if not TELEMETRY_STORE:
        raise HTTPException(
            status_code=409,
            detail="Optimize a dispatch before simulating vehicle telemetry.",
        )
    vehicle_id = req.vehicle_id or sorted(TELEMETRY_STORE)[0]
    record = TELEMETRY_STORE.get(vehicle_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Vehicle was not found.")

    if req.mode == "hardware_gps":
        next_checkpoint = _next_checkpoint(
            vehicle_id, record.get("current_stop_index", 0)
        )
        lat, lng = (record["lat"], record["lng"])
        if next_checkpoint:
            lat, lng = next_checkpoint[1]["lat"], next_checkpoint[1]["lng"]
        vehicle = _record_hardware_ping(
            vehicle_id,
            f"SIM-{vehicle_id}",
            lat,
            lng,
            38.0,
            True,
        )
    elif req.mode == "dead_reckoning":
        simulated_old_ping = time.time() - 901
        record.update(
            {
                "source": "hardware_gps",
                "last_seen_at": simulated_old_ping,
                "last_hardware_seen_at": simulated_old_ping,
                "speed_kmh": 38.0,
                "ignition_on": True,
            }
        )
        vehicle = _live_vehicle(vehicle_id, record, time.time())
    else:
        next_checkpoint = _next_checkpoint(
            vehicle_id, record.get("current_stop_index", 0)
        )
        if next_checkpoint is None:
            raise HTTPException(status_code=409, detail="No unconfirmed stop remains.")
        stop_index, _ = next_checkpoint
        otp_code = (
            VEHICLE_CHECKPOINTS[vehicle_id][stop_index]["otp"]
            if req.mode == "otp_verified"
            else ""
        )
        vehicle = _check_in_vehicle(
            vehicle_id,
            stop_index,
            otp_code,
            req.mode,
        )

    return {
        "mode": req.mode,
        "vehicle": vehicle,
        "vehicles": _live_telemetry_response()["vehicles"],
    }
