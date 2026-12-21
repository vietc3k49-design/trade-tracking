"""Tầng 1 Open Waters + tầng 2 tiện ích: server Open Waters GIẢ trên cổng loopback tạm, SQLite tạm.

Không gọi API Open Waters thật, không cần Chrome hay server 8770.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlparse
import json
import os
import sqlite3
import sys
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import app
import openwaters
app.ENV_FILE = BASE / "tests" / "khong-co.env"  # khong doc .env that (WEBHOOK_URL, API_KEY)
app.OPENWATERS_BASE_URL = "http://127.0.0.1:9"  # chot an toan: test nao quen tro server gia thi loi ngay, khong ra mang


def iso_ago(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def feature(mmsi, lat, lon, seen, **props):
    return {"type": "Feature", "id": int(mmsi), "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"mmsi": int(mmsi), "seen": seen, "kind": "vessel", "source": "aishub", **props}}


class FakeOpenWaters:
    """Server giả: dữ liệu theo MMSI, ghi lại từng yêu cầu; slow/limit429 để thử timeout và 429."""

    def __init__(self):
        self.data = {}
        self.requests = []  # (mmsi list, user-agent)
        self.slow = set()   # MMSI làm cả lô trả chậm 1,5 giây
        self.limit_after = None  # trả 429 từ yêu cầu thứ N+1
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # keep-alive như server thật

            def log_message(self, *args):
                pass

            def do_GET(self):
                url = urlparse(self.path)
                mmsis = (parse_qs(url.query).get("mmsi") or [""])[0].split(",")
                fake.requests.append((mmsis, self.headers.get("User-Agent")))
                if fake.limit_after is not None and len(fake.requests) > fake.limit_after:
                    body = b'{"error":"rate limited"}'
                    self.send_response(429)
                    self.send_header("Retry-After", "120")
                elif url.path != "/v1/vessels":
                    body = b"{}"
                    self.send_response(404)
                else:
                    if fake.slow & set(mmsis):
                        time.sleep(1.5)
                    features = [fake.data[m] for m in mmsis if m in fake.data]
                    body = json.dumps({"type": "FeatureCollection", "features": features}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/geo+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None  # client đóng keep-alive/timeout: không in traceback
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def http_json(port, method, path, payload=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        body = None if payload is None else json.dumps(payload).encode()
        hdrs = {"Content-Type": "application/json", **(headers or {})}
        conn.request(method, path, body=body, headers=hdrs)
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"null")
    finally:
        conn.close()


def check_normalisation():
    flag = openwaters.canonical_flag
    cases = {
        "Vietnam": "VN", "Viet Nam": "VN", "VN": "VN", "vn": "VN", " Panama ": "PA", "Marshall Islands": "MH",
        "Hong Kong": "HK", "Korea": "KR", "South Korea": "KR", "Korea, Republic of": "KR", "Liberia": "LR",
        "Singapore": "SG", "China": "CN", "Russia": "RU", "Iran": "IR", "Taiwan": "TW", "Macao": "MO",
        "Macau": "MO", "Bolivia": "BO", "Tanzania": "TZ", "Moldova": "MD", "Syria": "SY", "Laos": "LA",
        "Brunei": "BN", "Cape Verde": "CV", "Cabo Verde": "CV", "Ivory Coast": "CI", "Cote d'Ivoire": "CI",
        "Côte d’Ivoire": "CI", "St Kitts and Nevis": "KN", "Saint Kitts & Nevis": "KN",
        "St Vincent and Grenadines": "VC", "Saint Vincent and the Grenadines": "VC", "Antigua and Barbuda": "AG",
        "Antigua & Barbuda": "AG", "Sao Tome": "ST", "São Tomé and Príncipe": "ST", "Micronesia": "FM",
        "Cook Islands": "CK", "Niue": "NU", "Faroe Islands": "FO", "Gibraltar": "GI", "Isle of Man": "IM",
        "Bermuda": "BM", "Cayman Islands": "KY", "Curacao": "CW", "Curaçao": "CW", "Madeira": "PT",
        "The Bahamas": "BS", "United States": "US", "USA": "US", "United Kingdom": "GB", "Malta": "MT",
    }
    for raw, code in cases.items():
        assert flag(raw) == code, (raw, flag(raw), code)
    for bad in ("Atlantis", "XX", "123", "", None, 84, "<script>"):
        assert flag(bad) is None, bad

    nav = openwaters.canonical_nav_status
    assert [nav(i) for i in range(9)] == [
        "Underway Using Engine", "At Anchor", "Not Under Command", "Restricted Manoeuvrability",
        "Constrained By Her Draught", "Moored", "Aground", "Engaged In Fishing", "Underway Sailing"]
    for code in (9, 14, 15, -1, True, None, 3.0):
        assert nav(code) is None, code
    assert nav("Underway using Engine") == "Underway Using Engine"
    assert nav("at anchor") == "At Anchor" and nav("MOORED") == "Moored"
    assert nav("Restricted Maneuverability") == "Restricted Manoeuvrability"
    assert nav("Class B") is None and nav("class  b") is None
    assert nav("Stopped") == "Stopped"  # chữ riêng của MarineTraffic giữ nguyên
    # Bước làm sạch của server dùng cùng bảng cho bản ghi tiện ích.
    cleaned = app.clean_panel_fields({"mmsi": "574000001", "flag": "Vietnam", "nav_status": "Class B",
                                      "ais_type": 70})
    assert (cleaned["flag"], cleaned["nav_status"], cleaned["ais_type"]) == ("VN", None, 70)
    assert app.clean_panel_fields({"flag": "Atlantis", "ais_type": True}) == {
        "flag": None, "flag_raw": "Atlantis", "ais_type": None}

    read_at = "2026-12-21T10:00:00+07:00"
    now = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc).timestamp()
    f = feature("563033000", 37.238185, -126.13040333333333, "2026-12-21T02:30:00Z", name="EVER  LOVELY",
                sog=19.6, cog=248.3, heading=511, nav_status=0, draught=10.8, imo=9629110, callsign="9V9793",
                flag="SG", type=74, destination="  US OAK>CN TXG  ", eta="12-29 00:00", length=335, beam=46)
    record, category = openwaters.feature_to_record(f, {"mmsi": "563033000", "name": "Ever Lovely"}, read_at, now)
    assert category == "ok"
    assert record == {
        "mmsi": "563033000", "name": "Ever Lovely", "status": "ok", "error": None,
        "lat": 37.238185, "lon": -126.13040333333333, "coordinate_source": "openwaters_api",
        "ais_received_at": "2026-12-21T02:30:00+00:00", "position_read_at": read_at,
        "speed_kn": 19.6, "course_deg": 248.3, "heading_deg": None, "nav_status": "Underway Using Engine",
        "draught_m": 10.8, "destination_port": "US OAK>CN TXG", "imo": "9629110", "callsign": "9V9793",
        "flag": "SG", "ais_type": 74, "ais_source": "openwaters",
    }, record
    assert "eta" not in record and "name_mismatch" not in record  # so tên bỏ qua hoa/thường, khoảng trắng
    f2 = feature("574014764", 20.77, 106.93, "2026-12-20T20:00:00Z", name="OTHER NAME", imo=9629111,
                 destination="X" * 80 + "@@@", heading=143, nav_status=15, type=0)
    record, category = openwaters.feature_to_record(f2, {"mmsi": "574014764", "name": "VINASHINE 666"}, read_at, now)
    assert category == "stale"  # seen 7 giờ trước
    assert record["name"] == "VINASHINE 666" and record["name_mismatch"] is True and record["source_name"] == "OTHER NAME"
    assert (record["imo"], record["heading_deg"], record["nav_status"], record["ais_type"]) == (None, 143, None, None)
    assert record["destination_port"] == "X" * 60
    f3 = feature("574014764", 91, 181, "2026-12-21T02:30:00Z")
    record, category = openwaters.feature_to_record(f3, {"mmsi": "574014764", "name": "A"}, read_at, now)
    assert category == "error" and record["status"] == "error" and record["lat"] is None
    assert openwaters.parse_retry_after("120") == 120 and openwaters.parse_retry_after(None) == 60
    print("OK: chuan hoa co (ten MarineTraffic -> ISO alpha-2), nav_status (ma/chu, Class B -> null), ban ghi tang 1")


def vessels(n, start=574100000):
    return [{"mmsi": str(start + i), "name": f"TAU THU {i}"} for i in range(n)]


def check_client(fake):
    openwaters.reset_state()
    fleet = vessels(23)
    fresh = iso_ago(600)
    for i, v in enumerate(fleet):
        if i % 5 == 1:
            continue  # vắng mặt
        seen = iso_ago(7 * 3600) if i % 5 == 2 else fresh
        lat, lon = (91, 181) if i % 5 == 3 else (10 + i / 100, 106 + i / 100)
        fake.data[v["mmsi"]] = feature(v["mmsi"], lat, lon, seen, name=v["name"], sog=5.0, flag="VN", type=70)
    records, summary = openwaters.collect(fleet, base_url=fake.url)
    assert [len(m) for m, _ in fake.requests] == [10, 10, 3], [len(m) for m, _ in fake.requests]
    assert all(ua == "trade-tracking-ais/1.0" for _, ua in fake.requests)
    assert len(records) == 23 and summary["requests"] == 3
    assert (len(summary["ok"]), len(summary["stale"]), len(summary["missing"]), len(summary["errors"])) == (9, 5, 5, 4)
    assert len(summary["tier2"]) == 14 and not summary["rate_limited"]
    stale = [r for r in records if r["mmsi"] in summary["stale"]]
    assert all(r["status"] == "ok" and r["lat"] is not None for r in stale)

    # Timeout 1 giây: cả lô 10 tàu sang tầng 2, lô sau vẫn đọc được.
    fake.requests.clear()
    fake.slow = {fleet[12]["mmsi"]}
    started = time.monotonic()
    records, summary = openwaters.collect(fleet, base_url=fake.url)
    elapsed = time.monotonic() - started
    fake.slow = set()
    assert elapsed < 4, elapsed
    batch2 = {v["mmsi"] for v in fleet[10:20]}
    assert batch2 <= set(summary["errors"]) and batch2 <= {v["mmsi"] for v in summary["tier2"]}
    assert all("timeout" in r["error"] for r in records if r["mmsi"] in batch2), records[12]
    assert set(summary["ok"]) and not set(summary["ok"]) & batch2

    # 429: dừng tầng 1 cho phần còn lại của lượt, lượt sau chờ Retry-After.
    openwaters.reset_state()
    fake.requests.clear()
    fake.limit_after = 1
    records, summary = openwaters.collect(fleet, base_url=fake.url)
    assert len(fake.requests) == 2 and summary["rate_limited"]
    assert {v["mmsi"] for v in summary["tier2"]} >= {v["mmsi"] for v in fleet[10:]}
    assert openwaters.blocked_until() > time.time() + 100
    records, summary = openwaters.collect(fleet, base_url=fake.url)
    assert len(fake.requests) == 2 and summary["blocked"] and len(summary["tier2"]) == 23
    fake.limit_after = None
    openwaters.reset_state()
    fake.requests.clear()
    fake.data.clear()
    print("OK: lo 10 MMSI (10/10/3), User-Agent, timeout 1s -> ca lo sang tang 2, 429 -> dung luot va cho Retry-After")


def check_server(fake):
    openwaters.reset_state()
    app.OPENWATERS_BASE_URL = fake.url
    app.TIER1_ENABLED = True
    with TemporaryDirectory(prefix="trade-tracking-ow-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        app.VESSELS_TXT = Path(tmp) / "khong-co.txt"
        app.VESSELS_FILE = Path(tmp) / "khong-co.json"
        os.environ["INGEST_TOKEN"] = "test-only"
        token = {"X-Ingest-Token": "test-only"}
        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            port = srv.server_port
            try:
                # Thêm tàu chỉ với MMSI + tên: sẵn sàng ngay, chưa có shipid.
                names = ["ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT"]
                fleet = [{"mmsi": str(574200100 + i), "name": n} for i, n in enumerate(names)]
                status, preview = http_json(port, "POST", "/api/import/preview",
                                            {"rows": fleet + [{"name": "CHI CO TEN"}]})
                assert status == 200
                assert [r["status"] for r in preview["rows"]] == ["ready"] * 6 + ["lookup"], preview
                for v in fleet:
                    status, body = http_json(port, "POST", "/api/them-tau", v)
                    assert status == 200 and body["rows"][0]["status"] == "ready", body
                with closing(app.connect()) as conn:
                    assert conn.execute("SELECT count(*) FROM vessels WHERE shipid IS NULL AND tracking=1"
                                        ).fetchone()[0] == 6
                alpha, bravo, charlie, delta, echo, foxtrot = (v["mmsi"] for v in fleet)
                fake.data[alpha] = feature(alpha, 10.5, 106.5, iso_ago(300), name="ALPHA", flag="VN", type=70,
                                           nav_status=5, heading=511, sog=0.1)
                fake.data[bravo] = feature(bravo, 11.5, 107.5, iso_ago(8 * 3600), name="BRAVO", flag="PA")
                fake.data[delta] = feature(delta, 91, 181, iso_ago(60), name="DELTA")  # không có tọa độ
                fake.data[echo] = feature(echo, 12.5, 108.5, iso_ago(60), name="ECHO")  # ngoài limit 4

                # Chặn: Host/Origin lạ, limit sai, đang có lượt khác.
                assert http_json(port, "POST", "/api/crawl/now", {"limit": 4}, {"Host": "evil.example"})[0] == 403
                assert http_json(port, "POST", "/api/crawl/now", {"limit": 4},
                                 {"Origin": "http://evil.example"})[0] == 403
                for bad in (0, 1001, "4", True, 2.5):
                    assert http_json(port, "POST", "/api/crawl/now", {"limit": bad})[0] == 400, bad
                app.TIER1_LOCK.acquire()
                try:
                    assert http_json(port, "POST", "/api/crawl/now", {"limit": 4})[0] == 409
                finally:
                    app.TIER1_LOCK.release()
                assert fake.requests == []

                status, result = http_json(port, "POST", "/api/crawl/now", {"limit": 4},
                                           {"Origin": f"http://127.0.0.1:{port}"})
                assert status == 200, result
                assert [len(m) for m, _ in fake.requests] == [4] and echo not in fake.requests[0][0]
                assert (result["tier1_ok"], result["tier1_stale"], result["tier1_missing"], result["tier1_errors"]) == (
                    1, 1, 1, 1), result
                assert [v["mmsi"] for v in result["tier2_queued"]] == [bravo, charlie, delta]
                assert result["tier2_queued"][0] == {"mmsi": bravo, "name": "BRAVO"}
                run_id = result["run_id"]

                with closing(app.connect()) as conn:
                    run = conn.execute("SELECT * FROM collection_runs WHERE run_id=?", (run_id,)).fetchone()
                    assert (run["source"], run["vessel_count"], run["ok_count"], run["error_count"]) == (
                        "Open Waters AIS (tang 1)", 4, 2, 2)
                    obs = {r["mmsi"]: r for r in conn.execute("SELECT * FROM observations WHERE run_id=?", (run_id,))}
                    assert obs[bravo]["status"] == "ok" and obs[bravo]["lat"] == 11.5  # cũ hơn 6h vẫn lưu
                    assert obs[alpha]["coordinate_source"] == "openwaters_api"
                    assert obs[alpha]["ais_received_at"] == fake.data[alpha]["properties"]["seen"].replace("Z", "+00:00")
                    assert (obs[alpha]["nav_status"], obs[alpha]["heading_deg"]) == ("Moored", None)
                    assert obs[charlie]["status"] == "error" and obs[delta]["status"] == "error"
                    row = conn.execute("SELECT flag, ais_type, vessel_type, name FROM vessels WHERE mmsi=?",
                                       (alpha,)).fetchone()
                    assert tuple(row) == ("VN", 70, None, "ALPHA")
                    jobs = conn.execute("SELECT * FROM jobs WHERE kind='scheduled'").fetchall()
                    assert len(jobs) == 1 and jobs[0]["status"] == "queued"

                status, vessels_ui = http_json(port, "GET", "/api/vessels?view=ui")
                a = next(v for v in vessels_ui if v["mmsi"] == alpha)
                assert (a["flag"], a["ais_type"], a["coordinate_source"], a["nav_status"]) == (
                    "VN", 70, "openwaters_api", "Moored")
                assert abs(a["ais_position_epoch_ms"] / 1000 - (time.time() - 300)) < 30
                status, full = http_json(port, "GET", "/api/vessels")
                assert next(v for v in full if v["mmsi"] == alpha)["ais_type"] == 70

                # Tiện ích nhận đúng 3 tàu tầng 1 không đọc được (shipid null vẫn gửi, tiện ích tự tra).
                status, claim = http_json(port, "POST", "/api/jobs/claim", {"scheduled": True}, token)
                assert status == 200 and len(claim["jobs"]) == 1
                job = claim["jobs"][0]
                assert job["kind"] == "scheduled" and job["mmsis"] == [bravo, charlie, delta]
                assert [v["mmsi"] for v in job["vessels"]] == [bravo, charlie, delta]
                assert set(job["vessels"][0]) == {"mmsi", "name", "shipid", "vessel_type"}
                assert job["vessels"][0]["shipid"] is None

                # Tầng 2 gửi về: shipid tự tra được điền; vị trí so theo thời điểm AIS.
                now = datetime.now(timezone.utc)
                read = now.isoformat(timespec="seconds")
                status, ing = http_json(port, "POST", "/api/ingest", {
                    "run_id": "run-tier2-1", "collected_at": read, "source": app.CHROME_RUN_SOURCE,
                    "scheduled_job_id": job["id"], "scheduled_claimed_at": job["claimed_at"],
                    "vessels": [
                        # BRAVO: AIS 1 giờ trước, mới hơn bản tầng 1 (8 giờ) -> thắng.
                        {"mmsi": bravo, "name": "BRAVO", "shipid": 7001, "status": "ok", "lat": 1.0, "lon": 101.0,
                         "coordinate_source": "marinetraffic_map", "position_read_at": read,
                         "ais_age_seconds_at_read": 3600, "ais_received_at": read, "flag": "Panama",
                         "nav_status": "Class B", "panel_text": "BRAVO ..."},
                        {"mmsi": charlie, "name": "CHARLIE", "shipid": "7002", "status": "ok", "lat": 2.0,
                         "lon": 102.0, "coordinate_source": "marinetraffic_map", "position_read_at": read,
                         "ais_age_seconds_at_read": 120, "ais_received_at": read, "flag": "Marshall Islands"},
                        {"mmsi": delta, "name": "DELTA", "shipid": "7003", "status": "error",
                         "error": "khong co dau tau", "panel_text": "x"},
                        # ALPHA (không có trong lượt nhưng thử): AIS 2 giờ trước, cũ hơn bản tầng 1 (5 phút) -> bỏ.
                        {"mmsi": alpha, "name": "ALPHA", "shipid": "7000", "status": "ok", "lat": 3.0, "lon": 103.0,
                         "coordinate_source": "marinetraffic_map", "position_read_at": read,
                         "ais_age_seconds_at_read": 7200, "ais_received_at": read},
                    ]}, token)
                assert status == 200 and ing["ok"] == 3 and ing["errors"] == 1 and ing["duplicates_skipped"] == 1, ing
                with closing(app.connect()) as conn:
                    sids = dict(conn.execute("SELECT mmsi, shipid FROM vessels").fetchall())
                    assert (sids[bravo], sids[charlie], sids[delta], sids[alpha]) == ("7001", "7002", "7003", "7000")
                    latest = {v["mmsi"]: v for v in app.latest_vessels(conn)}
                    assert (latest[bravo]["lat"], latest[bravo]["flag"], latest[bravo]["nav_status"]) == (1.0, "PA", None)
                    assert latest[charlie]["flag"] == "MH"
                    assert latest[alpha]["lat"] == 10.5 and latest[alpha]["coordinate_source"] == "openwaters_api"
                    assert conn.execute("SELECT status FROM jobs WHERE id=?", (job["id"],)).fetchone()[0] == "done"
                    payload = conn.execute("SELECT payload_json FROM raw_payloads WHERE run_id='run-tier2-1'"
                                           ).fetchone()[0]
                    assert "panel_text" not in payload
                    raws = [r[0] for r in conn.execute("SELECT raw_json FROM observations")]
                    assert not any("panel_text" in r for r in raws)

                    # Shipid khác không thay shipid đã lưu.
                    app.ingest_payload(conn, {"run_id": "run-tier2-2", "collected_at": read, "vessels": [
                        {"mmsi": bravo, "shipid": "9999", "status": "error", "error": "x"}]})
                    assert conn.execute("SELECT shipid FROM vessels WHERE mmsi=?", (bravo,)).fetchone()[0] == "7001"

                # Tầng 1 lần 2 cho cả 6 tàu: BRAVO trên Open Waters vẫn 8 giờ -> không đè bản tầng 2 (1 giờ)
                # nhưng vẫn sang tầng 2; ALPHA mới hơn -> thắng; tên khác -> đánh dấu, không đổi tên.
                fake.requests.clear()
                fake.data[alpha] = feature(alpha, 10.6, 106.6, iso_ago(30), name="ALPHA 2", flag="VN", type=70)
                fake.data[charlie] = feature(charlie, 2.5, 102.5, iso_ago(30), name="CHARLIE", flag="MH", type=71)
                fake.data[delta] = feature(delta, 3.5, 103.5, iso_ago(30), name="DELTA")
                fake.data[foxtrot] = feature(foxtrot, 4.5, 104.5, iso_ago(30), name="FOXTROT")
                status, result = http_json(port, "POST", "/api/crawl/now", {})
                assert status == 200 and result["vessels"] == 6 and [len(m) for m, _ in fake.requests] == [6]
                assert (result["tier1_ok"], result["tier1_stale"]) == (5, 1)
                assert [v["mmsi"] for v in result["tier2_queued"]] == [bravo]
                with closing(app.connect()) as conn:
                    latest = {v["mmsi"]: v for v in app.latest_vessels(conn)}
                    assert latest[bravo]["lat"] == 1.0 and latest[bravo]["coordinate_source"] == "marinetraffic_map"
                    assert latest[alpha]["lat"] == 10.6 and latest[alpha]["name"] == "ALPHA"
                    raw = json.loads(conn.execute("SELECT raw_json FROM observations WHERE mmsi=? AND status='ok'",
                                                  (alpha,)).fetchone()[0])
                    assert raw["name_mismatch"] is True and raw["source_name"] == "ALPHA 2"
                    queued = conn.execute("SELECT * FROM jobs WHERE kind='scheduled' AND status='queued'").fetchall()
                    assert len(queued) == 1 and app.scheduled_subset(queued[0]["target"]) == {bravo}
                    # Lỗi tầng 1 không đóng job vị trí người dùng tự xếp.
                    app.queue_job(conn, "position", bravo)
                    conn.commit()

                # Tầng 1 đọc đủ: không xếp thêm, lượt tầng 2 đang chờ được đóng.
                fake.data[bravo] = feature(bravo, 1.5, 101.5, iso_ago(10), name="BRAVO")
                status, result = http_json(port, "POST", "/api/crawl/now", {})
                assert status == 200 and result["tier2_queued"] == [] and result["tier2_job_id"] is None
                with closing(app.connect()) as conn:
                    assert conn.execute("SELECT count(*) FROM jobs WHERE kind='scheduled' AND status='queued'"
                                        ).fetchone()[0] == 0
                    assert conn.execute("SELECT status FROM jobs WHERE kind='position'").fetchone()[0] == "queued"

                # --no-tier1: không gọi Open Waters, N tàu đầu sang tầng 2.
                app.TIER1_ENABLED = False
                fake.requests.clear()
                status, result = http_json(port, "POST", "/api/crawl/now", {"limit": 2})
                assert status == 200 and fake.requests == [] and result["run_id"] is None
                assert [v["mmsi"] for v in result["tier2_queued"]] == [alpha, bravo]
                with closing(app.connect()) as conn:
                    conn.execute("DELETE FROM jobs WHERE kind='position'")
                    conn.commit()
                status, claim = http_json(port, "POST", "/api/jobs/claim", {"scheduled": True}, token)
                assert [v["mmsi"] for v in claim["jobs"][0]["vessels"]] == [alpha, bravo]
                # Lượt kiểu cũ ("all") vẫn giao toàn bộ danh sách như extension 2.6.0 mong đợi.
                with closing(app.connect()) as conn:
                    conn.execute("UPDATE jobs SET status='done' WHERE kind='scheduled'")
                    app.queue_job(conn, "scheduled", "all")
                    conn.commit()
                status, claim = http_json(port, "POST", "/api/jobs/claim", {"scheduled": True}, token)
                assert len(claim["jobs"][0]["vessels"]) == 6 and claim["jobs"][0]["target"] == "all"
            finally:
                app.TIER1_ENABLED = True
                srv.shutdown()
                thread.join()
    print("OK: /api/crawl/now limit 4 -> tang 1 rieng 4 tau, tang 2 chi nhan tau thieu; so vi tri theo thoi diem AIS; "
          "shipid tu tang 2; panel_text bo; --no-tier1")


def check_tier2_same_timestamp_clears_failure():
    """Hồi quy: tầng 2 trả ok cùng mốc AIS sau khi tầng 1 lỗi phải xóa last_fetch_failed và đóng job position."""
    with TemporaryDirectory(prefix="trade-tracking-ow-reg-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        app.VESSELS_TXT = Path(tmp) / "khong-co.txt"
        app.VESSELS_FILE = Path(tmp) / "khong-co.json"
        mmsi = "574900001"
        base = datetime.now(timezone.utc).replace(microsecond=0)
        ais_dt = base - timedelta(hours=2)
        t1_dt = base - timedelta(minutes=30)
        t2_dt = base - timedelta(minutes=10)
        t3_dt = base + timedelta(seconds=5)
        ais_iso = ais_dt.isoformat(timespec="seconds")
        t1_iso = t1_dt.isoformat(timespec="seconds")
        t2_iso = t2_dt.isoformat(timespec="seconds")
        t3_iso = t3_dt.isoformat(timespec="seconds")

        with closing(app.connect()) as conn:
            app.upsert_vessel(conn, {"mmsi": mmsi, "name": "REGRESSION VESSEL", "shipid": "900001", "tracking": True})
            conn.commit()

            # (a) Bản ghi ok ban đầu.
            init_payload = {
                "run_id": "run-init-ok",
                "collected_at": t1_iso,
                "source": app.TIER1_SOURCE,
                "vessels": [{
                    "mmsi": mmsi, "name": "REGRESSION VESSEL", "status": "ok", "error": None,
                    "lat": 10.12345, "lon": 106.54321, "coordinate_source": "openwaters_api",
                    "ais_received_at": ais_iso, "position_read_at": t1_iso,
                }],
            }
            with conn:
                app.save_run(conn, init_payload, "run-init-ok", t1_iso, app.timestamp(t1_iso),
                             close_position_jobs=False)

            # (b) Tầng 1 ghi lỗi mới hơn bản ghi ok ban đầu.
            t1_fail_payload = {
                "run_id": "run-tier1-fail",
                "collected_at": t2_iso,
                "source": app.TIER1_SOURCE,
                "vessels": [{
                    "mmsi": mmsi, "name": "REGRESSION VESSEL", "status": "error",
                    "error": "Open Waters: khong co du lieu",
                    "lat": None, "lon": None, "coordinate_source": None,
                    "ais_received_at": t2_iso, "position_read_at": t2_iso,
                }],
            }
            with conn:
                app.save_run(conn, t1_fail_payload, "run-tier1-fail", t2_iso, app.timestamp(t2_iso),
                             close_position_jobs=False)

            before = {v["mmsi"]: v for v in app.latest_vessels(conn)}[mmsi]
            assert before["last_fetch_failed"] is True, before
            assert before["latest_attempt_status"] == "error", before

            # (c) Có job position đang chạy/chờ cho MMSI này.
            job_id = app.queue_job(conn, "position", mmsi)
            conn.execute("UPDATE jobs SET status = 'running', claimed_at = ? WHERE id = ?", (time.time(), job_id))
            conn.commit()

            # (d) Tầng 2 gửi status='ok' với CÙNG mốc AIS (không mới hơn).
            tier2_payload = {
                "run_id": "run-tier2-same-ais",
                "collected_at": t3_iso,
                "source": app.CHROME_RUN_SOURCE,
                "vessels": [{
                    "mmsi": mmsi, "name": "REGRESSION VESSEL", "shipid": "900001", "status": "ok", "error": None,
                    "lat": 10.99999, "lon": 106.99999, "coordinate_source": "marinetraffic_map",
                    "position_read_at": t3_iso,
                    "ais_age_seconds_at_read": int((t3_dt - ais_dt).total_seconds()),
                    "ais_received_at": t3_iso,
                }],
            }
            with conn:
                app.save_run(conn, tier2_payload, "run-tier2-same-ais", t3_iso, app.timestamp(t3_iso))

            # (e) Kiểm tra: last_fetch_failed == False, latest_attempt_status == 'ok',
            # tọa độ/collected_at cũ giữ nguyên, và job position đã đóng ('done').
            after = {v["mmsi"]: v for v in app.latest_vessels(conn)}[mmsi]
            assert after["last_fetch_failed"] is False, after
            assert after["latest_attempt_status"] == "ok", after
            assert after["lat"] == 10.12345 and after["lon"] == 106.54321, after
            assert after["collected_at"] == t1_iso, after
            job_status = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()[0]
            assert job_status == "done", job_status
    print("OK: hoi quy tang 2 cung moc AIS xoa last_fetch_failed va dong job position")


class FakeOpenWatersSearch:
    """Server giả hỗ trợ cả ?mmsi= (1 hoặc nhiều) và ?q=, lưu đầy đủ query/params để kiểm tra."""

    def __init__(self):
        self.by_mmsi = {}
        self.mmsi_responses = {}  # mmsi -> list[feature] (ưu tiên hơn by_mmsi)
        self.query_responses = {}  # upper query -> list[feature]
        self.requests = []
        self.delay = 0.0
        self.status_override = None
        self.retry_after = "120"
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                url = urlparse(self.path)
                params = parse_qs(url.query, keep_blank_values=True)
                fake.requests.append({
                    "path": url.path,
                    "raw_query": url.query,
                    "params": params,
                    "user_agent": self.headers.get("User-Agent"),
                })
                if fake.delay > 0:
                    time.sleep(fake.delay)
                if fake.status_override == 429:
                    body = b'{"error":"rate limited"}'
                    self.send_response(429)
                    self.send_header("Retry-After", str(fake.retry_after))
                elif fake.status_override is not None:
                    body = b'{"error":"server error"}'
                    self.send_response(int(fake.status_override))
                elif url.path != "/v1/vessels":
                    body = b"{}"
                    self.send_response(404)
                else:
                    features = []
                    if "mmsi" in params:
                        raw_mmsi = params["mmsi"][0]
                        if raw_mmsi in fake.mmsi_responses:
                            features = list(fake.mmsi_responses[raw_mmsi])
                        else:
                            for m in raw_mmsi.split(","):
                                if m in fake.by_mmsi:
                                    features.append(fake.by_mmsi[m])
                    elif "q" in params:
                        q_val = params["q"][0].strip().upper()
                        if q_val in fake.query_responses:
                            features = list(fake.query_responses[q_val])
                        else:
                            features = [
                                f for f in fake.by_mmsi.values()
                                if q_val and q_val in str((f.get("properties") or {}).get("name") or "").upper()
                            ]
                    body = json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/geo+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def check_two_tier_lookup_and_import():
    """Hồi quy ngoại tuyến cho tìm tàu 2 tầng và nhập tàu 2 tầng (không gọi mạng ngoài)."""
    openwaters.reset_state()
    orig_base_url = app.OPENWATERS_BASE_URL
    orig_tier1_enabled = app.TIER1_ENABLED
    orig_db_path = app.DB_PATH
    orig_vessels_txt = app.VESSELS_TXT
    orig_vessels_file = app.VESSELS_FILE

    with FakeOpenWatersSearch() as mock:
        # --- (a) openwaters.search_vessels: MMSI, tên, tên+MMSI, stale, empty, 429+blocked, timeout ---
        fresh_seen = iso_ago(180)
        stale_seen = iso_ago(7 * 3600)
        mmsi_hit = "574300001"
        mmsi_rank = "574300002"
        mmsi_stale = "574300010"

        mock.by_mmsi[mmsi_hit] = feature(
            mmsi_hit, 10.7626, 106.6602, fresh_seen,
            name="EVER LOVELY", flag="SG", type=74, imo=9629110, callsign="9V9793",
            sog=14.2, cog=182.5, heading=180, nav_status=0, draught=10.5, destination="VN SGN",
        )
        mock.by_mmsi["574300003"] = feature(
            "574300003", 20.8561, 106.6822, fresh_seen,
            name="HAI PHONG STAR", flag="VN", type=70, sog=8.1,
        )
        mock.by_mmsi[mmsi_stale] = feature(
            mmsi_stale, 11.1111, 107.2222, stale_seen,
            name="STALE SHIP", flag="PA", type=70,
        )
        # Trả về 2 feature (feature khác mới hơn nhưng không khớp tên) để kiểm tra xếp hạng tên khớp lên đầu.
        mock.mmsi_responses[mmsi_rank] = [
            feature("574300099", 12.0, 108.0, iso_ago(30), name="OTHER VESSEL", flag="LR", type=70),
            feature(mmsi_rank, 12.5, 108.5, iso_ago(300), name="STAR VOYAGER", flag="VN", type=71),
        ]

        # 1) Tìm theo MMSI 9 chữ số (qua mmsi= và qua query=) -> chỉ gửi ?mmsi=, không bao giờ gửi imo/q.
        mock.requests.clear()
        res_mmsi = openwaters.search_vessels(mmsi=mmsi_hit, base_url=mock.url)
        assert res_mmsi["ok"] is True and res_mmsi["reason"] is None, res_mmsi
        assert len(res_mmsi["candidates"]) == 1 and res_mmsi["candidates"][0]["mmsi"] == mmsi_hit
        assert res_mmsi["candidates"][0]["stale"] is False
        assert res_mmsi["candidates"][0]["coordinate_source"] == "openwaters_api"
        req = mock.requests[-1]
        assert req["params"] == {"mmsi": [mmsi_hit]} and "imo" not in req["params"] and "q" not in req["params"], req

        res_mmsi_q = openwaters.search_vessels(query=mmsi_hit, base_url=mock.url)
        assert res_mmsi_q["ok"] is True and res_mmsi_q["candidates"][0]["mmsi"] == mmsi_hit
        req = mock.requests[-1]
        assert req["params"] == {"mmsi": [mmsi_hit]} and "imo" not in req["params"] and "q" not in req["params"], req

        # 2) Tìm theo tên -> gửi ?q= mã hóa URL, không bao giờ gửi mmsi/imo.
        res_name = openwaters.search_vessels(query="HAI PHONG STAR", base_url=mock.url)
        assert res_name["ok"] is True and res_name["candidates"][0]["name"] == "HAI PHONG STAR", res_name
        req = mock.requests[-1]
        assert "q=HAI+PHONG+STAR" in req["raw_query"], req
        assert "q" in req["params"] and "mmsi" not in req["params"] and "imo" not in req["params"], req

        # 3) Tìm theo tên + MMSI -> chỉ gửi ?mmsi= và xếp ứng viên khớp tên lên đầu.
        res_pair = openwaters.search_vessels(query="STAR VOYAGER", mmsi=mmsi_rank, base_url=mock.url)
        assert res_pair["ok"] is True and len(res_pair["candidates"]) == 2, res_pair
        assert res_pair["candidates"][0]["name"] == "STAR VOYAGER"
        assert res_pair["candidates"][0]["mmsi"] == mmsi_rank
        req = mock.requests[-1]
        assert req["params"] == {"mmsi": [mmsi_rank]} and "q" not in req["params"] and "imo" not in req["params"], req

        # 4) Dữ liệu cũ > 6 giờ -> ok=False, reason='stale'.
        res_stale = openwaters.search_vessels(mmsi=mmsi_stale, base_url=mock.url)
        assert res_stale["ok"] is False and res_stale["reason"] == "stale", res_stale
        assert len(res_stale["candidates"]) == 1 and res_stale["candidates"][0]["stale"] is True

        # 5) Không tìm thấy -> ok=False, reason='empty'.
        res_empty = openwaters.search_vessels(query="KHONG TON TAI", base_url=mock.url)
        assert res_empty["ok"] is False and res_empty["reason"] == "empty" and res_empty["candidates"] == [], res_empty

        # 6) 429 rate_limited + blocked (không gọi mạng ở lần 2).
        openwaters.reset_state()
        mock.status_override = 429
        mock.retry_after = "120"
        res_429 = openwaters.search_vessels(mmsi=mmsi_hit, base_url=mock.url)
        assert res_429["ok"] is False and res_429["reason"] == "rate_limited", res_429
        assert res_429["retry_after"] == 120.0
        assert openwaters.blocked_until() > time.time() + 100
        req_count_before = len(mock.requests)
        res_blocked = openwaters.search_vessels(mmsi=mmsi_hit, base_url=mock.url)
        assert res_blocked["ok"] is False and res_blocked["reason"] == "blocked", res_blocked
        assert res_blocked["retry_after"] and res_blocked["retry_after"] > 0
        assert len(mock.requests) == req_count_before
        mock.status_override = None
        openwaters.reset_state()

        # 7) Timeout -> ok=False, reason='timeout'.
        mock.delay = 0.5
        try:
            res_timeout = openwaters.search_vessels(mmsi=mmsi_hit, base_url=mock.url, timeout=0.15)
        finally:
            mock.delay = 0.0
        assert res_timeout["ok"] is False and res_timeout["reason"] == "timeout", res_timeout
        assert "timeout" in (res_timeout["error"] or "")

        # --- (b)-(g) Server API: /api/jobs/lookup, /api/jobs, /api/import ---
        openwaters.reset_state()
        app.OPENWATERS_BASE_URL = mock.url
        app.TIER1_ENABLED = True
        with TemporaryDirectory(prefix="trade-tracking-2tier-") as tmp:
            app.DB_PATH = Path(tmp) / "test.db"
            app.VESSELS_TXT = Path(tmp) / "khong-co.txt"
            app.VESSELS_FILE = Path(tmp) / "khong-co.json"
            os.environ["INGEST_TOKEN"] = "test-only"
            with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
                thread = Thread(target=srv.serve_forever, daemon=True)
                thread.start()
                port = srv.server_port
                try:
                    # (b) POST /api/jobs/lookup tier='auto' trúng tầng 1 -> source='openwaters', tier=1,
                    #     job 'done' trong GET /api/jobs có lookup_source='openwaters'.
                    status, lookup_hit = http_json(port, "POST", "/api/jobs/lookup",
                                                   {"query": mmsi_hit, "tier": "auto"})
                    assert status == 200, lookup_hit
                    assert lookup_hit["source"] == "openwaters" and lookup_hit["tier"] == 1, lookup_hit
                    assert lookup_hit["tier1_reason"] is None and len(lookup_hit["jobs"]) == 1, lookup_hit
                    hit_job_id = lookup_hit["jobs"][0]

                    status, jobs_list = http_json(port, "GET", "/api/jobs")
                    assert status == 200
                    hit_job = next((j for j in jobs_list if j["id"] == hit_job_id), None)
                    assert hit_job is not None and hit_job["status"] == "done", hit_job
                    assert hit_job["lookup_source"] == "openwaters", hit_job
                    assert isinstance(hit_job["result"], list) and len(hit_job["result"]) == 1

                    # (c) POST /api/import với preview_job_id & shipid=None gieo bản ghi đầy đủ.
                    status, imp_seed = http_json(port, "POST", "/api/import", {
                        "crawl": False,
                        "preview_job_id": hit_job_id,
                        "rows": [{"mmsi": mmsi_hit, "name": "EVER LOVELY", "shipid": None}],
                    })
                    assert status == 200, imp_seed
                    assert imp_seed["seeded"] == 1 and len(imp_seed["saved"]) == 1, imp_seed
                    with closing(app.connect()) as conn:
                        obs = conn.execute(
                            "SELECT lat, lon, coordinate_source, status FROM observations WHERE mmsi=?",
                            (mmsi_hit,),
                        ).fetchone()
                        assert obs is not None and obs["status"] == "ok", dict(obs) if obs else None
                        assert (obs["lat"], obs["lon"], obs["coordinate_source"]) == (
                            10.7626, 106.6602, "openwaters_api"), dict(obs)
                        vrow = conn.execute(
                            "SELECT shipid, ais_type, flag, imo, callsign FROM vessels WHERE mmsi=?",
                            (mmsi_hit,),
                        ).fetchone()
                        assert vrow is not None
                        assert (vrow["shipid"], vrow["ais_type"], vrow["flag"], vrow["imo"], vrow["callsign"]) == (
                            None, 74, "SG", "9629110", "9V9793"), dict(vrow)

                    # (d) POST /api/jobs/lookup empty / stale / error -> rơi sang tầng 2 MarineTraffic (queued).
                    status, res_d_empty = http_json(port, "POST", "/api/jobs/lookup",
                                                    {"query": "NO SUCH SHIP", "tier": "auto"})
                    assert status == 200 and res_d_empty["source"] == "marinetraffic" and res_d_empty["tier"] == 2
                    assert res_d_empty["tier1_reason"] == "empty" and len(res_d_empty["jobs"]) == 1, res_d_empty

                    status, res_d_stale = http_json(port, "POST", "/api/jobs/lookup",
                                                    {"query": mmsi_stale, "tier": "auto"})
                    assert status == 200 and res_d_stale["source"] == "marinetraffic" and res_d_stale["tier"] == 2
                    assert res_d_stale["tier1_reason"] == "stale" and len(res_d_stale["jobs"]) == 1, res_d_stale

                    mock.status_override = 500
                    try:
                        status, res_d_err = http_json(port, "POST", "/api/jobs/lookup",
                                                      {"query": "SERVER ERR SHIP", "tier": "auto"})
                    finally:
                        mock.status_override = None
                    assert status == 200 and res_d_err["source"] == "marinetraffic" and res_d_err["tier"] == 2
                    assert res_d_err["tier1_reason"] == "error" and len(res_d_err["jobs"]) == 1, res_d_err

                    with closing(app.connect()) as conn:
                        for jid in (res_d_empty["jobs"][0], res_d_stale["jobs"][0], res_d_err["jobs"][0]):
                            jstatus = conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
                            assert jstatus == "queued", (jid, jstatus)

                    # (e) POST /api/jobs/lookup tier='marinetraffic' -> bỏ qua tầng 1, tier1_reason='manual';
                    #     tier không hợp lệ -> HTTP 400.
                    mock.requests.clear()
                    status, res_manual = http_json(port, "POST", "/api/jobs/lookup",
                                                   {"query": "MANUAL ONLY", "tier": "marinetraffic"})
                    assert status == 200 and res_manual["source"] == "marinetraffic" and res_manual["tier"] == 2
                    assert res_manual["tier1_reason"] == "manual" and mock.requests == [], (res_manual, mock.requests)

                    status_bad, _ = http_json(port, "POST", "/api/jobs/lookup",
                                              {"query": "BAD TIER", "tier": "bogus"})
                    assert status_bad == 400, status_bad

                    # (f) POST /api/import crawl=True cho 2 tàu (1 trúng tầng 1 mới, 1 thiếu):
                    #     tàu trúng có tọa độ Open Waters ngay (tier1_ok==1) và KHÔNG có job position tầng 2;
                    #     tàu thiếu xếp 1 job position tầng 2 (tier1_fallback==1, tier2_jobs==1).
                    mmsi_imp_hit = "574300101"
                    mmsi_imp_miss = "574300102"
                    mock.by_mmsi[mmsi_imp_hit] = feature(
                        mmsi_imp_hit, 10.8123, 106.7456, iso_ago(120),
                        name="IMPORT HIT", flag="VN", type=70, imo=9629110, callsign="3WAA",
                    )
                    status, imp_crawl = http_json(port, "POST", "/api/import", {
                        "crawl": True,
                        "rows": [
                            {"mmsi": mmsi_imp_hit, "name": "IMPORT HIT"},
                            {"mmsi": mmsi_imp_miss, "name": "IMPORT MISS"},
                        ],
                    })
                    assert status == 200, imp_crawl
                    assert len(imp_crawl["saved"]) == 2, imp_crawl
                    assert imp_crawl["tier1_ok"] == 1, imp_crawl
                    assert imp_crawl["tier1_fallback"] == 1, imp_crawl
                    assert imp_crawl["tier2_jobs"] == 1, imp_crawl
                    with closing(app.connect()) as conn:
                        hit_obs = conn.execute(
                            "SELECT lat, lon, coordinate_source, status FROM observations WHERE mmsi=?",
                            (mmsi_imp_hit,),
                        ).fetchone()
                        assert hit_obs is not None and hit_obs["status"] == "ok"
                        assert (hit_obs["lat"], hit_obs["lon"], hit_obs["coordinate_source"]) == (
                            10.8123, 106.7456, "openwaters_api"), dict(hit_obs)
                        hit_pos_jobs = conn.execute(
                            "SELECT count(*) FROM jobs WHERE kind='position' AND target=?", (mmsi_imp_hit,)
                        ).fetchone()[0]
                        miss_pos_jobs = conn.execute(
                            "SELECT status FROM jobs WHERE kind='position' AND target=?", (mmsi_imp_miss,)
                        ).fetchall()
                        assert hit_pos_jobs == 0, hit_pos_jobs
                        assert len(miss_pos_jobs) == 1 and miss_pos_jobs[0]["status"] == "queued", miss_pos_jobs

                    # (g) POST /api/import với dòng status='lookup' khớp tầng 1 mới -> tạo job lookup 'done'
                    #     có lookup_source='openwaters' (tier1_lookups==1, tier2_jobs==0), không xếp tầng 2.
                    mmsi_lkp = "574300201"
                    mock.by_mmsi[mmsi_lkp] = feature(
                        mmsi_lkp, 20.8501, 106.6801, iso_ago(90),
                        name="IMPORT LOOKUP HIT", flag="VN", type=70,
                    )
                    status, imp_lkp = http_json(port, "POST", "/api/import", {
                        "crawl": False,
                        "rows": [{"name": "IMPORT LOOKUP HIT"}],
                    })
                    assert status == 200, imp_lkp
                    assert imp_lkp["rows"][0]["status"] == "lookup", imp_lkp
                    assert imp_lkp["tier1_lookups"] == 1, imp_lkp
                    assert imp_lkp["tier2_jobs"] == 0, imp_lkp
                    assert len(imp_lkp["jobs"]) == 1, imp_lkp
                    lkp_job_id = imp_lkp["jobs"][0]

                    status, jobs_after = http_json(port, "GET", "/api/jobs")
                    assert status == 200
                    lkp_job = next((j for j in jobs_after if j["id"] == lkp_job_id), None)
                    assert lkp_job is not None and lkp_job["kind"] == "lookup", lkp_job
                    assert lkp_job["status"] == "done" and lkp_job["lookup_source"] == "openwaters", lkp_job
                    assert isinstance(lkp_job["result"], list) and len(lkp_job["result"]) == 1
                    assert lkp_job["result"][0]["mmsi"] == mmsi_lkp
                finally:
                    app.OPENWATERS_BASE_URL = orig_base_url
                    app.TIER1_ENABLED = orig_tier1_enabled
                    app.DB_PATH = orig_db_path
                    app.VESSELS_TXT = orig_vessels_txt
                    app.VESSELS_FILE = orig_vessels_file
                    openwaters.reset_state()
                    srv.shutdown()
                    thread.join()
    print("OK: tim tau 2 tang & nhap tau 2 tang (search_vessels, lookup auto/fallback/manual, preview seed, import crawl/lookup)")


def main():
    check_normalisation()
    with FakeOpenWaters() as fake:
        check_client(fake)
        check_server(fake)
    check_tier2_same_timestamp_clears_failure()
    check_two_tier_lookup_and_import()
    openwaters.reset_state()


if __name__ == "__main__":
    main()
