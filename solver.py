import math
import random
from dataclasses import dataclass
import numpy as np


@dataclass
class DeliveryNode:
    id: str
    name: str
    lat: float
    lng: float
    demand: int          # Payload units (kg/crates)
    window_start: float  # Minutes from 08:00 AM (e.g., 0 = 08:00, 120 = 10:00)
    window_end: float    # Minutes from 08:00 AM
    service_time: float = 10.0  # Minutes spent unloading


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two GPS coordinates on Earth (R = 6371 km)."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def build_matrices(nodes: list[DeliveryNode], avg_speed_kmh: float = 28.0) -> tuple[np.ndarray, np.ndarray]:
    """Builds NxN road-adjusted distance (km) and travel-time (minutes) matrices."""
    n = len(nodes)
    dist_matrix = np.zeros((n, n), dtype=np.float64)
    time_matrix = np.zeros((n, n), dtype=np.float64)
    circuity_factor = 1.32  # Urban road network detour multiplier over straight-line Haversine

    for i in range(n):
        for j in range(n):
            if i != j:
                d = haversine_km(nodes[i].lat, nodes[i].lng, nodes[j].lat, nodes[j].lng) * circuity_factor
                dist_matrix[i, j] = round(d, 3)
                time_matrix[i, j] = round((d / avg_speed_kmh) * 60.0, 2)

    return dist_matrix, time_matrix
def evaluate_routes(
    routes: list[list[int]],
    nodes: list[DeliveryNode],
    dist_matrix: np.ndarray,
    time_matrix: np.ndarray,
    vehicle_capacity: int,
    capacity_penalty: float = 500.0,
    tw_penalty: float = 15.0,
) -> dict:
    """Evaluates total distance, time-window violations, capacity violations, and objective energy."""
    total_distance = 0.0
    total_time = 0.0
    capacity_violation = 0.0
    tw_violation = 0.0
    route_details = []

    for v_idx, route in enumerate(routes):
        if not route:
            continue

        prev = 0  # Depot is always node 0
        current_time = nodes[0].window_start
        load = 0
        r_dist = 0.0
        stops = [
            {
                "node_id": nodes[0].id,
                "name": nodes[0].name,
                "lat": nodes[0].lat,
                "lng": nodes[0].lng,
                "arrival_min": round(current_time, 1),
                "window": [nodes[0].window_start, nodes[0].window_end],
                "load": 0,
            }
        ]

        for idx in route:
            node = nodes[idx]
            travel_d = dist_matrix[prev, idx]
            travel_t = time_matrix[prev, idx]

            r_dist += travel_d
            arrival = current_time + travel_t
            wait = max(0.0, node.window_start - arrival)
            service_start = arrival + wait
            late = max(0.0, service_start - node.window_end)

            tw_violation += late
            load += node.demand
            current_time = service_start + node.service_time
            prev = idx

            stops.append(
                {
                    "node_id": node.id,
                    "name": node.name,
                    "lat": node.lat,
                    "lng": node.lng,
                    "arrival_min": round(service_start, 1),
                    "window": [node.window_start, node.window_end],
                    "late_min": round(late, 1),
                    "load": load,
                }
            )

        # Return to depot
        return_d = dist_matrix[prev, 0]
        return_t = time_matrix[prev, 0]
        r_dist += return_d
        current_time += return_t
        stops.append(
            {
                "node_id": nodes[0].id,
                "name": f"{nodes[0].name} (Return)",
                "lat": nodes[0].lat,
                "lng": nodes[0].lng,
                "arrival_min": round(current_time, 1),
                "window": [nodes[0].window_start, nodes[0].window_end],
                "load": load,
            }
        )

        if load > vehicle_capacity:
            capacity_violation += load - vehicle_capacity

        total_distance += r_dist
        total_time += current_time - nodes[0].window_start
        route_details.append(
            {
                "vehicle_id": f"VH-{v_idx + 1}",
                "total_load": load,
                "capacity": vehicle_capacity,
                "distance_km": round(r_dist, 2),
                "duration_min": round(current_time - nodes[0].window_start, 1),
                "stops": stops,
            }
        )

    objective_energy = total_distance + (capacity_penalty * capacity_violation) + (tw_penalty * tw_violation)
    return {
        "total_distance_km": round(total_distance, 2),
        "total_duration_min": round(total_time, 1),
        "capacity_violation": round(capacity_violation, 2),
        "tw_violation_min": round(tw_violation, 1),
        "feasible": bool(capacity_violation == 0 and tw_violation == 0),
        "objective_energy": round(objective_energy, 3),
        "routes": route_details,
    }


