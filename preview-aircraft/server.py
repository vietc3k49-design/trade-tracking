"""Local read-only ADS-B demo. Run with python -X utf8 -B -u preview-aircraft/server.py."""

import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import socket
from threading import Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "positions.local.json"
ADSB_FI_INTERVAL = 15
FRESH_POSITION_AGE = 30
MAX_TRACE_POINTS = 240
MAX_POSITION_AGE = 90
MAX_FALLBACK_BODY_BYTES = 512 * 1024
ADSB_FI_OVERRIDE_SKEW = 60
ADSB_FI_GROUND_LANDING_AGE = 60
ADSB_LOL_LANDING_GAP = 3.0
HIGH_CRUISE_LANDING_MIN_AGE = 1200  # 20 min for >= 15,000 ft
MID_AIRBORNE_LANDING_MIN_AGE = 300  # 5 min for >= 5,000 ft or speed >= 250 kt
UNVERIFIED_CRUISE_LANDING_MIN_AGE = 3600  # 60 min if landed payload lacks BOTH destination and hist_callsign while previous was cruising
FLEET = {
    "888224": ("VN-A200", "Vietjet Air"),
    "888225": ("VN-A201", "Vietjet Air"),
    "88820e": ("VN-A279", "Sun PhuQuoc Airways"),
    "888220": ("VN-A286", "Sun PhuQuoc Airways"),
    "88808f": ("VN-A329", "Vietnam Airlines"),
    "888093": ("VN-A332", "Vietnam Airlines"),
    "8880a4": ("VN-A396", "Vietnam Airlines"),
    "88816a": ("VN-A619", "Vietnam Airlines"),
    "888140": ("VN-A643", "Vietjet Air"),
    "8880e4": ("VN-A886", "Vietnam Airlines"),
    "88823a": ("VN-A912", "Sun PhuQuoc Airways"),
    "8880ac": ("VN-A601", "Vietnam Airlines"),
    "88821b": ("VN-A282", "Sun PhuQuoc Airways"),
    "888187": ("VN-A872", "Vietnam Airlines"),
    "888061": ("VN-A363", "Pacific Airlines"),
    "888217": ("VN-A552", "Vietjet Air"),
    "8881ba": ("VN-A289", "Vietravel Airlines"),
    "88808b": ("VN-A324", "Vietnam Airlines"),
    "8880a5": ("VN-A397", "Vietnam Airlines"),
    "888226": ("VN-A202", "Vietjet Air"),
}
FLEET_BY_REG = {registration.strip().upper(): code for code, (registration, _) in FLEET.items()}
FLEET_BY_REG_COMPACT = {
    "".join(ch for ch in reg if ch.isalnum()): code for reg, code in FLEET_BY_REG.items()
}
AIRCRAFT_URL = "https://opendata.adsb.fi/api/v2/icao/" + ",".join(FLEET)
HISTORY_URL = "https://api.adsb.lol/1/trace/full/"
MAIN_MAP_CONFIG_URL = "http://127.0.0.1:8770/api/map-config"
AIRPORTS = {
    # 22 sân bay dân dụng Việt Nam
    "SGN": ("Tân Sơn Nhất", 10.8188, 106.6519),
    "HAN": ("Nội Bài", 21.2212, 105.8072),
    "DAD": ("Đà Nẵng", 16.0439, 108.1994),
    "PQC": ("Phú Quốc", 10.1698, 103.9931),
    "CXR": ("Cam Ranh", 11.9982, 109.2194),
    "HPH": ("Cát Bi", 20.8194, 106.7250),
    "VII": ("Vinh", 18.7376, 105.6708),
    "HUI": ("Phú Bài", 16.4015, 107.7026),
    "VCA": ("Cần Thơ", 10.0851, 105.7119),
    "DLI": ("Liên Khương", 11.7500, 108.3667),
    "UIH": ("Phù Cát", 13.9550, 109.0422),
    "VCL": ("Chu Lai", 15.4061, 108.7056),
    "THD": ("Thọ Xuân", 19.9017, 105.4678),
    "VDO": ("Vân Đồn", 21.1178, 107.4142),
    "VCS": ("Côn Đảo", 8.7318, 106.6289),
    "DIN": ("Điện Biên", 21.3975, 103.0078),
    "BMV": ("Buôn Ma Thuột", 12.6683, 108.1203),
    "PXU": ("Pleiku", 14.0045, 108.0172),
    "TBB": ("Tuy Hòa", 13.0496, 109.3337),
    "VKG": ("Rạch Giá", 9.9597, 105.1339),
    "CAH": ("Cà Mau", 9.1757, 105.1794),
    "VTG": ("Vũng Tàu", 10.3667, 107.0833),
    # Sân bay khu vực & quốc tế thường bay
    "ICN": ("Incheon", 37.4602, 126.4407),
    "GMP": ("Gimpo", 37.5583, 126.7906),
    "PUS": ("Gimhae", 35.1796, 128.9382),
    "NRT": ("Narita", 35.7720, 140.3929),
    "HND": ("Haneda", 35.5494, 139.7798),
    "KIX": ("Kansai", 34.4347, 135.2441),
    "FUK": ("Fukuoka", 33.5859, 130.4507),
    "NGO": ("Chubu Centrair", 34.8584, 136.8054),
    "TPE": ("Taoyuan", 25.0797, 121.2342),
    "KHH": ("Kaohsiung", 22.5771, 120.3500),
    "RMQ": ("Taichung", 24.2647, 120.6206),
    "HKG": ("Hong Kong", 22.3080, 113.9185),
    "MFM": ("Macau", 22.1496, 113.5915),
    "PVG": ("Shanghai Pudong", 31.1443, 121.8083),
    "PEK": ("Beijing Capital", 40.0799, 116.6031),
    "PKX": ("Beijing Daxing", 39.5098, 116.4105),
    "CAN": ("Guangzhou Baiyun", 23.3924, 113.2988),
    "SZX": ("Shenzhen Bao'an", 22.6393, 113.8107),
    "CTU": ("Chengdu Shuangliu", 30.5785, 103.9471),
    "TFU": ("Chengdu Tianfu", 30.3125, 104.4413),
    "CKG": ("Chongqing Jiangbei", 29.7192, 106.6417),
    "KMG": ("Kunming Changshui", 25.1019, 102.9292),
    "BKK": ("Suvarnabhumi", 13.6900, 100.7501),
    "DMK": ("Don Mueang", 13.9126, 100.6068),
    "HKT": ("Phuket", 8.1132, 98.3169),
    "CNX": ("Chiang Mai", 18.7668, 98.9626),
    "SIN": ("Singapore Changi", 1.3644, 103.9915),
    "KUL": ("Kuala Lumpur", 2.7456, 101.7099),
    "MNL": ("Manila", 14.5086, 121.0194),
    "CEB": ("Mactan-Cebu", 10.3075, 123.9794),
    "CGK": ("Soekarno-Hatta", -6.1256, 106.6559),
    "DPS": ("Ngurah Rai", -8.7482, 115.1672),
    "REP": ("Siem Reap", 13.4107, 103.8128),
    "SAI": ("Siem Reap-Angkor", 13.3694, 104.2225),
    "PNH": ("Phnom Penh", 11.5466, 104.8441),
    "KTI": ("Techo International", 11.3750, 104.9333),
    "VTE": ("Wattay", 17.9883, 102.5633),
    "LPQ": ("Luang Prabang", 19.8973, 102.1608),
    "RGN": ("Yangon", 16.9073, 96.1332),
    "SYD": ("Sydney", -33.9399, 151.1753),
    "MEL": ("Melbourne", -37.6690, 144.8410),
    "PER": ("Perth", -31.9403, 115.9672),
    "BNE": ("Brisbane", -27.3842, 153.1175),
    "DEL": ("Indira Gandhi", 28.5562, 77.1000),
    "BOM": ("Mumbai", 19.0896, 72.8656),
    "AMD": ("Ahmedabad", 23.0772, 72.6347),
    "COK": ("Cochin", 10.1520, 76.4019),
    "BLR": ("Bengaluru", 13.1986, 77.7066),
    "CDG": ("Paris Charles de Gaulle", 49.0097, 2.5479),
    "LHR": ("London Heathrow", 51.4700, -0.4543),
    "FRA": ("Frankfurt", 50.0379, 8.5622),
    "MUC": ("Munich", 48.3537, 11.7750),
    "SFO": ("San Francisco", 37.6213, -122.3790),
    "LAX": ("Los Angeles", 33.9416, -118.4085),
    "DXB": ("Dubai", 25.2532, 55.3657),
    "DOH": ("Hamad", 25.2731, 51.6081),
    "IST": ("Istanbul", 41.2753, 28.7519),
    "SVO": ("Sheremetyevo", 55.9726, 37.4146),
    "ALA": ("Almaty", 43.3521, 77.0405),
}
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "application/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def get_json(url, timeout):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "AIS Hub aircraft demo/1.0"})
    with urlopen(request, timeout=timeout) as response:
        payload = response.read()
    return json.loads(gzip.decompress(payload) if payload.startswith(b"\x1f\x8b") else payload)


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def bearing(value):
    return value % 360 if valid_number(value) and 0 <= value <= 360 else None


