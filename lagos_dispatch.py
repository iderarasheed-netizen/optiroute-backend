import csv
import math
import re
import secrets
from urllib.parse import urlencode

from solver import DeliveryNode


# Coordinates cover commercial districts and state capitals throughout Nigeria.
NIGERIA_HUBS: dict[str, tuple[float, float]] = {
    # Lagos
    "ikeja": (6.6018, 3.3515),
    "allen avenue": (6.6025, 3.3528),
    "computer village": (6.5944, 3.3412),
    "alausa": (6.6152, 3.3581),
    "ogba": (6.6336, 3.3389),
    "agege": (6.6180, 3.3209),
    "berger": (6.6478, 3.3742),
    "ojodu": (6.6450, 3.3680),
    "magodo": (6.6189, 3.3804),
    "ketu": (6.5967, 3.3881),
    "mile 12": (6.6062, 3.3976),
    "ikorodu": (6.6194, 3.5105),
    "maryland": (6.5768, 3.3665),
    "ojota": (6.5882, 3.3788),
    "gbagada": (6.5540, 3.3895),
    "anthony": (6.5641, 3.3698),
    "oshodi": (6.5568, 3.3436),
    "mushin": (6.5355, 3.3490),
    "isolo": (6.5312, 3.3225),
    "ejigbo": (6.5489, 3.3065),
    "egbeda": (6.5925, 3.2918),
    "iyana ipaja": (6.6145, 3.3012),
    "abule egba": (6.6492, 3.3035),
    "yaba": (6.5095, 3.3711),
    "sabo": (6.5122, 3.3755),
    "ebute metta": (6.4892, 3.3780),
    "surulere": (6.4969, 3.3540),
    "adeniran ogunsanya": (6.4955, 3.3562),
    "ojuelegba": (6.5091, 3.3618),
    "apapa": (6.4488, 3.3590),
    "mile 2": (6.4675, 3.3148),
    "festac": (6.4664, 3.2835),
    "amuwo odofin": (6.4712, 3.3045),
    "ojo": (6.4622, 3.1845),
    "ikoyi": (6.4549, 3.4346),
    "victoria island": (6.4281, 3.4219),
    "vi": (6.4281, 3.4219),
    "lekki": (6.4478, 3.4723),
    "lekki phase 1": (6.4478, 3.4723),
    "admiralty": (6.4455, 3.4690),
    "marwa": (6.4352, 3.5048),
    "chevron": (6.4412, 3.5365),
    "vgc": (6.4632, 3.5560),
    "ajah": (6.4698, 3.5852),
    "sangotedo": (6.4718, 3.6285),
    "epe": (6.5841, 3.9834),
    "badagry": (6.4150, 2.8813),
    "sango ota": (6.6963, 3.2397),
    "sango-ota": (6.6963, 3.2397),
    "agbara": (6.5245, 3.0545),
    "mowe": (6.8018, 3.4371),
    "ibafo": (6.7812, 3.3993),
    "redemption camp": (6.8150, 3.4330),
    "sagamu": (6.8485, 3.6463),
    "ijebu ode": (6.8194, 3.9189),
    "ijebu-ode": (6.8194, 3.9189),
    "ilaro": (6.8890, 3.0148),
    "lagos island": (6.4541, 3.3947),
    "marina": (6.4485, 3.3912),
    "idakum": (6.4670, 3.3850),
    # South West
    "abeokuta": (7.1475, 3.3619),
    "ibadan": (7.3775, 3.9470),
    "bodija": (7.4145, 3.9167),
    "bodija ibadan": (7.4145, 3.9167),
    "osogbo": (7.7827, 4.5418),
    "akure": (7.2571, 5.2058),
    "ado ekiti": (7.6233, 5.2215),
    "ekiti": (7.6233, 5.2215),
    "oyo": (7.8526, 3.9313),
    "ogbomoso": (8.1337, 4.2436),
    "iseyin": (7.9717, 3.5967),
    "saki": (8.6676, 3.3939),
    "ile ife": (7.4824, 4.5603),
    "ile-ife": (7.4824, 4.5603),
    "ilesa": (7.6279, 4.7416),
    "ede": (7.7369, 4.4350),
    "iwo": (7.6353, 4.1816),
    "ikire": (7.3675, 4.1833),
    "owo": (7.1962, 5.5868),
    "ikare": (7.5261, 5.7539),
    "ore": (6.7475, 4.8769),
    "ikole": (7.7895, 5.5161),
    "ijero": (7.8133, 5.0673),
    "ogun": (7.1475, 3.3619),
    "osun": (7.7827, 4.5418),
    "ondo": (7.2571, 5.2058),
    "ekiti state": (7.6233, 5.2215),
    # North Central and Abuja FCT
    "abuja": (9.0579, 7.4951),
    "wuse": (9.0765, 7.4898),
    "wuse 2": (9.0780, 7.4830),
    "wuse zone 4": (9.0606, 7.4704),
    "wuse zone4": (9.0606, 7.4704),
    "garki": (9.0370, 7.4890),
    "maitama": (9.0920, 7.4950),
    "gwarinpa": (9.1120, 7.3960),
    "kubwa": (9.1530, 7.3280),
    "lugbe": (8.9780, 7.3660),
    "gwagwalada": (8.9430, 7.0810),
    "ilorin": (8.4966, 4.5421),
    "offa": (8.1492, 4.7200),
    "jebba": (9.1197, 4.8196),
    "omu aran": (8.1389, 5.1022),
    "omu-aran": (8.1389, 5.1022),
    "lokoja": (7.8023, 6.7333),
    "okene": (7.5512, 6.2365),
    "kabba": (7.8272, 6.0732),
    "anyigba": (7.4934, 7.1695),
    "idah": (7.1060, 6.7380),
    "idahkan": (7.1060, 6.7380),
    "suleja": (9.1809, 7.1793),
    "minna": (9.6139, 6.5569),
    "kontagora": (10.4030, 5.4708),
    "bida": (9.0833, 6.0167),
    "new bussa": (9.8831, 4.5128),
    "jos": (9.8965, 8.8583),
    "bukuru": (9.7939, 8.8734),
    "pankshin": (9.3233, 9.4353),
    "kafanchan": (9.5833, 8.2917),
    "lafia": (8.4939, 8.5153),
    "keffi": (8.8488, 7.8736),
    "makurdi": (7.7322, 8.5391),
    "gboko": (7.3228, 9.0068),
    "otukpo": (7.1906, 8.1342),
    "nasarawa": (8.4939, 8.5153),
    "kogi": (7.8023, 6.7333),
    "kwara": (8.4966, 4.5421),
    "niger": (9.6139, 6.5569),
    "plateau": (9.8965, 8.8583),
    "benue": (7.7322, 8.5391),
    # South South
    "port harcourt": (4.8156, 7.0498),
    "trans amadi": (4.8170, 7.0492),
    "rumuokoro": (4.8580, 7.0760),
    "rumuokoro port harcourt": (4.8580, 7.0760),
    "warri": (5.5160, 5.7500),
    "sapele": (5.8941, 5.6767),
    "ughelli": (5.5000, 6.0030),
    "asaba": (6.1989, 6.7333),
    "agbor": (6.2530, 6.1942),
    "auchi": (7.0677, 6.2634),
    "ekpoma": (6.7477, 6.1284),
    "benin city": (6.3350, 5.6037),
    "benin": (6.3350, 5.6037),
    "uyo": (5.0377, 7.9128),
    "calabar": (4.9757, 8.3417),
    "yenagoa": (4.9267, 6.2676),
    "delta": (6.1989, 6.7333),
    "edo": (6.3350, 5.6037),
    "akwa ibom": (5.0377, 7.9128),
    "cross river": (4.9757, 8.3417),
    "bayelsa": (4.9267, 6.2676),
    "rivers": (4.8156, 7.0498),
    # South East
    "onitsha": (6.1498, 6.7857),
    "nnewi": (6.0193, 6.9141),
    "nnewi industrial": (6.0180, 6.9180),
    "ihiala": (5.8546, 6.8598),
    "ekwulobia": (6.0330, 7.0900),
    "awka": (6.2109, 7.0723),
    "enugu": (6.5244, 7.5106),
    "owerri": (5.4840, 7.0350),
    "okigwe": (5.8292, 7.3506),
    "orlu": (5.7957, 7.0350),
    "nsukka": (6.8567, 7.3958),
    "aba": (5.1066, 7.3667),
    "umuahia": (5.5249, 7.4946),
    "abakaliki": (6.3249, 8.1137),
    "afikpo": (5.8927, 7.9353),
    "ohafia": (5.6146, 7.8119),
    "eket": (4.6423, 7.9244),
    "ikot ekpene": (5.1819, 7.7148),
    "oron": (4.8220, 8.2310),
    "ikom": (5.9630, 8.7100),
    "ogoja": (6.6569, 8.7993),
    "bonny": (4.4527, 7.1686),
    "anambra": (6.2109, 7.0723),
    "imo": (5.4840, 7.0350),
    "abia": (5.5249, 7.4946),
    "ebonyi": (6.3249, 8.1137),
    # North West
    "kano": (12.0022, 8.5919),
    "sabon gari": (12.0007, 8.5540),
    "sabon gari kano": (12.0007, 8.5540),
    "kaduna": (10.5105, 7.4165),
    "zaria": (11.0855, 7.7199),
    "funtua": (11.5236, 7.3083),
    "katsina": (12.9978, 7.6176),
    "daura": (13.0320, 8.3230),
    "hadejia": (12.4500, 10.0400),
    "azare": (11.6760, 10.1940),
    "sokoto": (13.0059, 5.2476),
    "gusau": (12.1704, 6.6641),
    "birnin kebbi": (12.4539, 4.1975),
    "dutse": (11.7562, 9.3381),
    "jigawa": (11.7562, 9.3381),
    "zamfara": (12.1704, 6.6641),
    "kebbi": (12.4539, 4.1975),
    # North East
    "maiduguri": (11.8311, 13.1510),
    "bauchi": (10.3103, 9.8439),
    "gombe": (10.2897, 11.1710),
    "yola": (9.2035, 12.4954),
    "jalingo": (8.8937, 11.3596),
    "damaturu": (11.7470, 11.9660),
    "potiskum": (11.7110, 11.0810),
    "biu": (10.6110, 12.1950),
    "mubi": (10.2670, 13.2670),
    "wukari": (7.8535, 9.7833),
    "borno": (11.8311, 13.1510),
    "adamawa": (9.2035, 12.4954),
    "taraba": (8.8937, 11.3596),
    "yobe": (11.7470, 11.9660),
}