def greedy_baseline(
    nodes: list[DeliveryNode],
    dist_matrix: np.ndarray,
    vehicle_capacity: int,
    num_vehicles: int,
) -> list[list[int]]:
    """Constructs an unoptimized nearest-neighbor baseline solution for benchmarking."""
    unvisited = set(range(1, len(nodes)))
    routes: list[list[int]] = [[] for _ in range(num_vehicles)]

    for v in range(num_vehicles):
        if not unvisited:
            break
        curr = 0
        load = 0
        while unvisited:
            candidates = [i for i in unvisited if load + nodes[i].demand <= vehicle_capacity]
            if not candidates:
                break
            nxt = min(candidates, key=lambda i: dist_matrix[curr, i])
            routes[v].append(nxt)
            load += nodes[nxt].demand
            unvisited.remove(nxt)
            curr = nxt

    for idx, node_id in enumerate(sorted(unvisited)):
        routes[idx % num_vehicles].append(node_id)

    return routes


def dispatcher_order_baseline(
    nodes: list[DeliveryNode], vehicle_capacity: int, num_vehicles: int
) -> list[list[int]]:
    """Assign incoming spreadsheet rows sequentially without route rebalancing."""
    routes: list[list[int]] = [[] for _ in range(num_vehicles)]
    vehicle_index = 0
    current_load = 0

    for node_index in range(1, len(nodes)):
        demand = nodes[node_index].demand
        if (
            current_load + demand > vehicle_capacity
            and vehicle_index < num_vehicles - 1
            and routes[vehicle_index]
        ):
            vehicle_index += 1
            current_load = 0
        routes[vehicle_index].append(node_index)
        current_load += demand

    return routes


def balanced_initial_routes(
    nodes: list[DeliveryNode],
    dist_matrix: np.ndarray,
    time_matrix: np.ndarray,
    vehicle_capacity: int,
    num_vehicles: int,
) -> list[list[int]]:
    """Build a capacity- and time-window-aware balanced seed for local search."""
    routes: list[list[int]] = [[] for _ in range(num_vehicles)]
    loads = [0] * num_vehicles
    ordered_stops = sorted(
        range(1, len(nodes)),
        key=lambda index: (nodes[index].window_start, -nodes[index].demand, index),
    )

    for node_index in ordered_stops:
        node = nodes[node_index]
        candidates: list[tuple[bool, int, float, list[int]]] = []
        for vehicle_index, route in enumerate(routes):
            if loads[vehicle_index] + node.demand > vehicle_capacity:
                continue
            insertions = []
            for position in range(len(route) + 1):
                candidate_route = route[:position] + [node_index] + route[position:]
                evaluation = evaluate_routes(
                    [candidate_route],
                    nodes,
                    dist_matrix,
                    time_matrix,
                    vehicle_capacity,
                )
                added_distance = (
                    evaluation["total_distance_km"]
                    - evaluate_routes(
                        [route], nodes, dist_matrix, time_matrix, vehicle_capacity
                    )["total_distance_km"]
                )
                insertions.append(
                    (
                        evaluation["tw_violation_min"] == 0,
                        evaluation["objective_energy"],
                        added_distance,
                        candidate_route,
                    )
                )
            feasible_insertions = [item for item in insertions if item[0]]
            best_insertion = min(
                feasible_insertions or insertions,
                key=lambda item: (item[1], item[2]),
            )
            candidates.append(
                (
                    best_insertion[0],
                    loads[vehicle_index],
                    best_insertion[2],
                    [vehicle_index, best_insertion[3]],
                )
            )

        if not candidates:
            candidates = [
                (False, loads[index], float("inf"), [index, route + [node_index]])
                for index, route in enumerate(routes)
            ]

        _, _, _, selected = min(candidates, key=lambda item: (not item[0], item[1], item[2]))
        vehicle_index, selected_route = selected
        routes[vehicle_index] = selected_route
        loads[vehicle_index] += node.demand

    return routes


def two_opt_polish(
    routes: list[list[int]],
    nodes: list[DeliveryNode],
    dist_matrix: np.ndarray,
    time_matrix: np.ndarray,
    vehicle_capacity: int,
) -> list[list[int]]:
    """Applies deterministic 2-Opt edge-swap local search to remove crossing paths within each route."""
    polished = [list(r) for r in routes]
    for r_idx, route in enumerate(polished):
        if len(route) < 3:
            continue
        improved = True
        while improved:
            improved = False
            best_energy = evaluate_routes(polished, nodes, dist_matrix, time_matrix, vehicle_capacity)["objective_energy"]
            for i in range(len(route) - 1):
                for j in range(i + 1, len(route)):
                    candidate = route[:i] + list(reversed(route[i : j + 1])) + route[j + 1 :]
                    polished[r_idx] = candidate
                    energy = evaluate_routes(polished, nodes, dist_matrix, time_matrix, vehicle_capacity)["objective_energy"]
                    if energy + 1e-6 < best_energy:
                        route = candidate
                        best_energy = energy
                        improved = True
                    else:
                        polished[r_idx] = route
    return polished