def haversine_km(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def airport_info(code):
    iata = sanitize_text(code, 8, upper=True)
    if not iata or iata not in AIRPORTS:
        return None
    name, lat, lon = AIRPORTS[iata]
    return (iata, name, lat, lon)


def nearest_airport(lat, lon, max_km=30.0):
    if not (valid_number(lat) and valid_number(lon)):
        return None
    best = None
    for code, (name, alat, alon) in AIRPORTS.items():
        dist = haversine_km(lat, lon, alat, alon)
        if dist <= max_km and (best is None or dist < best[2]):
            best = (code, name, dist)
    return best


def parse_positions(payload, received_at, source="adsb.fi"):
    rows = payload.get("ac") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Thiếu danh sách máy bay trong phản hồi")
    source_time = payload.get("now")
    if not valid_number(source_time):
        source_time = received_at
    if source_time > 100_000_000_000:
        source_time /= 1000
    if not received_at - MAX_POSITION_AGE <= source_time <= received_at + 5:
        raise ValueError("Mốc thời gian phản hồi nằm ngoài khoảng hợp lệ")

    positions = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("hex", "")).lower()
        lat, lon, age = row.get("lat"), row.get("lon"), row.get("seen_pos")
        if (code not in FLEET or not all(valid_number(value) for value in (lat, lon, age))
                or abs(lat) > 90 or abs(lon) > 180 or not 0 <= age <= MAX_POSITION_AGE):
            continue
        altitude = row.get("alt_baro")
        ground = row.get("ground")
        if type(ground) is not bool:
            ground = True if altitude == "ground" else False if valid_number(altitude) else None
        seen = row.get("seen")
        has_orientation = valid_number(seen) and 0 <= seen <= FRESH_POSITION_AGE and age <= FRESH_POSITION_AGE
        position = {
            "lat": lat, "lon": lon, "position_at": min(source_time, received_at) - age,
            "position_source": source, "position_kind": "live",
            "seen_at": min(source_time, received_at) - seen if valid_number(seen) and seen >= 0 else None,
            "ground": ground, "altitude_ft": altitude if valid_number(altitude) else None,
            "speed_kt": row["gs"] if valid_number(row.get("gs")) and row["gs"] >= 0 else None,
            "track": bearing(row.get("track")) if has_orientation else None,
            "true_heading": bearing(row.get("true_heading")) if has_orientation else None,
            "flight": str(row.get("flight") or "").strip()[:12],
        }
        if code not in positions or position["position_at"] >= positions[code]["position_at"]:
            positions[code] = position
    return positions


