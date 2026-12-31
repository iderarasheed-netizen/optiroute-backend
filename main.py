from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from lagos_dispatch import build_whatsapp_driver_manifest, parse_dispatch_orders
from solver import DeliveryNode, solve_cvrptw

app = FastAPI(title="OptiRoute Nigeria Fleet Dispatch & CVRPTW Engine", version="3.0.0")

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
Ajah Depot | 0810-442-6618 | Abraham Adesanya Ajah | 25 | Afternoon"""

REGIONAL_PRESETS = [
    {
        "id": "lagos",
        "name": "Lagos Metro Last-Mile",
        "depot_landmark": "Ikeja",
        "vehicle_capacity": 100,
        "num_vehicles": 3,
        "orders_text": SAMPLE_DISPATCH_ORDERS,
    },
    {
        "id": "abuja",
        "name": "Abuja FCT Express",
        "depot_landmark": "Garki",
        "vehicle_capacity": 120,
        "num_vehicles": 3,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Wuse Office | 0803-111-2200 | Wuse 2 Abuja | 25 | Morning
Maitama Clinic | 0812-222-3300 | Maitama Abuja | 30 | Morning
Gwarinpa Market | 0706-333-4400 | Gwarinpa Abuja | 20 | Any
Kubwa Warehouse | 0809-444-5500 | Kubwa Abuja | 35 | Afternoon
Lugbe Retail | 0815-555-6600 | Lugbe Abuja | 25 | Afternoon
Gwagwalada Depot | 0703-666-7700 | Gwagwalada Abuja | 20 | Any""",
    },
    {
        "id": "interstate",
        "name": "South-West / North-Central Linehaul",
        "depot_landmark": "Ikeja",
        "vehicle_capacity": 500,
        "num_vehicles": 2,
        "orders_text": """Customer | Phone | Landmark Address | Weight (kg) | Window
Abeokuta Linehaul | 0803-101-2001 | Abeokuta | 80 | Any
Ibadan Linehaul | 0812-202-3002 | Ibadan | 80 | Any
Osogbo Linehaul | 0706-303-4003 | Osogbo | 80 | Any
Akure Linehaul | 0809-404-5004 | Akure | 80 | Any
Ilorin Linehaul | 0815-505-6005 | Ilorin | 80 | Any
Abuja Linehaul | 0703-606-7006 | Abuja | 80 | Any""",
    },
]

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
    return {
        **result,
        "parsed_nodes_count": len(domain_nodes),
        "fleet_size": req.num_vehicles,
        "interstate_calibration_factor": interstate_factor,
        "driver_manifests": manifests,
    }
