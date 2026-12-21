"""Replay 4 recorded markers into a temporary SQLite database on an ephemeral port."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import math
import os
import sqlite3
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import app
app.ENV_FILE = BASE / "tests" / "khong-co.env"  # khong doc .env that (WEBHOOK_URL, API_KEY)
app.OPENWATERS_BASE_URL = "http://127.0.0.1:9"  # khong bao gio goi Open Waters that trong test

def main():
    with TemporaryDirectory(prefix="trade-tracking-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-only"
        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                subprocess.run(["node", "tests/replay.cjs", str(srv.server_port)],
                               cwd=BASE, timeout=30, check=True)
            finally:
                srv.shutdown()
                thread.join()
        db = sqlite3.connect(app.DB_PATH)
        try:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("SELECT count(*) FROM observations").fetchone()[0] == 4
            assert db.execute("SELECT count(*) FROM collection_runs").fetchone()[0] == 1
            print("OK: 2 submissions, 1 run, 4 observations, temporary DB only")
        finally:
            db.close()
    check_latest_attempt_and_progress()
    check_lookup_preview()
    check_batch_v2414()
    check_unlimited_and_delete()
    check_map_config_and_name_backfill()
    check_vessel_type()
    check_import_group()
    check_panel_fields()
    # Tầng 1 Open Waters (server giả trên loopback) + tầng 2; chạy cuối vì đổi DB_PATH/VESSELS_TXT.
    import check_openwaters
    check_openwaters.main()


XIN_DAN_DONG = {
    "mmsi": "413153000", "name": "XIN DAN DONG", "shipid": "123456", "status": "ok", "error": None,
    "lat": 47.6, "lon": -122.4, "coordinate_source": "marinetraffic_map",
    "speed_kn": 17.5, "course_deg": 268, "heading_deg": 268, "nav_status": "Underway using Engine",
    "draught_m": 12, "origin_port": "Seattle", "origin_locode": "US SEA", "atd": "2026-12-13T05:54:00-08:00",
    "destination_port": "Tianjin", "destination_locode": "CN TXG", "eta": "2026-12-31T13:00:00+08:00",
    "imo": "9312597", "callsign": "BPBY", "flag": "China", "ais_source": "Roaming",
    "vessel_type": "Container Ship", "panel_text": "XIN DAN DONG\nIMO 9312597 " + "x" * 4000,
}
PANEL_KEYS = ("imo", "callsign", "flag", "nav_status", "speed_kn", "course_deg", "heading_deg", "draught_m",
              "origin_port", "origin_locode", "atd", "destination_port", "destination_locode", "eta", "ais_source")
UI_PANEL_KEYS = ("imo", "callsign", "flag", "nav_status", "speed_kn", "course_deg", "heading_deg", "draught_m",
                 "destination_port", "ais_source")
# Từ 21/12/2026 server quy cờ về mã ISO và nav_status về chữ chuẩn.
XIN_SAVED = {**XIN_DAN_DONG, "flag": "CN", "nav_status": "Underway Using Engine"}


def check_panel_fields():
    """Trường khung tàu MarineTraffic (extension 2.6.0): lưu đúng, giá trị rác thành null, bản ghi cũ giữ nguyên."""
    assert app._panel_imo("9312597") == "9312597" and app._panel_imo(9312597) == "9312597"
    for bad in ("9312598", "931259", "0000000", None, True, 9312597.0, "93125970"):
        assert app._panel_imo(bad) is None, bad
    assert app._panel_locode("USSEA") == "US SEA" and app._panel_locode("us sea") is None
    assert app._panel_number(True, 0, 30) is None and app._panel_number(float("nan"), 0, 30) is None

    with TemporaryDirectory(prefix="trade-tracking-panel-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-only"
        # DB kiểu cũ (chưa có cột imo/callsign/nhóm chỉnh tay) được nâng cấp khi connect().
        old = sqlite3.connect(app.DB_PATH)
        old.execute("CREATE TABLE vessels (mmsi TEXT PRIMARY KEY, name TEXT, flag TEXT, vessel_type TEXT, "
                    "length_m REAL, width_m REAL, shipid TEXT, note TEXT, tracking INTEGER NOT NULL DEFAULT 1, "
                    "updated_at TEXT)")
        old.commit()
        old.close()
        conn = app.connect()
        try:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(vessels)")}
            assert {"imo", "callsign", "vessel_group_manual", "vessel_label_manual"} <= columns, columns
            for mmsi, name in (("413153000", "XIN DAN DONG"), ("574200001", "TAU RAC"), ("574200002", "TAU CU")):
                app.upsert_vessel(conn, {"mmsi": mmsi, "name": name, "shipid": "7" + mmsi[-6:], "tracking": True})
            conn.commit()

            garbage = {
                "mmsi": "574200001", "name": "TAU RAC", "status": "ok", "lat": 10.1, "lon": 106.1,
                "speed_kn": "17.5", "course_deg": 361, "heading_deg": 360, "nav_status": "x" * 200,
                "draught_m": 99, "origin_port": ["Seattle"], "origin_locode": "Seattle",
                "atd": "13 Dec 05:54", "destination_port": "", "destination_locode": 5, "eta": 12345,
                "imo": "9312598", "callsign": "<b>BP</b>", "flag": "123", "ais_source": {"a": 1},
                "panel_text": 42,
            }
            old_style = {
                "mmsi": "574200002", "name": "TAU CU", "shipid": "7200002", "status": "ok", "error": None,
                "ais_received_at": None, "lat": 11.2, "lon": 107.3, "coordinate_source": "marinetraffic_map",
                "speed_kn": None, "course_deg": None, "heading_deg": None, "nav_status": None, "draught_m": None,
                "origin_port": None, "atd": None, "destination_port": None, "eta": None,
                "position_read_at": "2026-12-21T03:00:00+00:00",
            }
            at = "2026-12-21T03:00:00+00:00"
            result = app.ingest_payload(conn, {"run_id": "run-panel-1", "collected_at": at,
                                               "vessels": [{**XIN_DAN_DONG, "position_read_at": at}, garbage, old_style]})
            assert (result["ok"], result["errors"], result["inserted"]) == (3, 0, 3), result

            row = conn.execute("SELECT * FROM observations WHERE mmsi='413153000'").fetchone()
            assert (row["speed_kn"], row["course_deg"], row["heading_deg"], row["draught_m"]) == (17.5, 268, 268, 12)
            assert (row["nav_status"], row["origin_port"], row["destination_port"]) == (
                "Underway Using Engine", "Seattle", "Tianjin")
            assert (row["atd"], row["eta"]) == ("2026-12-13T05:54:00-08:00", "2026-12-31T13:00:00+08:00")
            raw = json.loads(row["raw_json"])
            assert (raw["origin_locode"], raw["destination_locode"], raw["ais_source"]) == ("US SEA", "CN TXG", "Roaming")
            assert "panel_text" not in raw  # trường tạm bị bỏ, kể cả trong raw_payloads
            assert "panel_text" not in conn.execute("SELECT payload_json FROM raw_payloads "
                                                    "WHERE run_id='run-panel-1'").fetchone()[0]
            ship = conn.execute("SELECT imo, callsign, flag FROM vessels WHERE mmsi='413153000'").fetchone()
            assert tuple(ship) == ("9312597", "BPBY", "CN"), tuple(ship)

            row = conn.execute("SELECT * FROM observations WHERE mmsi='574200001'").fetchone()
            assert (row["status"], row["lat"], row["lon"]) == ("ok", 10.1, 106.1)
            for key in ("speed_kn", "course_deg", "heading_deg", "nav_status", "draught_m",
                        "origin_port", "atd", "destination_port", "eta"):
                assert row[key] is None, (key, row[key])
            raw = json.loads(row["raw_json"])
            for key in ("origin_locode", "destination_locode", "ais_source", "imo", "callsign", "flag"):
                assert raw[key] is None, (key, raw[key])
            assert "panel_text" not in raw and raw["flag_raw"] == "123"
            ship = conn.execute("SELECT imo, callsign, flag FROM vessels WHERE mmsi='574200001'").fetchone()
            assert tuple(ship) == (None, None, None)

            # Bản ghi kiểu cũ: raw_json giữ nguyên, các trường cũ vẫn null.
            row = conn.execute("SELECT * FROM observations WHERE mmsi='574200002'").fetchone()
            assert json.loads(row["raw_json"]) == old_style
            assert row["speed_kn"] is None and row["eta"] is None

            latest = {v["mmsi"]: v for v in app.latest_vessels(conn, True)}
            xin = latest["413153000"]
            assert {k: xin[k] for k in PANEL_KEYS} == {k: XIN_SAVED[k] for k in PANEL_KEYS}
            assert "panel_text" not in xin and "raw_json" not in xin
            assert all(latest["574200002"][k] is None for k in PANEL_KEYS)
            assert all(latest["574200001"][k] is None for k in PANEL_KEYS)

            # Lượt sau không đọc được thông tin tĩnh: giữ IMO/hô hiệu/cờ cũ; hành trình theo bản ghi mới nhất.
            # Bản ghi lỗi mang IMO khác không được ghi đè.
            at2 = "2026-12-21T04:00:00+00:00"
            app.ingest_payload(conn, {"run_id": "run-panel-2", "collected_at": at2, "vessels": [
                {"mmsi": "413153000", "name": "XIN DAN DONG", "status": "ok", "lat": 47.0, "lon": -125.0,
                 "position_read_at": at2, "imo": None, "callsign": None, "flag": None, "speed_kn": 16.0},
                {"mmsi": "574200002", "status": "error", "error": "khong co dau tau tren ban do",
                 "imo": "9312597", "flag": "Panama"},
            ]})
            ship = conn.execute("SELECT imo, callsign, flag FROM vessels WHERE mmsi='413153000'").fetchone()
            assert tuple(ship) == ("9312597", "BPBY", "CN")
            ship = conn.execute("SELECT imo, flag FROM vessels WHERE mmsi='574200002'").fetchone()
            assert tuple(ship) == (None, None)
            latest = {v["mmsi"]: v for v in app.latest_vessels(conn, True)}
            assert latest["413153000"]["speed_kn"] == 16.0 and latest["413153000"]["destination_port"] is None
            assert latest["413153000"]["imo"] == "9312597"
        finally:
            conn.close()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{srv.server_port}"
                status, _ = _http_json(f"{base}/api/ingest", {
                    "run_id": "run-panel-3", "collected_at": "2026-12-21T05:00:00+00:00",
                    "source": app.CHROME_RUN_SOURCE,
                    "vessels": [{**XIN_DAN_DONG, "position_read_at": "2026-12-21T05:00:00+00:00"}],
                }, token="test-only")
                assert status == 200
                status, vessels = _http_json(f"{base}/api/vessels?all=1&view=ui")
                assert status == 200
                xin = next(v for v in vessels if v["mmsi"] == "413153000")
                assert set(xin) == set(app.UI_VESSEL_FIELDS) and "panel_text" not in xin
                assert {k: xin[k] for k in UI_PANEL_KEYS} == {k: XIN_SAVED[k] for k in UI_PANEL_KEYS}
                assert xin["coordinate_source"] == "marinetraffic_map" and xin["ais_type"] is None
                old_ui = next(v for v in vessels if v["mmsi"] == "574200002")
                assert all(old_ui[k] is None for k in UI_PANEL_KEYS)
                status, history = _http_json(f"{base}/api/vessels/413153000/history")
                assert status == 200 and history and "panel_text" not in json.dumps(history)
            finally:
                srv.shutdown()
                thread.join()
    print("OK: panel fields (IMO/callsign/flag/voyage) stored, garbage nulled, old records unchanged, view=ui")


def check_import_group():
    """Nhập tàu kèm nhóm/nhãn chỉnh tay tùy chọn (group, label) qua add_import và /api/import."""
    with TemporaryDirectory(prefix="trade-tracking-import-group-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-only"

        def manual(conn, mmsi):
            v = next(x for x in app.latest_vessels(conn, True) if x["mmsi"] == mmsi)
            return v["vessel_group_manual"], v["vessel_label_manual"]

        def stored(conn, mmsi):
            return conn.execute("SELECT 1 FROM vessels WHERE mmsi=?", (mmsi,)).fetchone() is not None

        conn = app.connect()
        try:
            # 1. group=other + nhãn có khoảng trắng thừa -> lưu nhóm và nhãn đã gom
            with conn:
                res = app.add_import(conn, {"crawl": False, "rows": [
                    {"mmsi": "574200001", "name": "GROUP OTHER", "shipid": "9100001",
                     "group": "other", "label": "  Tàu   hàng tổng hợp "},
                ]})
            row = res["rows"][0]
            assert row["status"] == "ready" and row["error"] is None
            assert row["group"] == "other" and row["label"] == "Tàu hàng tổng hợp"
            assert res["saved"] == [{"mmsi": "574200001", "tracking": True}]
            assert manual(conn, "574200001") == ("other", "Tàu hàng tổng hợp")

            # 2. group=barge không nhãn
            with conn:
                res = app.add_import(conn, {"crawl": False, "rows": [
                    {"mmsi": "574200002", "name": "GROUP BARGE", "shipid": "9100002", "group": "barge"},
                ]})
            row = res["rows"][0]
            assert row["status"] == "ready" and row["group"] == "barge" and row["label"] is None
            assert manual(conn, "574200002") == ("barge", None)

            # 3. group=bulk kèm nhãn -> invalid, không lưu tàu
            # 4. group lạ (chuỗi lạ, sai hoa thường, không phải chuỗi) -> invalid, không lưu tàu
            bad_rows = [
                {"mmsi": "574200003", "name": "BULK LABEL", "shipid": "9100003",
                 "group": "bulk", "label": "Nhãn riêng"},
                {"mmsi": "574200004", "name": "BAD GROUP", "shipid": "9100004", "group": "tanker"},
                {"mmsi": "574200005", "name": "BAD NAME", "shipid": "9100005", "group": "Tàu dầu"},
                {"mmsi": "574200006", "name": "BAD TYPE", "shipid": "9100006", "group": ["bulk"]},
                {"mmsi": "574200007", "name": "LONG LABEL", "shipid": "9100007",
                 "group": "other", "label": "x" * 61},
            ]
            preview = app.preview_import(conn, {"rows": bad_rows})
            assert [r["status"] for r in preview] == ["invalid"] * len(bad_rows), preview
            assert all(isinstance(r["error"], str) and r["error"] for r in preview)
            assert all("group" not in r and "label" not in r for r in preview), preview
            with conn:
                res = app.add_import(conn, {"crawl": False, "rows": bad_rows})
            assert res["saved"] == [] and res["jobs"] == []
            assert [r["status"] for r in res["rows"]] == ["invalid"] * len(bad_rows)
            for bad in bad_rows:
                assert not stored(conn, bad["mmsi"]), bad["mmsi"]

            # CSV có cột nhóm và nhãn riêng: tên cột/tên nhóm tiếng Việt, nhãn không ghi nhóm -> Others
            csv_text = ("mmsi,name,shipid,Nhóm,Nhãn riêng\n"
                        "574200101,CSV KHACH,9200101,Others,  Tàu   khách \n"
                        "574200102,CSV SA LAN,9200102,Sà lan,\n"
                        "574200103,CSV ROI,9200103,tàu rời\n"
                        "574200104,CSV CONG,9200104,CONTAINER,\n"
                        "574200105,CSV NHAN,9200105,,Tàu kéo\n"
                        "574200106,CSV TU DONG,9200106,,\n"
                        "574200107,CSV SAI,9200107,Tàu dầu,\n"
                        "574200108,CSV SAI NHAN,9200108,Sà lan,Nhãn thừa\n")
            rows = app.preview_import(conn, {"csv": csv_text})
            assert [(r["status"], r.get("group"), r.get("label")) for r in rows] == [
                ("ready", "other", "Tàu khách"), ("ready", "barge", None), ("ready", "bulk", None),
                ("ready", "container", None), ("ready", "other", "Tàu kéo"), ("ready", None, None),
                ("invalid", None, None), ("invalid", None, None)], rows
            # Không có dòng tiêu đề: 5 cột theo thứ tự; CSV 3 cột cũ vẫn như trước
            rows = app.preview_import(conn, {"csv": "574200111,KHONG TIEU DE,9200111,other,Tàu cá\n"
                                                    "574200112,BA COT,9200112\n"})
            assert [(r["status"], r.get("group"), r.get("label")) for r in rows] == [
                ("ready", "other", "Tàu cá"), ("ready", None, None)], rows
            assert set(rows[1]) == {"line", "mmsi", "name", "shipid", "status", "error"}
            assert [r["status"] for r in app.preview_import(conn, {"csv": "1,2,3,4,5,6\n"})] == ["invalid"]
            with conn:
                res = app.add_import(conn, {"csv": csv_text})
            assert len(res["saved"]) == 6
            assert manual(conn, "574200101") == ("other", "Tàu khách")
            assert manual(conn, "574200103") == ("bulk", None)
            assert manual(conn, "574200105") == ("other", "Tàu kéo")
            assert manual(conn, "574200106") == (None, None)
            assert not stored(conn, "574200107") and not stored(conn, "574200108")

            # Nhãn đúng 60 ký tự vẫn hợp lệ trong preview (không ghi DB)
            edge = app.preview_import(conn, {"rows": [
                {"mmsi": "574200008", "name": "EDGE LABEL", "shipid": "9100008",
                 "group": "other", "label": "y" * 60},
            ]})[0]
            assert edge["status"] == "ready" and edge["label"] == "y" * 60
            assert not stored(conn, "574200008")

            # 5. Dòng không gửi group -> y như cũ, không có khóa group/label, không chỉnh tay
            legacy_keys = {"line", "mmsi", "name", "shipid", "status", "error"}
            with conn:
                res = app.add_import(conn, {"crawl": False, "rows": [
                    {"mmsi": "574200009", "name": "NO GROUP", "shipid": "9100009"},
                    {"mmsi": "574200010", "name": "EMPTY GROUP", "shipid": "9100010", "group": "", "label": ""},
                    {"mmsi": "574200011", "name": "NULL GROUP", "shipid": "9100011", "group": None, "label": None},
                ]})
            assert len(res["saved"]) == 3
            for row in res["rows"]:
                assert row["status"] == "ready"
                assert set(row.keys()) == legacy_keys, row
                assert manual(conn, row["mmsi"]) == (None, None)

            # 6. Nhập lại tàu đã chỉnh tay mà không gửi group -> giữ nguyên nhóm/nhãn chỉnh tay
            with conn:
                res = app.add_import(conn, {"crawl": False, "rows": [
                    {"mmsi": "574200001", "name": "GROUP OTHER", "shipid": "9100001"},
                    {"mmsi": "574200002", "name": "GROUP BARGE", "shipid": "9100002"},
                ]})
            assert len(res["saved"]) == 2
            assert all("group" not in r for r in res["rows"])
            assert manual(conn, "574200001") == ("other", "Tàu hàng tổng hợp")
            assert manual(conn, "574200002") == ("barge", None)

            # Nhập lại có gửi group mới -> đổi nhóm và xóa nhãn cũ
            with conn:
                app.add_import(conn, {"crawl": False, "rows": [
                    {"mmsi": "574200001", "name": "GROUP OTHER", "shipid": "9100001", "group": "container"},
                ]})
            assert manual(conn, "574200001") == ("container", None)
        finally:
            conn.close()

        # 7. HTTP /api/import: một ca thành công, đọc lại qua /api/vessels
        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                status, imp = _http_json(f"{base}/api/import", {
                    "crawl": False,
                    "rows": [
                        {"mmsi": "574200020", "name": "HTTP OTHER", "shipid": "9100020",
                         "group": "other", "label": " Sà lan   tự hành "},
                        {"mmsi": "574200021", "name": "HTTP PLAIN", "shipid": "9100021"},
                        {"mmsi": "574200022", "name": "HTTP BAD", "shipid": "9100022",
                         "group": "container", "label": "Không hợp lệ"},
                    ],
                })
                assert status == 200, imp
                assert [r["status"] for r in imp["rows"]] == ["ready", "ready", "invalid"]
                assert imp["rows"][0]["group"] == "other" and imp["rows"][0]["label"] == "Sà lan tự hành"
                assert "group" not in imp["rows"][1] and "group" not in imp["rows"][2]
                assert [s["mmsi"] for s in imp["saved"]] == ["574200020", "574200021"]

                status, vessels = _http_json(f"{base}/api/vessels?all=1&view=ui")
                assert status == 200
                by_mmsi = {v["mmsi"]: v for v in vessels}
                assert by_mmsi["574200020"]["vessel_group_manual"] == "other"
                assert by_mmsi["574200020"]["vessel_label_manual"] == "Sà lan tự hành"
                assert by_mmsi["574200020"]["vessel_group"] == "other"
                assert by_mmsi["574200021"]["vessel_group_manual"] is None
                assert by_mmsi["574200021"]["vessel_label_manual"] is None
                assert "574200022" not in by_mmsi
            finally:
                srv.shutdown()
                thread.join()
    print("OK: import with optional manual group/label (valid, invalid, legacy rows, re-import, /api/import) verified")


def check_vessel_type():
    """Nhãn loại tàu: làm sạch, gom 4 nhóm, ghi khi nạp và gửi lại cho tiện ích."""
    groups = {
        "Container Ship": "container", "Bulk Carrier": "bulk", "Ore Carrier": "bulk",
        "Self Discharging Bulk Carrier": "bulk", "Cargo Barge": "barge", "Pontoon": "barge",
        "Container Barge": "barge", "Tank Barge": "barge",
        "General Cargo Ship": "other", "Crude Oil Tanker": "other", "Tug": "other",
        "Fishing": "other", None: "other", "": "other",
    }
    for label, expected in groups.items():
        assert app.vessel_group(label) == expected, (label, app.vessel_group(label))
    assert app.clean_vessel_type("  Bulk   Carrier ") == "Bulk Carrier"
    assert app.clean_vessel_type("Ro-Ro/Passenger Ship") == "Ro-Ro/Passenger Ship"
    for bad in (None, 5, "", "X", "Upgrade to unlock", "<b>Bulk</b>", "9 Bulk", "A" * 61):
        assert app.clean_vessel_type(bad) is None, bad

    with TemporaryDirectory(prefix="trade-tracking-type-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        conn = app.connect()
        try:
            app.upsert_vessel(conn, {"mmsi": "636017372", "name": "EN MAY", "shipid": "5210340", "tracking": True})
            app.upsert_vessel(conn, {"mmsi": "567635000", "name": "RATTANADHEVI", "shipid": "414074", "tracking": True})
            listed = {v["mmsi"]: v for v in app.tracking_list(conn)}
            assert "vessel_type" in listed["636017372"] and listed["636017372"]["vessel_type"] is None

            def run(idx, vessels):
                at = f"2026-12-20T05:0{idx}:00+00:00"
                rows = [{"status": "ok", "lat": 18.2 + idx / 100, "lon": 106.4, "position_read_at": at, **v}
                        for v in vessels]
                app.save_run(conn, {"run_id": f"run-type-{idx}", "collected_at": at, "vessels": rows},
                             f"run-type-{idx}", at, app.timestamp(at))

            def stored(mmsi):
                return conn.execute("SELECT vessel_type FROM vessels WHERE mmsi=?", (mmsi,)).fetchone()["vessel_type"]

            run(1, [{"mmsi": "636017372", "name": "EN MAY", "vessel_type": "Bulk Carrier"},
                    {"mmsi": "567635000", "name": "RATTANADHEVI", "vessel_type": "General Cargo Ship"},
                    {"mmsi": "353000111", "name": "TAU MOI", "vessel_type": "Container Ship"}])
            assert stored("636017372") == "Bulk Carrier"
            assert stored("567635000") == "General Cargo Ship"
            assert stored("353000111") == "Container Ship"

            # Bản ghi sau không có nhãn hoặc nhãn hỏng thì giữ nhãn cũ.
            run(2, [{"mmsi": "636017372", "name": "EN MAY"},
                    {"mmsi": "567635000", "name": "RATTANADHEVI", "vessel_type": "Upgrade to unlock"}])
            assert stored("636017372") == "Bulk Carrier"
            assert stored("567635000") == "General Cargo Ship"

            latest = {v["mmsi"]: v for v in app.latest_vessels(conn, True)}
            assert (latest["636017372"]["vessel_type"], latest["636017372"]["vessel_group"]) == ("Bulk Carrier", "bulk")
            assert (latest["567635000"]["vessel_type"], latest["567635000"]["vessel_group"]) == ("General Cargo Ship", "other")
            assert latest["353000111"]["vessel_group"] == "container"
            assert app.tracking_list(conn)[0]["vessel_type"] in ("Bulk Carrier", "General Cargo Ship")

            # Chỉnh nhóm bằng tay: ghi đè nhóm tự gom, giữ nguyên nhãn gốc, trả về tự gom được.
            def grouped(mmsi):
                v = next(x for x in app.latest_vessels(conn, True) if x["mmsi"] == mmsi)
                return v["vessel_type"], v["vessel_group"], v["vessel_group_manual"]

            assert grouped("567635000") == ("General Cargo Ship", "other", None)
            with conn:
                res = app.set_vessel_group(conn, "567635000", "barge")
            assert res["vessel_group"] == "barge" and res["vessel_group_manual"] == "barge"
            assert grouped("567635000") == ("General Cargo Ship", "barge", "barge")
            # Lượt thu sau và upsert không xóa lựa chọn tay.
            run(3, [{"mmsi": "567635000", "name": "RATTANADHEVI", "vessel_type": "General Cargo Ship"}])
            app.upsert_vessel(conn, {"mmsi": "567635000", "name": "RATTANADHEVI", "tracking": True})
            assert grouped("567635000") == ("General Cargo Ship", "barge", "barge")
            with conn:
                res = app.set_vessel_group(conn, "567635000", None)
            assert res["vessel_group"] == "other" and res["vessel_group_manual"] is None
            assert grouped("567635000") == ("General Cargo Ship", "other", None)
            # Others kèm nhãn tự nhập: giữ nhãn gốc, đổi sang nhóm khác thì bỏ nhãn tự nhập.
            def own_label(mmsi):
                return next(x for x in app.latest_vessels(conn, True) if x["mmsi"] == mmsi)["vessel_label_manual"]

            with conn:
                res = app.set_vessel_group(conn, "567635000", "other", "  Tàu   hàng tổng hợp ")
            assert res["vessel_label_manual"] == "Tàu hàng tổng hợp"
            assert grouped("567635000") == ("General Cargo Ship", "other", "other")
            assert own_label("567635000") == "Tàu hàng tổng hợp"
            with conn:
                assert app.set_vessel_group(conn, "567635000", "other", "   ")["vessel_label_manual"] is None
                app.set_vessel_group(conn, "567635000", "other", "Nhãn riêng")
                app.set_vessel_group(conn, "567635000", "bulk")
            assert grouped("567635000") == ("General Cargo Ship", "bulk", "bulk")
            assert own_label("567635000") is None
            for bad_group, bad_label in (("bulk", "Nhãn riêng"), (None, "Nhãn riêng"), ("other", "A" * 61),
                                         ("other", 5), ("other", "a\x00b")):
                try:
                    app.set_vessel_group(conn, "567635000", bad_group, bad_label)
                except ValueError:
                    pass
                else:
                    raise AssertionError((bad_group, bad_label))
            with conn:
                app.set_vessel_group(conn, "567635000", None)
            assert grouped("567635000") == ("General Cargo Ship", "other", None)
            for bad_mmsi, bad_group, exc in (("abc", "bulk", ValueError), ("567635000", "tanker", ValueError),
                                             ("567635000", "", ValueError), ("999999999", "bulk", LookupError)):
                try:
                    app.set_vessel_group(conn, bad_mmsi, bad_group)
                except exc:
                    pass
                else:
                    raise AssertionError((bad_mmsi, bad_group))
        finally:
            conn.close()

        # DB tạo trước khi có cột nhóm chỉnh tay phải tự được nâng cấp, không mất dữ liệu.
        app.DB_PATH = Path(tmp) / "old.db"
        old = sqlite3.connect(app.DB_PATH)
        old.execute("CREATE TABLE vessels (mmsi TEXT PRIMARY KEY, name TEXT, flag TEXT, vessel_type TEXT, "
                    "length_m REAL, width_m REAL, shipid TEXT, note TEXT, "
                    "tracking INTEGER NOT NULL DEFAULT 1, updated_at TEXT)")
        old.execute("INSERT INTO vessels (mmsi, name, vessel_type) VALUES ('574401507', 'CAI MEP 20', 'Dry Cargo')")
        old.commit()
        old.close()
        for _ in range(2):
            conn = app.connect()
            try:
                row = conn.execute(
                    "SELECT name, vessel_type, vessel_group_manual, vessel_label_manual FROM vessels").fetchone()
                assert tuple(row) == ("CAI MEP 20", "Dry Cargo", None, None)
            finally:
                conn.close()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                status, body = _http_json(f"{base}/api/vessels/group", {"mmsi": "574401507", "group": "bulk"})
                assert status == 200 and body["vessel_group"] == "bulk"
                status, vessels = _http_json(f"{base}/api/vessels?all=1&view=ui")
                assert [(v["vessel_type"], v["vessel_group"], v["vessel_group_manual"]) for v in vessels] == [
                    ("Dry Cargo", "bulk", "bulk")]
                status, _, _ = _http_raw(f"{base}/api/vessels/group", payload={"mmsi": "574401507", "group": "x"})
                assert status == 400
                status, body = _http_json(f"{base}/api/vessels/group",
                                          {"mmsi": "574401507", "group": "other", "label": "Sà lan tự hành"})
                assert status == 200 and body["vessel_label_manual"] == "Sà lan tự hành"
                status, vessels = _http_json(f"{base}/api/vessels?all=1&view=ui")
                assert vessels[0]["vessel_label_manual"] == "Sà lan tự hành" and vessels[0]["vessel_type"] == "Dry Cargo"
                status, _, _ = _http_raw(f"{base}/api/vessels/group",
                                         payload={"mmsi": "574401507", "group": "bulk", "label": "x y"})
                assert status == 400
                status, _, _ = _http_raw(f"{base}/api/vessels/group", payload={"mmsi": "999999999", "group": "bulk"})
                assert status == 404
                status, body = _http_json(f"{base}/api/vessels/group", {"mmsi": "574401507", "group": None})
                assert status == 200 and body["vessel_group"] == "other" and body["vessel_group_manual"] is None
            finally:
                srv.shutdown()
                thread.join()
    print("OK: vessel type label stored, kept, grouped into 4 groups and returned to the extension")
    print("OK: manual vessel group override, reset, old-DB upgrade and /api/vessels/group verified")


def _http_json(url, payload=None, token=None):
    headers = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Ingest-Token"] = token
    req = Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def check_latest_attempt_and_progress():
    token = "test-only"
    with TemporaryDirectory(prefix="trade-tracking-attempt-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = token
        conn = app.connect()
        try:
            with conn:
                app.upsert_vessel(conn, {"mmsi": "574001111", "name": "VESSEL A", "tracking": True})
                app.upsert_vessel(conn, {"mmsi": "574002222", "name": "VESSEL B", "tracking": True})
        finally:
            conn.close()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # 1a. Initial ok observations for A and B
                t1 = "2026-12-20T01:00:00+00:00"
                a_read_t1 = "2026-12-20T00:59:00+00:00"
                b_read_t1 = "2026-12-20T00:59:30+00:00"
                status, _ = _http_json(f"{base}/api/ingest", {
                    "run_id": "run-1",
                    "collected_at": t1,
                    "vessels": [
                        {"mmsi": "574001111", "status": "ok", "lat": 10.1234, "lon": 106.5678,
                         "position_read_at": a_read_t1},
                        {"mmsi": "574002222", "status": "ok", "lat": 11.1111, "lon": 107.2222,
                         "position_read_at": b_read_t1},
                    ],
                }, token=token)
                assert status == 200

                status, vessels = _http_json(f"{base}/api/vessels")
                assert status == 200
                by_mmsi = {v["mmsi"]: v for v in vessels}
                for mmsi in ("574001111", "574002222"):
                    assert by_mmsi[mmsi]["last_fetch_failed"] is False
                    assert by_mmsi[mmsi]["latest_attempt_status"] == "ok"
                    assert by_mmsi[mmsi]["latest_attempt_error"] is None

                # 1b. Newer failed observation for A while B succeeds
                t2 = "2026-12-20T01:15:00+00:00"
                b_read_t2 = "2026-12-20T01:14:30+00:00"
                status, _ = _http_json(f"{base}/api/ingest", {
                    "run_id": "run-2",
                    "collected_at": t2,
                    "vessels": [
                        {"mmsi": "574001111", "status": "error", "lat": None, "lon": None,
                         "error": "Vessel is Out-of-Range"},
                        {"mmsi": "574002222", "status": "ok", "lat": 11.5555, "lon": 107.6666,
                         "position_read_at": b_read_t2},
                    ],
                }, token=token)
                assert status == 200

                status, vessels = _http_json(f"{base}/api/vessels")
                assert status == 200
                by_mmsi = {v["mmsi"]: v for v in vessels}
                va, vb = by_mmsi["574001111"], by_mmsi["574002222"]
                assert va["lat"] == 10.1234 and va["lon"] == 106.5678
                assert va["position_read_at"] == a_read_t1
                assert va["last_fetch_failed"] is True
                assert va["latest_attempt_status"] == "error"
                assert va["latest_attempt_error"] == "Vessel is Out-of-Range"
                assert va["latest_attempt_at"] == t2
                assert vb["last_fetch_failed"] is False
                assert vb["latest_attempt_status"] == "ok"
                assert vb["latest_attempt_error"] is None
                assert vb["lat"] == 11.5555 and vb["lon"] == 107.6666

                # 1c. Late older failed observation for B after B's newer ok
                t_old = "2026-12-20T01:05:00+00:00"
                status, _ = _http_json(f"{base}/api/ingest", {
                    "run_id": "run-late-old",
                    "collected_at": t_old,
                    "vessels": [
                        {"mmsi": "574002222", "status": "error", "lat": None, "lon": None,
                         "error": "Late timeout"},
                    ],
                }, token=token)
                assert status == 200

                status, vessels = _http_json(f"{base}/api/vessels")
                assert status == 200
                vb = {v["mmsi"]: v for v in vessels}["574002222"]
                assert vb["last_fetch_failed"] is False
                assert vb["latest_attempt_status"] == "ok"
                assert vb["latest_attempt_error"] is None
                assert vb["lat"] == 11.5555 and vb["lon"] == 107.6666

                # 2. POST /api/jobs/progress: legacy and enriched payloads (with control/newline chars)
                status, body = _http_json(f"{base}/api/jobs/progress", {
                    "done": 2, "total": 10, "ok": 1, "errors": 1,
                }, token=token)
                assert status == 200 and body == {"ok": True}

                status, body = _http_json(f"{base}/api/jobs/progress", {
                    "done": 3, "total": 10, "ok": 2, "errors": 1,
                    "current_vessel": "VESSEL A\r\n\x00\x07 (574001111)",
                    "last_error": "Vessel is\nOut-of-Range\t\x1b[31m",
                    "reason": "scheduled\r\nretry",
                }, token=token)
                assert status == 200 and body == {"ok": True}
            finally:
                srv.shutdown()
                thread.join()
        print("OK: latest_attempt fields and progress API verified")


def check_lookup_preview():
    token = "test-only"
    with TemporaryDirectory(prefix="trade-tracking-lookup-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = token

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Queue lookup job
                status, body = _http_json(f"{base}/api/jobs/lookup", {"query": "PREVIEW VESSEL"})
                assert status in (200, 202)
                assert isinstance(body.get("jobs"), list) and len(body["jobs"]) == 1
                job_id = body["jobs"][0]
                assert isinstance(job_id, int)

                # 2. Claim lookup job
                status, claim_body = _http_json(f"{base}/api/jobs/claim", {}, token=token)
                assert status == 200
                claimed = claim_body.get("jobs", [])
                assert len(claimed) == 1
                assert claimed[0]["id"] == job_id
                assert claimed[0]["kind"] == "lookup"

                # 3. Finish lookup job with 2 candidates (one with valid coords, one with error)
                pos_read_at = "2026-12-20T01:00:00+00:00"
                ais_age_read_at = "2026-12-20T01:00:10+00:00"
                ais_age_seconds = 120
                err_msg = "timeout: khong co dau tau duy nhat"
                status, fin_body = _http_json(f"{base}/api/jobs/finish", {
                    "id": job_id,
                    "candidates": [
                        {
                            "shipid": "1234567",
                            "mmsi": "574009001",
                            "name": "PREVIEW ONE",
                            "lat": 10.7626,
                            "lon": 106.6602,
                            "coordinate_source": "marinetraffic_map",
                            "position_read_at": pos_read_at,
                            "ais_age_seconds_at_read": ais_age_seconds,
                            "ais_age_read_at": ais_age_read_at,
                        },
                        {
                            "shipid": "7654321",
                            "mmsi": "574009002",
                            "name": "PREVIEW TWO",
                            "lat": None,
                            "lon": None,
                            "position_error": err_msg,
                        },
                    ],
                }, token=token)
                assert status == 200 and fin_body == {"ok": True}

                # Verify GET /api/jobs returns both candidates cleanly
                status, jobs = _http_json(f"{base}/api/jobs")
                assert status == 200
                job = next(j for j in jobs if j["id"] == job_id)
                assert job["status"] == "done"
                by_sid = {c["shipid"]: c for c in job["result"]}
                assert len(by_sid) == 2

                c1 = by_sid["1234567"]
                assert c1["lat"] == 10.7626 and c1["lon"] == 106.6602
                assert c1["coordinate_source"] == "marinetraffic_map"
                assert c1["position_read_at"] == pos_read_at
                assert c1["ais_age_seconds_at_read"] == ais_age_seconds
                assert c1["ais_age_read_at"] == ais_age_read_at
                assert isinstance(c1["ais_position_epoch_ms"], (int, float))
                assert math.isfinite(c1["ais_position_epoch_ms"])
                assert c1["position_error"] is None

                c2 = by_sid["7654321"]
                assert c2["lat"] is None and c2["lon"] is None
                assert c2["ais_position_epoch_ms"] is None
                assert c2["position_error"] == err_msg
            finally:
                srv.shutdown()
                thread.join()

        # 4. Verify zero rows added to vessels and observations
        db = sqlite3.connect(app.DB_PATH)
        try:
            assert db.execute("SELECT count(*) FROM vessels").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM observations").fetchone()[0] == 0
        finally:
            db.close()
        print("OK: lookup coordinate preview verified (0 vessels/observations written)")


def _http_raw(url, payload=None, token=None, raw_body=None):
    headers = {}
    data = None
    if raw_body is not None:
        data = raw_body
        headers["Content-Type"] = "application/json"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["X-Ingest-Token"] = token
    req = Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urlopen(req, timeout=10) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def check_batch_v2414():
    token = "test-only"
    ui_keys = {
        "mmsi", "name", "shipid", "lat", "lon", "tracking",
        "ais_position_epoch_ms", "position_read_at", "last_fetch_failed",
        "latest_attempt_status", "latest_attempt_error", "latest_attempt_at",
        "vessel_type", "vessel_group", "vessel_group_manual", "vessel_label_manual",
        "imo", "callsign", "flag", "nav_status", "speed_kn", "course_deg", "heading_deg", "draught_m",
        "destination_port", "ais_source", "coordinate_source", "ais_type",
    }
    with TemporaryDirectory(prefix="trade-tracking-v2414-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = token
        app.SHUTDOWN_EVENT.clear()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Security/cache headers on JSON endpoints, /favicon.ico 204, malformed non-dict JSON
                status, headers, raw = _http_raw(f"{base}/health")
                assert status == 200
                hdrs = {k.lower(): v for k, v in headers.items()}
                assert hdrs.get("x-content-type-options") == "nosniff"
                assert hdrs.get("cache-control") == "no-store"

                status, _, raw = _http_raw(f"{base}/favicon.ico")
                assert status == 204 and raw == b""

                status, headers, raw = _http_raw(f"{base}/api/import", raw_body=b'["not-a-dict"]')
                assert status == 400
                hdrs = {k.lower(): v for k, v in headers.items()}
                assert hdrs.get("x-content-type-options") == "nosniff"
                assert hdrs.get("cache-control") == "no-store"
                err_text = raw.decode("utf-8")
                err_body = json.loads(err_text)
                assert isinstance(err_body, dict) and isinstance(err_body.get("error"), str) and err_body["error"]
                for forbidden in ("TypeError", "AttributeError", "Traceback"):
                    assert forbidden not in err_text

                # 3. /api/import with preview_job_id seeds observation & skips redundant position job
                status, body = _http_json(f"{base}/api/jobs/lookup", {"query": "SEEDED VESSEL"})
                assert status in (200, 202)
                preview_job_id = body["jobs"][0]

                status, claim_body = _http_json(f"{base}/api/jobs/claim", {}, token=token)
                assert status == 200 and len(claim_body["jobs"]) == 1

                pos_read_at = "2026-12-20T01:00:00+00:00"
                status, fin_body = _http_json(f"{base}/api/jobs/finish", {
                    "id": preview_job_id,
                    "candidates": [{
                        "shipid": "2233445",
                        "mmsi": "574009101",
                        "name": "SEEDED VESSEL",
                        "lat": 10.5,
                        "lon": 106.5,
                        "coordinate_source": "marinetraffic_map",
                        "position_read_at": pos_read_at,
                    }],
                }, token=token)
                assert status == 200 and fin_body == {"ok": True}

                status, imp = _http_json(f"{base}/api/import", {
                    "preview_job_id": preview_job_id,
                    "crawl": True,
                    "rows": [{"mmsi": "574009101", "name": "SEEDED VESSEL", "shipid": "2233445"}],
                })
                assert status == 200
                assert imp["seeded"] == 1
                assert imp["jobs"] == []

                # Forged client lat/lon when preview_job_id is absent or invalid
                status, imp_no_id = _http_json(f"{base}/api/import", {
                    "crawl": False,
                    "rows": [{
                        "mmsi": "574009102", "name": "FORGED ONE", "shipid": "2233446",
                        "lat": 20.1234, "lon": 108.5678,
                    }],
                })
                assert status == 200 and imp_no_id["seeded"] == 0

                status, imp_bad_id = _http_json(f"{base}/api/import", {
                    "preview_job_id": 999999,
                    "crawl": False,
                    "rows": [{
                        "mmsi": "574009103", "name": "FORGED TWO", "shipid": "2233447",
                        "lat": 21.1234, "lon": 109.5678,
                    }],
                })
                assert status == 200 and imp_bad_id["seeded"] == 0

                # 2. GET /api/vessels?all=1&view=ui vs GET /api/vessels?all=1
                status, headers, raw = _http_raw(f"{base}/api/vessels?all=1&view=ui")
                assert status == 200
                hdrs = {k.lower(): v for k, v in headers.items()}
                assert hdrs.get("x-content-type-options") == "nosniff"
                assert hdrs.get("cache-control") == "no-store"
                ui_vessels = json.loads(raw.decode("utf-8"))
                assert len(ui_vessels) == 3
                for v in ui_vessels:
                    assert set(v.keys()) == ui_keys

                status, full_vessels = _http_json(f"{base}/api/vessels?all=1")
                assert status == 200 and len(full_vessels) == 3
                for v in full_vessels:
                    for legacy_key in ("flag", "speed_kn", "eta"):
                        assert legacy_key in v

                # 4. POST /api/jobs/wait: timeout, early wake, token enforcement
                status, wait_body = _http_json(f"{base}/api/jobs/wait", {"timeout": 0.3}, token=token)
                assert status == 200 and wait_body == {"wake": False}

                def _queue_later():
                    time.sleep(0.1)
                    _http_json(f"{base}/api/jobs/lookup", {"query": "WAKE TEST"})

                orig_tier1_enabled = app.TIER1_ENABLED
                app.TIER1_ENABLED = False
                try:
                    t0 = time.monotonic()
                    bg = Thread(target=_queue_later, daemon=True)
                    bg.start()
                    status, wake_body = _http_json(f"{base}/api/jobs/wait", {"timeout": 5.0}, token=token)
                    elapsed = time.monotonic() - t0
                    bg.join(timeout=5)
                finally:
                    app.TIER1_ENABLED = orig_tier1_enabled
                assert status == 200
                assert wake_body == {"wake": True}
                assert set(wake_body.keys()) == {"wake"}
                assert elapsed < 1.0, f"Expected wake in < 1.0s, took {elapsed:.3f}s"

                status_missing, _, _ = _http_raw(f"{base}/api/jobs/wait", payload={"timeout": 0.1})
                assert status_missing == 403
                status_wrong, _, _ = _http_raw(f"{base}/api/jobs/wait", payload={"timeout": 0.1}, token="wrong-token")
                assert status_wrong == 403
            finally:
                srv.shutdown()
                thread.join()

        db = sqlite3.connect(app.DB_PATH)
        try:
            assert db.execute("SELECT count(*) FROM jobs WHERE kind='position'").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM observations WHERE mmsi='574009101'").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM observations WHERE mmsi IN ('574009102','574009103')").fetchone()[0] == 0
        finally:
            db.close()
        print("OK: batch v2414 (headers, favicon, view=ui, preview seed, jobs/wait) verified")


def check_unlimited_and_delete():
    token = "test-only"
    orig_vessels_txt = app.VESSELS_TXT
    with TemporaryDirectory(prefix="trade-tracking-unlimited-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = token
        rows = [
            {"mmsi": f"574100{i:03d}", "name": f"UNLIM {i:03d}", "shipid": str(9000000 + i)}
            for i in range(1, 106)
        ]
        target_mmsi = "574100105"
        target_name = "UNLIM 105"

        # 1. Unlimited tracking: import 105 vessels in two batches (<=100 rows/batch)
        conn = app.connect()
        try:
            with conn:
                r1 = app.add_import(conn, {"rows": rows[:60], "crawl": False})
                r2 = app.add_import(conn, {"rows": rows[60:], "crawl": False})
            assert len(r1["saved"]) == 60 and len(r2["saved"]) == 45
            assert all(item["tracking"] is True for item in r1["saved"] + r2["saved"])
            assert conn.execute("SELECT count(*) FROM vessels WHERE tracking=1").fetchone()[0] == 105
            assert len(app.tracking_list(conn)) == 105

            # 2. add_import re-enables an existing tracking=0 vessel to tracking=1
            with conn:
                conn.execute("UPDATE vessels SET tracking=0 WHERE mmsi=?", ("574100001",))
            assert conn.execute("SELECT tracking FROM vessels WHERE mmsi=?", ("574100001",)).fetchone()[0] == 0
            with conn:
                re_res = app.add_import(conn, {"rows": [rows[0]], "crawl": False})
            assert re_res["saved"][0]["tracking"] is True
            assert conn.execute("SELECT tracking FROM vessels WHERE mmsi=?", ("574100001",)).fetchone()[0] == 1

            # 3. enable_all_tracking(conn) enables all tracking=0 vessels and returns exact count
            with conn:
                conn.execute(
                    "UPDATE vessels SET tracking=0 WHERE mmsi IN ('574100002','574100003','574100004')"
                )
            with conn:
                updated = app.enable_all_tracking(conn)
            assert updated == 3
            assert conn.execute("SELECT count(*) FROM vessels WHERE tracking=0").fetchone()[0] == 0
            with conn:
                assert app.enable_all_tracking(conn) == 0

            # Seed an observation and a queued position job for target_mmsi before delete test
            t_seed = "2026-12-20T01:00:00+00:00"
            app.ingest_payload(conn, {
                "run_id": "run-before-delete",
                "collected_at": t_seed,
                "vessels": [{
                    "mmsi": target_mmsi, "name": target_name, "shipid": "9000105",
                    "status": "ok", "lat": 10.5, "lon": 106.5, "position_read_at": t_seed,
                }],
            })
            with conn:
                app.queue_job(conn, "position", target_mmsi)
            assert conn.execute("SELECT count(*) FROM observations WHERE mmsi=?", (target_mmsi,)).fetchone()[0] == 1
            assert conn.execute(
                "SELECT count(*) FROM jobs WHERE kind='position' AND target=? AND status='queued'",
                (target_mmsi,),
            ).fetchone()[0] == 1
        finally:
            conn.close()

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            base = f"http://127.0.0.1:{srv.server_port}"
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # GET /api/vessels returns all 105
                status, vessels = _http_json(f"{base}/api/vessels")
                assert status == 200 and len(vessels) == 105

                # 4. Security/cache headers on GET / and GET /dashboard.js
                for path in ("/", "/dashboard.js"):
                    status, headers, _ = _http_raw(f"{base}{path}")
                    assert status == 200
                    hdrs = {k.lower(): v for k, v in headers.items()}
                    assert hdrs.get("x-content-type-options") == "nosniff"
                    assert hdrs.get("cache-control") == "no-store"

                # 5. POST /api/tracking works for vessel #105 without 100-limit rejection
                status, tr_off = _http_json(f"{base}/api/tracking", {"mmsi": target_mmsi, "tracking": False})
                assert status == 200 and tr_off.get("tracking") is False
                status, tr_on = _http_json(f"{base}/api/tracking", {"mmsi": target_mmsi, "tracking": True})
                assert status == 200 and tr_on.get("tracking") is True

                # 6. POST /api/vessels/delete: 400 invalid, 404 missing, 200 valid
                status, _, _ = _http_raw(f"{base}/api/vessels/delete", payload={"mmsi": "abc"})
                assert status == 400
                status, _, _ = _http_raw(f"{base}/api/vessels/delete", payload={"mmsi": "999999999"})
                assert status == 404
                status, del_body = _http_json(f"{base}/api/vessels/delete", {"mmsi": target_mmsi})
                assert status == 200
                assert del_body == {"deleted": target_mmsi, "name": target_name}

                # Verify DB state after delete + anti-resurrection + re-add
                tmp_txt = Path(tmp) / "danh-sach-tau.txt"
                tmp_txt.write_text(f"{target_mmsi} | {target_name} | 9000105\n", encoding="utf-8")
                app.VESSELS_TXT = tmp_txt
                conn = app.connect()
                try:
                    assert conn.execute("SELECT 1 FROM vessels WHERE mmsi=?", (target_mmsi,)).fetchone() is None
                    assert conn.execute("SELECT count(*) FROM observations WHERE mmsi=?", (target_mmsi,)).fetchone()[0] == 0
                    assert conn.execute(
                        "SELECT count(*) FROM jobs WHERE kind='position' AND target=? AND status='queued'",
                        (target_mmsi,),
                    ).fetchone()[0] == 0
                    assert conn.execute("SELECT 1 FROM deleted_vessels WHERE mmsi=?", (target_mmsi,)).fetchone() is not None

                    # 7. Anti-resurrection via load_vessel_list and save_run
                    app.load_vessel_list(conn)
                    assert conn.execute("SELECT 1 FROM vessels WHERE mmsi=?", (target_mmsi,)).fetchone() is None

                    t_after = "2026-12-20T01:30:00+00:00"
                    with conn:
                        app.save_run(conn, {
                            "run_id": "run-after-delete",
                            "collected_at": t_after,
                            "vessels": [{
                                "mmsi": target_mmsi, "name": target_name, "shipid": "9000105",
                                "status": "ok", "lat": 10.6, "lon": 106.6, "position_read_at": t_after,
                            }],
                        }, "run-after-delete", t_after, app.timestamp(t_after))
                    assert conn.execute("SELECT 1 FROM vessels WHERE mmsi=?", (target_mmsi,)).fetchone() is None
                    assert conn.execute("SELECT count(*) FROM observations WHERE mmsi=?", (target_mmsi,)).fetchone()[0] == 0

                    # 8. Re-add after delete via add_import
                    with conn:
                        readd = app.add_import(conn, {"rows": [rows[-1]], "crawl": False})
                    assert readd["saved"] == [{"mmsi": target_mmsi, "tracking": True}]
                    assert conn.execute("SELECT 1 FROM deleted_vessels WHERE mmsi=?", (target_mmsi,)).fetchone() is None
                    assert conn.execute("SELECT tracking FROM vessels WHERE mmsi=?", (target_mmsi,)).fetchone()[0] == 1
                finally:
                    app.VESSELS_TXT = orig_vessels_txt
                    conn.close()

                # GET /api/vessels includes the re-added vessel again (105 total)
                status, vessels_after = _http_json(f"{base}/api/vessels")
                assert status == 200 and len(vessels_after) == 105
                assert any(v["mmsi"] == target_mmsi for v in vessels_after)
            finally:
                srv.shutdown()
                thread.join()
        print("OK: unlimited tracking, delete + anti-resurrection, re-add, and UI headers verified")


def check_map_config_and_name_backfill():
    real_names = (
        "VNL RUBY",
        "P4 TH TRANG A37E3",
        "SANG 2 CAO 1 C22 C35",
        "TÀU KIỂM NGƯ 01",
        "DUNG CHIEN 68",
        "TAU 01",
        "VESSEL 123",
    )
    fake_names = (
        "",
        None,
        "574014414",
        "Tàu · 574014414",
        "Vessel",
        "Tàu 574014414",
    )
    for name in real_names:
        assert app.is_real_vessel_name(name, "574014414") is True, f"Expected real name: {name!r}"
    for name in fake_names:
        assert app.is_real_vessel_name(name, "574014414") is False, f"Expected non-real name: {name!r}"

    assert "MarineTraffic Chrome extension (profile chinh)" in app.CHROME_RUN_SOURCES
    assert "MarineTraffic Chrome extension (priority)" in app.CHROME_RUN_SOURCES

    with TemporaryDirectory(prefix="trade-tracking-map-name-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-only"

        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            port = srv.server_port
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                expected_has_token = bool(app.load_mapbox_token())
                conn_http = HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    conn_http.request("GET", "/api/map-config", headers={"Host": f"127.0.0.1:{port}"})
                    resp = conn_http.getresponse()
                    raw = resp.read()
                    hdrs = {k.lower(): v for k, v in resp.getheaders()}
                    assert resp.status == 200
                    assert hdrs.get("x-content-type-options") == "nosniff"
                    assert hdrs.get("cache-control") == "no-store"
                    body = json.loads(raw.decode("utf-8"))
                    assert isinstance(body.get("has_token"), bool)
                    assert body["has_token"] is expected_has_token

                    orig_mapbox = os.environ.get("MAPBOX_TOKEN")
                    try:
                        os.environ["MAPBOX_TOKEN"] = "test-mapbox-placeholder"
                        conn_http.request("GET", "/api/map-config", headers={"Host": f"127.0.0.1:{port}"})
                        resp_tok = conn_http.getresponse()
                        body_tok = json.loads(resp_tok.read().decode("utf-8"))
                        assert resp_tok.status == 200
                        assert body_tok.get("has_token") is True
                    finally:
                        if orig_mapbox is None:
                            os.environ.pop("MAPBOX_TOKEN", None)
                        else:
                            os.environ["MAPBOX_TOKEN"] = orig_mapbox

                    conn_http.request("GET", "/api/map-config", headers={"Host": "evil.example"})
                    resp_bad = conn_http.getresponse()
                    resp_bad.read()
                    assert resp_bad.status == 403
                finally:
                    conn_http.close()
            finally:
                srv.shutdown()
                thread.join()

        conn = app.connect()
        try:
            with conn:
                # upsert_vessel: keep existing real name on empty/None/MMSI/placeholder
                app.upsert_vessel(conn, {"mmsi": "574014414", "name": "VNL RUBY", "tracking": True})
                for bad in fake_names:
                    app.upsert_vessel(conn, {"mmsi": "574014414", "name": bad, "tracking": True})
                    row = conn.execute("SELECT name FROM vessels WHERE mmsi=?", ("574014414",)).fetchone()
                    assert row["name"] == "VNL RUBY", f"Overwrote real name with {bad!r}"

                # upsert_vessel: fill missing name when incoming is real
                app.upsert_vessel(conn, {"mmsi": "574014415", "name": None, "tracking": True})
                app.upsert_vessel(conn, {"mmsi": "574014415", "name": "DUNG CHIEN 68", "tracking": True})
                assert conn.execute("SELECT name FROM vessels WHERE mmsi=?", ("574014415",)).fetchone()["name"] == "DUNG CHIEN 68"

                # save_run: backfill missing "" / None with real name, keep existing real name
                app.upsert_vessel(conn, {"mmsi": "574014421", "name": "", "tracking": True})
                app.upsert_vessel(conn, {"mmsi": "574014422", "name": None, "tracking": True})

                t1 = "2026-12-20T02:00:00+00:00"
                app.save_run(conn, {
                    "run_id": "run-backfill-1",
                    "collected_at": t1,
                    "vessels": [
                        {"mmsi": "574014421", "name": "TAU 01", "status": "ok",
                         "lat": 10.1, "lon": 106.1, "position_read_at": t1},
                        {"mmsi": "574014422", "name": "TÀU KIỂM NGƯ 01", "status": "ok",
                         "lat": 10.2, "lon": 106.2, "position_read_at": t1},
                    ],
                }, "run-backfill-1", t1, app.timestamp(t1))
                assert conn.execute("SELECT name FROM vessels WHERE mmsi=?", ("574014421",)).fetchone()["name"] == "TAU 01"
                assert conn.execute("SELECT name FROM vessels WHERE mmsi=?", ("574014422",)).fetchone()["name"] == "TÀU KIỂM NGƯ 01"

                for idx, incoming in enumerate(("OTHER REAL NAME", "", None, "Vessel", "574014421"), start=2):
                    tx = f"2026-12-20T02:0{idx}:00+00:00"
                    run_id = f"run-backfill-{idx}"
                    app.save_run(conn, {
                        "run_id": run_id,
                        "collected_at": tx,
                        "vessels": [{
                            "mmsi": "574014421", "name": incoming, "status": "ok",
                            "lat": 10.3, "lon": 106.3, "position_read_at": tx,
                        }],
                    }, run_id, tx, app.timestamp(tx))
                    assert conn.execute("SELECT name FROM vessels WHERE mmsi=?", ("574014421",)).fetchone()["name"] == "TAU 01", (
                        f"save_run overwrote existing real name with {incoming!r}"
                    )
        finally:
            conn.close()
    print("OK: map-config, name validation/backfill, and CHROME_RUN_SOURCES verified")


if __name__ == "__main__":
    main()