def parse_history(payload, code, received_at):
    if not isinstance(payload, dict) or str(payload.get("icao", "")).lower() != code:
        raise ValueError("Sai mã ICAO trong lịch sử")
    timestamp = payload.get("timestamp")
    trace = payload.get("trace")
    if not valid_number(timestamp) or not isinstance(trace, list):
        raise ValueError("Lịch sử thiếu mốc thời gian hoặc danh sách tọa độ")

    points = {}
    for row in trace:
        if not isinstance(row, list) or len(row) < 6 or not all(valid_number(value) for value in row[:3]):
            continue
        offset, lat, lon = row[:3]
        position_at = timestamp + offset
        if 0 <= offset and 0 < position_at <= received_at + 5 and abs(lat) <= 90 and abs(lon) <= 180:
            points[position_at] = row
    if not points:
        raise ValueError("Lịch sử không có tọa độ hợp lệ")

    times = sorted(points)[-MAX_TRACE_POINTS:]
    _, lat, lon, altitude, speed, direction, *details = points[times[-1]]
    ground = True if altitude == "ground" else False if valid_number(altitude) else None
    aircraft = details[2] if len(details) > 2 and isinstance(details[2], dict) else {}
    return {
        "lat": lat, "lon": lon, "position_at": times[-1],
        "position_source": "adsb.lol", "position_kind": "history",
        "seen_at": None, "ground": ground,
        "altitude_ft": altitude if valid_number(altitude) else None,
        "speed_kt": speed if valid_number(speed) and speed >= 0 else None,
        "track": bearing(direction) if ground is False else None,
        "true_heading": bearing(direction) if ground is True else None,
        "flight": str(aircraft.get("flight") or "").strip()[:12],
        "trail": [[points[at][2], points[at][1], at] for at in times],
    }


def retry_delay(value, minimum=ADSB_FI_INTERVAL):
    if not value:
        return 60
    if value.isdecimal():
        return max(minimum, int(value))
    try:
        return max(minimum, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return 60


def is_live(position, now):
    position_at = position.get("position_at")
    return (
        position.get("position_kind") == "live"
        and valid_number(position_at)
        and now - position_at < FRESH_POSITION_AGE
    )


def is_adsb_fi_live(position, now):
    return bool(position and position.get("position_source") == "adsb.fi" and is_live(position, now))


def sanitize_text(value, max_len, upper=False):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split()).strip()
    if not text:
        return None
    if upper:
        text = text.upper()
    return text[:max_len]


AIRLINE_PREFIX_ALIASES = {
    "HVN": "VN",
    "VN": "VN",
    "VJC": "VJ",
    "VJ": "VJ",
    "BAV": "QH",
    "QH": "QH",
    "VAG": "VU",
    "VU": "VU",
    "PIC": "BL",
    "BL": "BL",
    "SPQ": "9G",
    "9G": "9G",
}


def _normalize_flight_key(raw):
    if not isinstance(raw, str):
        return None
    text = "".join(ch for ch in raw.strip().upper() if ch.isalnum())
    if not text or not any(ch.isdigit() for ch in text):
        return None
    prefix = ""
    rest = text
    for length in (3, 2):
        cand = text[:length]
        if cand in AIRLINE_PREFIX_ALIASES and len(text) > length and text[length].isdigit():
            prefix = AIRLINE_PREFIX_ALIASES[cand]
            rest = text[length:]
            break
    if not prefix:
        idx = 0
        while idx < len(text) and text[idx].isalpha():
            idx += 1
        prefix = text[:idx]
        rest = text[idx:]
    digits = rest.lstrip("0") or "0" if rest.isdigit() else rest
    return (prefix, digits)


def flight_numbers_conflict(active_flight, hist_flight):
    active_key = _normalize_flight_key(active_flight)
    hist_key = _normalize_flight_key(hist_flight)
    if not active_key or not hist_key:
        return False
    return active_key != hist_key