# Kept as a public alias for callers that still import the Lagos-only name.
LAGOS_LANDMARKS = NIGERIA_HUBS


def geocode_lagos_address(address_text: str, stop_index: int = 1) -> tuple[float, float, str]:
    """Match a Nigerian hub or landmark, then apply deterministic spiral jitter."""
    cleaned = address_text.lower().strip()
    matched_lat, matched_lng, matched_zone = 9.0579, 7.4951, "Abuja Central"

    for landmark in sorted(NIGERIA_HUBS.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(landmark)}\b", cleaned):
            matched_lat, matched_lng = NIGERIA_HUBS[landmark]
            matched_zone = landmark.title()
            break

    angle = (stop_index * 137.5) * (math.pi / 180.0)
    radius = 0.0022 * ((stop_index % 4) + 1)
    lat = round(matched_lat + radius * math.cos(angle), 5)
    lng = round(matched_lng + radius * math.sin(angle), 5)
    return lat, lng, matched_zone


def parse_dispatch_orders(raw_text: str, depot_landmark: str = "Ikeja") -> list[DeliveryNode]:
    """Parse CSV, tab-, pipe-, semicolon-, and multi-space-separated dispatch rows."""
    depot_lat, depot_lng, depot_zone = geocode_lagos_address(depot_landmark, stop_index=0)
    nodes: list[DeliveryNode] = [
        DeliveryNode(
            id="DEPOT",
            name=f"{depot_zone} Dispatch Depot",
            lat=depot_lat,
            lng=depot_lng,
            demand=0,
            window_start=0,
            window_end=600,
            service_time=0,
        )
    ]

    lines = [line.strip() for line in raw_text.strip().splitlines() if line.strip()]
    idx = 1
    for raw_line in lines:
        raw_line = raw_line.strip().strip('"').strip()
        if "\t" in raw_line:
            cells = [cell.strip().strip('"') for cell in raw_line.split("\t") if cell.strip()]
        elif "|" in raw_line:
            cells = [cell.strip().strip('"') for cell in raw_line.split("|") if cell.strip()]
        elif ";" in raw_line:
            cells = [cell.strip().strip('"') for cell in raw_line.split(";") if cell.strip()]
        elif "," in raw_line:
            cells = [cell.strip().strip('"') for cell in next(csv.reader([raw_line])) if cell.strip()]
        else:
            cells = [cell.strip().strip('"') for cell in re.split(r"\s{2,}", raw_line) if cell.strip()]

        if len(cells) < 2:
            continue
        if cells[0].strip().lower() == "customer" and cells[1].strip().lower() == "phone":
            continue

        customer = cells[0]
        if len(cells) >= 3 and re.search(r"\d{7,}", re.sub(r"[^\d]", "", cells[1])):
            phone = cells[1]
            address = cells[2]
            weight_str = cells[3] if len(cells) >= 4 else "15"
            window_tag = cells[4].lower() if len(cells) >= 5 else "any"
        else:
            phone = "0800-000-0000"
            address = cells[1]
            weight_str = cells[2] if len(cells) >= 3 else "15"
            window_tag = cells[3].lower() if len(cells) >= 4 else "any"

        weight_digits = re.sub(r"[^\d]", "", weight_str)
        demand = max(1, int(weight_digits)) if weight_digits else 15

        if "morning" in window_tag or "am" in window_tag:
            w_start, w_end = 0.0, 210.0
        elif "afternoon" in window_tag or "pm" in window_tag:
            w_start, w_end = 180.0, 420.0
        else:
            w_start, w_end = 0.0, 1440.0

        lat, lng, zone = geocode_lagos_address(address, stop_index=idx)
        display_name = f"{customer} ({phone}) — {address} [{zone}]"
        nodes.append(
            DeliveryNode(
                id=f"ORD-{idx:02d}",
                name=display_name,
                lat=lat,
                lng=lng,
                demand=demand,
                window_start=w_start,
                window_end=w_end,
                service_time=10.0,
            )
        )
        idx += 1

    return nodes