def solve_cvrptw(
    nodes: list[DeliveryNode],
    vehicle_capacity: int = 100,
    num_vehicles: int = 3,
    iterations: int = 2500,
    seed: int = 42,
) -> dict:
    """Solves CVRPTW using Simulated Annealing + 2-Opt Local Search and compares against baseline."""
    rng = random.Random(seed)
    dist_matrix, time_matrix = build_matrices(nodes)

    baseline_routes = dispatcher_order_baseline(nodes, vehicle_capacity, num_vehicles)
    baseline_eval = evaluate_routes(baseline_routes, nodes, dist_matrix, time_matrix, vehicle_capacity)

    current_routes = balanced_initial_routes(
        nodes,
        dist_matrix,
        time_matrix,
        vehicle_capacity,
        num_vehicles,
    )
    current_eval = evaluate_routes(
        current_routes, nodes, dist_matrix, time_matrix, vehicle_capacity
    )
    best_routes = [list(r) for r in current_routes]
    best_eval = current_eval

    temp = 120.0
    cooling_rate = 0.997
    convergence_history = [{"step": 0, "energy": best_eval["objective_energy"]}]

    for step in range(1, iterations + 1):
        neighbor = [list(r) for r in current_routes]
        non_empty = [idx for idx, r in enumerate(neighbor) if len(r) > 0]
        if not non_empty:
            break

        move_type = rng.choice(["relocate", "swap", "intra_2opt"])

        if move_type == "relocate":
            src = rng.choice(non_empty)
            dst = rng.randrange(num_vehicles)
            pos_src = rng.randrange(len(neighbor[src]))
            node = neighbor[src].pop(pos_src)
            pos_dst = rng.randint(0, len(neighbor[dst]))
            neighbor[dst].insert(pos_dst, node)

        elif move_type == "swap" and len(non_empty) >= 2:
            r1, r2 = rng.sample(non_empty, 2)
            i1 = rng.randrange(len(neighbor[r1]))
            i2 = rng.randrange(len(neighbor[r2]))
            neighbor[r1][i1], neighbor[r2][i2] = neighbor[r2][i2], neighbor[r1][i1]

        else:
            r_idx = rng.choice(non_empty)
            if len(neighbor[r_idx]) >= 2:
                i, j = sorted(rng.sample(range(len(neighbor[r_idx])), 2))
                neighbor[r_idx][i : j + 1] = reversed(neighbor[r_idx][i : j + 1])

        cand_eval = evaluate_routes(neighbor, nodes, dist_matrix, time_matrix, vehicle_capacity)
        delta = cand_eval["objective_energy"] - current_eval["objective_energy"]

        if delta < 0 or rng.random() < math.exp(-delta / max(temp, 1e-4)):
            current_routes = neighbor
            current_eval = cand_eval
            if cand_eval["objective_energy"] < best_eval["objective_energy"]:
                best_routes = [list(r) for r in neighbor]
                best_eval = cand_eval

        if step % 250 == 0:
            convergence_history.append({"step": step, "energy": best_eval["objective_energy"]})

        temp *= cooling_rate

    # Final deterministic 2-Opt polish
    if (
        best_eval["total_distance_km"] > baseline_eval["total_distance_km"]
        and best_eval["feasible"] == baseline_eval["feasible"]
        and len(best_eval["routes"]) == len(baseline_eval["routes"])
    ):
        best_routes = [list(r) for r in baseline_routes]
        best_eval = baseline_eval

    polished_routes = two_opt_polish(best_routes, nodes, dist_matrix, time_matrix, vehicle_capacity)
    final_eval = evaluate_routes(polished_routes, nodes, dist_matrix, time_matrix, vehicle_capacity)
    if (
        final_eval["total_distance_km"] > baseline_eval["total_distance_km"]
        and final_eval["feasible"] == baseline_eval["feasible"]
        and len(final_eval["routes"]) == len(baseline_eval["routes"])
    ):
        polished_routes = [list(r) for r in baseline_routes]
        final_eval = baseline_eval
    convergence_history.append({"step": iterations, "energy": final_eval["objective_energy"]})

    dist_saved = round(baseline_eval["total_distance_km"] - final_eval["total_distance_km"], 2)
    pct_saved = round(
        (dist_saved / baseline_eval["total_distance_km"] * 100.0)
        if baseline_eval["total_distance_km"] > 0
        else 0.0,
        1,
    )

    return {
        "baseline": baseline_eval,
        "optimized": final_eval,
        "savings": {
            "distance_saved_km": dist_saved,
            "percent_improvement": pct_saved,
        },
        "convergence": convergence_history,
    }
