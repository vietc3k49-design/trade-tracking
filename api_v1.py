"""API v1 cho du an chinh: doc vi tri tau (co khoa) va webhook sau moi luot thu.

Chi dung thu vien chuan. Tep nay khong import app.py (tranh nap app hai lan khi chay
`python app.py`); app.py truyen du lieu da doc tu SQLite vao cac ham o day.

Hop dong (on dinh, chi them truong moi, khong doi/xoa truong cu):
  GET /api/v1/vessels[?group=container|bulk|barge|other]
  GET /api/v1/vessels/{mmsi}
  GET /api/v1/runs/latest
Khong co API lich su: SQLite chi giu vi tri hop le moi nhat cua moi tau (save_run xoa
vi tri cu). Du an chinh muon co hanh trinh thi tu luu moi su kien webhook.
Khoa: header `X-API-Key: <API_KEY>` hoac `Authorization: Bearer <API_KEY>`.
Webhook: dat WEBHOOK_URL (+ WEBHOOK_SECRET) trong .env; server POST su kien
`run.completed` sau moi luot thu moi, ky HMAC-SHA256 trong header X-Signature.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

API_VERSION = "1"
VESSEL_GROUPS = ("container", "bulk", "barge", "other")
WEBHOOK_TIMEOUT_SECONDS = 10
WEBHOOK_RETRY_DELAYS = (0, 30, 120)  # 3 lan thu: ngay, sau 30 giay, sau 2 phut
# Hanh trinh/AIS lay cung ban ghi vi tri hop le moi nhat. Chi gom phan GIAO cua 2 nguon
# (Open Waters tang 1 + MarineTraffic tang 2), chot 21/12/2026: khong co cang di, ATD, ETA.
VOYAGE_FIELDS = ("speed_kn", "course_deg", "heading_deg", "nav_status", "draught_m", "destination_port")
# coordinate_source -> (position_source, position_tier)
POSITION_SOURCES = {
    "openwaters_api": ("openwaters", 1),
    "marinetraffic_map": ("marinetraffic", 2),
}
# Ma loai tau ITU (AIS) -> nhan tho; chi dung khi tau chua co nhan MarineTraffic.
ITU_TYPE_EXACT = {30: "Fishing", 31: "Towing", 32: "Towing", 33: "Dredging", 34: "Diving", 35: "Military",
                  36: "Sailing", 37: "Pleasure Craft", 50: "Pilot", 51: "Search and Rescue", 52: "Tug",
                  53: "Port Tender", 54: "Anti-pollution", 55: "Law Enforcement", 58: "Medical Transport"}
ITU_TYPE_RANGES = ((20, "Wing in Ground"), (40, "High Speed Craft"), (60, "Passenger"), (70, "Cargo"),
                   (80, "Tanker"), (90, "Other Type"))


def itu_type_label(code) -> str | None:
    if type(code) is not int:
        return None
    if code in ITU_TYPE_EXACT:
        return ITU_TYPE_EXACT[code]
    for start, label in ITU_TYPE_RANGES:
        if start <= code <= start + 9:
            return label
    return None


def position_source(coordinate_source) -> tuple[str | None, int | None]:
    """Tang 1 = Open Waters API, tang 2 = tien ich Chrome. Nguon khac (vd tra cuu luc them tau) giu nguyen, tier null."""
    if not coordinate_source:
        return None, None
    return POSITION_SOURCES.get(coordinate_source, (coordinate_source, None))


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def iso_from_epoch(seconds) -> str | None:
    if type(seconds) not in (int, float):
        return None
    try:
        return datetime.fromtimestamp(seconds, timezone.utc).astimezone().isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def check_api_key(headers, expected: str) -> None:
    """Nem ApiError neu chua cau hinh khoa hoac khoa gui len sai."""
    if not expected:
        raise ApiError(503, "API v1 chua cau hinh khoa (dat API_KEY trong .env)")
    given = headers.get("X-API-Key") or ""
    auth = headers.get("Authorization") or ""
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:].strip()
    if not given or not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
        raise ApiError(401, "Sai hoac thieu API key")


def vessel_v1(v: dict) -> dict:
    """Chuyen mot dong latest_vessels() sang dinh dang v1 (luon du truong, thieu thi null)."""
    epoch_ms = v.get("ais_position_epoch_ms")
    has_position = v.get("lat") is not None and v.get("lon") is not None
    age = v.get("ais_age_hours")
    source, tier = position_source(v.get("coordinate_source")) if has_position else (None, None)
    mt_type = v.get("vessel_type")
    itu_type = v.get("ais_type") if type(v.get("ais_type")) is int else None
    fallback_type = None if mt_type else itu_type_label(itu_type)
    return {
        "mmsi": v.get("mmsi"),
        "shipid": v.get("shipid"),
        "name": v.get("name"),
        # Nhan MarineTraffic; chua co thi lay nhan tho tu ma ITU (vessel_type_source cho biet nguon).
        "vessel_type": mt_type or fallback_type,
        "vessel_type_source": "marinetraffic" if mt_type else ("ais_itu" if fallback_type else None),
        "ais_type": itu_type,
        "vessel_group": v.get("vessel_group"),
        "vessel_label": v.get("vessel_label_manual"),
        "tracking": bool(v.get("tracking")),
        "lat": v.get("lat") if has_position else None,
        "lon": v.get("lon") if has_position else None,
        "position_time": iso_from_epoch(epoch_ms / 1000) if type(epoch_ms) in (int, float) else None,
        "position_age_hours": round(age, 2) if type(age) in (int, float) else None,
        # Tang 1 = Open Waters API, tang 2 = tien ich Chrome doc ban do MarineTraffic.
        "position_source": source,
        "position_tier": tier,
        "collected_at": v.get("collected_at") if has_position else None,
        "last_status": v.get("latest_attempt_status"),
        "last_error": v.get("latest_attempt_error"),
        "last_attempt_at": v.get("latest_attempt_at"),
        # Them tu 21/12/2026; chua co thi null. flag = ma ISO 3166 alpha-2 (vd "VN").
        "imo": v.get("imo"),
        "callsign": v.get("callsign"),
        "flag": v.get("flag"),
        "voyage": {key: v.get(key) if has_position else None for key in VOYAGE_FIELDS},
    }


def vessels_response(vessels: list[dict], group: str | None = None) -> dict:
    if group is not None and group not in VESSEL_GROUPS:
        raise ApiError(400, "group chi nhan: " + ", ".join(VESSEL_GROUPS))
    items = [vessel_v1(v) for v in vessels if group is None or v.get("vessel_group") == group]
    return {"api_version": API_VERSION, "generated_at": utc_now_iso(), "count": len(items), "vessels": items}


def run_v1(row) -> dict | None:
    if row is None:
        return None
    return {
        "run_id": row["run_id"],
        "collected_at": row["collected_at"],
        "vessel_count": row["vessel_count"],
        "ok_count": row["ok_count"],
        "error_count": row["error_count"],
    }


# ---------------- Webhook ----------------

def sign(secret: str, timestamp_text: str, body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), timestamp_text.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def build_webhook_event(run: dict | None, vessels: list[dict]) -> dict:
    return {
        "event": "run.completed",
        "api_version": API_VERSION,
        "sent_at": utc_now_iso(),
        "run": run,
        "count": len(vessels),
        "vessels": [vessel_v1(v) for v in vessels],
    }


def valid_webhook_url(url: str) -> bool:
    parsed = urlparse(url or "")
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def post_webhook(url: str, secret: str, event: dict, log=print, sleep=time.sleep) -> bool:
    """Gui su kien, thu lai theo WEBHOOK_RETRY_DELAYS. Tra True neu ben nhan tra 2xx."""
    body = json.dumps(event, ensure_ascii=False).encode("utf-8")
    run_id = (event.get("run") or {}).get("run_id")
    for attempt, delay in enumerate(WEBHOOK_RETRY_DELAYS, start=1):
        if delay:
            sleep(delay)
        stamp = str(int(time.time()))
        headers = {"Content-Type": "application/json; charset=utf-8", "User-Agent": "trade-tracking-webhook/1",
                   "X-Event": event.get("event", ""), "X-Timestamp": stamp}
        if secret:
            headers["X-Signature"] = sign(secret, stamp, body)
        try:
            with urlopen(Request(url, data=body, headers=headers, method="POST"),
                         timeout=WEBHOOK_TIMEOUT_SECONDS) as resp:
                if 200 <= resp.status < 300:
                    log(f"{utc_now_iso()} [Webhook] Da gui {run_id} ({event.get('count')} tau) -> HTTP {resp.status}")
                    return True
                reason = f"HTTP {resp.status}"
        except HTTPError as exc:
            reason = f"HTTP {exc.code}"
            if 400 <= exc.code < 500 and exc.code not in (408, 429):
                log(f"{utc_now_iso()} [Webhook] Ben nhan tu choi {run_id}: {reason}, khong thu lai")
                return False
        except (URLError, OSError, ValueError) as exc:
            reason = type(exc).__name__
        log(f"{utc_now_iso()} [Webhook] Lan {attempt}/{len(WEBHOOK_RETRY_DELAYS)} loi {run_id}: {reason}")
    return False


def send_webhook_async(url: str, secret: str, event: dict, log=print) -> threading.Thread:
    thread = threading.Thread(target=post_webhook, args=(url, secret, event, log), daemon=True)
    thread.start()
    return thread