def parse_timestamp(value, now):
    if value is None:
        return now
    if valid_number(value):
        ts = float(value)
        if ts > 100_000_000_000:
            ts /= 1000.0
        if not math.isfinite(ts) or ts <= 0:
            return now
        return now if ts > now + 60 else ts
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return now
        if text[-1] in ("Z", "z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ts = dt.timestamp()
        except (ValueError, TypeError, OverflowError):
            return now
        if not math.isfinite(ts) or ts <= 0:
            return now
        return now if ts > now + 60 else ts
    return now


def match_fleet_code(item, flight_to_code):
    icao_raw = str(item.get("icao_hex") or "").strip().lower()
    if icao_raw in FLEET:
        return icao_raw
    reg_raw = str(item.get("registration") or "").strip().upper()
    if reg_raw:
        if reg_raw in FLEET_BY_REG:
            return FLEET_BY_REG[reg_raw]
        reg_compact = "".join(ch for ch in reg_raw if ch.isalnum())
        if reg_compact in FLEET_BY_REG_COMPACT:
            return FLEET_BY_REG_COMPACT[reg_compact]
    callsign_raw = str(item.get("callsign") or item.get("flight") or "").strip().upper()
    if callsign_raw and callsign_raw in flight_to_code:
        return flight_to_code[callsign_raw]
    return None


class AircraftFeed:
    def __init__(self, state_file):
        self.state_file = state_file
        self.lock = Lock()
        try:
            cached = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = {}
        if not isinstance(cached, dict):
            cached = {}
        self.saved = {code: cached[code] for code in FLEET if isinstance(cached.get(code), dict)}
        for position in self.saved.values():
            position.setdefault("position_source", "adsb.fi")
            if position.get("position_kind") not in ("landing", "airport"):
                default_kind = "history" if position["position_source"] == "adsb.lol" else "live"
                position.setdefault("position_kind", default_kind)
                if position["position_source"] == "FlyItalyADSB":
                    position["position_kind"] = "history"
            if position.get("flight_status") == "landed":
                position["ground"] = True
                position["altitude_ft"] = 0
                position["speed_kt"] = 0
        retry_at = cached.get("_backup_retry_at")
        self.backup_retry_at = retry_at if valid_number(retry_at) else 0
        self.save_needed = False
        self.next_live_poll = 0
        self.live_check = {}
        self.live_sources = {}
        self._feed_status = "starting"
        self._feed_message = "Đang kết nối adsb.fi"
        self._next_poll = time.time()
        self.publish(self._feed_status, self._feed_message, self._next_poll)

    def _publish_locked(self, status, message, next_poll):
        now = time.time()
        self._feed_status = status
        self._feed_message = message
        self._next_poll = next_poll
        aircraft = []
        for code, (registration, airline) in FLEET.items():
            position = self.saved.get(code, {})
            position_status = "live" if is_live(position, now) else "last_seen" if position else "unknown"
            aircraft.append({"icao": code, "registration": registration, "airline": airline,
                             "status": position_status, **position})
        live_sources = {}
        if self.live_check:
            live_sources["adsb.fi"] = dict(self.live_check)
        for source_name, source_info in self.live_sources.items():
            live_sources[source_name] = dict(source_info)
        self.snapshot = {
            "source": "adsb.fi",
            "interval_seconds": ADSB_FI_INTERVAL,
            "fresh_seconds": FRESH_POSITION_AGE,
            "feed_status": status, "message": message,
            "last_poll_at": self.live_check.get("last_poll_at"), "last_success_at": self.live_check.get("last_success_at"),
            "next_poll_at": next_poll,
            "live_sources": live_sources,
            "pipeline": {
                "primary": {"source": "adsb.fi", "interval_seconds": ADSB_FI_INTERVAL},
                "fallback": {"source": "Flightradar24", "interval_seconds": 30},
                "landing": {"source": "adsb.lol", "mode": "once_on_landing"},
            },
            "aircraft": aircraft,
        }

    def publish(self, status, message, next_poll):
        with self.lock:
            self._publish_locked(status, message, next_poll)

    def missing_aircraft(self):
        now = time.time()
        airborne_missing = []
        with self.lock:
            for code, (registration, _) in FLEET.items():
                position = self.saved.get(code)
                if not position:
                    continue
                if is_adsb_fi_live(position, now):
                    continue
                if is_live(position, now):
                    continue
                if position.get("flight_status") == "landed":
                    continue
                ground = position.get("ground")
                if ground is True:
                    continue
                speed_kt = position.get("speed_kt")
                altitude_ft = position.get("altitude_ft")
                inferred_airborne = (
                    ground is None
                    and ((valid_number(speed_kt) and speed_kt >= 60) or (valid_number(altitude_ft) and altitude_ft > 0))
                )
                if ground is False or inferred_airborne:
                    airborne_missing.append({
                        "icao_hex": code,
                        "registration": registration,
                        "callsign": position.get("flight") or None,
                        "last_seen_at": position.get("position_at"),
                        "reason": "airborne_missing",
                    })
        airborne_missing.sort(
            key=lambda item: item["last_seen_at"] if valid_number(item.get("last_seen_at")) else -1,
            reverse=True,
        )
        return {
            "generated_at": int(now),
            "fresh_seconds": FRESH_POSITION_AGE,
            "aircraft": airborne_missing,
        }

    def _mark_grounded_landings_locked(self, now):
        changed = 0
        for code, position in list(self.saved.items()):
            if position.get("flight_status") == "landed":
                continue
            if position.get("ground") is not True:
                continue
            if is_live(position, now):
                continue
            pos_at = position.get("position_at")
            if not valid_number(pos_at) or now - pos_at < ADSB_FI_GROUND_LANDING_AGE:
                continue
            merged = dict(position)
            merged["flight_status"] = "landed"
            merged["ground"] = True
            merged["altitude_ft"] = 0
            merged["speed_kt"] = 0
            merged["landing_source"] = position.get("position_source") or "adsb.fi"
            merged["landed_at_epoch"] = pos_at
            merged["landing_trace_fetched"] = False
            nearest = nearest_airport(merged.get("lat"), merged.get("lon"))
            if nearest:
                iata, name, _ = nearest
                merged["landing_airport"] = iata
                merged["landing_place"] = f"{name} ({iata})"
                if not merged.get("destination"):
                    merged["destination"] = iata
            self.saved[code] = merged
            self.save_needed = True
            changed += 1
        return changed

    def _save_locked(self, positions):
        now = time.time()
        updated = self.saved.copy()
        landing_keys = (
            "landing_trace_fetched",
            "landing_trace_fetched_at",
            "landing_source",
            "landing_airport",
            "landing_place",
            "landed_at",
            "landed_at_epoch",
        )
        for code, position in positions.items():
            previous = self.saved.get(code, {})
            pos_at = position.get("position_at")
            if not valid_number(pos_at):
                continue
            prev_at = previous.get("position_at")
            incoming_source = position.get("position_source")
            if incoming_source == "Flightradar24" and is_adsb_fi_live(previous, now):
                continue
            if (
                is_adsb_fi_live(position, now)
                and previous.get("position_source") != "adsb.fi"
            ):
                if valid_number(prev_at) and pos_at < prev_at - ADSB_FI_OVERRIDE_SKEW:
                    continue
            elif valid_number(prev_at) and pos_at < prev_at:
                continue
            trace = {point[2]: point for point in position.get("trail", [])}
            trace.update({point[2]: point for point in previous.get("trail", [])})
            at = pos_at
            if valid_number(position.get("lat")) and valid_number(position.get("lon")):
                trace[at] = [position["lon"], position["lat"], at]
            trail = [trace[at] for at in sorted(trace)[-MAX_TRACE_POINTS:]]
            seen = position.get("seen_at")
            if position.get("position_kind") == "live" and position.get("position_source") == previous.get("position_source"):
                seen = max(seen or 0, previous.get("seen_at") or 0) or None
            record = {**position, "seen_at": seen, "trail": trail}
            if record.get("position_kind") == "live":
                for key in landing_keys:
                    record.pop(key, None)
                if record.get("flight_status") == "landed":
                    record.pop("flight_status", None)
            updated[code] = record
        if updated != self.saved:
            self.saved = updated
            self.save_needed = True
        if self.save_needed:
            temporary = self.state_file.with_suffix(".tmp.local.json")
            cached = {
                **updated,
                "_backup_retry_at": self.backup_retry_at,
            }
            temporary.write_text(json.dumps(cached, separators=(",", ":")), encoding="utf-8")
            temporary.replace(self.state_file)
            self.save_needed = False

    def save(self, positions):
        with self.lock:
            self._save_locked(positions)

    def ingest_fallback(self, payload):
        items = payload.get("aircraft") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise ValueError("Thiếu danh sách máy bay hợp lệ")
        now = time.time()
        incoming_ts = parse_timestamp(payload.get("collected_at"), now)
        received = len(items)
        accepted = 0
        landed_accepted = 0
        ignored = 0
        ignored_reasons = []

        with self.lock:
            flight_to_code = {}
            for code, pos in self.saved.items():
                fl = str(pos.get("flight") or "").strip().upper()
                if fl:
                    flight_to_code[fl] = code

            accepted_positions = {}
            for item in items:
                label = (
                    (item.get("callsign") or item.get("registration") or item.get("icao_hex") or "?")
                    if isinstance(item, dict) else "?"
                )
                if not isinstance(item, dict):
                    ignored += 1
                    ignored_reasons.append(f"{label}=invalid")
                    continue

                code = match_fleet_code(item, flight_to_code)
                if code is not None and is_adsb_fi_live(self.saved.get(code), now):
                    ignored += 1
                    ignored_reasons.append(f"{label}=adsb-fi-live")
                    continue

                is_landed = (
                    str(item.get("status") or "").strip().lower() == "landed"
                    or str(item.get("flight_status") or "").strip().lower() == "landed"
                )
                if is_landed:
                    if code is None:
                        ignored += 1
                        ignored_reasons.append(f"{label}=unmatched")
                        continue
                    previous = self.saved.get(code, {})
                    if code in accepted_positions or is_live(previous, now):
                        ignored += 1
                        ignored_reasons.append(f"{label}=live")
                        continue
                    if (
                        previous
                        and previous.get("ground") is False
                        and valid_number(previous.get("position_at"))
                    ):
                        age = now - previous["position_at"]
                        prev_alt = previous.get("altitude_ft")
                        prev_spd = previous.get("speed_kt")
                        if (
                            (valid_number(prev_alt) and prev_alt >= 15000 and age < HIGH_CRUISE_LANDING_MIN_AGE)
                            or (valid_number(prev_alt) and prev_alt >= 5000 and age < MID_AIRBORNE_LANDING_MIN_AGE)
                            or (prev_alt is None and valid_number(prev_spd) and prev_spd >= 250 and age < MID_AIRBORNE_LANDING_MIN_AGE)
                        ):
                            ignored += 1
                            ignored_reasons.append(f"{label}=recent-cruise")
                            continue
                        if age < 3600 and flight_numbers_conflict(
                            previous.get("flight"),
                            item.get("hist_callsign") or item.get("callsign"),
                        ):
                            ignored += 1
                            ignored_reasons.append(f"{label}=callsign-mismatch")
                            continue
                        incoming_dest = sanitize_text(item.get("destination"), 12, upper=True)
                        incoming_hist_cs = sanitize_text(item.get("hist_callsign"), 12, upper=True)
                        if (
                            age < UNVERIFIED_CRUISE_LANDING_MIN_AGE
                            and not incoming_dest
                            and not incoming_hist_cs
                            and (
                                (valid_number(prev_alt) and prev_alt >= 10000)
                                or (valid_number(prev_spd) and prev_spd >= 250)
                            )
                        ):
                            ignored += 1
                            ignored_reasons.append(f"{label}=unverified-cruise-landed")
                            continue
                    incoming_callsign = str(item.get("callsign") or item.get("flight") or "").strip()[:12]
                    existing_flight = str(previous.get("flight") or "").strip()[:12]
                    already_landed = previous.get("flight_status") == "landed"
                    if previous:
                        merged = dict(previous)
                    else:
                        merged = {
                            "lat": None,
                            "lon": None,
                            "position_at": None,
                            "position_source": "Flightradar24",
                            "position_kind": "history",
                        }
                    merged["flight_status"] = "landed"
                    merged["ground"] = True
                    merged["altitude_ft"] = 0
                    merged["speed_kt"] = 0
                    merged["landing_source"] = "Flightradar24"
                    incoming_origin = sanitize_text(item.get("origin"), 12, upper=True)
                    incoming_dest = sanitize_text(item.get("destination"), 12, upper=True)
                    incoming_landed_at = sanitize_text(item.get("landed_at"), 40)
                    merged["origin"] = incoming_origin if incoming_origin is not None else previous.get("origin")
                    merged["destination"] = incoming_dest if incoming_dest is not None else previous.get("destination")
                    merged["landed_at"] = incoming_landed_at if incoming_landed_at is not None else previous.get("landed_at")
                    merged["landed_at_epoch"] = (
                        previous.get("position_at") if valid_number(previous.get("position_at")) else now
                    )
                    if not (already_landed and previous.get("landing_trace_fetched")):
                        merged["landing_trace_fetched"] = False
                    dest_info = airport_info(merged.get("destination"))
                    if dest_info:
                        merged["landing_airport"] = dest_info[0]
                        merged["landing_place"] = f"{dest_info[1]} ({dest_info[0]})"
                    else:
                        nearest = nearest_airport(merged.get("lat"), merged.get("lon"))
                        if nearest:
                            merged["landing_airport"] = nearest[0]
                            merged["landing_place"] = f"{nearest[1]} ({nearest[0]})"
                    merged["flight"] = incoming_callsign or existing_flight
                    self.saved[code] = merged
                    self.save_needed = True
                    accepted += 1
                    landed_accepted += 1
                    continue

                if item.get("status") != "ok":
                    ignored += 1
                    err = item.get("error")
                    ignored_reasons.append(f"{label}={err or 'not-ok'}")
                    continue
                lat, lon = item.get("lat"), item.get("lon")
                if not (valid_number(lat) and valid_number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                    ignored += 1
                    ignored_reasons.append(f"{label}=bad-coord")
                    continue
                if code is None:
                    ignored += 1
                    ignored_reasons.append(f"{label}=unmatched")
                    continue
                previous = self.saved.get(code, {})
                existing_at = previous.get("position_at", 0)
                if valid_number(existing_at) and existing_at > incoming_ts:
                    ignored += 1
                    ignored_reasons.append(f"{label}=older-ts")
                    continue

                raw_alt = item.get("altitude_ft")
                altitude_ft = raw_alt if valid_number(raw_alt) else None
                raw_speed = item.get("ground_speed_kt")
                speed_kt = raw_speed if valid_number(raw_speed) and raw_speed >= 0 else None
                incoming_callsign = str(item.get("callsign") or "").strip()[:12]
                existing_flight = str(previous.get("flight") or "").strip()[:12]
                pos_record = {
                    "lat": lat,
                    "lon": lon,
                    "position_at": incoming_ts,
                    "position_source": "Flightradar24",
                    "position_kind": "live",
                    "flight_status": "live",
                    "seen_at": incoming_ts,
                    "ground": (altitude_ft == 0) if altitude_ft is not None else (
                        False if (speed_kt is not None and speed_kt >= 60) else None
                    ),
                    "altitude_ft": altitude_ft,
                    "speed_kt": speed_kt,
                    "track": bearing(item.get("track_deg")),
                    "true_heading": None,
                    "flight": incoming_callsign or existing_flight,
                }
                origin = sanitize_text(item.get("origin"), 12, upper=True)
                destination = sanitize_text(item.get("destination"), 12, upper=True)
                if origin:
                    pos_record["origin"] = origin
                if destination:
                    pos_record["destination"] = destination
                accepted_positions[code] = pos_record
                accepted += 1

            if accepted_positions or self.save_needed:
                self._save_locked(accepted_positions)

            prev_source = self.live_sources.get("Flightradar24", {})
            last_success = now if accepted > 0 else prev_source.get("last_success_at")
            self.live_sources["Flightradar24"] = {
                "status": "ok",
                "message": f"Đã nhận {accepted}/{received} vị trí/trạng thái từ Flightradar24",
                "last_poll_at": now,
                "last_success_at": last_success,
                "accepted_count": accepted,
                "last_ignored_reasons": ignored_reasons[:10],
            }
            self._publish_locked(self._feed_status, self._feed_message, self._next_poll)
            snapshot_at = int(time.time())

        if received > 0:
            clock = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
            detail = f" | chi tiết: {', '.join(ignored_reasons)}" if ignored_reasons else ""
            landed_note = f", gồm {landed_accepted} hạ cánh" if landed_accepted > 0 else ""
            print(
                f"{clock} Flightradar24 fallback: nhận {accepted}/{received} vị trí/trạng thái{landed_note} (bỏ qua {ignored}){detail}",
                flush=True,
            )

        return {
            "ok": True,
            "received": received,
            "accepted": accepted,
            "ignored": ignored,
            "snapshot_at": snapshot_at,
        }

    def read_backup(self, url, timeout=8):
        try:
            return get_json(url, timeout=timeout)
        except HTTPError as exc:
            if exc.code in (429, 503):
                delay = retry_delay(exc.headers.get("Retry-After"))
                with self.lock:
                    self.backup_retry_at = time.time() + delay
                    self.save_needed = True
                print(f"adsb.lol: HTTP {exc.code}, thử lại sau {delay:.0f} giây", flush=True)
            elif exc.code != 404:
                print(f"adsb.lol: HTTP {exc.code}", flush=True)
            exc.close()
        except (URLError, OSError, ValueError, EOFError) as exc:
            print(f"adsb.lol: {type(exc).__name__}", flush=True)
        return None

    def fetch_landing_trace_once(self, target_code=None, timeout=8):
        with self.lock:
            now = time.time()
            if now < self.backup_retry_at:
                return False
            code = None
            if target_code is not None:
                candidate = str(target_code).strip().lower()
                pos = self.saved.get(candidate)
                if pos and pos.get("flight_status") == "landed" and not pos.get("landing_trace_fetched"):
                    code = candidate
            else:
                pending = [
                    (c, pos) for c, pos in self.saved.items()
                    if pos.get("flight_status") == "landed" and not pos.get("landing_trace_fetched")
                ]
                if pending:
                    pending.sort(
                        key=lambda pair: (
                            pair[1].get("position_at")
                            if valid_number(pair[1].get("position_at"))
                            else pair[1].get("landed_at_epoch")
                            if valid_number(pair[1].get("landed_at_epoch"))
                            else -1
                        ),
                        reverse=True,
                    )
                    code = pending[0][0]
            if not code:
                return False

        polled_at = time.time()
        payload = (
            self.read_backup(HISTORY_URL + code)
            if timeout == 8
            else self.read_backup(HISTORY_URL + code, timeout=timeout)
        )
        with self.lock:
            if self.backup_retry_at > time.time():
                if self.save_needed:
                    self._save_locked({})
                prev_lol = self.live_sources.get("adsb.lol", {})
                self.live_sources["adsb.lol"] = {
                    "status": "rate_limited",
                    "last_poll_at": polled_at,
                    "last_success_at": prev_lol.get("last_success_at"),
                    "fetched_icao": code,
                    "message": "adsb.lol tạm giới hạn tốc độ, sẽ thử lại sau",
                }
                self._publish_locked(self._feed_status, self._feed_message, self._next_poll)
                return False

        trace = None
        if payload is not None:
            try:
                trace = parse_history(payload, code, time.time())
            except ValueError as exc:
                print(f"adsb.lol: {exc}", flush=True)

        with self.lock:
            now_done = time.time()
            previous = self.saved.get(code, {})
            if not previous or is_live(previous, now_done) or previous.get("flight_status") != "landed":
                return False

            merged = dict(previous)
            used_trace = False
            if trace is not None and (
                not valid_number(previous.get("position_at"))
                or trace["position_at"] > previous["position_at"]
                or (
                    previous.get("position_source") == "FlyItalyADSB"
                    and trace["position_at"] >= previous["position_at"]
                )
            ):
                used_trace = True
                merged["lat"] = trace["lat"]
                merged["lon"] = trace["lon"]
                merged["position_at"] = trace["position_at"]
                merged["position_source"] = "adsb.lol"
                merged["position_kind"] = "landing"
                merged["landing_source"] = "adsb.lol"
                merged["landed_at_epoch"] = trace["position_at"]
                merged["flight"] = trace.get("flight") or previous.get("flight") or ""
                merged["track"] = None
                merged["true_heading"] = trace.get("true_heading")
                trail_map = {
                    pt[2]: pt for pt in previous.get("trail", [])
                    if isinstance(pt, list) and len(pt) >= 3 and valid_number(pt[2])
                }
                for pt in trace.get("trail", []):
                    if isinstance(pt, list) and len(pt) >= 3 and valid_number(pt[2]):
                        trail_map[pt[2]] = pt
                merged["trail"] = [trail_map[at] for at in sorted(trail_map)[-MAX_TRACE_POINTS:]]

            merged["flight_status"] = "landed"
            merged["ground"] = True
            merged["altitude_ft"] = 0
            merged["speed_kt"] = 0

            dest_info = airport_info(merged.get("destination"))
            if used_trace or dest_info is None:
                nearest = nearest_airport(merged.get("lat"), merged.get("lon"), max_km=30.0)
                if nearest:
                    iata, name, _ = nearest
                    merged["landing_airport"] = iata
                    merged["landing_place"] = f"{name} ({iata})"
                    if not merged.get("destination"):
                        merged["destination"] = iata
                elif dest_info:
                    dest_iata, dest_name, dest_lat, dest_lon = dest_info
                    need_airport_snap = (
                        not valid_number(merged.get("lat"))
                        or not valid_number(merged.get("lon"))
                        or haversine_km(merged["lat"], merged["lon"], dest_lat, dest_lon) > 35.0
                    )
                    merged["landing_airport"] = dest_iata
                    merged["landing_place"] = f"{dest_name} ({dest_iata})"
                    if need_airport_snap:
                        merged["lat"] = dest_lat
                        merged["lon"] = dest_lon
                        merged["position_source"] = f"Sân bay {dest_iata}"
                        merged["position_kind"] = "airport"
                        merged["track"] = None
                        merged["true_heading"] = None
            else:
                dest_iata, dest_name, dest_lat, dest_lon = dest_info
                need_airport_snap = (
                    not valid_number(merged.get("lat"))
                    or not valid_number(merged.get("lon"))
                    or haversine_km(merged["lat"], merged["lon"], dest_lat, dest_lon) > 35.0
                )
                merged["landing_airport"] = dest_iata
                merged["landing_place"] = f"{dest_name} ({dest_iata})"
                if need_airport_snap:
                    merged["lat"] = dest_lat
                    merged["lon"] = dest_lon
                    merged["position_source"] = f"Sân bay {dest_iata}"
                    merged["position_kind"] = "airport"
                    merged["track"] = None
                    merged["true_heading"] = None

            if not valid_number(merged.get("landed_at_epoch")) and valid_number(merged.get("position_at")):
                merged["landed_at_epoch"] = merged["position_at"]
            merged["landing_trace_fetched"] = True
            merged["landing_trace_fetched_at"] = now_done

            self.saved[code] = merged
            self.save_needed = True
            self._save_locked({})

            reg = FLEET[code][0]
            flight_label = merged.get("flight") or reg
            place_label = (
                merged.get("landing_place")
                or (
                    f"{merged['lat']:.4f}, {merged['lon']:.4f}"
                    if valid_number(merged.get("lat")) and valid_number(merged.get("lon"))
                    else "chưa rõ vị trí"
                )
            )
            prev_lol = self.live_sources.get("adsb.lol", {})
            self.live_sources["adsb.lol"] = {
                "status": "ok",
                "last_poll_at": polled_at,
                "last_success_at": now_done if used_trace else prev_lol.get("last_success_at"),
                "fetched_icao": code,
                "message": (
                    f"Đã cập nhật điểm hạ cánh từ adsb.lol cho {reg} ({place_label})"
                    if used_trace
                    else f"Đã kiểm tra adsb.lol, giữ tọa độ hiện có cho {reg} ({place_label})"
                ),
            }
            self._publish_locked(self._feed_status, self._feed_message, self._next_poll)

        clock = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        source_note = "dùng trace adsb.lol" if used_trace else "giữ tọa độ hiện có"
        print(
            f"{clock} adsb.lol hạ cánh: {reg} ({flight_label}) tại {place_label} — {source_note}",
            flush=True,
        )
        return True

    def refresh_live(self, started):
        if started < self.next_live_poll:
            return {}
        polled_at = time.time()
        delay = ADSB_FI_INTERVAL
        positions = {}
        last_success = self.live_check.get("last_success_at")
        status, message = "ok", "Đã nhận dữ liệu từ adsb.fi"
        try:
            payload = get_json(AIRCRAFT_URL, timeout=8)
            positions = parse_positions(payload, time.time())
            last_success = time.time()
        except HTTPError as exc:
            status, message = "upstream_error", f"adsb.fi trả HTTP {exc.code}"
            if exc.code in (429, 503):
                delay = retry_delay(exc.headers.get("Retry-After"))
                # Retry-After is measured from the response, not the start of the request.
                started = time.monotonic()
            exc.close()
        except (URLError, OSError, ValueError, EOFError) as exc:
            status, message = "upstream_error", f"adsb.fi: {type(exc).__name__}"
        self.next_live_poll = started + delay
        now = time.time()
        fresh_count = sum(is_live(position, now) for position in positions.values())
        with self.lock:
            self.live_check = {
                "status": status, "message": message, "last_poll_at": polled_at,
                "last_success_at": last_success,
                "fresh_count": fresh_count,
            }
        clock = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        print(f"{clock} {message}: {fresh_count}/{len(FLEET)} vị trí mới, {len(positions)} tọa độ trả về", flush=True)
        return positions

    def run(self):
        while True:
            start = time.monotonic()
            positions = self.refresh_live(start)
            status, message = self.live_check["status"], self.live_check["message"]
            next_poll = time.time() + max(0, self.next_live_poll - time.monotonic())
            try:
                with self.lock:
                    self._save_locked(positions)
                    if self._mark_grounded_landings_locked(time.time()):
                        self._save_locked({})
                    self._publish_locked(status, message, next_poll)
            except OSError:
                status, message = "storage_error", "Đã nhận vị trí, chưa ghi được lịch sử xuống đĩa"
                self.publish(status, message, next_poll)
            wake_at = min(start + ADSB_FI_INTERVAL, self.next_live_poll)
            while True:
                remaining = wake_at - time.monotonic()
                if remaining < 3.0:
                    break
                try:
                    did_fetch = self.fetch_landing_trace_once(
                        timeout=min(8.0, max(2.0, remaining - 1.0))
                    )
                except OSError:
                    did_fetch = False
                if not did_fetch:
                    break
                remaining = wake_at - time.monotonic()
                if remaining < 3.0:
                    break
                time.sleep(min(ADSB_LOL_LANDING_GAP, max(0, remaining - 3.0)))
            time.sleep(max(0, wake_at - time.monotonic()))


class DemoServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, feed):
        super().__init__(("127.0.0.1", port), Handler)
        self.feed = feed

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def send_payload(self, content, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_json(self, payload, status=200):
        self.send_payload(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          "application/json; charset=utf-8", status)

    def check_loopback_host(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_json({"error": "Yêu cầu địa chỉ loopback"}, 403)
            return False
        return True

    def do_GET(self):
        if not self.check_loopback_host():
            return
        path = urlsplit(self.path).path
        if path in FILES:
            name, content_type = FILES[path]
            try:
                content = (ROOT / name).read_bytes()
            except OSError:
                self.send_json({"error": "Thiếu tệp giao diện"}, 404)
                return
            self.send_payload(content, content_type)
        elif path == "/api/aircraft":
            self.send_json(self.server.feed.snapshot)
        elif path == "/api/aircraft/missing":
            self.send_json(self.server.feed.missing_aircraft())
        elif path == "/api/map-config":
            try:
                config = get_json(MAIN_MAP_CONFIG_URL, timeout=2)
                token = config.get("mapbox_token", "") if isinstance(config, dict) else ""
            except (URLError, OSError, ValueError):
                token = ""
            self.send_json({"mapbox_token": token if isinstance(token, str) and token.startswith("pk.") else ""})
        elif path == "/health":
            self.send_json({"status": "ok"})
        elif path == "/favicon.ico":
            self.send_payload(b"", "image/x-icon", 204)
        else:
            self.send_json({"error": "Không tìm thấy"}, 404)

    def do_POST(self):
        if not self.check_loopback_host():
            return
        path = urlsplit(self.path).path
        if path != "/api/aircraft/fallback":
            self.send_json({"error": "Không tìm thấy"}, 404)
            return
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else -1
        except ValueError:
            length = -1
        if length < 0 or length > MAX_FALLBACK_BODY_BYTES:
            self.send_json({"error": "Kích thước nội dung không hợp lệ"}, 400)
            return
        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.send_json({"error": "JSON không hợp lệ"}, 400)
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("aircraft"), list):
            self.send_json({"error": "Thiếu danh sách máy bay hợp lệ"}, 400)
            return
        try:
            result = self.server.feed.ingest_fallback(payload)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        except OSError:
            self.send_json({"error": "Không ghi được trạng thái xuống đĩa"}, 500)
            return
        self.send_json(result)

    def log_request(self, code="-", size="-"):
        if code not in (200, 204):
            super().log_request(code, size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8772)
    args = parser.parse_args()
    feed = AircraftFeed(STATE_FILE)
    with DemoServer(args.port, feed) as server:
        Thread(target=feed.run, name="aircraft-feed", daemon=True).start()
        print(f"Demo máy bay: http://127.0.0.1:{server.server_port}/ (Ctrl+C để dừng)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
