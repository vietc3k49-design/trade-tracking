#!/usr/bin/env python3
"""
MVP server local theo doi tau - chi dung thu vien chuan Python 3.10+.

Khong can pip install gi ca: http.server + sqlite3 co san trong Python.

Cach dung:
    python app.py serve              # mo server http://127.0.0.1:8765
    python app.py ingest             # nap moi file JSON trong data/inbox/
    python app.py ingest <file.json> # nap mot file cu the
    python app.py init               # tao database + nap danh sach tau

Server xep lich moi 60 phut theo 2 tang: tang 1 server goi Open Waters AIS API (openwaters.py),
tang 2 tien ich Chrome chi nhan tau tang 1 khong doc duoc va gui JSON ve server
(serve --no-tier1: moi tau giao tien ich nhu truoc). POST /api/crawl/now {"limit": 4} chay thu ngay.
Tep Chrome luu du phong duoc chuyen tu Downloads vao data/inbox/ de nap vao SQLite.
Chong trung theo run_id va chi giu vi tri hop le moi nhat cho tung MMSI.
Bao mat: server mac dinh chi nghe 127.0.0.1. POST /api/ingest: neu dat bien
moi truong INGEST_TOKEN thi phai gui header X-Ingest-Token trung khop; neu
chua dat token thi chi chap nhan ket noi tu 127.0.0.1/::1 (Chrome extension
local). GET /api/danh-sach tra danh sach tau tu data/danh-sach-tau.txt.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlparse

import api_v1
import openwaters

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "vessels.db"
INBOX = BASE / "data" / "inbox"
VESSELS_FILE = BASE / "data" / "vessels.json"
VESSELS_TXT = BASE / "data" / "danh-sach-tau.txt"
ENV_FILE = BASE / ".env"  # test tro sang tep khong ton tai de khong doc khoa/webhook that
IMPORT_BATCH_LIMIT = 1000
PROGRESS_MAX_TOTAL = 10000
CRAWL_INTERVAL_SECONDS = 60 * 60
CHROME_RUN_SOURCE = "MarineTraffic Chrome extension (profile chinh)"
CHROME_RUN_SOURCES = {CHROME_RUN_SOURCE, "MarineTraffic Chrome extension (priority)"}
CHROME_DOWNLOAD_NAME = re.compile(r"(run-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6}-[0-9]{1,3})(?: \([1-9][0-9]*\))?\.json")
UI_VESSEL_FIELDS = (
    "mmsi", "name", "shipid", "lat", "lon", "tracking",
    "ais_position_epoch_ms", "position_read_at", "last_fetch_failed",
    "latest_attempt_status", "latest_attempt_error", "latest_attempt_at",
    "vessel_type", "vessel_group", "vessel_group_manual", "vessel_label_manual",
    # Từ khung thông tin công khai của MarineTraffic (extension >= 2.6.0) hoặc Open Waters; thiếu thì null.
    # flag = mã ISO alpha-2; coordinate_source "openwaters_api" = tầng 1, "marinetraffic_map" = tầng 2.
    "imo", "callsign", "flag", "nav_status", "speed_kn", "course_deg", "heading_deg", "draught_m",
    "destination_port", "ais_source", "coordinate_source", "ais_type",
)
# Trường chỉ lưu trong raw_json của observation (không có cột riêng).
RAW_ONLY_PANEL_FIELDS = ("origin_locode", "destination_locode", "ais_source")

WAKE_CONDITION = threading.Condition()
WAKE_SEQ = 0
SHUTDOWN_EVENT = threading.Event()
LOG_LOCK = threading.Lock()
LOOPBACK_IPS = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
ThreadingHTTPServer.daemon_threads = True


def log_line(msg) -> None:
    text = str(msg).rstrip("\r\n") + "\n"
    with LOG_LOCK:
        try:
            sys.stdout.write(text)
        except UnicodeEncodeError:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            sys.stdout.write(text.encode(enc, errors="replace").decode(enc, errors="replace"))
        sys.stdout.flush()


def notify_jobs_changed() -> None:
    global WAKE_SEQ
    with WAKE_CONDITION:
        WAKE_SEQ += 1
        WAKE_CONDITION.notify_all()


def pending_job_exists(conn: sqlite3.Connection, allow_scheduled: bool = False) -> bool:
    now = time.time()
    if conn.execute(
        "SELECT 1 FROM jobs WHERE status='running' "
        "AND claimed_at >= ? - CASE WHEN kind='scheduled' THEN 1800 ELSE 600 END LIMIT 1",
        (now,),
    ).fetchone():
        return False
    return conn.execute(
        "SELECT 1 FROM jobs WHERE ("
        "status='queued' OR (status='running' AND claimed_at < ? - CASE WHEN kind='scheduled' THEN 1800 ELSE 600 END)"
        ") AND (? OR kind<>'scheduled') LIMIT 1",
        (now, bool(allow_scheduled)),
    ).fetchone() is not None

SCHEMA = """
CREATE TABLE IF NOT EXISTS vessels (
    mmsi TEXT PRIMARY KEY,
    name TEXT, flag TEXT, vessel_type TEXT,
    length_m REAL, width_m REAL,
    shipid TEXT, note TEXT,
    tracking INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT,
    vessel_group_manual TEXT,
    vessel_label_manual TEXT,
    imo TEXT,
    callsign TEXT,
    ais_type INTEGER
);
CREATE TABLE IF NOT EXISTS deleted_vessels (
    mmsi TEXT PRIMARY KEY,
    deleted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_runs (
    run_id TEXT PRIMARY KEY,
    collected_at TEXT NOT NULL,
    source TEXT,
    vessel_count INTEGER NOT NULL DEFAULT 0,
    ok_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mmsi TEXT NOT NULL,
    ais_received_at TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    run_id TEXT,
    lat REAL, lon REAL,
    coordinate_source TEXT,
    speed_kn REAL, course_deg REAL, heading_deg REAL,
    nav_status TEXT, draught_m REAL,
    origin_port TEXT, atd TEXT,
    destination_port TEXT, eta TEXT,
    status TEXT NOT NULL DEFAULT 'ok',
    error TEXT,
    raw_json TEXT,
    UNIQUE (mmsi, ais_received_at)
);
CREATE INDEX IF NOT EXISTS idx_obs_mmsi_time ON observations (mmsi, ais_received_at DESC);
CREATE TABLE IF NOT EXISTS raw_payloads (
    run_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued', requested_at REAL NOT NULL,
    claimed_at REAL, result TEXT, error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_pending ON jobs(kind, target)
    WHERE status IN ('queued', 'running');
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    # DB tạo trước 20/12/2026 chưa có cột nhóm chỉnh tay; trước 21/12/2026 chưa có imo/callsign.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(vessels)")}
    # ais_type (mã loại tàu ITU từ Open Waters) có từ 21/12/2026 tối.
    for column, kind in (("vessel_group_manual", "TEXT"), ("vessel_label_manual", "TEXT"), ("imo", "TEXT"),
                         ("callsign", "TEXT"), ("ais_type", "INTEGER")):
        if column not in columns:
            try:
                conn.execute(f"ALTER TABLE vessels ADD COLUMN {column} {kind}")
            except sqlite3.OperationalError:
                pass  # Kết nối khác vừa thêm cột này.
    return conn


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def valid_coordinates(v):
    lat, lon = v.get("lat"), v.get("lon")
    return (type(lat) in (int, float) and type(lon) in (int, float)
            and -90 <= lat <= 90 and -180 <= lon <= 180)


PLACEHOLDER_VESSEL_NAME_RE = re.compile(r"^(?:t[aà]u|vessel)(?:\s*[·\-:]\s*\d*|\s+\d{9})?$", re.IGNORECASE)


def _parse_env_value(raw: str) -> str:
    val = raw.strip()
    if not val:
        return ""
    if val[0] in ('"', "'"):
        quote = val[0]
        end = val.find(quote, 1)
        return (val[1:end] if end != -1 else val[1:]).strip()
    return val.split("#", 1)[0].strip()


def load_mapbox_token() -> str:
    return env_setting("MAPBOX_TOKEN")


def env_setting(name: str) -> str:
    """Doc cau hinh tu bien moi truong, neu trong thi tu tep .env (doc moi lan, khong can khoi dong lai)."""
    env_val = os.environ.get(name)
    if env_val is not None:
        parsed = _parse_env_value(env_val)
        if parsed:
            return parsed
    env_path = ENV_FILE
    try:
        if env_path.is_file():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith("export "):
                    stripped = stripped[7:].strip()
                if "=" not in stripped:
                    continue
                key, raw_val = stripped.split("=", 1)
                if key.strip() == name:
                    return _parse_env_value(raw_val)
    except OSError:
        return ""
    return ""


def is_allowed_host(host_header: str | None, server_port: int) -> bool:
    if not isinstance(host_header, str) or not host_header.strip():
        return False
    host = host_header.strip().lower()
    return host in {
        f"127.0.0.1:{server_port}",
        f"localhost:{server_port}",
        f"[::1]:{server_port}",
    }


def is_real_vessel_name(name, mmsi) -> bool:
    if not isinstance(name, str):
        return False
    cleaned = name.strip()
    if not cleaned:
        return False
    if mmsi is not None and cleaned == str(mmsi).strip():
        return False
    if re.fullmatch(r"\d{9}", cleaned):
        return False
    if PLACEHOLDER_VESSEL_NAME_RE.fullmatch(cleaned):
        return False
    return True


VESSEL_TYPE_RE = re.compile(r"[A-Za-z][A-Za-z0-9 /&().,'+-]*")


def clean_vessel_type(value):
    """Nhãn loại tàu nguyên văn từ MarineTraffic (đồng bộ với vessel-type.js)."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not 2 <= len(text) <= 60 or not VESSEL_TYPE_RE.fullmatch(text):
        return None
    if re.search(r"\b(?:upgrade|unlock)\b", text, re.IGNORECASE):
        return None
    return text


PANEL_SHORT_TEXT_MAX = 60
LOCODE_RE = re.compile(r"([A-Z]{2}) ?([A-Z0-9]{3})")
CALLSIGN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .-]{0,14}")


def _panel_number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        return None
    return value


def _panel_text(value, limit=PANEL_SHORT_TEXT_MAX):
    """Chuỗi ngắn một dòng; sai kiểu, rỗng hoặc dài quá giới hạn thì null."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > limit or not text.isprintable():
        return None
    return text


def _panel_iso(value):
    text = _panel_text(value, 40)
    return text if text and timestamp(text) is not None else None


def _panel_imo(value):
    text = str(value).strip() if type(value) in (int, str) else ""
    if not re.fullmatch(r"[1-9][0-9]{6}", text):
        return None
    check = sum(int(d) * w for d, w in zip(text[:6], range(7, 1, -1))) % 10
    return text if check == int(text[6]) else None


def _panel_callsign(value):
    text = _panel_text(value, 15)
    return text if text and CALLSIGN_RE.fullmatch(text) else None


def _panel_flag(value):
    """Cờ tàu quy về mã ISO 3166 alpha-2 ("Vietnam"/"VN" -> "VN"); không nhận ra thì null."""
    return openwaters.canonical_flag(value)


def _panel_nav_status(value):
    """Mã AIS hoặc chữ MarineTraffic -> chữ chuẩn; "Class B" (loại thiết bị) -> null."""
    return _panel_text(openwaters.canonical_nav_status(value))


def _panel_ais_type(value):
    return value if type(value) is int and 1 <= value <= 99 else None


def _panel_locode(value):
    match = LOCODE_RE.fullmatch(_panel_text(value, 6) or "")
    return f"{match[1]} {match[2]}" if match else None


PANEL_FIELD_CLEANERS = {
    "speed_kn": lambda x: _panel_number(x, 0, 102.3),
    "course_deg": lambda x: _panel_number(x, 0, 360),
    "heading_deg": lambda x: _panel_number(x, 0, 359),
    "draught_m": lambda x: _panel_number(x, 0, 30),
    "nav_status": _panel_nav_status,
    "origin_port": _panel_text,
    "destination_port": _panel_text,
    "atd": _panel_iso,
    "eta": _panel_iso,
    "imo": _panel_imo,
    "callsign": _panel_callsign,
    "flag": _panel_flag,
    "origin_locode": _panel_locode,
    "destination_locode": _panel_locode,
    "ais_source": lambda x: _panel_text(x, 30),
    "ais_type": _panel_ais_type,
}
# Trường tạm của extension 2.6.0 (chữ thô cả bảng tàu): server bỏ đi, không lưu.
DROPPED_RECORD_FIELDS = ("panel_text",)


def drop_temporary_fields(v):
    if isinstance(v, dict) and any(key in v for key in DROPPED_RECORD_FIELDS):
        return {key: value for key, value in v.items() if key not in DROPPED_RECORD_FIELDS}
    return v


def clean_panel_fields(v: dict) -> dict:
    """Làm sạch trường đọc từ khung tàu MarineTraffic; sai kiểu/khoảng thì null, không bỏ bản ghi.

    Chỉ đụng tới khóa có trong bản ghi để bản ghi kiểu cũ giữ nguyên như trước.
    """
    if not any(key in v for key in PANEL_FIELD_CLEANERS):
        return v
    cleaned = {**v, **{key: clean(v[key]) for key, clean in PANEL_FIELD_CLEANERS.items() if key in v}}
    if cleaned.get("flag") is None and isinstance(v.get("flag"), str) and v["flag"].strip():
        cleaned["flag_raw"] = _panel_text(v["flag"])  # cờ chưa nhận ra: giữ chữ gốc trong raw_json
    return cleaned


def vessel_group(label) -> str:
    """Gom nhãn MarineTraffic về 4 nhóm: barge, container, bulk, other.

    Tính lúc đọc để sửa bảng gom là áp dụng ngay cho dữ liệu cũ. Sà lan xét trước
    để nhãn kiểu "Container Barge" vào đúng nhóm sà lan.
    """
    text = (label or "").lower()
    if re.search(r"\b(?:barge|pontoon)\b", text):
        return "barge"
    if "container" in text:
        return "container"
    if re.search(r"\bbulk\b|\bore carrier\b", text):
        return "bulk"
    return "other"


VESSEL_GROUPS = ("container", "bulk", "barge", "other")


MANUAL_LABEL_MAX = 60


def clean_manual_label(value):
    """Nhãn do người dùng tự nhập cho nhóm Others; rỗng thì coi như không nhập."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Nhãn tự nhập không hợp lệ.")
    text = " ".join(value.split())
    if not text:
        return None
    if len(text) > MANUAL_LABEL_MAX or not text.isprintable():
        raise ValueError(f"Nhãn tự nhập tối đa {MANUAL_LABEL_MAX} ký tự.")
    return text


def set_vessel_group(conn: sqlite3.Connection, mmsi, group, label=None) -> dict:
    """Người dùng tự chọn nhóm cho một tàu; None trả về chế độ tự gom theo nhãn.

    Chỉ nhóm Others được kèm nhãn tự nhập; nhãn gốc MarineTraffic không bị đổi.
    """
    if not isinstance(mmsi, str) or not re.fullmatch(r"[0-9]{9}", mmsi):
        raise ValueError("MMSI khong hop le.")
    if group is not None and group not in VESSEL_GROUPS:
        raise ValueError("Nhóm tàu không hợp lệ.")
    label = clean_manual_label(label)
    if label and group != "other":
        raise ValueError("Chỉ nhóm Others được nhập nhãn riêng.")
    row = conn.execute("SELECT vessel_type FROM vessels WHERE mmsi = ?", (mmsi,)).fetchone()
    if not row:
        raise LookupError("Không tìm thấy tàu")
    conn.execute(
        "UPDATE vessels SET vessel_group_manual = ?, vessel_label_manual = ?, updated_at = ? WHERE mmsi = ?",
        (group, label, now_iso(), mmsi))
    return {"ok": True, "mmsi": mmsi, "vessel_group_manual": group, "vessel_label_manual": label,
            "vessel_group": group or vessel_group(row["vessel_type"])}


def upsert_vessel(conn: sqlite3.Connection, v: dict) -> None:
    mmsi = str(v["mmsi"])
    raw_name = v.get("name")
    clean_name = raw_name.strip() if isinstance(raw_name, str) else None
    existing = conn.execute("SELECT name FROM vessels WHERE mmsi = ?", (mmsi,)).fetchone()
    if existing is not None:
        resolved_name = clean_name if is_real_vessel_name(clean_name, mmsi) else existing["name"]
    else:
        resolved_name = clean_name or None
    conn.execute(
        """
        INSERT INTO vessels (mmsi, name, flag, vessel_type, length_m, width_m,
                             shipid, note, tracking, updated_at)
        VALUES (:mmsi, :name, :flag, :vessel_type, :length_m, :width_m,
                :shipid, :note, :tracking, :updated_at)
        ON CONFLICT(mmsi) DO UPDATE SET
            name = :resolved_name,
            flag = COALESCE(excluded.flag, vessels.flag),
            vessel_type = COALESCE(excluded.vessel_type, vessels.vessel_type),
            length_m = COALESCE(excluded.length_m, vessels.length_m),
            width_m = COALESCE(excluded.width_m, vessels.width_m),
            shipid = COALESCE(excluded.shipid, vessels.shipid),
            note = COALESCE(excluded.note, vessels.note),
            updated_at = excluded.updated_at
        """,
        {
            "mmsi": mmsi,
            "name": resolved_name,
            "resolved_name": resolved_name,
            "flag": v.get("flag"),
            "vessel_type": v.get("vessel_type") or v.get("type"),
            "length_m": v.get("length_m"),
            "width_m": v.get("width_m"),
            "shipid": str(v["shipid"]) if v.get("shipid") else None,
            "note": v.get("note"),
            "tracking": 1 if v.get("tracking", True) else 0,
            "updated_at": now_iso(),
        },
    )


def parse_vessels_txt(path: Path | None = None) -> list[dict]:
    """Doc danh sach tau tu file txt, moi dong: MMSI | Ten tau | shipid (tuy chon).

    Chap nhan ca dau phay/tab lam dau phan cach. Dong # la ghi chu.
    Chi can MMSI o cot dau; ten va shipid co the bo trong.
    """
    path = VESSELS_TXT if path is None else path
    vessels = []
    if not path.exists():
        return vessels
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.replace("\t", "|").replace(",", "|").split("|")]
        mmsi = parts[0].strip()
        if not mmsi.isdigit():
            continue
        vessels.append({
            "mmsi": mmsi,
            "name": parts[1] if len(parts) > 1 and parts[1] else None,
            "shipid": parts[2] if len(parts) > 2 and parts[2] else None,
        })
    return vessels


def load_vessel_list(conn: sqlite3.Connection) -> int:
    """Nap danh sach tau: uu tien danh-sach-tau.txt, bo sung tu vessels.json neu co."""
    deleted = {r["mmsi"] for r in conn.execute("SELECT mmsi FROM deleted_vessels")}
    vessels = {v["mmsi"]: v for v in parse_vessels_txt()}
    has_txt = bool(vessels)
    if VESSELS_FILE.exists():
        data = json.loads(VESSELS_FILE.read_text(encoding="utf-8"))
        extra = data.get("vessels", data) if isinstance(data, dict) else data
        for v in extra:
            mmsi = str(v["mmsi"])
            if has_txt and mmsi not in vessels:
                continue
            # Dữ liệu JSON chỉ bổ sung thông tin còn thiếu ở lần khởi tạo.
            vessels[mmsi] = {**v, **{k: value for k, value in vessels.get(mmsi, {}).items() if value is not None}}
    loaded = 0
    for mmsi, v in vessels.items():
        if str(mmsi) in deleted:
            continue
        loaded += 1
        if not conn.execute("SELECT 1 FROM vessels WHERE mmsi = ?", (str(v["mmsi"]),)).fetchone():
            v["tracking"] = True
            upsert_vessel(conn, v)
    conn.commit()
    return loaded


def enable_all_tracking(conn: sqlite3.Connection) -> int:
    with conn:
        cur = conn.execute("UPDATE vessels SET tracking = 1 WHERE tracking = 0")
        return cur.rowcount


def delete_vessel(conn: sqlite3.Connection, mmsi: str) -> dict:
    if not isinstance(mmsi, str) or not re.fullmatch(r"[0-9]{9}", mmsi):
        raise ValueError("MMSI khong hop le.")
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT name FROM vessels WHERE mmsi = ?", (mmsi,)).fetchone()
        if not row:
            raise LookupError("Không tìm thấy tàu")
        old_name = row["name"]
        conn.execute("DELETE FROM observations WHERE mmsi = ?", (mmsi,))
        conn.execute("DELETE FROM vessels WHERE mmsi = ?", (mmsi,))
        conn.execute(
            "DELETE FROM jobs WHERE kind = 'position' AND target = ? AND status = 'queued'",
            (mmsi,),
        )
        conn.execute(
            "INSERT INTO deleted_vessels (mmsi, deleted_at) VALUES (?, ?) "
            "ON CONFLICT(mmsi) DO UPDATE SET deleted_at = excluded.deleted_at",
            (mmsi, now_iso()),
        )
    return {"deleted": mmsi, "name": old_name}


def ingest_payload(conn: sqlite3.Connection, payload: dict) -> dict:
    """Nap mot run JSON vao database. Tra ve thong ke."""
    run_id = str(payload.get("run_id") or payload.get("collected_at") or now_iso())
    collected_at = payload.get("collected_at") or now_iso()
    collected_stamp = timestamp(collected_at)
    if collected_stamp is None:
        raise ValueError("Mốc thu thập không hợp lệ")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        previous_run = conn.execute("SELECT * FROM collection_runs WHERE run_id = ?", (run_id,)).fetchone()
        if previous_run is not None:
            return {"run_id": run_id, "vessels": previous_run["vessel_count"], "ok": previous_run["ok_count"],
                    "errors": previous_run["error_count"], "inserted": 0,
                    "duplicates_skipped": previous_run["vessel_count"], "duplicate_run": True}
        return save_run(conn, payload, run_id, collected_at, collected_stamp)


def observation_ais_epoch(rec):
    """Ước lượng thời điểm AIS (epoch giây) của một bản ghi; không biết thì None.

    Tiện ích: thời điểm đọc trừ tuổi AIS công khai. Open Waters: ais_received_at = `seen`.
    """
    estimated = estimate_ais_epoch(rec.get("ais_age_read_at"), rec.get("position_read_at"),
                                   rec.get("ais_age_seconds_at_read"))
    if estimated is None and rec.get("coordinate_source") == openwaters.COORDINATE_SOURCE:
        estimated = timestamp(rec.get("ais_received_at"))
    return estimated


def position_rank(rec, collected_at):
    """Mốc so sánh hai vị trí của cùng tàu (kể cả khác nguồn): thời điểm AIS, thiếu thì lúc đọc/lúc thu."""
    stamp = observation_ais_epoch(rec)
    if stamp is None:
        stamp = timestamp(rec.get("position_read_at"))
    return timestamp(collected_at) if stamp is None else stamp


def save_run(conn, payload, run_id, collected_at, collected_stamp, close_position_jobs=True):
    payload = {**payload, "vessels": [drop_temporary_fields(v) for v in payload.get("vessels", [])]}
    vessels = payload["vessels"]
    ok = err = inserted = duplicates = 0
    deleted = {r["mmsi"] for r in conn.execute("SELECT mmsi FROM deleted_vessels")}
    superseded_ok_mmsis = set()

    conn.execute(
        "INSERT OR REPLACE INTO raw_payloads (run_id, payload_json) VALUES (?, ?)",
        (run_id, json.dumps(payload, ensure_ascii=False)),
    )
    for v in vessels:
        if not v.get("mmsi"):
            err += 1
            continue
        mmsi = str(v["mmsi"])
        if mmsi in deleted:
            continue
        v = clean_panel_fields(v)
        existing_vessel = conn.execute("SELECT name, vessel_type FROM vessels WHERE mmsi = ?", (mmsi,)).fetchone()
        type_label = clean_vessel_type(v.get("vessel_type"))
        if not existing_vessel:
            # flag/imo/callsign chỉ ghi từ bản ghi ok (xem bên dưới).
            upsert_vessel(conn, {**v, "vessel_type": type_label, "type": None, "tracking": False, "flag": None})
        elif not is_real_vessel_name(existing_vessel["name"], mmsi) and is_real_vessel_name(v.get("name"), mmsi):
            conn.execute(
                "UPDATE vessels SET name = ?, updated_at = ? WHERE mmsi = ?",
                (v["name"].strip(), now_iso(), mmsi),
            )
        if existing_vessel and type_label and type_label != existing_vessel["vessel_type"]:
            conn.execute(
                "UPDATE vessels SET vessel_type = ?, updated_at = ? WHERE mmsi = ?",
                (type_label, now_iso(), mmsi),
            )
        status = v.get("status", "ok")
        if status == "ok" and not valid_coordinates(v):
            v = {**v, "status": "error", "lat": None, "lon": None, "error": "Tọa độ không hợp lệ"}
            status = "error"
        sid = ship_id(v.get("shipid"))
        if sid and existing_vessel:
            # Tiện ích tự tra shipid ở tầng 2: chỉ điền khi tàu chưa có, không thay shipid khác đã lưu.
            conn.execute(
                "UPDATE vessels SET shipid = ?, updated_at = ? WHERE mmsi = ? AND shipid IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM vessels o WHERE o.shipid = ? AND o.mmsi <> ?)",
                (sid, now_iso(), mmsi, sid, mmsi),
            )
        if status == "ok":
            static = {key: v.get(key) for key in ("imo", "callsign", "flag", "ais_type")}
            if any(value is not None for value in static.values()):
                conn.execute(
                    "UPDATE vessels SET imo = COALESCE(:imo, imo), callsign = COALESCE(:callsign, callsign), "
                    "flag = COALESCE(:flag, flag), ais_type = COALESCE(:ais_type, ais_type), "
                    "updated_at = :updated_at WHERE mmsi = :mmsi",
                    {**static, "updated_at": now_iso(), "mmsi": mmsi},
                )
        ais_at = v.get("ais_received_at") or collected_at
        if status == "ok":
            # So theo thời điểm AIS ước lượng (không theo lúc đọc) để tầng 1 và tầng 2 so được với nhau;
            # bằng nhau thì giữ bản cũ.
            position_stamp = position_rank(v, collected_at)
            previous = conn.execute(
                "SELECT collected_at, raw_json FROM observations "
                "WHERE mmsi = ? AND status = 'ok' AND lat IS NOT NULL AND lon IS NOT NULL "
                "ORDER BY julianday(collected_at) DESC, id DESC LIMIT 1", (str(v["mmsi"]),),
            ).fetchone()
            if previous:
                previous_stamp = position_rank(json.loads(previous["raw_json"] or "{}"), previous["collected_at"])
                if previous_stamp is not None and position_stamp is not None and previous_stamp >= position_stamp:
                    if previous["collected_at"]:
                        conn.execute(
                            "DELETE FROM observations WHERE mmsi = ? AND status != 'ok' "
                            "AND julianday(collected_at) >= julianday(?) "
                            "AND julianday(collected_at) <= julianday(?)",
                            (mmsi, previous["collected_at"], collected_at),
                        )
                    else:
                        conn.execute(
                            "DELETE FROM observations WHERE mmsi = ? AND status != 'ok' "
                            "AND julianday(collected_at) <= julianday(?)",
                            (mmsi, collected_at),
                        )
                    superseded_ok_mmsis.add(mmsi)
                    ok += 1
                    duplicates += 1
                    continue
        cur = conn.execute(
            """
            INSERT INTO observations
                (mmsi, ais_received_at, collected_at, run_id, lat, lon,
                 coordinate_source, speed_kn, course_deg, heading_deg,
                 nav_status, draught_m, origin_port, atd,
                 destination_port, eta, status, error, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(mmsi, ais_received_at) DO UPDATE SET
                collected_at = excluded.collected_at, run_id = excluded.run_id,
                lat = excluded.lat, lon = excluded.lon,
                coordinate_source = excluded.coordinate_source,
                speed_kn = excluded.speed_kn, course_deg = excluded.course_deg,
                heading_deg = excluded.heading_deg,
                nav_status = excluded.nav_status, draught_m = excluded.draught_m,
                origin_port = excluded.origin_port, atd = excluded.atd,
                destination_port = excluded.destination_port, eta = excluded.eta,
                status = excluded.status, error = excluded.error,
                raw_json = excluded.raw_json
            WHERE excluded.status = 'ok'
            """,
            (
                str(v["mmsi"]), ais_at, collected_at, run_id,
                v.get("lat"), v.get("lon"), v.get("coordinate_source"),
                v.get("speed_kn"), v.get("course_deg"), v.get("heading_deg"),
                v.get("nav_status"), v.get("draught_m"),
                v.get("origin_port"), v.get("atd"),
                v.get("destination_port"), v.get("eta"),
                status, v.get("error"),
                json.dumps(v, ensure_ascii=False),
            ),
        )
        if cur.rowcount:
            inserted += 1
        else:
            duplicates += 1
        if status == "ok":
            ok += 1
            if cur.rowcount:
                conn.execute(
                    "DELETE FROM observations WHERE mmsi = ? AND status = 'ok' AND ais_received_at <> ?",
                    (str(v["mmsi"]), ais_at),
                )
        else:
            err += 1
        if close_position_jobs:
            conn.execute(
                "UPDATE jobs SET status = ?, error = ?, result = ? WHERE kind = 'position' AND target = ? "
                "AND status IN ('queued', 'running') AND requested_at <= ?",
                ("done" if status == "ok" else "error", v.get("error"), json.dumps({"run_id": run_id}),
                 str(v["mmsi"]), collected_stamp + 1),
            )

    if close_position_jobs and superseded_ok_mmsis:
        result_json = json.dumps({"run_id": run_id})
        for mmsi in superseded_ok_mmsis:
            conn.execute(
                "UPDATE jobs SET status = 'done', error = NULL, result = ? WHERE kind = 'position' AND target = ? "
                "AND status IN ('queued', 'running') AND requested_at <= ?",
                (result_json, mmsi, collected_stamp + 1),
            )

    conn.execute(
        """
        INSERT INTO collection_runs
            (run_id, collected_at, source, vessel_count, ok_count, error_count, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (run_id, collected_at, payload.get("source"), len(vessels), ok, err, now_iso()),
    )
    scheduled_job_id = payload.get("scheduled_job_id")
    scheduled_claimed_at = payload.get("scheduled_claimed_at")
    if type(scheduled_job_id) is int and type(scheduled_claimed_at) in (int, float):
        conn.execute("UPDATE jobs SET status = 'done', result = ? "
                     "WHERE kind = 'scheduled' AND id = ? AND status = 'running' AND claimed_at = ?",
                     (json.dumps({"run_id": run_id, "ok": ok, "errors": err}),
                      scheduled_job_id, scheduled_claimed_at))
    return {"run_id": run_id, "vessels": len(vessels), "ok": ok, "errors": err,
            "inserted": inserted, "duplicates_skipped": duplicates}


def ingest_file(conn: sqlite3.Connection, path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    result = ingest_payload(conn, payload)
    result["file"] = path.name
    return result


def ingest_inbox(conn: sqlite3.Connection) -> list[dict]:
    INBOX.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(INBOX.glob("*.json")):
        try:
            result = ingest_file(conn, path)
            if not result.get("duplicate_run"):
                results.append(result)
        except Exception as exc:
            results.append({"file": path.name, "error": str(exc)})
    return results


def collect_downloads(downloads_dir: Path) -> None:
    if downloads_dir.resolve() == INBOX.resolve():
        return
    INBOX.mkdir(parents=True, exist_ok=True)
    for source in sorted(downloads_dir.glob("run-*.json")):
        name = CHROME_DOWNLOAD_NAME.fullmatch(source.name)
        if not name or not source.is_file() or source.is_symlink():
            continue
        try:
            original = source.read_bytes()
            payload = json.loads(original.decode("utf-8-sig"))
            if (not isinstance(payload, dict) or payload.get("source") not in CHROME_RUN_SOURCES
                    or payload.get("run_id") != name[1] or timestamp(payload.get("collected_at")) is None):
                continue
            vessels = payload.get("vessels")
            if not isinstance(vessels, list) or len(vessels) > PROGRESS_MAX_TOTAL or any(
                not isinstance(v, dict) or not re.fullmatch(r"[0-9]{9}", str(v.get("mmsi")))
                or v.get("status") not in ("ok", "error") for v in vessels
            ):
                continue
            target = INBOX / f"{name[1]}.json"
            if target.is_symlink():
                continue
            if not target.exists():
                # Publish the complete file in one step, even if Downloads is on another drive.
                with NamedTemporaryFile(dir=INBOX, suffix=".tmp", delete=False) as staged:
                    temporary = Path(staged.name)
                    try:
                        staged.write(original)
                        staged.close()
                        temporary.replace(target)
                    finally:
                        temporary.unlink(missing_ok=True)
            if target.read_bytes() == original and source.read_bytes() == original:
                source.unlink()
        except (OSError, ValueError):
            # Keep partial files, unavailable files and conflicting copies for a later scan.
            continue


def clean_log_text(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    chars = [
        " " if ch in "\r\n\t" else ch
        for ch in value
        if ch in "\r\n\t" or not unicodedata.category(ch).startswith("C")
    ]
    return re.sub(r"\s+", " ", "".join(chars)).strip()[:limit].rstrip()


def iso_timestamp(value):
    if isinstance(value, str):
        text = value.strip()
        if text and timestamp(text) is not None:
            return text
    return None


def estimate_ais_epoch(ais_age_read_at, position_read_at, ais_age_seconds_at_read):
    read = timestamp(ais_age_read_at or position_read_at)
    age = ais_age_seconds_at_read
    if read is not None and type(age) in (int, float) and math.isfinite(age) and 0 <= age <= 31536000:
        return read - age
    return None


LOOKUP_OPTIONAL_PANEL_FIELDS = (
    "ais_type", "flag", "imo", "callsign", "speed_kn", "course_deg",
    "heading_deg", "nav_status", "draught_m", "destination_port",
)


def normalize_lookup_candidate(candidate, sid, mmsi, name):
    item = {"mmsi": mmsi, "shipid": sid, "name": name}
    if valid_coordinates(candidate):
        position_read_at = iso_timestamp(candidate.get("position_read_at"))
        age = candidate.get("ais_age_seconds_at_read")
        ais_age_seconds = age if type(age) in (int, float) and math.isfinite(age) and age >= 0 else None
        ais_age_read_at = iso_timestamp(candidate.get("ais_age_read_at")) or position_read_at
        estimated = estimate_ais_epoch(ais_age_read_at, position_read_at, ais_age_seconds)
        item.update(
            lat=float(candidate["lat"]),
            lon=float(candidate["lon"]),
            coordinate_source=clean_log_text(candidate.get("coordinate_source"), 64) or "marinetraffic_map",
            position_read_at=position_read_at,
            ais_age_seconds_at_read=ais_age_seconds,
            ais_age_read_at=ais_age_read_at,
            ais_position_epoch_ms=round(estimated * 1000) if estimated is not None else None,
            position_error=None,
        )
    else:
        item.update(
            lat=None,
            lon=None,
            coordinate_source=None,
            position_read_at=None,
            ais_age_seconds_at_read=None,
            ais_age_read_at=None,
            ais_position_epoch_ms=None,
            position_error=clean_log_text(candidate.get("position_error"), 160) or None,
        )
    for key in LOOKUP_OPTIONAL_PANEL_FIELDS:
        if key in candidate:
            item[key] = PANEL_FIELD_CLEANERS[key](candidate[key])
    if "stale" in candidate and isinstance(candidate["stale"], bool):
        item["stale"] = candidate["stale"]
    return item


def latest_vessels(conn: sqlite3.Connection, include_untracked=False) -> list[dict]:
    rows = conn.execute(
        """
        SELECT v.*, o.ais_received_at, o.collected_at, o.lat, o.lon,
               o.coordinate_source, o.speed_kn, o.course_deg, o.heading_deg,
               o.nav_status, o.draught_m, o.origin_port, o.atd,
               o.destination_port, o.eta, o.status, o.error, o.raw_json, o.run_id,
               a.status AS latest_attempt_status,
               CASE WHEN a.status IS NOT NULL AND a.status != 'ok' THEN a.error ELSE NULL END AS latest_attempt_error,
               a.collected_at AS latest_attempt_at,
               a.run_id AS latest_attempt_run_id
        FROM vessels v
        LEFT JOIN observations o ON o.id = (
            SELECT id FROM observations
            WHERE mmsi = v.mmsi AND status = 'ok' AND lat IS NOT NULL AND lon IS NOT NULL
            ORDER BY julianday(collected_at) DESC, id DESC LIMIT 1
        )
        LEFT JOIN observations a ON a.id = (
            SELECT id FROM observations
            WHERE mmsi = v.mmsi
            ORDER BY julianday(collected_at) DESC, id DESC LIMIT 1
        )
        WHERE v.tracking = 1 OR ?
        ORDER BY v.name, v.mmsi
        """, (include_untracked,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        raw = json.loads(d.pop("raw_json") or "{}")
        estimated = observation_ais_epoch(raw)
        d["position_read_at"] = raw.get("position_read_at") or d["collected_at"]
        for key in RAW_ONLY_PANEL_FIELDS:
            d[key] = raw.get(key)
        # Dữ liệu lưu trước 21/12/2026 có thể còn tên nước/"Class B": quy về một dạng khi đọc.
        d["flag"] = openwaters.canonical_flag(d.get("flag"))
        d["nav_status"] = _panel_nav_status(d.get("nav_status"))
        d["ais_type"] = _panel_ais_type(d.get("ais_type"))
        d["ais_position_epoch_ms"] = round(estimated * 1000) if estimated is not None else None
        d["ais_age_hours"] = max(0, (time.time() - estimated) / 3600) if estimated is not None else None
        d["last_fetch_failed"] = bool(d["latest_attempt_status"] and d["latest_attempt_status"] != "ok")
        manual = d.get("vessel_group_manual")
        d["vessel_group_manual"] = manual if manual in VESSEL_GROUPS else None
        d["vessel_group"] = d["vessel_group_manual"] or vessel_group(d.get("vessel_type"))
        d["vessel_label_manual"] = d.get("vessel_label_manual") if d["vessel_group_manual"] == "other" else None
        out.append(d)
    return out


def history_row(row) -> dict:
    """Một dòng lịch sử; bỏ panel_text tạm (bản ghi extension 2.6.0 cũ còn lưu) khỏi raw_json."""
    d = dict(row)
    if d.get("raw_json"):
        try:
            raw = json.loads(d["raw_json"])
        except ValueError:
            raw = None
        if isinstance(raw, dict) and any(key in raw for key in DROPPED_RECORD_FIELDS):
            d["raw_json"] = json.dumps(drop_temporary_fields(raw), ensure_ascii=False)
    return d


def fire_webhook(run_id) -> None:
    """Gui su kien run.completed cho du an chinh neu .env co WEBHOOK_URL. Khong bao gio lam hong luot nap."""
    try:
        url = env_setting("WEBHOOK_URL")
        if not url:
            return
        if not api_v1.valid_webhook_url(url):
            print(f"{now_iso()} [Webhook] WEBHOOK_URL khong hop le (can http:// hoac https://), bo qua.", flush=True)
            return
        with closing(connect()) as c:
            row = c.execute("SELECT * FROM collection_runs WHERE run_id = ?", (run_id,)).fetchone()
            vessels = latest_vessels(c)
        event = api_v1.build_webhook_event(api_v1.run_v1(row), vessels)
        api_v1.send_webhook_async(url, env_setting("WEBHOOK_SECRET"), event,
                                  log=lambda message: print(message, flush=True))
    except Exception as exc:  # webhook la phu, khong duoc chan luong thu tau
        print(f"{now_iso()} [Webhook] Khong tao duoc su kien cho {run_id}: {type(exc).__name__}", flush=True)


def tracking_list(conn):
    rows = {r["mmsi"]: dict(r) for r in conn.execute(
        "SELECT mmsi, name, shipid, vessel_type FROM vessels WHERE tracking = 1 ORDER BY rowid",
    )}
    first = [rows.pop(v["mmsi"]) for v in parse_vessels_txt() if v["mmsi"] in rows]
    return first + list(rows.values())


def ship_id(value):
    value = str(value or "").strip()
    parsed = urlparse(value)
    if parsed.hostname in ("www.marinetraffic.com", "marinetraffic.com"):
        match = re.search(r"/shipid:(\d+)(?:/|$)", parsed.path)
        value = match[1] if match else ""
    return value if re.fullmatch(r"[1-9][0-9]{0,12}", value) else None


IMPORT_COLUMNS = ("mmsi", "name", "shipid", "group", "label")
IMPORT_HEADER_ALIASES = {"nhom": "group", "nhan": "label", "nhan rieng": "label", "ten": "name", "ten tau": "name"}
# Tên nhóm người dùng hay gõ trong CSV; mã nhóm gốc vẫn dùng được.
IMPORT_GROUP_ALIASES = {
    "container": "container", "cong": "container", "tau cong": "container", "tau container": "container",
    "bulk": "bulk", "roi": "bulk", "tau roi": "bulk",
    "barge": "barge", "sa lan": "barge", "xa lan": "barge",
    "other": "other", "others": "other", "khac": "other",
}


def fold_text(value):
    """Bỏ dấu, hạ chữ thường, gom khoảng trắng để so tên cột và tên nhóm."""
    text = unicodedata.normalize("NFD", str(value).replace("đ", "d").replace("Đ", "D"))
    return " ".join("".join(ch for ch in text if not unicodedata.combining(ch)).casefold().split())


def parse_import(text):
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    columns = None
    for line, row in enumerate(rows, 1):
        parts = [part.strip() for part in row]
        if not any(parts):
            continue
        header = [IMPORT_HEADER_ALIASES.get(fold_text(p), p.lower()) for p in parts]
        if line == 1 and set(header) <= set(IMPORT_COLUMNS):
            columns = header
            continue
        if columns:
            if len(parts) > len(columns):
                yield {"line": line, "invalid": True}
                continue
            yield {"line": line, **dict(zip(columns, parts))}
        elif len(parts) == 1 and not parts[0].isdigit():
            yield {"line": line, "name": parts[0]}
        elif len(parts) <= len(IMPORT_COLUMNS):
            yield {"line": line, **dict(zip(IMPORT_COLUMNS, parts))}
        else:
            yield {"line": line, "invalid": True}


def preview_import(conn, payload):
    rows = payload.get("rows", [])
    if not isinstance(rows, list):
        raise ValueError("Danh sách dòng nhập không hợp lệ")
    source = rows + list(parse_import(payload.get("csv", "")))
    if len(source) > IMPORT_BATCH_LIMIT:
        raise ValueError(f"Mỗi lần nhập tối đa {IMPORT_BATCH_LIMIT} dòng")
    seen = set()
    result = []
    for i, row in enumerate(source, 1):
        mmsi = str(row.get("mmsi") or "").strip()
        name = str(row.get("name") or "").strip()
        sid = ship_id(row.get("shipid"))
        existing = conn.execute("SELECT name, shipid FROM vessels WHERE mmsi=?", (mmsi,)).fetchone()
        status, error = "ready", None
        key = mmsi or name.casefold()
        # Nhóm/nhãn chỉnh tay là tùy chọn; dòng không gửi thì giữ nguyên hành vi cũ.
        group = row.get("group") or None
        label, group_error = None, None
        try:
            label = clean_manual_label(row.get("label"))
        except ValueError as exc:
            group_error = str(exc)
        if isinstance(group, str):
            group = IMPORT_GROUP_ALIASES.get(fold_text(group), group)
        if group is None and label:
            group = "other"  # Có nhãn riêng mà không ghi nhóm thì hiểu là Others.
        if group is not None and not (isinstance(group, str) and group in VESSEL_GROUPS):
            group, group_error = None, "Nhóm tàu không hợp lệ."
        elif label and group != "other":
            group_error = "Chỉ nhóm Others được nhập nhãn riêng."
        if group_error:
            status, error = "invalid", group_error
        elif (row.get("invalid") or (mmsi and not re.fullmatch(r"[0-9]{9}", mmsi))
                or len(name) > 120 or (not name and not mmsi)
                or (row.get("shipid") and not sid)):
            status, error = "invalid", "Kiểm tra tên, MMSI 9 chữ số và shipid."
        elif key in seen:
            status, error = "duplicate", "Trùng dòng trước."
        elif existing and existing["shipid"] and sid and sid != existing["shipid"]:
            status, error = "invalid", "Shipid khác với tàu đã lưu."
        else:
            seen.add(key)
            if existing:
                name = name or existing["name"]
                sid = sid or existing["shipid"]
            # Từ 21/12/2026 chỉ cần MMSI + tên: tầng 1 đọc theo MMSI, tầng 2 tự tra shipid khi cần.
            if not mmsi or not (sid or name):
                status, error = "lookup", "Cần chọn kết quả tra cứu MarineTraffic."
        entry = {"line": row.get("line", i), "mmsi": mmsi, "name": name,
                 "shipid": sid, "status": status, "error": error}
        if group and not group_error:
            entry.update(group=group, label=label)
        result.append(entry)
    return result


def queue_job(conn, kind, target):
    conn.execute("INSERT OR IGNORE INTO jobs(kind,target,requested_at) VALUES(?,?,?)",
                 (kind, target, time.time()))
    return conn.execute("SELECT id FROM jobs WHERE kind=? AND target=? AND status IN ('queued','running')",
                        (kind, target)).fetchone()["id"]


def lookup_target(name, mmsi):
    # Old jobs store a stripped search term. A leading newline marks a pair.
    return "\n" + json.dumps([name, mmsi], ensure_ascii=False) if name and mmsi else name or mmsi


def queue_lookup(conn, name, mmsi):
    return queue_job(conn, "lookup", lookup_target(name, mmsi))


def describe_job(row):
    job = dict(row)
    if job["kind"] == "lookup":
        if job["target"].startswith("\n"):
            name, mmsi = json.loads(job["target"])
            job.update(target=name, name=name, mmsi=mmsi)
        if job.get("status") == "done" or job.get("result") is not None:
            raw_result = job.get("result")
            parsed = raw_result
            if isinstance(raw_result, str):
                try:
                    parsed = json.loads(raw_result)
                except ValueError:
                    parsed = None
            if isinstance(parsed, list) and any(
                isinstance(c, dict) and c.get("coordinate_source") == openwaters.COORDINATE_SOURCE
                for c in parsed
            ):
                job["lookup_source"] = "openwaters"
            else:
                job["lookup_source"] = "marinetraffic"
    elif job["kind"] == "scheduled" and job["target"].startswith("\n"):
        subset = json.loads(job["target"])
        job.update(target="tier2", mmsis=subset["mmsis"], tier1_run_id=subset.get("run_id"))
    return job


def scheduled_subset(target):
    """Tập MMSI của lượt định kỳ tầng 2; None = toàn bộ danh sách theo dõi (target "all")."""
    if isinstance(target, str) and target.startswith("\n"):
        return set(json.loads(target)["mmsis"])
    return None


def queue_tier2(conn, failed_mmsis, read_mmsis, run_id):
    """Xếp lượt định kỳ cho tiện ích Chrome chỉ với tàu tầng 1 chưa đọc được.

    Gộp với lượt tầng 2 còn chờ (chưa nhận) rồi bỏ các tàu tầng 1 vừa đọc được; không còn tàu
    nào thì đóng lượt chờ đó. Lượt đang chạy giữ nguyên. Trả id lượt hoặc None.
    """
    queued = conn.execute("SELECT id, target FROM jobs WHERE kind='scheduled' AND status='queued' "
                          "ORDER BY id LIMIT 1").fetchone()
    wanted = set(failed_mmsis)
    if queued:
        previous = scheduled_subset(queued["target"])
        if previous is None:
            previous = {v["mmsi"] for v in tracking_list(conn)}
        wanted |= previous - set(read_mmsis)
    order = {v["mmsi"]: i for i, v in enumerate(tracking_list(conn))}
    mmsis = sorted((m for m in wanted if m in order), key=order.get)
    if not mmsis:
        if queued:
            conn.execute("UPDATE jobs SET status='done', result=? WHERE id=? AND status='queued'",
                         (json.dumps({"tier1_run_id": run_id, "tier1_read_all": True}), queued["id"]))
        return None
    target = "\n" + json.dumps({"mmsis": mmsis, "run_id": run_id})
    if queued:
        conn.execute("UPDATE jobs SET target=?, requested_at=? WHERE id=?", (target, time.time(), queued["id"]))
        return queued["id"]
    return queue_job(conn, "scheduled", target)


def normalized_vessel_name(name):
    return " ".join(unicodedata.normalize("NFKC", name).upper().split())


def _load_preview_candidates(conn, raw_preview_id):
    preview_job_id = raw_preview_id if type(raw_preview_id) is int and 0 < raw_preview_id <= 2**63 - 1 else None
    preview_candidates = {}
    if preview_job_id is not None:
        job_row = conn.execute(
            "SELECT result FROM jobs WHERE id = ? AND kind = 'lookup' AND status = 'done'",
            (preview_job_id,),
        ).fetchone()
        if job_row and job_row["result"]:
            try:
                items = json.loads(job_row["result"])
            except ValueError:
                items = []
            if isinstance(items, list):
                for c in items:
                    if not isinstance(c, dict):
                        continue
                    c_mmsi = str(c.get("mmsi") or "").strip()
                    raw_sid = c.get("shipid")
                    c_sid = ship_id(raw_sid)
                    if raw_sid is not None and str(raw_sid).strip() != "" and c_sid is None:
                        continue
                    if not (re.fullmatch(r"[0-9]{9}", c_mmsi) and valid_coordinates(c)):
                        continue
                    c_name = str(c.get("name") or "").strip()[:120]
                    norm = normalize_lookup_candidate(c, c_sid, c_mmsi, c_name)
                    if valid_coordinates(norm):
                        preview_candidates[(c_mmsi, str(c_sid) if c_sid else None)] = norm
    return preview_job_id, preview_candidates


def _match_preview_candidate(preview_candidates, row):
    row_sid = str(row["shipid"]) if row.get("shipid") else None
    candidate = preview_candidates.get((row["mmsi"], row_sid)) if row_sid else None
    if candidate is None:
        candidate = preview_candidates.get((row["mmsi"], None))
    return candidate


def add_import(conn, payload, *, tier1_lookups=None, tier1_lookup_reasons=None, tier1_crawl_result=None):
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    rows = preview_import(conn, payload)
    preview_job_id, preview_candidates = _load_preview_candidates(conn, payload.get("preview_job_id"))
    saved, job_ids, queued_job_ids, lookup_done_job_ids = [], [], [], []
    seeded_mmsis, crawl_mmsis = set(), []
    tier1_ok = tier1_lookup_count = tier1_fallback = 0
    for row in rows:
        if row["status"] == "lookup":
            target = lookup_target(row["name"], row["mmsi"])
            cands = (tier1_lookups or {}).get(target)
            if cands:
                now = time.time()
                cur = conn.execute(
                    "INSERT INTO jobs(kind, target, status, requested_at, claimed_at, result, error) "
                    "VALUES('lookup', ?, 'done', ?, ?, ?, NULL)",
                    (target, now, now, json.dumps(cands, ensure_ascii=False)),
                )
                jid = cur.lastrowid
                lookup_done_job_ids.append(jid)
                job_ids.append(jid)
                tier1_lookup_count += 1
            else:
                jid = queue_lookup(conn, row["name"], row["mmsi"])
                queued_job_ids.append(jid)
                job_ids.append(jid)
                tier1_fallback += 1
        if row["status"] != "ready":
            continue
        conn.execute("DELETE FROM deleted_vessels WHERE mmsi = ?", (row["mmsi"],))
        upsert_vessel(conn, {**row, "tracking": True})
        conn.execute("UPDATE vessels SET tracking = 1 WHERE mmsi = ?", (row["mmsi"],))
        if row.get("group"):
            set_vessel_group(conn, row["mmsi"], row["group"], row.get("label"))
        saved.append({"mmsi": row["mmsi"], "tracking": True})
        row_sid = str(row["shipid"]) if row.get("shipid") else None
        candidate = _match_preview_candidate(preview_candidates, row)
        if candidate is not None:
            run_id = f"preview-{preview_job_id}-{row['mmsi']}"
            collected_at = now_iso()
            collected_stamp = timestamp(collected_at)
            position_read_at = candidate.get("position_read_at")
            coord_source = candidate.get("coordinate_source") or "marinetraffic_map"
            vessel_obs = {
                "mmsi": row["mmsi"],
                "name": row["name"] or candidate.get("name"),
                "shipid": row_sid,
                "status": "ok",
                "lat": candidate["lat"],
                "lon": candidate["lon"],
                "coordinate_source": coord_source,
                "position_read_at": position_read_at,
                "ais_age_seconds_at_read": candidate.get("ais_age_seconds_at_read"),
                "ais_age_read_at": candidate.get("ais_age_read_at"),
                "ais_received_at": position_read_at or collected_at,
            }
            if coord_source == openwaters.COORDINATE_SOURCE:
                vessel_obs["ais_source"] = openwaters.AIS_SOURCE
            for key in LOOKUP_OPTIONAL_PANEL_FIELDS:
                if key in candidate and candidate[key] is not None:
                    vessel_obs[key] = candidate[key]
            obs_payload = {
                "run_id": run_id,
                "collected_at": collected_at,
                "source": "lookup_preview",
                "vessels": [vessel_obs],
            }
            if conn.execute("SELECT 1 FROM collection_runs WHERE run_id = ?", (run_id,)).fetchone() is None:
                save_res = save_run(conn, obs_payload, run_id, collected_at, collected_stamp)
                if save_res["inserted"] > 0:
                    seeded_mmsis.add(row["mmsi"])
        if payload.get("crawl") and row["mmsi"] not in seeded_mmsis:
            crawl_mmsis.append(row["mmsi"])

    if crawl_mmsis:
        crawl_mmsi_set = set(crawl_mmsis)
        tier1_ok_mmsis = set()
        if tier1_crawl_result is not None:
            records, summary = tier1_crawl_result
            filtered_records = [r for r in (records or []) if str(r.get("mmsi") or "") in crawl_mmsi_set]
            if filtered_records:
                collected_at = now_iso()
                run_id = f"ow-import-{collected_at[:10]}-{collected_at[11:19].replace(':', '')}-{time.time_ns() % 1_000_000_000:09d}"
                save_run(
                    conn,
                    {
                        "run_id": run_id,
                        "collected_at": collected_at,
                        "source": TIER1_SOURCE,
                        "vessels": filtered_records,
                    },
                    run_id,
                    collected_at,
                    timestamp(collected_at),
                    close_position_jobs=False,
                )
            tier1_ok_mmsis = {str(m) for m in (summary.get("ok") or [])}
        for mmsi in crawl_mmsis:
            if mmsi in tier1_ok_mmsis:
                tier1_ok += 1
            else:
                jid = queue_job(conn, "position", mmsi)
                queued_job_ids.append(jid)
                job_ids.append(jid)
                tier1_fallback += 1

    return {
        "rows": rows,
        "saved": saved,
        "jobs": job_ids,
        "seeded": len(seeded_mmsis),
        "tier1_ok": tier1_ok,
        "tier1_lookups": tier1_lookup_count,
        "tier1_fallback": tier1_fallback,
        "tier2_jobs": len(queued_job_ids),
    }


TIER1_ENABLED = True  # serve --no-tier1 tắt: mọi tàu sang tiện ích Chrome như trước
OPENWATERS_BASE_URL = openwaters.DEFAULT_BASE_URL  # test trỏ sang server giả trên loopback
TIER1_SOURCE = "Open Waters AIS (tang 1)"
TIER1_LOCK = threading.Lock()
CRAWL_NOW_MAX = 1000


def run_tier1(limit=None):
    """Một lượt 2 tầng: đọc Open Waters cho `limit` tàu đầu (mặc định tất cả), lưu thành một run,
    rồi xếp lượt định kỳ tầng 2 chỉ cho tàu chưa đọc được. Trả None nếu đang có lượt tầng 1 khác.

    Không giữ giao dịch ghi SQLite trong lúc gọi mạng.
    """
    if not TIER1_LOCK.acquire(blocking=False):
        return None
    try:
        with closing(connect()) as conn:
            vessels = tracking_list(conn)
        if limit is not None:
            vessels = vessels[:limit]
        if TIER1_ENABLED:
            records, summary = openwaters.collect(vessels, base_url=OPENWATERS_BASE_URL)
        else:
            records, summary = [], {"ok": [], "stale": [], "missing": [], "errors": [], "tier2": list(vessels),
                                    "rate_limited": False, "blocked": False, "requests": 0}
        collected_at = now_iso()
        run_id = None
        with closing(connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                if records:
                    run_id = f"ow-{collected_at[:10]}-{collected_at[11:19].replace(':', '')}-{time.time_ns() % 1000:03d}"
                    save_run(conn, {"run_id": run_id, "collected_at": collected_at, "source": TIER1_SOURCE,
                                    "vessels": records}, run_id, collected_at, timestamp(collected_at),
                             close_position_jobs=False)
                tier2 = [str(v["mmsi"]) for v in summary["tier2"]]
                job_id = queue_tier2(conn, tier2, summary["ok"], run_id) if vessels else None
        notify_jobs_changed()
        result = {
            "run_id": run_id,
            "tier1_enabled": TIER1_ENABLED,
            "vessels": len(vessels),
            "tier1_ok": len(summary["ok"]),
            "tier1_stale": len(summary["stale"]),
            "tier1_missing": len(summary["missing"]),
            "tier1_errors": len(summary["errors"]),
            "tier1_rate_limited": summary["rate_limited"] or summary["blocked"],
            "tier2_queued": [{"mmsi": str(v["mmsi"]), "name": v.get("name")} for v in summary["tier2"]],
            "tier2_job_id": job_id,
        }
        line = (f"{now_iso()} [Tang 1] Open Waters {len(vessels)} tau | OK {result['tier1_ok']} | "
                f"Cu hon 6h {result['tier1_stale']} | Khong co {result['tier1_missing']} | "
                f"Loi {result['tier1_errors']} | Chuyen tang 2: {len(tier2)} tau")
        if not TIER1_ENABLED:
            line = f"{now_iso()} [Tang 1] DANG TAT (--no-tier1) | Chuyen tang 2: {len(tier2)} tau"
        elif summary["blocked"]:
            line += " | Dang cho Retry-After sau 429"
        elif summary["rate_limited"]:
            line += " | Gap 429, dung tang 1 luot nay"
        log_line(line)
        if run_id:
            fire_webhook(run_id)
        return result
    finally:
        TIER1_LOCK.release()


def start_tier1_thread():
    def work():
        try:
            run_tier1()
        except Exception as exc:  # luồng nền không được làm sập server
            print(now_iso(), "Loi luot tang 1:", type(exc).__name__, exc, flush=True)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def restart_crawl_schedule(conn, queue_first=True):
    """Dọn lượt định kỳ dở dang khi khởi động; queue_first=False thì không xếp lượt mới.

    Bật tầng 1 thì lượt đầu chạy Open Waters ở luồng nền rồi mới xếp tầng 2 cho tàu còn thiếu.
    """
    with conn:
        conn.execute("UPDATE jobs SET status='error', error=? WHERE kind='scheduled' AND status IN ('queued','running')",
                     ("Server đã khởi động lại trước khi lượt hoàn tất.",))
        if queue_first and not TIER1_ENABLED:
            queue_job(conn, "scheduled", "all")
    notify_jobs_changed()
    if queue_first and TIER1_ENABLED:
        start_tier1_thread()


def run_crawl_schedule(stop, started_at):
    deadline = started_at + CRAWL_INTERVAL_SECONDS
    while not stop.wait(max(0, deadline - time.monotonic())):
        try:
            if TIER1_ENABLED:
                try:
                    if run_tier1() is None:
                        print(now_iso(), "Bo qua luot tang 1: luot truoc chua xong.", flush=True)
                except Exception as exc:
                    # Không thử lại sau 5 giây như nhánh cũ để khỏi gọi Open Waters dồn dập; chờ lượt sau.
                    print(now_iso(), "Loi luot tang 1:", type(exc).__name__, exc, flush=True)
            else:
                with closing(connect()) as conn, conn:
                    queue_job(conn, "scheduled", "all")
                notify_jobs_changed()
        except sqlite3.Error as exc:
            print(now_iso(), "Loi xep lich lay vi tri:", exc)
            if stop.wait(5):
                return
            continue
        # The cadence stays anchored to the server's startup time.
        elapsed = time.monotonic() - deadline
        deadline += CRAWL_INTERVAL_SECONDS * (1 + max(0, int(elapsed // CRAWL_INTERVAL_SECONDS)))


def claim_jobs(conn, allow_scheduled=False, interrupted=None, priority_only=False):
    if interrupted is not None:
        job_id = interrupted.get("id") if isinstance(interrupted, dict) else None
        claimed_at = interrupted.get("claimed_at") if isinstance(interrupted, dict) else None
        if (type(job_id) is not int or not 0 < job_id <= 2**63 - 1
                or type(claimed_at) not in (int, float) or not 0 < claimed_at <= 2**53 - 1):
            raise ValueError("Thông tin lượt bị gián đoạn không hợp lệ")
    conn.execute("BEGIN IMMEDIATE")
    now = time.time()
    if interrupted is not None:
        # A restarted Chrome worker can release only the exact attempt it saved.
        recovered = conn.execute("UPDATE jobs SET status='queued',claimed_at=NULL "
                                 "WHERE id=? AND kind='scheduled' AND status='running' AND claimed_at=?",
                                 (job_id, claimed_at))
        if recovered.rowcount and now == claimed_at:
            now = math.nextafter(now, math.inf)
    conn.execute("UPDATE jobs SET status='queued',claimed_at=NULL WHERE status='running' "
                 "AND claimed_at < ? - CASE WHEN kind='scheduled' THEN 1800 ELSE 600 END", (now,))
    if priority_only:
        if conn.execute("SELECT 1 FROM jobs WHERE status='running' AND kind<>'scheduled' LIMIT 1").fetchone():
            return []
        allow_scheduled = False
    elif conn.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
        return []
    rows = conn.execute("SELECT id,kind,target FROM jobs WHERE status='queued' AND (? OR kind<>'scheduled') "
                        "ORDER BY (kind='scheduled'), id LIMIT 5", (allow_scheduled,)).fetchall()
    if not rows:
        return []
    if rows[0]["kind"] != "position":
        rows = rows[:1]
    else:
        rows = [row for row in rows if row["kind"] == "position"]
    jobs = []
    for row in rows:
        job = describe_job(row)
        if job["kind"] == "position":
            vessel = conn.execute("SELECT mmsi,name,shipid,vessel_type FROM vessels WHERE mmsi=?", (row["target"],)).fetchone()
            job["vessel"] = dict(vessel)
        elif job["kind"] == "scheduled":
            subset = scheduled_subset(row["target"])
            vessels = tracking_list(conn)
            if subset is not None:
                vessels = [v for v in vessels if v["mmsi"] in subset]
                if not vessels:  # các tàu trong lượt đã bị xóa/tắt theo dõi
                    conn.execute("UPDATE jobs SET status='done', result=? WHERE id=?",
                                 (json.dumps({"skipped": "khong con tau"}), row["id"]))
                    continue
            job.update(vessels=vessels, claimed_at=now)
        conn.execute("UPDATE jobs SET status='running',claimed_at=? WHERE id=?", (now, row["id"]))
        jobs.append(job)
    return jobs


INDEX_HTML = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Theo doi tau - server local</title>
<style>
 body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px;background:#0f172a;color:#e2e8f0}
 h1{font-size:22px} .sub{color:#94a3b8;margin-bottom:16px}
 table{border-collapse:collapse;width:100%;background:#1e293b}
 th,td{padding:8px 10px;border-bottom:1px solid #334155;text-align:left;font-size:14px}
 th{color:#93c5fd} .fresh{color:#4ade80}.aging{color:#facc15}.stale{color:#f87171}
 canvas{background:#020617;border:1px solid #334155;width:100%;height:320px;margin:16px 0}
 a{color:#7dd3fc}
</style></head><body>
<h1>Theo doi tau (server local)</h1>
<div class="sub" id="run">Dang tai...</div>
<canvas id="map" width="1100" height="320"></canvas>
<table><thead><tr>
<th>Tau</th><th>MMSI</th><th>Toa do</th><th>Toc do</th><th>Huong</th>
<th>Tin hieu AIS</th><th>Tuoi tin hieu</th><th>Diem den</th><th>Trang thai</th>
</tr></thead><tbody id="rows"></tbody></table>
<script>
function ageClass(h){ if(h===null) return 'stale'; if(h<1) return 'fresh'; if(h<6) return 'aging'; return 'stale'; }
function ageText(h){ if(h===null) return '-'; if(h<1) return Math.round(h*60)+' phut'; return h.toFixed(1)+' gio'; }
async function load(){
  const [vessels, run] = await Promise.all([
    fetch('/api/vessels').then(r=>r.json()),
    fetch('/api/runs/latest').then(r=>r.json()).catch(()=>null)
  ]);
  document.getElementById('run').textContent = run && run.run_id
    ? `Lan cap nhat gan nhat: ${run.collected_at} | ${run.ok_count}/${run.vessel_count} tau ok | nguon: ${run.source||'-'}`
    : 'Chua co lan cap nhat nao. Chay: python app.py ingest';
  const rows = document.getElementById('rows'); rows.innerHTML='';
  for(const v of vessels){
    const tr=document.createElement('tr');
    const coord = (v.lat!==null && v.lon!==null) ? `${v.lat.toFixed(4)}, ${v.lon.toFixed(4)}` : '-';
    tr.innerHTML = `<td>${v.name||'-'}</td><td>${v.mmsi}</td><td>${coord}</td>
      <td>${v.speed_kn??'-'} kn</td><td>${v.course_deg??'-'}&deg;</td>
      <td>${v.ais_received_at||'-'}</td>
      <td class="${ageClass(v.ais_age_hours)}">${ageText(v.ais_age_hours)}</td>
      <td>${v.destination_port||'-'}</td><td>${v.status||'chua co du lieu'}</td>`;
    rows.appendChild(tr);
  }
  drawMap(vessels);
}
function drawMap(vessels){
  const c=document.getElementById('map'), ctx=c.getContext('2d');
  ctx.clearRect(0,0,c.width,c.height);
  const pts=vessels.filter(v=>v.lat!==null&&v.lon!==null);
  ctx.fillStyle='#64748b'; ctx.font='13px system-ui';
  if(!pts.length){ ctx.fillText('Chua co toa do de ve',20,30); return; }
  let minLat=Math.min(...pts.map(v=>v.lat)), maxLat=Math.max(...pts.map(v=>v.lat));
  let minLon=Math.min(...pts.map(v=>v.lon)), maxLon=Math.max(...pts.map(v=>v.lon));
  const pad=0.05; minLat-=pad; maxLat+=pad; minLon-=pad; maxLon+=pad;
  ctx.strokeStyle='#1e293b';
  for(let i=1;i<6;i++){ ctx.beginPath();ctx.moveTo(c.width*i/6,0);ctx.lineTo(c.width*i/6,c.height);ctx.stroke();
    ctx.beginPath();ctx.moveTo(0,c.height*i/6);ctx.lineTo(c.width,c.height*i/6);ctx.stroke(); }
  for(const v of pts){
    const x=(v.lon-minLon)/(maxLon-minLon)*c.width;
    const y=c.height-(v.lat-minLat)/(maxLat-minLat)*c.height;
    ctx.fillStyle = v.ais_age_hours<1 ? '#4ade80' : (v.ais_age_hours<6 ? '#facc15' : '#f87171');
    ctx.beginPath(); ctx.arc(x,y,6,0,Math.PI*2); ctx.fill();
    ctx.fillStyle='#e2e8f0'; ctx.fillText(`${v.name||v.mmsi} (${v.lat.toFixed(3)}, ${v.lon.toFixed(3)})`, x+10, y+4);
  }
  ctx.fillStyle='#64748b';
  ctx.fillText('Ban do so do lat/lon (khong phai ban do nen) - xanh <1h, vang 1-6h, do >6h', 12, c.height-10);
}
load(); setInterval(load, 60000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # gon log
        log_line("%s - %s" % (self.address_string(), fmt % args))

    def log_request(self, code="-", size="-"):
        if str(code) == "200":
            path = urlparse(self.path).path.rstrip("/")
            if ((self.command == "GET" and path in ("/api/vessels", "/api/runs", "/api/jobs"))
                    or (self.command == "POST" and path in ("/api/jobs/claim", "/api/jobs/progress", "/api/jobs/wait"))):
                return
        super().log_request(code, size)

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            url = urlparse(self.path)
            path = url.path.rstrip("/") or "/"
            if path == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/api/v1" or path.startswith("/api/v1/"):
                self.handle_v1(url, path)
                return
            if self.client_address[0] not in LOOPBACK_IPS and path != "/health":
                # Khi chay --host 0.0.0.0 cho du an chinh, may khac chi duoc dung /api/v1 (co khoa).
                self.send_json({"error": "Chi duoc dung /api/v1 tu may khac"}, 403)
                return
            if path == "/api/map-config":
                if (self.client_address[0] not in LOOPBACK_IPS
                        or not is_allowed_host(self.headers.get("Host"), self.server.server_address[1])):
                    self.send_json({"error": "Forbidden"}, 403)
                    return
                token = load_mapbox_token()
                self.send_json({"mapbox_token": token, "has_token": bool(token)})
                return
            conn = connect()
            try:
                if path == "/":
                    ui_file = BASE / "ui.html"
                    body = (ui_file.read_bytes() if ui_file.exists()
                            else INDEX_HTML.encode("utf-8"))
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/dashboard.js":
                    body = (BASE / "dashboard.js").read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/javascript; charset=utf-8")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/danh-sach":
                    if not conn.execute("SELECT 1 FROM vessels LIMIT 1").fetchone():
                        load_vessel_list(conn)
                    self.send_json({"vessels": tracking_list(conn)})
                elif path == "/api/vessels":
                    qs = parse_qs(url.query)
                    vessels = latest_vessels(conn, qs.get("all") == ["1"])
                    if qs.get("view") == ["ui"]:
                        vessels = [{k: v.get(k) for k in UI_VESSEL_FIELDS} for v in vessels]
                    self.send_json(vessels)
                elif path == "/api/jobs":
                    rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 120").fetchall()
                    self.send_json([{**describe_job(row), "result": json.loads(row["result"] or "null")} for row in rows])
                elif path == "/api/runs":
                    rows = conn.execute(
                        "SELECT * FROM collection_runs ORDER BY julianday(collected_at) DESC, rowid DESC LIMIT 30"
                    ).fetchall()
                    self.send_json([dict(r) for r in rows])
                elif path == "/api/runs/latest":
                    row = conn.execute(
                        "SELECT * FROM collection_runs ORDER BY julianday(collected_at) DESC, rowid DESC LIMIT 1"
                    ).fetchone()
                    self.send_json(dict(row) if row else {})
                elif path.startswith("/api/vessels/"):
                    parts = path.split("/")
                    mmsi = parts[3]
                    if len(parts) == 5 and parts[4] == "history":
                        rows = conn.execute(
                            "SELECT * FROM observations WHERE mmsi=? "
                            "ORDER BY ais_received_at DESC LIMIT 500", (mmsi,)
                        ).fetchall()
                        self.send_json([history_row(r) for r in rows])
                    else:
                        vessel = [v for v in latest_vessels(conn, True) if v["mmsi"] == mmsi]
                        self.send_json(vessel[0] if vessel else {"error": "not found"},
                                       200 if vessel else 404)
                elif path == "/health":
                    self.send_json({"status": "ok"})
                else:
                    self.send_json({"error": "not found"}, 404)
            finally:
                conn.close()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception:
            try:
                self.send_json({"error": "Loi xu ly yeu cau."}, 500)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                return

    def handle_v1(self, url, path):
        try:
            api_v1.check_api_key(self.headers, env_setting("API_KEY"))
            qs = parse_qs(url.query)
            parts = path.split("/")  # ['', 'api', 'v1', 'vessels', '<mmsi>']
            with closing(connect()) as conn:
                if path == "/api/v1/vessels":
                    body = api_v1.vessels_response(latest_vessels(conn), (qs.get("group") or [None])[0])
                elif path == "/api/v1/runs/latest":
                    row = conn.execute("SELECT * FROM collection_runs "
                                       "ORDER BY julianday(collected_at) DESC, rowid DESC LIMIT 1").fetchone()
                    body = {"api_version": api_v1.API_VERSION, "run": api_v1.run_v1(row)}
                elif len(parts) == 5 and parts[3] == "vessels" and parts[4].isdigit() and len(parts[4]) <= 15:
                    found = [v for v in latest_vessels(conn, True) if v["mmsi"] == parts[4]]
                    if not found:
                        raise api_v1.ApiError(404, "Khong co tau nay")
                    body = {"api_version": api_v1.API_VERSION, "vessel": api_v1.vessel_v1(found[0])}
                else:
                    raise api_v1.ApiError(404, "Khong co API nay")
            self.send_json(body)
        except api_v1.ApiError as exc:
            self.send_json({"error": str(exc)}, exc.status)

    def do_POST(self):
        try:
            path = urlparse(self.path).path.rstrip("/") or "/"
            token = os.environ.get("INGEST_TOKEN")
            worker = path in ("/api/ingest", "/api/jobs/claim", "/api/jobs/finish", "/api/jobs/progress", "/api/jobs/wait")
            authenticated = worker and token and self.headers.get("X-Ingest-Token") == token
            if ((worker and token and not authenticated) or
                    (self.client_address[0] not in LOOPBACK_IPS and not authenticated)):
                self.send_json({"error": "Không được phép gửi yêu cầu này"}, 403)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= 2_000_000 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Cần gửi dữ liệu dạng JSON")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Dữ liệu cần là một object JSON")
                if path == "/api/jobs/progress":
                    done, total, ok, errors = (payload.get(key) for key in ("done", "total", "ok", "errors"))
                    if (any(type(value) is not int for value in (done, total, ok, errors))
                            or not (0 <= done <= total <= PROGRESS_MAX_TOTAL and ok >= 0 and errors >= 0 and ok + errors == done)):
                        raise ValueError("Số liệu tiến độ không hợp lệ")
                    line = f"{now_iso()} [Thu thap] Da xu ly {done}/{total} tau | OK {ok} | Loi {errors}"
                    current_vessel = clean_log_text(payload.get("current_vessel"), 80)
                    reason = clean_log_text(payload.get("reason"), 120)
                    last_error = clean_log_text(payload.get("last_error"), 160)
                    if current_vessel:
                        line += f" | Dang xu ly: {current_vessel}"
                    if reason:
                        line += f" | Ly do: {reason}"
                    if last_error:
                        line += f" | Loi gan nhat: {last_error}"
                    print(line, flush=True)
                    self.send_json({"ok": True})
                    return
                if path == "/api/jobs/wait":
                    allow_scheduled = payload.get("scheduled") is True
                    raw_timeout = payload.get("timeout", 20)
                    if raw_timeout is None:
                        timeout_sec = 20.0
                    elif type(raw_timeout) in (int, float) and math.isfinite(raw_timeout):
                        timeout_sec = max(0.0, min(25.0, float(raw_timeout)))
                    else:
                        raise ValueError("Thời gian chờ không hợp lệ")
                    deadline = time.monotonic() + timeout_sec
                    while True:
                        with WAKE_CONDITION:
                            seen_seq = WAKE_SEQ
                        with closing(connect()) as wait_conn:
                            if pending_job_exists(wait_conn, allow_scheduled):
                                self.send_json({"wake": True})
                                return
                        if SHUTDOWN_EVENT.is_set():
                            self.send_json({"wake": False})
                            return
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            self.send_json({"wake": False})
                            return
                        with WAKE_CONDITION:
                            if WAKE_SEQ == seen_seq and not SHUTDOWN_EVENT.is_set():
                                WAKE_CONDITION.wait(timeout=remaining)
                        with closing(connect()) as wait_conn:
                            if pending_job_exists(wait_conn, allow_scheduled):
                                self.send_json({"wake": True})
                                return
                        if SHUTDOWN_EVENT.is_set() or time.monotonic() >= deadline:
                            self.send_json({"wake": False})
                            return
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            except (TypeError, AttributeError):
                self.send_json({"error": "Du lieu gui len khong hop le."}, 400)
                return
            if path == "/api/crawl/now":
                self.crawl_now(payload)
                return
            if path == "/api/jobs/lookup":
                self.jobs_lookup(payload)
                return
            if path in ("/api/import", "/api/them-tau"):
                self.handle_import(path, payload)
                return
            conn = connect()
            try:
                with conn:
                    result = self.post_json(conn, path, payload)
                if path in ("/api/jobs/position", "/api/jobs/finish", "/api/ingest"):
                    notify_jobs_changed()
                if path == "/api/ingest" and not result.get("duplicate_run"):
                    print(f"{now_iso()} [Thu thap] Da nap {result['vessels']} ban ghi | "
                          f"OK {result['ok']} | Loi {result['errors']}", flush=True)
                    fire_webhook(result["run_id"])
                self.send_json(result)
            except (ValueError, csv.Error) as exc:
                self.send_json({"error": str(exc)}, 400)
            except (TypeError, AttributeError):
                self.send_json({"error": "Du lieu gui len khong hop le."}, 400)
            except LookupError as exc:
                self.send_json({"error": str(exc)}, 404)
            finally:
                conn.close()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception:
            try:
                self.send_json({"error": "Loi xu ly yeu cau."}, 500)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                return

    def crawl_now(self, payload):
        """POST /api/crawl/now {"limit": N}: chạy ngay tầng 1 cho N tàu đầu rồi xếp tầng 2 cho tàu thiếu.

        Chỉ từ máy này (loopback, Host/Origin local) vì việc này gọi API bên ngoài.
        """
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        local_origins = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")}
        if (self.client_address[0] not in LOOPBACK_IPS
                or not is_allowed_host(self.headers.get("Host"), port)
                or (origin is not None and origin not in local_origins)):
            self.send_json({"error": "Không được phép gửi yêu cầu này"}, 403)
            return
        limit = payload.get("limit")
        if limit is not None and (type(limit) is not int or not 1 <= limit <= CRAWL_NOW_MAX):
            self.send_json({"error": f"limit phải là số nguyên từ 1 đến {CRAWL_NOW_MAX}"}, 400)
            return
        result = run_tier1(limit)
        if result is None:
            self.send_json({"error": "Đang có lượt tầng 1 khác, thử lại sau."}, 409)
            return
        self.send_json(result)

    def jobs_lookup(self, payload):
        """POST /api/jobs/lookup: tra cứu 2 tầng (tầng 1 Open Waters -> tầng 2 MarineTraffic).

        Gọi mạng tầng 1 ngoài giao dịch SQLite để không giữ khóa DB.
        """
        try:
            query = str(payload.get("query") or "").strip()
            name = str(payload.get("name") or "").strip()
            mmsi = str(payload.get("mmsi") or "").strip()
            raw_tier = payload.get("tier")
            tier = "auto" if raw_tier is None else raw_tier
            if tier not in ("auto", "marinetraffic"):
                raise ValueError("tier phải là 'auto' hoặc 'marinetraffic'.")
            if query and (name or mmsi):
                raise ValueError("Gửi từ khóa tìm kiếm hoặc tên và MMSI.")
            if not (query or name or mmsi) or len(query) > 120 or len(name) > 120:
                raise ValueError("Nhập tên tàu hoặc MMSI")
            if mmsi and not re.fullmatch(r"[0-9]{9}", mmsi):
                raise ValueError("MMSI phải gồm 9 chữ số.")
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        except (TypeError, AttributeError):
            self.send_json({"error": "Du lieu gui len khong hop le."}, 400)
            return

        search_name = name or query
        target_display = search_name or mmsi
        raw_label = f"{target_display} ({mmsi})" if search_name and mmsi else target_display
        label = clean_log_text(raw_label, 100) or "-"

        if tier == "auto" and TIER1_ENABLED:
            res = openwaters.search_vessels(
                query=search_name or None,
                mmsi=mmsi or None,
                base_url=OPENWATERS_BASE_URL,
            )
            normalized = []
            if res.get("ok") is True and res.get("candidates"):
                for candidate in res["candidates"][:20]:
                    if not isinstance(candidate, dict):
                        continue
                    c_mmsi = str(candidate.get("mmsi") or "").strip()
                    if not re.fullmatch(r"[0-9]{9}", c_mmsi):
                        continue
                    c_sid = ship_id(candidate.get("shipid"))
                    c_name = str(candidate.get("name") or "").strip()[:120]
                    normalized.append(normalize_lookup_candidate(candidate, c_sid, c_mmsi, c_name))
            if normalized:
                target = lookup_target(search_name, mmsi)
                now = time.time()
                with closing(connect()) as conn:
                    with conn:
                        cur = conn.execute(
                            "INSERT INTO jobs(kind, target, status, requested_at, claimed_at, result, error) "
                            "VALUES('lookup', ?, 'done', ?, ?, ?, NULL)",
                            (target, now, now, json.dumps(normalized, ensure_ascii=False)),
                        )
                        job_id = cur.lastrowid
                log_line(f"{now_iso()} [Tim tau tang 1] {label} -> OK {len(normalized)} ket qua (Open Waters)")
                self.send_json({
                    "jobs": [job_id],
                    "source": "openwaters",
                    "tier": 1,
                    "candidates": normalized,
                    "fallback_available": True,
                    "tier1_reason": None,
                })
                return
            reason = clean_log_text(str(res.get("reason") or "not_found"), 64) or "not_found"
            log_line(f"{now_iso()} [Tim tau tang 1] {label} -> {reason} -> chuyen tang 2 MarineTraffic")
            with closing(connect()) as conn:
                with conn:
                    job_id = queue_lookup(conn, search_name, mmsi)
            notify_jobs_changed()
            self.send_json({
                "jobs": [job_id],
                "source": "marinetraffic",
                "tier": 2,
                "tier1_reason": res.get("reason"),
                "tier1_error": res.get("error"),
            })
            return

        with closing(connect()) as conn:
            with conn:
                job_id = queue_lookup(conn, search_name, mmsi)
        notify_jobs_changed()
        self.send_json({
            "jobs": [job_id],
            "source": "marinetraffic",
            "tier": 2,
            "tier1_reason": "manual" if tier == "marinetraffic" else "disabled",
        })

    def handle_import(self, path, payload):
        """POST /api/import va /api/them-tau: them tau theo 2 tang (Open Waters -> MarineTraffic).

        Goi mang tang 1 ngoai giao dich SQLite de khong giu khoa DB.
        """
        raw_tier = payload.get("tier")
        tier = "auto" if raw_tier is None else raw_tier
        if tier not in ("auto", "marinetraffic"):
            self.send_json({"error": "tier phải là 'auto' hoặc 'marinetraffic'."}, 400)
            return

        if path == "/api/them-tau":
            import_payload = {"rows": [payload]}
            if "crawl" in payload:
                import_payload["crawl"] = payload.get("crawl")
            if "preview_job_id" in payload:
                import_payload["preview_job_id"] = payload.get("preview_job_id")
        else:
            import_payload = payload

        try:
            with closing(connect()) as conn:
                preview_rows = preview_import(conn, import_payload)
                if path == "/api/them-tau" and preview_rows and preview_rows[0]["status"] == "invalid":
                    raise ValueError(preview_rows[0]["error"])
                preview_job_id, preview_candidates = _load_preview_candidates(conn, import_payload.get("preview_job_id"))
                will_seed_mmsis = set()
                if preview_job_id is not None and preview_candidates:
                    for row in preview_rows:
                        if row["status"] != "ready":
                            continue
                        if _match_preview_candidate(preview_candidates, row) is not None:
                            run_id = f"preview-{preview_job_id}-{row['mmsi']}"
                            if conn.execute("SELECT 1 FROM collection_runs WHERE run_id = ?", (run_id,)).fetchone() is None:
                                will_seed_mmsis.add(row["mmsi"])
        except (ValueError, csv.Error) as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        except (TypeError, AttributeError):
            self.send_json({"error": "Du lieu gui len khong hop le."}, 400)
            return

        tier1_lookups = {}
        tier1_lookup_reasons = {}
        tier1_crawl_result = None
        if tier == "auto" and TIER1_ENABLED:
            seen_lookup_keys = set()
            for row in preview_rows:
                if row["status"] != "lookup":
                    continue
                name = row["name"]
                mmsi = row["mmsi"]
                key = lookup_target(name, mmsi)
                if key in seen_lookup_keys:
                    continue
                seen_lookup_keys.add(key)
                res = openwaters.search_vessels(
                    query=name or None,
                    mmsi=mmsi or None,
                    base_url=OPENWATERS_BASE_URL,
                )
                normalized = []
                if isinstance(res, dict) and res.get("ok") is True and res.get("candidates"):
                    for candidate in res["candidates"][:20]:
                        if not isinstance(candidate, dict):
                            continue
                        c_mmsi = str(candidate.get("mmsi") or "").strip()
                        if not re.fullmatch(r"[0-9]{9}", c_mmsi):
                            continue
                        c_sid = ship_id(candidate.get("shipid"))
                        c_name = str(candidate.get("name") or "").strip()[:120]
                        normalized.append(normalize_lookup_candidate(candidate, c_sid, c_mmsi, c_name))
                raw_label = f"{name} ({mmsi})" if name and mmsi else (name or mmsi)
                label = clean_log_text(raw_label, 100) or "-"
                if normalized:
                    tier1_lookups[key] = normalized
                    log_line(f"{now_iso()} [Them tau tang 1] Tim {label} -> OK {len(normalized)} ket qua (Open Waters)")
                else:
                    raw_reason = res.get("reason") if isinstance(res, dict) else None
                    reason = clean_log_text(str(raw_reason or "not_found"), 64) or "not_found"
                    tier1_lookup_reasons[key] = reason
                    log_line(f"{now_iso()} [Them tau tang 1] Tim {label} -> {reason} -> chuyen tang 2 MarineTraffic")

            if import_payload.get("crawl"):
                tier1_crawl_targets = []
                seen_crawl_mmsis = set()
                for row in preview_rows:
                    if row["status"] != "ready":
                        continue
                    mmsi = row["mmsi"]
                    if mmsi in will_seed_mmsis or mmsi in seen_crawl_mmsis:
                        continue
                    seen_crawl_mmsis.add(mmsi)
                    tier1_crawl_targets.append({
                        "mmsi": mmsi,
                        "name": row["name"],
                        "shipid": row.get("shipid"),
                    })
                if tier1_crawl_targets:
                    tier1_crawl_result = openwaters.collect(tier1_crawl_targets, base_url=OPENWATERS_BASE_URL)
                    _records, summary = tier1_crawl_result
                    line = (
                        f"{now_iso()} [Them tau tang 1] Open Waters {len(tier1_crawl_targets)} tau | "
                        f"OK {len(summary['ok'])} | Cu hon 6h {len(summary['stale'])} | "
                        f"Khong co {len(summary['missing'])} | Loi {len(summary['errors'])} | "
                        f"Chuyen tang 2: {len(summary['tier2'])} tau"
                    )
                    if summary.get("blocked"):
                        line += " | Dang cho Retry-After sau 429"
                    elif summary.get("rate_limited"):
                        line += " | Gap 429, dung tang 1 luot nay"
                    log_line(line)

        try:
            with closing(connect()) as conn:
                with conn:
                    result = add_import(
                        conn,
                        import_payload,
                        tier1_lookups=tier1_lookups,
                        tier1_lookup_reasons=tier1_lookup_reasons,
                        tier1_crawl_result=tier1_crawl_result,
                    )
                    if path == "/api/them-tau":
                        row = result["rows"][0]
                        if row["status"] == "invalid":
                            raise ValueError(row["error"])
                        result = {"ok": True, "mmsi": row["mmsi"], **result}
            if result.get("tier2_jobs"):
                notify_jobs_changed()
            self.send_json(result)
        except (ValueError, csv.Error) as exc:
            self.send_json({"error": str(exc)}, 400)
        except (TypeError, AttributeError):
            self.send_json({"error": "Du lieu gui len khong hop le."}, 400)
        except LookupError as exc:
            self.send_json({"error": str(exc)}, 404)

    def post_json(self, conn, path, payload):
        if path == "/api/ingest":
            if not isinstance(payload.get("vessels"), list):
                raise ValueError("Cần danh sách vessels")
            return ingest_payload(conn, payload)
        if path == "/api/import/preview":
            return {"rows": preview_import(conn, payload)}
        if path == "/api/import":
            return add_import(conn, payload)
        if path == "/api/them-tau":
            result = add_import(conn, {"rows": [payload]})
            row = result["rows"][0]
            if row["status"] == "invalid":
                raise ValueError(row["error"])
            return {"ok": True, "mmsi": row["mmsi"], **result}
        if path == "/api/tracking":
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            mmsi, tracking = str(payload.get("mmsi")), bool(payload.get("tracking"))
            current = conn.execute("SELECT tracking FROM vessels WHERE mmsi=?", (mmsi,)).fetchone()
            if not current:
                raise LookupError("Không tìm thấy tàu")
            conn.execute("UPDATE vessels SET tracking=? WHERE mmsi=?", (tracking, mmsi))
            return {"ok": True, "mmsi": mmsi, "tracking": tracking}
        if path == "/api/vessels/delete":
            return delete_vessel(conn, payload.get("mmsi"))
        if path == "/api/vessels/group":
            return set_vessel_group(conn, payload.get("mmsi"), payload.get("group"), payload.get("label"))
        if path == "/api/jobs/position":
            mmsis = payload.get("mmsis")
            if not isinstance(mmsis, list) or not 1 <= len(mmsis) <= IMPORT_BATCH_LIMIT:
                raise ValueError(f"Chọn từ 1 đến {IMPORT_BATCH_LIMIT} tàu")
            ids = []
            for mmsi in dict.fromkeys(mmsis):
                row = conn.execute("SELECT shipid FROM vessels WHERE mmsi=?", (str(mmsi),)).fetchone()
                if not row or not row["shipid"]:
                    raise ValueError(f"Tàu {mmsi} chưa có shipid được xác định")
                ids.append(queue_job(conn, "position", str(mmsi)))
            return {"jobs": ids}
        if path == "/api/jobs/claim":
            return {"jobs": claim_jobs(conn, allow_scheduled=payload.get("scheduled") is True,
                                      interrupted=payload.get("interrupted"),
                                      priority_only=payload.get("priority_only") is True)}
        if path == "/api/jobs/finish":
            job_id = int(payload["id"])
            row = conn.execute("SELECT kind,target FROM jobs WHERE id=? AND kind='lookup' AND status='running'",
                               (job_id,)).fetchone()
            if row is None:
                return {"ok": True}
            job = describe_job(row)
            error = str(payload.get("error") or "")[:240] or None
            candidates = {}
            for candidate in payload.get("candidates", [])[:20]:
                if not isinstance(candidate, dict):
                    continue
                sid = ship_id(candidate.get("shipid"))
                mmsi = str(candidate.get("mmsi") or "")
                name = str(candidate.get("name") or "").strip()[:120]
                if sid and (not mmsi or re.fullmatch(r"[0-9]{9}", mmsi)):
                    if job.get("mmsi") and (mmsi != job["mmsi"] or
                            normalized_vessel_name(name) != normalized_vessel_name(job["name"])):
                        continue
                    candidates[sid] = normalize_lookup_candidate(candidate, sid, mmsi, name)
            if job.get("mmsi") and len(candidates) != 1:
                error = error or ("Có nhiều hồ sơ khớp cả tên và MMSI." if candidates else
                                  "Chưa xác minh được hồ sơ khớp cả tên và MMSI.")
            now_status = "error" if error else "done"
            saved_candidates = list(candidates.values()) if not error else []
            conn.execute("UPDATE jobs SET status=?,error=?,result=? WHERE id=? AND kind='lookup' AND status='running'",
                         (now_status, error, json.dumps(saved_candidates), job_id))
            target_label = clean_log_text(f"{job['target']} ({job['mmsi']})" if job.get("mmsi") else job["target"], 100) or "-"
            with_coords = sum(1 for item in saved_candidates if item["lat"] is not None and item["lon"] is not None)
            log_line = f"{now_iso()} [Tim tau] {target_label} -> {len(saved_candidates)} ung vien | Co toa do: {with_coords}"
            if error:
                clean_err = clean_log_text(error, 160)
                if clean_err:
                    log_line += f" | Loi: {clean_err}"
            print(log_line, flush=True)
            return {"ok": True}
        raise LookupError("Không tìm thấy API")


def main() -> int:
    ap = argparse.ArgumentParser(description="MVP server local theo doi tau")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("init", help="Tao database + nap danh sach tau")
    p_ingest = sub.add_parser("ingest", help="Nap JSON tu data/inbox/ hoac mot file")
    p_ingest.add_argument("file", nargs="?", default=None)
    p_serve = sub.add_parser("serve", help="Chay server local")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--no-crawl-schedule", action="store_true",
                         help="Khong tu xep luot thu khi khoi dong va khong lap lai moi 60 phut")
    p_serve.add_argument("--no-tier1", action="store_true",
                         help="Khong goi Open Waters (tang 1); moi tau giao tien ich Chrome nhu truoc")
    p_serve.add_argument("--watch-minutes", type=int, default=60,
                         help="Tu chuyen tep Downloads va nap inbox moi N phut (0 = chi luc khoi dong)")
    p_serve.add_argument("--downloads-dir", type=Path, default=Path.home() / "Downloads",
                         help="Thu muc Chrome luu JSON khi gui that bai")
    p_watch = sub.add_parser("watch", help="Chi nap inbox lap lai theo chu ky")
    p_watch.add_argument("--minutes", type=int, default=60)
    args = ap.parse_args()

    conn = connect()
    try:
        n = load_vessel_list(conn)
        if args.cmd == "init":
            print(f"Database: {DB_PATH}")
            print(f"Da nap {n} tau tu {VESSELS_TXT.name} / {VESSELS_FILE.name}")
            return 0
        if args.cmd == "watch":
            print(f"Nap inbox moi {args.minutes} phut. Ctrl+C de dung.")
            try:
                while True:
                    for r in ingest_inbox(conn):
                        print(now_iso(), "ingest:", json.dumps(r, ensure_ascii=False))
                    load_vessel_list(conn)
                    time.sleep(args.minutes * 60)
            except KeyboardInterrupt:
                print("\nDa dung watch.")
            return 0
        if args.cmd == "ingest":
            if args.file:
                print(json.dumps(ingest_file(conn, Path(args.file)),
                                 ensure_ascii=False, indent=2))
            else:
                for r in ingest_inbox(conn):
                    print(json.dumps(r, ensure_ascii=False))
            return 0
    finally:
        conn.close()

    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8765)
    watch_minutes = getattr(args, "watch_minutes", 60)
    crawl_schedule = not getattr(args, "no_crawl_schedule", False)
    global TIER1_ENABLED
    TIER1_ENABLED = not getattr(args, "no_tier1", False)
    downloads_dir = getattr(args, "downloads_dir", Path.home() / "Downloads")
    stop = threading.Event()

    def recover_downloads():
        collect_downloads(downloads_dir)
        with closing(connect()) as c:
            for r in ingest_inbox(c):
                print(now_iso(), "ingest:", json.dumps(r, ensure_ascii=False))
                if r.get("run_id") and not r.get("error"):
                    fire_webhook(r["run_id"])

    def watch():
        while not stop.wait(watch_minutes * 60):
            try:
                with closing(connect()) as c:
                    load_vessel_list(c)
                recover_downloads()
            except (OSError, ValueError, sqlite3.Error) as exc:
                print(now_iso(), "Loi nap inbox:", exc)

    with ThreadingHTTPServer((host, port), Handler) as server:
        SHUTDOWN_EVENT.clear()
        recover_downloads()
        with closing(connect()) as c:
            enabled = enable_all_tracking(c)
            if enabled > 0:
                print(f"{now_iso()} Da bat theo doi cho {enabled} tau.", flush=True)
            started_at = time.monotonic()
            restart_crawl_schedule(c, queue_first=crawl_schedule)
        workers = []
        if crawl_schedule:
            workers.append(threading.Thread(target=run_crawl_schedule, args=(stop, started_at), daemon=True))
        if watch_minutes > 0:
            workers.append(threading.Thread(target=watch, daemon=True))
            print(f"Kiem tra Downloads va inbox moi {watch_minutes} phut.")
        for worker in workers:
            worker.start()
        print(f"Server local: http://{host}:{server.server_port} (Ctrl+C để dừng)")
        print("API v1: " + ("bat (/api/v1/..., can X-API-Key)" if env_setting("API_KEY")
                            else "chua co API_KEY trong .env, /api/v1 tra 503")
              + " | Webhook: " + ("bat" if env_setting("WEBHOOK_URL") else "tat (chua dat WEBHOOK_URL)"))
        print("Tang 1 Open Waters: " + ("bat (tien ich Chrome chi nhan tau tang 1 khong doc duoc)"
                                         if TIER1_ENABLED else "TAT (--no-tier1), moi tau giao tien ich Chrome"))
        if crawl_schedule:
            print("Da xep luot dau khi khoi dong. Cac luot tiep theo moi 60 phut.")
        else:
            print("Lich thu tu dong DANG TAT (--no-crawl-schedule). Chi thu khi co yeu cau rieng.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nDa dung server.")
        finally:
            stop.set()
            SHUTDOWN_EVENT.set()
            notify_jobs_changed()
            for worker in workers:
                worker.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
