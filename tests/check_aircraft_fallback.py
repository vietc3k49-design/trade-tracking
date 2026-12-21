"""Standalone tests for /api/aircraft/missing and /api/aircraft/fallback."""

from datetime import datetime, timezone
from http.client import HTTPConnection
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERVER_PATH = ROOT / "preview-aircraft" / "server.py"


def load_server_module():
    spec = importlib.util.spec_from_file_location("preview_aircraft_server_test", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def iso_utc(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class AircraftFallbackTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_server_module()
        self.tmpdir = TemporaryDirectory(prefix="aircraft-fallback-")
        self.state_file = Path(self.tmpdir.name) / "positions.local.json"
        self.orig_state_file = self.mod.STATE_FILE
        self.mod.STATE_FILE = self.state_file

        now = time.time()
        self.now = now
        self.live_icao = "888224"          # VN-A200 (live, airborne)
        self.stale_icao = "888225"         # VN-A201 (stale, airborne, older)
        self.unknown_icao = "88820e"       # VN-A279 (unknown, never seen)
        self.stale_recent_icao = "88808f"  # VN-A329 (stale, airborne, more recent)
        self.grounded_icao = "888093"      # VN-A332 (stale, on ground)

        initial_state = {
            self.live_icao: {
                "lat": 21.0285,
                "lon": 105.8542,
                "position_at": now - 5,
                "position_source": "adsb.fi",
                "position_kind": "live",
                "seen_at": now - 5,
                "ground": False,
                "altitude_ft": 32000,
                "speed_kt": 440,
                "track": 120,
                "true_heading": None,
                "flight": "VJC200",
                "trail": [[105.8542, 21.0285, now - 5]],
            },
            self.stale_icao: {
                "lat": 16.0544,
                "lon": 108.2022,
                "position_at": now - 3600,
                "position_source": "adsb.fi",
                "position_kind": "live",
                "seen_at": now - 3600,
                "ground": False,
                "altitude_ft": 28000,
                "speed_kt": 410,
                "track": 90,
                "true_heading": None,
                "flight": "VJC201",
                "trail": [[108.2022, 16.0544, now - 3600]],
            },
            self.stale_recent_icao: {
                "lat": 12.2388,
                "lon": 109.1967,
                "position_at": now - 1500,
                "position_source": "adsb.fi",
                "position_kind": "live",
                "seen_at": now - 1500,
                "ground": False,
                "altitude_ft": 31000,
                "speed_kt": 430,
                "track": 185,
                "true_heading": None,
                "flight": "HVN329",
                "trail": [[109.1967, 12.2388, now - 1500]],
            },
            self.grounded_icao: {
                "lat": 10.8188,
                "lon": 106.6519,
                "position_at": now - 1200,
                "position_source": "adsb.fi",
                "position_kind": "live",
                "seen_at": now - 1200,
                "ground": True,
                "altitude_ft": 0,
                "speed_kt": 0,
                "track": None,
                "true_heading": 180,
                "flight": "HVN332",
                "trail": [[106.6519, 10.8188, now - 1200]],
            },
        }
        self.state_file.write_text(json.dumps(initial_state), encoding="utf-8")

        # AircraftFeed loads state_file without starting any background polling thread.
        self.feed = self.mod.AircraftFeed(self.state_file)
        self.feed.publish("ok", "mock feed", now + 30)

        self.server = self.mod.DemoServer(0, self.feed)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.mod.STATE_FILE = self.orig_state_file
        self.tmpdir.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            req_headers = {"Host": f"127.0.0.1:{self.port}"}
            if headers:
                req_headers.update(headers)
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, raw
        finally:
            conn.close()

    def request_json(self, method, path, payload=None, headers=None):
        body = None
        req_headers = dict(headers or {})
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        status, raw = self.request(method, path, body=body, headers=req_headers)
        return status, json.loads(raw.decode("utf-8"))

    def test_get_missing_returns_only_stale_airborne_sorted_desc(self):
        self.assertEqual(self.mod.ADSB_FI_INTERVAL, 15)
        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        self.assertEqual(snap.get("interval_seconds"), 15)
        self.assertEqual(
            snap.get("pipeline"),
            {
                "primary": {"source": "adsb.fi", "interval_seconds": 15},
                "fallback": {"source": "Flightradar24", "interval_seconds": 30},
                "landing": {"source": "adsb.lol", "mode": "once_on_landing"},
            },
        )

        status, data = self.request_json("GET", "/api/aircraft/missing")
        self.assertEqual(status, 200)
        self.assertIn("generated_at", data)
        self.assertEqual(data.get("fresh_seconds"), self.mod.FRESH_POSITION_AGE)
        self.assertIsInstance(data.get("aircraft"), list)

        items = data["aircraft"]
        self.assertTrue(all(item.get("reason") == "airborne_missing" for item in items))
        self.assertFalse(any(item.get("reason") == "landed_check" for item in items))

        all_icaos = [str(item.get("icao_hex", "")).lower() for item in items]
        self.assertNotIn(self.live_icao, all_icaos)
        self.assertNotIn(self.grounded_icao, all_icaos)
        self.assertNotIn(self.unknown_icao, all_icaos)
        self.assertEqual(all_icaos, [self.stale_recent_icao, self.stale_icao])

        last_seen_values = [item.get("last_seen_at") for item in items]
        self.assertTrue(all(v is not None for v in last_seen_values))
        self.assertEqual(last_seen_values, sorted(last_seen_values, reverse=True))

    def test_post_fallback_accepts_valid_ok_entry_and_persists(self):
        collected_ts = time.time()
        payload = {
            "collected_at": iso_utc(collected_ts),
            "source": "flightradar24-extension",
            "aircraft": [
                {
                    "registration": "VN-A201",
                    "callsign": "VJC201",
                    "icao_hex": self.stale_icao.upper(),
                    "lat": 15.8801,
                    "lon": 108.3380,
                    "altitude_ft": 34000,
                    "ground_speed_kt": 455,
                    "track_deg": 175,
                    "status": "ok",
                    "error": None,
                }
            ],
        }
        status, _ = self.request_json("POST", "/api/aircraft/fallback", payload)
        self.assertEqual(status, 200)

        # Snapshot reflects live Flightradar24 update
        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        updated = by_icao[self.stale_icao]
        self.assertEqual(updated["position_source"], "Flightradar24")
        self.assertEqual(updated["position_kind"], "live")
        self.assertEqual(updated["status"], "live")
        self.assertAlmostEqual(updated["lat"], 15.8801, places=4)
        self.assertAlmostEqual(updated["lon"], 108.3380, places=4)

        # Removed from /api/aircraft/missing
        status, missing = self.request_json("GET", "/api/aircraft/missing")
        self.assertEqual(status, 200)
        missing_icaos = {str(item.get("icao_hex", "")).lower() for item in missing["aircraft"]}
        self.assertNotIn(self.stale_icao, missing_icaos)

        # Persisted to temp STATE_FILE
        persisted = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertIn(self.stale_icao, persisted)
        self.assertEqual(persisted[self.stale_icao]["position_source"], "Flightradar24")
        self.assertEqual(persisted[self.stale_icao]["position_kind"], "live")

    def test_stale_fallback_does_not_overwrite_newer_adsb_fi_position(self):
        older_ts = self.now - 120
        payload = {
            "collected_at": iso_utc(older_ts),
            "source": "flightradar24-extension",
            "aircraft": [
                {
                    "registration": "VN-A200",
                    "callsign": "VJC200",
                    "icao_hex": self.live_icao.upper(),
                    "lat": 10.8231,
                    "lon": 106.6297,
                    "altitude_ft": 25000,
                    "ground_speed_kt": 390,
                    "track_deg": 45,
                    "status": "ok",
                    "error": None,
                },
                {
                    "registration": "VN-A329",
                    "callsign": "HVN329",
                    "icao_hex": self.stale_recent_icao.upper(),
                    "lat": 11.5000,
                    "lon": 108.5000,
                    "altitude_ft": 29000,
                    "ground_speed_kt": 410,
                    "track_deg": 180,
                    "status": "ok",
                    "error": None,
                },
            ],
        }
        # Second item uses a timestamp older than stale_recent_icao (now - 1500)
        stale_older_payload = {
            "collected_at": iso_utc(self.now - 2400),
            "source": "flightradar24-extension",
            "aircraft": [payload["aircraft"][1]],
        }
        status, _ = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": payload["collected_at"],
                "source": payload["source"],
                "aircraft": [payload["aircraft"][0]],
            },
        )
        self.assertEqual(status, 200)

        status, older_res = self.request_json("POST", "/api/aircraft/fallback", stale_older_payload)
        self.assertEqual(status, 200)
        self.assertEqual(older_res["accepted"], 0)
        self.assertEqual(older_res["ignored"], 1)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        current = by_icao[self.live_icao]
        self.assertEqual(current["position_source"], "adsb.fi")
        self.assertAlmostEqual(current["lat"], 21.0285, places=4)
        self.assertAlmostEqual(current["lon"], 105.8542, places=4)

        stale_current = by_icao[self.stale_recent_icao]
        self.assertEqual(stale_current["position_source"], "adsb.fi")
        self.assertAlmostEqual(stale_current["lat"], 12.2388, places=4)
        self.assertAlmostEqual(stale_current["lon"], 109.1967, places=4)
        reasons = snap["live_sources"]["Flightradar24"].get("last_ignored_reasons", [])
        self.assertTrue(any("older-ts" in r for r in reasons), reasons)

    def test_error_unmatched_and_out_of_range_entries_are_ignored(self):
        collected_ts = time.time()
        payload = {
            "collected_at": iso_utc(collected_ts),
            "source": "flightradar24-extension",
            "aircraft": [
                {
                    "registration": "VN-A279",
                    "callsign": "SPA279",
                    "icao_hex": self.unknown_icao.upper(),
                    "lat": None,
                    "lon": None,
                    "altitude_ft": None,
                    "ground_speed_kt": None,
                    "track_deg": None,
                    "status": "error",
                    "error": "khong doc duoc toa do",
                },
                {
                    "registration": "ZZ-9999",
                    "callsign": "UNK999",
                    "icao_hex": "ABCDEF",
                    "lat": 15.0,
                    "lon": 108.0,
                    "altitude_ft": 30000,
                    "ground_speed_kt": 420,
                    "track_deg": 90,
                    "status": "ok",
                    "error": None,
                },
                {
                    "registration": "VN-A286",
                    "callsign": "SPA286",
                    "icao_hex": "888220",
                    "lat": 95.5,
                    "lon": 210.0,
                    "altitude_ft": 30000,
                    "ground_speed_kt": 420,
                    "track_deg": 90,
                    "status": "ok",
                    "error": None,
                },
            ],
        }
        status, _ = self.request_json("POST", "/api/aircraft/fallback", payload)
        self.assertEqual(status, 200)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        self.assertEqual(by_icao[self.unknown_icao]["status"], "unknown")
        self.assertEqual(by_icao["888220"]["status"], "unknown")
        self.assertNotIn("abcdef", by_icao)

    def test_invalid_json_returns_400_and_non_loopback_host_returns_403(self):
        status, _ = self.request(
            "POST",
            "/api/aircraft/fallback",
            body=b"{invalid json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)

        status, _ = self.request(
            "GET",
            "/api/aircraft/missing",
            headers={"Host": f"evil.example.com:{self.port}"},
        )
        self.assertEqual(status, 403)

        status, _ = self.request(
            "POST",
            "/api/aircraft/fallback",
            body=b"{}",
            headers={
                "Host": f"evil.example.com:{self.port}",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(status, 403)

    def test_post_fallback_landed_updates_stale_and_preserves_live(self):
        collected_ts = time.time()
        payload = {
            "collected_at": iso_utc(collected_ts),
            "source": "flightradar24-extension",
            "aircraft": [
                {
                    "registration": "VN-A201",
                    "callsign": "VJC201",
                    "icao_hex": self.stale_icao.upper(),
                    "lat": None,
                    "lon": None,
                    "status": "landed",
                    "origin": "HAN",
                    "destination": "SGN",
                    "landed_at": "23:45",
                    "error": None,
                },
                {
                    "registration": "VN-A200",
                    "callsign": "VJC200",
                    "icao_hex": self.live_icao.upper(),
                    "lat": None,
                    "lon": None,
                    "status": "landed",
                    "origin": "HAN",
                    "destination": "SGN",
                    "landed_at": "23:45",
                    "error": None,
                },
            ],
        }
        status, _ = self.request_json("POST", "/api/aircraft/fallback", payload)
        self.assertEqual(status, 200)

        # Snapshot reflects landed metadata on stale aircraft while preserving coordinates and trail
        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}

        landed = by_icao[self.stale_icao]
        self.assertEqual(landed.get("flight_status"), "landed")
        self.assertEqual(landed.get("origin"), "HAN")
        self.assertEqual(landed.get("destination"), "SGN")
        self.assertEqual(landed.get("landed_at"), "23:45")
        self.assertIs(landed.get("ground"), True)
        self.assertAlmostEqual(landed["lat"], 16.0544, places=4)
        self.assertAlmostEqual(landed["lon"], 108.2022, places=4)
        self.assertEqual(landed["trail"], [[108.2022, 16.0544, self.now - 3600]])

        # Currently live ADS-B aircraft is NOT overwritten
        live = by_icao[self.live_icao]
        self.assertEqual(live["status"], "live")
        self.assertEqual(live["position_source"], "adsb.fi")
        self.assertIs(live.get("ground"), False)
        self.assertNotEqual(live.get("flight_status"), "landed")
        self.assertAlmostEqual(live["lat"], 21.0285, places=4)
        self.assertAlmostEqual(live["lon"], 105.8542, places=4)

        # Removed from /api/aircraft/missing
        status, missing = self.request_json("GET", "/api/aircraft/missing")
        self.assertEqual(status, 200)
        missing_icaos = {str(item.get("icao_hex", "")).lower() for item in missing["aircraft"]}
        self.assertNotIn(self.stale_icao, missing_icaos)

        # Persisted to temp STATE_FILE
        persisted = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertIn(self.stale_icao, persisted)
        saved_stale = persisted[self.stale_icao]
        self.assertEqual(saved_stale.get("flight_status"), "landed")
        self.assertEqual(saved_stale.get("origin"), "HAN")
        self.assertEqual(saved_stale.get("destination"), "SGN")
        self.assertEqual(saved_stale.get("landed_at"), "23:45")
        self.assertIs(saved_stale.get("ground"), True)
        self.assertAlmostEqual(saved_stale["lat"], 16.0544, places=4)
        self.assertAlmostEqual(saved_stale["lon"], 108.2022, places=4)
        self.assertEqual(saved_stale["trail"], [[108.2022, 16.0544, self.now - 3600]])

    def test_adsb_fi_live_never_overwritten_by_fr24(self):
        now = time.time()
        live_ground_icao = "8880a4"  # VN-A396 (live, on ground)
        self.feed.save(
            {
                live_ground_icao: {
                    "lat": 21.2187,
                    "lon": 105.8042,
                    "position_at": now - 4,
                    "position_source": "adsb.fi",
                    "position_kind": "live",
                    "seen_at": now - 4,
                    "ground": True,
                    "altitude_ft": 0,
                    "speed_kt": 0,
                    "track": None,
                    "true_heading": 280,
                    "flight": "HVN396",
                    "trail": [[105.8042, 21.2187, now - 4]],
                }
            }
        )
        self.feed.publish("ok", "mock feed", now + 30)

        cases = [
            (
                self.live_icao,
                21.0285,
                105.8542,
                {
                    "registration": "VN-A200",
                    "callsign": "VJC200",
                    "icao_hex": self.live_icao.upper(),
                    "lat": 10.8231,
                    "lon": 106.6297,
                    "altitude_ft": 33000,
                    "ground_speed_kt": 450,
                    "track_deg": 90,
                    "status": "ok",
                    "error": None,
                },
            ),
            (
                self.live_icao,
                21.0285,
                105.8542,
                {
                    "registration": "VN-A200",
                    "callsign": "VJC200",
                    "icao_hex": self.live_icao.upper(),
                    "lat": None,
                    "lon": None,
                    "status": "landed",
                    "origin": "HAN",
                    "destination": "SGN",
                    "landed_at": "23:50",
                    "error": None,
                },
            ),
            (
                live_ground_icao,
                21.2187,
                105.8042,
                {
                    "registration": "VN-A396",
                    "callsign": "HVN396",
                    "icao_hex": live_ground_icao.upper(),
                    "lat": 16.0544,
                    "lon": 108.2022,
                    "altitude_ft": 15000,
                    "ground_speed_kt": 320,
                    "track_deg": 180,
                    "status": "ok",
                    "error": None,
                },
            ),
            (
                live_ground_icao,
                21.2187,
                105.8042,
                {
                    "registration": "VN-A396",
                    "callsign": "HVN396",
                    "icao_hex": live_ground_icao.upper(),
                    "lat": None,
                    "lon": None,
                    "status": "landed",
                    "origin": "SGN",
                    "destination": "HAN",
                    "landed_at": "23:55",
                    "error": None,
                },
            ),
        ]

        for icao, orig_lat, orig_lon, entry in cases:
            payload = {
                "collected_at": iso_utc(time.time()),
                "source": "flightradar24-extension",
                "aircraft": [entry],
            }
            status, res = self.request_json("POST", "/api/aircraft/fallback", payload)
            self.assertEqual(status, 200)
            self.assertEqual(res["accepted"], 0)
            self.assertEqual(res["ignored"], 1)

            status, snap = self.request_json("GET", "/api/aircraft")
            self.assertEqual(status, 200)
            fr24_meta = snap["live_sources"]["Flightradar24"]
            reasons = fr24_meta.get("last_ignored_reasons", [])
            self.assertTrue(
                any("adsb-fi-live" in r for r in reasons),
                f"Expected adsb-fi-live in {reasons} for {icao} ({entry['status']})",
            )
            by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
            current = by_icao[icao]
            self.assertEqual(current["position_source"], "adsb.fi")
            self.assertAlmostEqual(current["lat"], orig_lat, places=4)
            self.assertAlmostEqual(current["lon"], orig_lon, places=4)
            self.assertNotEqual(current.get("flight_status"), "landed")

    def test_adsb_fi_overrides_slightly_newer_fr24_and_clears_landed(self):
        now = time.time()

        # Case 1: Aircraft has a Flightradar24 live position at now + 5
        fr24_future_ts = now + 5
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(fr24_future_ts),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC201",
                        "icao_hex": self.stale_icao.upper(),
                        "lat": 15.8801,
                        "lon": 108.3380,
                        "altitude_ft": 34000,
                        "ground_speed_kt": 455,
                        "track_deg": 175,
                        "status": "ok",
                        "error": None,
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)

        # Case 2: Aircraft has flight_status == "landed" from Flightradar24
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN329",
                        "icao_hex": self.stale_recent_icao.upper(),
                        "lat": None,
                        "lon": None,
                        "status": "landed",
                        "origin": "SGN",
                        "destination": "CXR",
                        "landed_at": "23:40",
                        "error": None,
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)

        # Now adsb.fi reports fresh live positions at `now` for both aircraft
        self.feed.save(
            {
                self.stale_icao: {
                    "lat": 15.9100,
                    "lon": 108.3600,
                    "position_at": now,
                    "position_source": "adsb.fi",
                    "position_kind": "live",
                    "seen_at": now,
                    "ground": False,
                    "altitude_ft": 35000,
                    "speed_kt": 460,
                    "track": 170,
                    "true_heading": None,
                    "flight": "VJC201",
                },
                self.stale_recent_icao: {
                    "lat": 12.5000,
                    "lon": 109.2500,
                    "position_at": now,
                    "position_source": "adsb.fi",
                    "position_kind": "live",
                    "seen_at": now,
                    "ground": False,
                    "altitude_ft": 12000,
                    "speed_kt": 310,
                    "track": 15,
                    "true_heading": None,
                    "flight": "HVN329",
                },
            }
        )
        self.feed.publish("ok", "mock feed", now + 30)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}

        overridden_fr24 = by_icao[self.stale_icao]
        self.assertEqual(overridden_fr24["position_source"], "adsb.fi")
        self.assertEqual(overridden_fr24["position_kind"], "live")
        self.assertAlmostEqual(overridden_fr24["lat"], 15.9100, places=4)
        self.assertAlmostEqual(overridden_fr24["lon"], 108.3600, places=4)
        self.assertIsNone(overridden_fr24.get("flight_status"))

        overridden_landed = by_icao[self.stale_recent_icao]
        self.assertEqual(overridden_landed["position_source"], "adsb.fi")
        self.assertEqual(overridden_landed["position_kind"], "live")
        self.assertIs(overridden_landed.get("ground"), False)
        self.assertAlmostEqual(overridden_landed["lat"], 12.5000, places=4)
        self.assertAlmostEqual(overridden_landed["lon"], 109.2500, places=4)
        self.assertIsNone(overridden_landed.get("flight_status"))
        self.assertIsNone(overridden_landed.get("landing_trace_fetched"))
        self.assertIsNone(overridden_landed.get("landing_source"))
        self.assertIsNone(overridden_landed.get("landing_airport"))

        persisted = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(persisted[self.stale_icao]["position_source"], "adsb.fi")
        self.assertIsNone(persisted[self.stale_icao].get("flight_status"))
        self.assertEqual(persisted[self.stale_recent_icao]["position_source"], "adsb.fi")
        self.assertIsNone(persisted[self.stale_recent_icao].get("flight_status"))
        self.assertIsNone(persisted[self.stale_recent_icao].get("landing_trace_fetched"))

    def test_stale_adsb_fi_does_not_overwrite_fresh_live_fr24(self):
        now = time.time()
        self.feed.save(
            {
                self.stale_icao: {
                    "lat": 15.8801,
                    "lon": 108.3380,
                    "position_at": now,
                    "position_source": "Flightradar24",
                    "position_kind": "live",
                    "seen_at": now,
                    "ground": False,
                    "altitude_ft": 34000,
                    "speed_kt": 455,
                    "track": 175,
                    "true_heading": None,
                    "flight": "VJC201",
                    "trail": [[108.3380, 15.8801, now]],
                }
            }
        )

        # A stale 45s-old adsb.fi entry must not overwrite the fresh live FR24 position
        self.feed.save(
            {
                self.stale_icao: {
                    "lat": 16.0544,
                    "lon": 108.2022,
                    "position_at": now - 45,
                    "position_source": "adsb.fi",
                    "position_kind": "live",
                    "seen_at": now - 45,
                    "ground": False,
                    "altitude_ft": 28000,
                    "speed_kt": 410,
                    "track": 90,
                    "true_heading": None,
                    "flight": "VJC201",
                    "trail": [[108.2022, 16.0544, now - 45]],
                }
            }
        )
        self.feed.publish("ok", "mock feed", now + 30)

        saved = self.feed.saved[self.stale_icao]
        self.assertEqual(saved["position_source"], "Flightradar24")
        self.assertEqual(saved["position_kind"], "live")
        self.assertAlmostEqual(saved["lat"], 15.8801, places=4)
        self.assertAlmostEqual(saved["lon"], 108.3380, places=4)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        self.assertEqual(by_icao[self.stale_icao]["position_source"], "Flightradar24")
        self.assertEqual(by_icao[self.stale_icao]["status"], "live")

    def test_landing_trace_fetched_once_from_adsb_lol_and_never_repeated_across_restart(self):
        now = time.time()
        target_icao = self.stale_icao  # 888225 VN-A201

        # FR24 reports aircraft landed at SGN (currently last seen near DAD)
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "HVN257",
                        "icao_hex": target_icao.upper(),
                        "lat": None,
                        "lon": None,
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                        "landed_at": "01:15",
                        "error": None,
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)
        self.assertIs(self.feed.saved[target_icao].get("landing_trace_fetched"), False)

        # Mock read_backup to return an HVN257-like adsb.lol trace ending at SGN Tan Son Nhat
        trace_base = now - 300
        mock_payload = {
            "icao": target_icao,
            "timestamp": trace_base,
            "trace": [
                [0, 10.9000, 106.7000, 1800, 150, 250, 0, None, {"flight": "HVN257 "}],
                [60, 10.8195, 106.6525, "ground", 12, 252, 0, None, {"flight": "HVN257 "}],
            ],
        }
        calls = []

        def fake_read_backup(url):
            calls.append(url)
            return mock_payload

        self.feed.read_backup = fake_read_backup

        # First fetch reads adsb.lol once and snaps to SGN
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith("/" + target_icao))

        saved = self.feed.saved[target_icao]
        self.assertEqual(saved["flight_status"], "landed")
        self.assertIs(saved["ground"], True)
        self.assertEqual(saved["speed_kt"], 0)
        self.assertEqual(saved["altitude_ft"], 0)
        self.assertIs(saved["landing_trace_fetched"], True)
        self.assertEqual(saved["position_source"], "adsb.lol")
        self.assertEqual(saved["position_kind"], "landing")
        self.assertEqual(saved["landing_source"], "adsb.lol")
        self.assertEqual(saved["landing_airport"], "SGN")
        self.assertEqual(saved["landing_place"], "Tân Sơn Nhất (SGN)")
        self.assertAlmostEqual(saved["lat"], 10.8195, places=4)
        self.assertAlmostEqual(saved["lon"], 106.6525, places=4)
        self.assertAlmostEqual(saved["landed_at_epoch"], trace_base + 60, places=2)
        self.assertGreaterEqual(len(saved["trail"]), 3)

        # Second call does 0 read_backup calls
        self.assertFalse(self.feed.fetch_landing_trace_once(target_icao))
        self.assertFalse(self.feed.fetch_landing_trace_once())
        self.assertEqual(len(calls), 1)

        # Restarted AircraftFeed preserves landing state and does 0 read_backup calls
        restarted = self.mod.AircraftFeed(self.state_file)
        restarted_calls = []
        restarted.read_backup = lambda url: restarted_calls.append(url) or mock_payload
        self.assertEqual(restarted.saved[target_icao]["position_kind"], "landing")
        self.assertIs(restarted.saved[target_icao]["landing_trace_fetched"], True)
        self.assertFalse(restarted.fetch_landing_trace_once(target_icao))
        self.assertFalse(restarted.fetch_landing_trace_once())
        self.assertEqual(len(restarted_calls), 0)

    def test_takeoff_resets_landed_and_allows_next_landing_trace_fetch(self):
        now = time.time()
        target_icao = self.stale_icao

        # First landing + adsb.lol fetch
        self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now - 200),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC201",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "destination": "SGN",
                    }
                ],
            },
        )
        calls = []
        self.feed.read_backup = lambda url: calls.append(url) or {
            "icao": target_icao,
            "timestamp": now - 250,
            "trace": [[20, 10.8188, 106.6519, "ground", 5, 180, 0, None, {"flight": "VJC201"}]],
        }
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertEqual(len(calls), 1)
        self.assertIs(self.feed.saved[target_icao]["landing_trace_fetched"], True)

        # Aircraft takes off and reports live on adsb.fi
        self.feed.save(
            {
                target_icao: {
                    "lat": 11.2000,
                    "lon": 106.9000,
                    "position_at": now - 10,
                    "position_source": "adsb.fi",
                    "position_kind": "live",
                    "seen_at": now - 10,
                    "ground": False,
                    "altitude_ft": 18000,
                    "speed_kt": 360,
                    "track": 25,
                    "true_heading": None,
                    "flight": "VJC202",
                }
            }
        )
        self.assertIsNone(self.feed.saved[target_icao].get("flight_status"))
        self.assertIsNone(self.feed.saved[target_icao].get("landing_trace_fetched"))

        # Make the live position stale so FR24 can report the next landing at HAN
        self.feed.saved[target_icao]["position_at"] = now - 1500
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC202",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "SGN",
                        "destination": "HAN",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)
        self.assertIs(self.feed.saved[target_icao]["landing_trace_fetched"], False)

        # Next landing triggers a fresh single fetch from adsb.lol
        self.feed.read_backup = lambda url: calls.append(url) or {
            "icao": target_icao,
            "timestamp": now - 60,
            "trace": [[30, 21.2212, 105.8072, "ground", 4, 290, 0, None, {"flight": "VJC202"}]],
        }
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.feed.saved[target_icao]["landing_airport"], "HAN")
        self.assertEqual(self.feed.saved[target_icao]["landing_place"], "Nội Bài (HAN)")
        self.assertIs(self.feed.saved[target_icao]["landing_trace_fetched"], True)
        self.assertFalse(self.feed.fetch_landing_trace_once(target_icao))

    def test_adsb_fi_ground_timeout_marks_landed_and_fetches_once(self):
        now = time.time()
        # grounded_icao (888093) is on ground at SGN with position_at = now - 1200 (>= 60s)
        with self.feed.lock:
            changed = self.feed._mark_grounded_landings_locked(now)
            if changed:
                self.feed._save_locked({})
        self.assertEqual(changed, 1)

        grounded = self.feed.saved[self.grounded_icao]
        self.assertEqual(grounded["flight_status"], "landed")
        self.assertIs(grounded["ground"], True)
        self.assertEqual(grounded["altitude_ft"], 0)
        self.assertEqual(grounded["speed_kt"], 0)
        self.assertEqual(grounded["landing_source"], "adsb.fi")
        self.assertIs(grounded["landing_trace_fetched"], False)
        self.assertEqual(grounded["landing_airport"], "SGN")
        self.assertEqual(grounded["landing_place"], "Tân Sơn Nhất (SGN)")
        self.assertEqual(grounded["destination"], "SGN")

        calls = []
        self.feed.read_backup = lambda url: calls.append(url) or None
        self.assertTrue(self.feed.fetch_landing_trace_once(self.grounded_icao))
        self.assertEqual(len(calls), 1)
        self.assertIs(self.feed.saved[self.grounded_icao]["landing_trace_fetched"], True)
        self.assertFalse(self.feed.fetch_landing_trace_once(self.grounded_icao))

    def test_airport_fallback_when_adsb_lol_404_and_far_from_destination(self):
        now = time.time()
        target_icao = self.stale_icao
        # Last known position is near DAD (16.0544, 108.2022), far from destination SGN
        orig_trail = list(self.feed.saved[target_icao]["trail"])

        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC201",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                        "landed_at": "01:30",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)

        # Put last known position out over the sea (not within 30km of any airport)
        self.feed.saved[target_icao]["lat"] = 14.0000
        self.feed.saved[target_icao]["lon"] = 110.5000

        calls = []
        self.feed.read_backup = lambda url: calls.append(url) or None
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertEqual(len(calls), 1)

        saved = self.feed.saved[target_icao]
        self.assertEqual(saved["position_kind"], "airport")
        self.assertEqual(saved["position_source"], "Sân bay SGN")
        self.assertEqual(saved["landing_airport"], "SGN")
        self.assertEqual(saved["landing_place"], "Tân Sơn Nhất (SGN)")
        self.assertAlmostEqual(saved["lat"], 10.8188, places=4)
        self.assertAlmostEqual(saved["lon"], 106.6519, places=4)
        self.assertIsNone(saved["track"])
        self.assertIsNone(saved["true_heading"])
        self.assertIs(saved["landing_trace_fetched"], True)
        # Trail must NOT be polluted with synthetic airport coordinate
        self.assertEqual(saved["trail"], orig_trail)

    def test_adsb_lol_429_does_not_mark_fetched_permanently(self):
        now = time.time()
        target_icao = self.stale_icao

        self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC201",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "destination": "SGN",
                    }
                ],
            },
        )

        def fake_rate_limited(url):
            with self.feed.lock:
                self.feed.backup_retry_at = time.time() + 120
                self.feed.save_needed = True
            return None

        self.feed.read_backup = fake_rate_limited
        self.assertFalse(self.feed.fetch_landing_trace_once(target_icao))
        # Must NOT be marked fetched when 429 occurred
        self.assertIs(self.feed.saved[target_icao].get("landing_trace_fetched"), False)
        self.assertGreater(self.feed.backup_retry_at, time.time())

        # Once retry window passes, it fetches once cleanly
        self.feed.backup_retry_at = 0
        self.feed.read_backup = lambda url: {
            "icao": target_icao,
            "timestamp": now - 60,
            "trace": [[20, 10.8188, 106.6519, "ground", 0, 180, 0, None, {"flight": "VJC201"}]],
        }
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertIs(self.feed.saved[target_icao].get("landing_trace_fetched"), True)

    def test_recent_cruise_aircraft_rejects_stale_fr24_landed(self):
        now = time.time()
        target_icao = self.stale_recent_icao  # VN-A329
        self.feed.saved[target_icao]["position_at"] = now - 60
        self.feed.saved[target_icao]["altitude_ft"] = 32000
        self.feed.saved[target_icao]["speed_kt"] = 440
        self.feed.saved[target_icao]["ground"] = False
        self.feed.saved[target_icao]["flight"] = "HVN329"

        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN329",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                        "landed_at": "01:10",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 0)
        self.assertEqual(res["ignored"], 1)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        reasons = snap["live_sources"]["Flightradar24"].get("last_ignored_reasons", [])
        self.assertTrue(any("recent-cruise" in r for r in reasons), reasons)

        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        self.assertNotEqual(by_icao[target_icao].get("flight_status"), "landed")
        self.assertIs(by_icao[target_icao].get("ground"), False)

        status, missing = self.request_json("GET", "/api/aircraft/missing")
        self.assertEqual(status, 200)
        missing_icaos = {str(item.get("icao_hex", "")).lower() for item in missing["aircraft"]}
        self.assertIn(target_icao, missing_icaos)

    def test_callsign_mismatch_rejects_stale_fr24_landed(self):
        now = time.time()
        target_icao = self.stale_recent_icao  # VN-A329
        self.feed.saved[target_icao]["position_at"] = now - 1500
        self.feed.saved[target_icao]["altitude_ft"] = 28000
        self.feed.saved[target_icao]["ground"] = False
        self.feed.saved[target_icao]["flight"] = "VJC1925"

        # Mismatched flight number (VJC1925 vs VJ123) -> rejected with callsign-mismatch
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "VJ123",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 0)
        self.assertEqual(res["ignored"], 1)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        reasons = snap["live_sources"]["Flightradar24"].get("last_ignored_reasons", [])
        self.assertTrue(any("callsign-mismatch" in r for r in reasons), reasons)
        self.assertNotEqual(self.feed.saved[target_icao].get("flight_status"), "landed")

        # Matching ICAO/IATA alias (HVN257 vs VN257) -> accepted
        self.feed.saved[target_icao]["flight"] = "HVN257"
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "VN257",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)
        self.assertEqual(self.feed.saved[target_icao].get("flight_status"), "landed")

    def test_no_trace_prefers_fr24_destination_over_stale_departure_airport(self):
        now = time.time()
        target_icao = self.stale_icao
        # Last known coord is right near HAN (Noi Bai)
        self.feed.saved[target_icao]["lat"] = 21.2200
        self.feed.saved[target_icao]["lon"] = 105.8060
        orig_trail = [[105.8060, 21.2200, now - 3600]]
        self.feed.saved[target_icao]["trail"] = list(orig_trail)

        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A201",
                        "callsign": "VJC201",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                        "landed_at": "01:40",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)

        # adsb.lol returns None (no trace)
        calls = []
        self.feed.read_backup = lambda url: calls.append(url) or None
        self.assertTrue(self.feed.fetch_landing_trace_once(target_icao))
        self.assertEqual(len(calls), 1)

        saved = self.feed.saved[target_icao]
        self.assertEqual(saved["landing_airport"], "SGN")
        self.assertEqual(saved["landing_place"], "Tân Sơn Nhất (SGN)")
        self.assertEqual(saved["position_kind"], "airport")
        self.assertEqual(saved["position_source"], "Sân bay SGN")
        self.assertAlmostEqual(saved["lat"], 10.8188, places=4)
        self.assertAlmostEqual(saved["lon"], 106.6519, places=4)
        self.assertIsNone(saved["track"])
        self.assertIsNone(saved["true_heading"])
        self.assertEqual(saved["trail"], orig_trail)

    def test_cruise_aircraft_rejects_landed_within_20_min(self):
        now = time.time()
        target_icao = self.stale_recent_icao  # VN-A329
        self.feed.saved[target_icao]["position_at"] = now - 600
        self.feed.saved[target_icao]["altitude_ft"] = 35975
        self.feed.saved[target_icao]["speed_kt"] = 450
        self.feed.saved[target_icao]["ground"] = False
        self.feed.saved[target_icao]["flight"] = "HVN329"

        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN329",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "origin": "HAN",
                        "destination": "SGN",
                        "landed_at": "01:20",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 0)
        self.assertEqual(res["ignored"], 1)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        reasons = snap["live_sources"]["Flightradar24"].get("last_ignored_reasons", [])
        self.assertTrue(any("recent-cruise" in r for r in reasons), reasons)

        by_icao = {item["icao"].lower(): item for item in snap["aircraft"]}
        self.assertNotEqual(by_icao[target_icao].get("flight_status"), "landed")
        self.assertIs(by_icao[target_icao].get("ground"), False)

        status, missing = self.request_json("GET", "/api/aircraft/missing")
        self.assertEqual(status, 200)
        missing_icaos = {str(item.get("icao_hex", "")).lower() for item in missing["aircraft"]}
        self.assertIn(target_icao, missing_icaos)

    def test_unverified_empty_landed_rejected_within_60_min(self):
        now = time.time()
        target_icao = self.stale_recent_icao  # VN-A329
        self.feed.saved[target_icao]["position_at"] = now - 1500
        self.feed.saved[target_icao]["altitude_ft"] = 35000
        self.feed.saved[target_icao]["speed_kt"] = 450
        self.feed.saved[target_icao]["ground"] = False
        self.feed.saved[target_icao]["flight"] = "HVN257"

        # Empty landed payload (no destination, no hist_callsign) -> rejected
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN257",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "destination": None,
                        "hist_callsign": None,
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 0)
        self.assertEqual(res["ignored"], 1)

        status, snap = self.request_json("GET", "/api/aircraft")
        self.assertEqual(status, 200)
        reasons = snap["live_sources"]["Flightradar24"].get("last_ignored_reasons", [])
        self.assertTrue(any("unverified-cruise-landed" in r for r in reasons), reasons)
        self.assertNotEqual(self.feed.saved[target_icao].get("flight_status"), "landed")

        # Same 25-min aircraft with destination='SGN' -> accepted
        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN257",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "destination": "SGN",
                        "hist_callsign": None,
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)
        self.assertEqual(self.feed.saved[target_icao].get("flight_status"), "landed")

        # Reset to 25-min airborne cruise state and test matching hist_callsign='VN257' without destination -> accepted
        self.feed.saved[target_icao]["flight_status"] = None
        self.feed.saved[target_icao]["ground"] = False
        self.feed.saved[target_icao]["altitude_ft"] = 35000
        self.feed.saved[target_icao]["speed_kt"] = 450
        self.feed.saved[target_icao]["position_at"] = now - 1500
        self.feed.saved[target_icao]["flight"] = "HVN257"
        self.feed.saved[target_icao].pop("destination", None)

        status, res = self.request_json(
            "POST",
            "/api/aircraft/fallback",
            {
                "collected_at": iso_utc(now),
                "source": "flightradar24-extension",
                "aircraft": [
                    {
                        "registration": "VN-A329",
                        "callsign": "HVN257",
                        "icao_hex": target_icao.upper(),
                        "status": "landed",
                        "destination": None,
                        "hist_callsign": "VN257",
                    }
                ],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["accepted"], 1)
        self.assertEqual(self.feed.saved[target_icao].get("flight_status"), "landed")


if __name__ == "__main__":
    unittest.main()