def build_whatsapp_driver_manifest(
    route: dict, start_time: str = "08:00", traffic_factor: float = 1.0
) -> dict:
    """Build a WhatsApp manifest and Google Maps directions URL with adjusted ETAs."""
    try:
        base_hr, base_min = map(int, start_time.split(":"))
    except ValueError:
        base_hr, base_min = 8, 0

    start_total_mins = base_hr * 60 + base_min
    stops = route["stops"]
    stops_otp = []
    used_otp_codes: set[str] = set()
    for stop_index, stop in enumerate(stops[1:-1], start=1):
        otp = f"{secrets.randbelow(10000):04d}"
        while otp in used_otp_codes:
            otp = f"{secrets.randbelow(10000):04d}"
        used_otp_codes.add(otp)
        stops_otp.append(
            {"stop_index": stop_index, "customer": stop["name"], "otp": otp}
        )
    otp_by_stop_index = {item["stop_index"]: item["otp"] for item in stops_otp}

    lines = [
        f"*NAIJAROUTE DISPATCH MANIFEST — {route['vehicle_id']}*",
        f"Departure: {base_hr:02d}:{base_min:02d} | Load: {route['total_load']}/{route['capacity']} kg | Dist: {route['distance_km']} km",
        "----------------------------------",
    ]

    coordinates = [f"{stop['lat']},{stop['lng']}" for stop in stops]
    for idx, stop in enumerate(stops):
        scaled_arrival = stop["arrival_min"] * traffic_factor
        total_mins = int(round(start_total_mins + scaled_arrival))
        eta = f"{(total_mins // 60) % 24:02d}:{total_mins % 60:02d}"

        if idx == 0:
            lines.append(f"[START {eta}] {stop['name']}")
        elif idx == len(stops) - 1:
            lines.append(f"[RETURN {eta}] {stop['name']}")
        else:
            lines.append(
                f"[STOP {idx} | ETA {eta} | OTP {otp_by_stop_index[idx]}] {stop['name']}"
            )

    query = {
        "api": "1",
        "origin": coordinates[0],
        "destination": coordinates[-1],
        "waypoints": "|".join(coordinates[1:-1]),
        "travelmode": "driving",
    }

    gmaps_url = "https://www.google.com/maps/dir/?" + urlencode(query)
    lines.extend(["----------------------------------", "Tap for Voice Navigation:", gmaps_url])

    return {
        "vehicle_id": route["vehicle_id"],
        "whatsapp_text": "\n".join(lines),
        "google_maps_url": gmaps_url,
        "stops_otp": stops_otp,
    }
