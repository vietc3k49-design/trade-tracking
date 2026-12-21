"""Kiem tra API v1 va webhook tren cong loopback tam + SQLite tam (khong can Chrome hay server that)."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import hashlib
import hmac
import json
import os
import sys
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import app
import api_v1
app.ENV_FILE = BASE / "tests" / "khong-co.env"  # khong doc .env that (WEBHOOK_URL, API_KEY)

KEY = "test-api-key-only"


def get(port, path, key=KEY, bearer=False):
    headers = {}
    if key is not None:
        headers["Authorization" if bearer else "X-API-Key"] = f"Bearer {key}" if bearer else key
    try:
        with urlopen(Request(f"http://127.0.0.1:{port}{path}", headers=headers), timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except HTTPError as err:
        return err.code, json.loads(err.read())


def post(port, path, payload, token):
    req = Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json", "X-Ingest-Token": token}, method="POST")
    with urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read())


def run_payload(run_id, collected_at, vessels):
    return {"run_id": run_id, "collected_at": collected_at, "source": app.CHROME_RUN_SOURCE, "vessels": vessels}


def seed(conn):
    with conn:
        for mmsi, name, label in (("574000001", "TAU CONT", "Container Ship"),
                                  ("574000002", "TAU HANG ROI", "Bulk Carrier"),
                                  ("574000003", "TAU CHUA THU", None)):
            app.upsert_vessel(conn, {"mmsi": mmsi, "name": name, "shipid": "9" + mmsi[-6:], "vessel_type": label})


def check_api():
    with TemporaryDirectory(prefix="trade-tracking-v1-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-only"
        os.environ.pop("API_KEY", None)
        os.environ.pop("WEBHOOK_URL", None)
        conn = app.connect()
        seed(conn)
        conn.close()
        received = []

        class Hook(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((dict(self.headers.items()), body))
                self.send_response(204)
                self.end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv, \
                ThreadingHTTPServer(("127.0.0.1", 0), Hook) as hook:
            threads = [Thread(target=s.serve_forever, daemon=True) for s in (srv, hook)]
            for t in threads:
                t.start()
            port = srv.server_port
            try:
                # 1. Chua co API_KEY -> 503, khong lo du lieu
                status, body = get(port, "/api/v1/vessels")
                assert status == 503 and "vessels" not in body, (status, body)

                os.environ["API_KEY"] = KEY
                # 2. Sai / thieu khoa -> 401
                assert get(port, "/api/v1/vessels", key=None)[0] == 401
                assert get(port, "/api/v1/vessels", key="sai")[0] == 401

                # 3. Hai luot thu: luot 2 tau 2 loi -> van giu vi tri cu, last_status=error
                os.environ["WEBHOOK_URL"] = f"http://127.0.0.1:{hook.server_port}/hook"
                os.environ["WEBHOOK_SECRET"] = "hook-secret"
                post(port, "/api/ingest", run_payload("run-a", "2026-12-21T10:00:00+07:00", [
                    {"mmsi": "574000001", "lat": 10.5, "lon": 106.7, "status": "ok"},
                    {"mmsi": "574000002", "lat": 20.1, "lon": 107.1, "status": "ok"},
                ]), "test-only")
                post(port, "/api/ingest", run_payload("run-b", "2026-12-21T11:00:00+07:00", [
                    {"mmsi": "574000001", "lat": 10.6, "lon": 106.8, "status": "ok"},
                    {"mmsi": "574000002", "status": "error", "error": "khong co dau tau tren ban do"},
                ]), "test-only")

                status, body = get(port, "/api/v1/vessels")
                assert status == 200 and body["api_version"] == "1" and body["count"] == 3, body
                by = {v["mmsi"]: v for v in body["vessels"]}
                assert set(by["574000001"]) == {
                    "mmsi", "shipid", "name", "vessel_type", "vessel_group", "vessel_label", "tracking",
                    "lat", "lon", "position_time", "position_age_hours", "collected_at",
                    "last_status", "last_error", "last_attempt_at", "imo", "callsign", "flag", "voyage",
                    "vessel_type_source", "ais_type", "position_source", "position_tier"}
                assert set(api_v1.VOYAGE_FIELDS) == {"speed_kn", "course_deg", "heading_deg", "nav_status",
                                                     "draught_m", "destination_port"}
                assert set(by["574000001"]["voyage"]) == set(api_v1.VOYAGE_FIELDS)
                # Ban ghi kieu cu (khong co truong khung tau) -> null, giu nguyen cac truong cu
                for v in by.values():
                    assert (v["imo"], v["callsign"], v["flag"]) == (None, None, None)
                    assert all(value is None for value in v["voyage"].values()), v["voyage"]
                assert (by["574000001"]["lat"], by["574000001"]["lon"]) == (10.6, 106.8)
                assert by["574000001"]["vessel_group"] == "container"
                assert by["574000001"]["vessel_type"] == "Container Ship"
                assert (by["574000002"]["lat"], by["574000002"]["last_status"]) == (20.1, "error")
                assert by["574000002"]["last_error"] == "khong co dau tau tren ban do"
                assert by["574000003"]["lat"] is None and by["574000003"]["last_status"] is None
                assert get(port, "/api/v1/vessels", bearer=True)[0] == 200

                # 4. Loc nhom
                status, body = get(port, "/api/v1/vessels?group=bulk")
                assert status == 200 and [v["mmsi"] for v in body["vessels"]] == ["574000002"]
                assert get(port, "/api/v1/vessels?group=tau-ca")[0] == 400

                # 5. Mot tau; khong co API lich su
                status, body = get(port, "/api/v1/vessels/574000001")
                assert status == 200 and body["vessel"]["name"] == "TAU CONT"
                assert body["vessel"]["lat"] == 10.6
                assert get(port, "/api/v1/vessels/999999999")[0] == 404
                assert get(port, "/api/v1/vessels/abc")[0] == 404
                assert get(port, "/api/v1/vessels/574000001/track")[0] == 404
                assert get(port, "/api/v1/khong-co")[0] == 404

                # 5b. Ban ghi day du tu extension 2.6.0 + ban ghi rac (van nhan luot, rac thanh null)
                post(port, "/api/ingest", run_payload("run-panel", "2026-12-21T11:30:00+07:00", [
                    {"mmsi": "413153000", "name": "XIN DAN DONG", "status": "ok", "lat": 47.6, "lon": -122.4,
                     "coordinate_source": "marinetraffic_map", "speed_kn": 17.5, "course_deg": 268, "heading_deg": 268,
                     "nav_status": "Underway using Engine", "draught_m": 12, "origin_port": "Seattle",
                     "origin_locode": "US SEA", "atd": "2026-12-13T05:54:00-08:00", "destination_port": "Tianjin",
                     "destination_locode": "CN TXG", "eta": "2026-12-31T13:00:00+08:00", "imo": "9312597",
                     "callsign": "BPBY", "flag": "China", "ais_source": "Roaming", "panel_text": "XIN DAN DONG ..."},
                    {"mmsi": "574000003", "status": "ok", "lat": 9.0, "lon": 105.0, "speed_kn": -1,
                     "course_deg": "268", "heading_deg": 999, "draught_m": 31, "imo": "1234568",
                     "flag": "<script>", "eta": "ngay mai", "ais_source": 7},
                ]), "test-only")
                status, body = get(port, "/api/v1/vessels/413153000")
                assert status == 200, body
                xin = body["vessel"]
                # Server quy ve 1 dang: co -> ma ISO, nav_status -> chu chuan.
                assert (xin["imo"], xin["callsign"], xin["flag"]) == ("9312597", "BPBY", "CN"), xin
                assert xin["voyage"] == {
                    "speed_kn": 17.5, "course_deg": 268, "heading_deg": 268, "nav_status": "Underway Using Engine",
                    "draught_m": 12, "destination_port": "Tianjin"}, xin["voyage"]
                assert (xin["position_source"], xin["position_tier"]) == ("marinetraffic", 2), xin
                assert "panel_text" not in json.dumps(body)
                for gone in ("origin_port", "atd", "eta", "origin_locode", "destination_locode", "ais_source"):
                    assert gone not in json.dumps(body), gone
                status, body = get(port, "/api/v1/vessels/574000003")
                junk = body["vessel"]
                assert (junk["lat"], junk["imo"], junk["flag"]) == (9.0, None, None), junk
                assert all(value is None for value in junk["voyage"].values()), junk["voyage"]

                # 5c. Ban ghi tang 1 (Open Waters): nguon/tang, co ma ISO, "Class B" -> null, loai tau tho tu ma ITU
                # Luot nay som hon run-panel de buoc 6 van thay run-panel la luot moi nhat.
                post(port, "/api/ingest", run_payload("run-ow", "2026-12-21T11:20:00+07:00", [
                    {"mmsi": "574999001", "name": "TAU OW", "status": "ok", "lat": 20.8, "lon": 106.7,
                     "coordinate_source": "openwaters_api", "ais_received_at": "2026-12-21T11:15:00+07:00",
                     "position_read_at": "2026-12-21T11:15:00+07:00", "speed_kn": 9.1, "course_deg": 45,
                     "nav_status": "Class B", "flag": "VN", "ais_type": 70, "destination_port": "HAIPHONG"},
                ]), "test-only")
                status, body = get(port, "/api/v1/vessels/574999001")
                assert status == 200, body
                ow = body["vessel"]
                assert (ow["position_source"], ow["position_tier"], ow["flag"]) == ("openwaters", 1, "VN"), ow
                assert (ow["vessel_type"], ow["vessel_type_source"], ow["ais_type"]) == ("Cargo", "ais_itu", 70), ow
                assert ow["voyage"]["nav_status"] is None and ow["voyage"]["destination_port"] == "HAIPHONG", ow

                # 6. Luot moi nhat
                status, body = get(port, "/api/v1/runs/latest")
                assert status == 200 and body["run"]["run_id"] == "run-panel"
                assert (body["run"]["ok_count"], body["run"]["error_count"]) == (2, 0)

                # 7. API cu tren loopback khong doi
                with urlopen(f"http://127.0.0.1:{port}/api/vessels", timeout=10) as resp:
                    assert resp.status == 200 and len(json.loads(resp.read())) == 3  # tau moi tu luot thu: tracking=0

                # 8. Webhook: 4 luot (them run-ow) -> 4 su kien, ky HMAC dung, gui lai run trung thi khong gui them
                deadline = time.time() + 10
                while len(received) < 4 and time.time() < deadline:
                    time.sleep(0.05)
                post(port, "/api/ingest", run_payload("run-b", "2026-12-21T11:00:00+07:00", []), "test-only")
                time.sleep(0.5)
                assert len(received) == 4, len(received)
                received.sort(key=lambda item: json.loads(item[1])["run"]["collected_at"])
                headers, raw = received[1]
                headers = {k.lower(): v for k, v in headers.items()}
                expected = "sha256=" + hmac.new(b"hook-secret", headers["x-timestamp"].encode() + b"." + raw,
                                                hashlib.sha256).hexdigest()
                assert hmac.compare_digest(headers["x-signature"], expected)
                event = json.loads(raw)
                assert event["event"] == "run.completed" and event["run"]["run_id"] == "run-b"
                assert event["count"] == 3 and {v["mmsi"] for v in event["vessels"]} >= {"574000001"}
            finally:
                for s in (srv, hook):
                    s.shutdown()
                for t in threads:
                    t.join()
        for name in ("API_KEY", "WEBHOOK_URL", "WEBHOOK_SECRET"):
            os.environ.pop(name, None)
    print("OK: /api/v1 khoa, danh sach, loc nhom, mot tau, runs/latest, webhook HMAC + khong gui trung")


def check_non_loopback_guard():
    """May khac (khong phai 127.0.0.1) chi duoc /api/v1 va /health."""

    class Fake(app.Handler):
        def __init__(self, path, client):
            self.path = path
            self.client_address = (client, 50000)
            self.headers = {}
            self.sent = None

        def send_json(self, obj, status=200):
            self.sent = (status, obj)

        def handle_v1(self, url, path):
            self.sent = ("v1", path)

    for path, want in (("/", 403), ("/api/vessels", 403), ("/api/jobs", 403), ("/api/map-config", 403),
                       ("/api/v1/vessels", "v1")):
        h = Fake(path, "192.168.1.20")
        h.do_GET()
        assert h.sent[0] == want, (path, h.sent)
    h = Fake("/api/vessels", "127.0.0.1")
    with TemporaryDirectory(prefix="trade-tracking-v1g-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        h.do_GET()
    assert h.sent[0] == 200, h.sent
    print("OK: may khac bi chan ngoai /api/v1 va /health; loopback giu nguyen")


def check_webhook_retry():
    calls = []

    class Flaky(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(1)
            self.send_response(503 if len(calls) < 2 else 200)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Flaky) as srv:
        t = Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            logs = []
            ok = api_v1.post_webhook(f"http://127.0.0.1:{srv.server_port}/", "", {"event": "run.completed",
                                     "run": {"run_id": "r"}, "count": 0}, log=logs.append, sleep=lambda s: None)
            assert ok and len(calls) == 2, (ok, calls, logs)
        finally:
            srv.shutdown()
            t.join()
    assert not api_v1.valid_webhook_url("ftp://x") and api_v1.valid_webhook_url("https://a.b/hook")
    print("OK: webhook thu lai khi 5xx, dung URL http/https")


if __name__ == "__main__":
    check_api()
    check_non_loopback_guard()
    check_webhook_retry()
