"""Exercise the MVP over loopback with a temporary SQLite database."""
from datetime import datetime, timedelta, timezone
from contextlib import closing, redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import io
import json
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


def check(base):
    def call(path, payload=None):
        headers = {"Content-Type": "application/json", "X-Ingest-Token": "test-mvp"}
        data = json.dumps(payload).encode() if payload is not None else None
        with urlopen(Request(base + path, data, headers), timeout=5) as r:
            return json.load(r)

    progress_path = "/api/jobs/progress"
    with redirect_stdout(io.StringIO()) as console:
        for done, ok, errors in [(0, 0, 0), (20, 19, 1)]:
            assert call(progress_path, {"total": 100, "done": done, "ok": ok, "errors": errors}) == {"ok": True}
        try:
            call(progress_path, {"total": 100, "done": 20, "ok": 20, "errors": 1})
        except HTTPError as error:
            assert error.code == 400
        else:
            raise AssertionError("Invalid progress was accepted")
    assert "Da xu ly 20/100 tau | OK 19 | Loi 1" in console.getvalue()
    assert len(console.getvalue().splitlines()) == 2

    first, second, *_ = call("/api/danh-sach")["vessels"]
    assert len(call("/api/danh-sach")["vessels"]) == 100
    data = {"csv": 'mmsi,name,shipid\n001234567,"TAU, MOI",12345\n001234567,SAME,12345\n123,SAI,\n',
            "rows": [{"name": "TAU DANG TIM"}]}
    preview = call("/api/import/preview", data)["rows"]
    assert [row["status"] for row in preview] == ["lookup", "ready", "duplicate", "invalid"]
    result = call("/api/import", {**data, "crawl": True})
    assert result["saved"] == [{"mmsi": "001234567", "tracking": False}]
    assert len(result["jobs"]) == 2
    lookup, = call("/api/jobs/claim", {})["jobs"]
    assert lookup["kind"] == "lookup"
    assert not call("/api/jobs/claim", {})["jobs"]
    call("/api/jobs/finish", {"id": lookup["id"], "candidates": [
        {"mmsi": "001234568", "name": "TAU DANG TIM", "shipid": "23456"},
    ]})
    claimed, = call("/api/jobs/claim", {})["jobs"]
    assert claimed["vessel"]["mmsi"] == "001234567"

    call("/api/tracking", {"mmsi": first["mmsi"], "tracking": False})
    call("/api/tracking", {"mmsi": "001234567", "tracking": True})
    assert len(call("/api/danh-sach")["vessels"]) == 100
    queued = call("/api/jobs/position", {"mmsis": [first["mmsi"]]})
    assert call("/api/jobs/position", {"mmsis": [first["mmsi"]]}) == queued

    stamp = datetime.now(timezone.utc)
    t1 = (stamp - timedelta(minutes=20)).isoformat()
    t2 = (stamp + timedelta(seconds=1)).isoformat()

    def position(vessel, lat, read):
        return {**vessel, "status": "ok", "lat": lat, "lon": 106,
                "position_read_at": read, "ais_age_seconds_at_read": 360}

    old = {"run_id": "mvp-one", "collected_at": t1, "vessels": [position(first, 17, t1), position(second, 18, t1)]}
    call("/api/ingest", old)
    assert next(job for job in call("/api/jobs") if job["id"] == queued["jobs"][0])["status"] == "queued"
    call("/api/ingest", {"run_id": "mvp-two", "collected_at": t2, "vessels": [
        position(first, 17.5, t2), {**second, "status": "error", "error": "timeout"},
    ]})
    call("/api/ingest", old)
    a = call(f"/api/vessels/{first['mmsi']}")
    b = call(f"/api/vessels/{second['mmsi']}")
    assert a["lat"] == 17.5 and a["position_read_at"] == t2
    assert b["lat"] == 18 and b["position_read_at"] == t1
    assert abs((stamp.timestamp() * 1000 - b["ais_position_epoch_ms"]) - 26 * 60000) < 1
    history = call(f"/api/vessels/{first['mmsi']}/history")
    assert [row["lat"] for row in history if row["status"] == "ok"] == [17.5]
    assert next(job for job in call("/api/jobs") if job["id"] == queued["jobs"][0])["status"] == "done"
    call("/api/ingest", {"run_id": "mvp-imported-position", "collected_at": t2,
                        "vessels": [position(claimed["vessel"], 18, t2)]})

    pair = {"name": "NGO QUYEN", "mmsi": "574000111"}
    queued_pair = call("/api/jobs/lookup", pair)
    from_import = call("/api/import", {"rows": [{"name": "VIFISH 24", "mmsi": "574952599"}]})
    assert call("/api/jobs/lookup", pair) == queued_pair
    ngo, = call("/api/jobs/claim", {})["jobs"]
    assert (ngo["target"], ngo["mmsi"]) == ("NGO QUYEN", "574000111")
    call("/api/jobs/finish", {"id": ngo["id"], "candidates": [
        {"name": "OC GAO", "mmsi": "574000111", "shipid": "10591474"},
        {"name": "NGO QUYEN", "mmsi": "000000001", "shipid": "897143"},
    ]})
    vifish, = call("/api/jobs/claim", {})["jobs"]
    assert (vifish["id"], vifish["target"], vifish["mmsi"]) == (from_import["jobs"][0], "VIFISH 24", "574952599")
    call("/api/jobs/finish", {"id": vifish["id"], "candidates": [
        {"name": "Vifish  24", "mmsi": "574952599", "shipid": "12345"},
    ]})
    jobs = {job["id"]: job for job in call("/api/jobs")}
    assert jobs[ngo["id"]]["status"] == "error" and jobs[ngo["id"]]["result"] == []
    assert jobs[vifish["id"]]["result"] == [{"name": "Vifish  24", "mmsi": "574952599", "shipid": "12345"}]
    assert call("/api/vessels/574000111")["shipid"] == "897143"
    assert call("/api/vessels/574952599")["shipid"] is None
    with urlopen(base + "/dashboard.js", timeout=5) as response:
        assert 'server-status' in response.read().decode()
    print("OK: CSV, tracking, paired lookup, dedup queue, retention, AIS 6 + 20 minutes")


def check_schedule_and_recovery(base, root):
    app.DB_PATH = root / "scheduled.db"
    app.INBOX = root / "inbox"
    downloads = root / "Downloads"
    downloads.mkdir()

    def call(path, payload=None):
        headers = {"Content-Type": "application/json", "X-Ingest-Token": "test-mvp"}
        data = json.dumps(payload).encode() if payload is not None else None
        with urlopen(Request(base + path, data, headers), timeout=5) as response:
            return json.load(response)

    first, second, *_ = call("/api/danh-sach")["vessels"]
    with closing(app.connect()) as conn, conn:
        old_job = app.queue_job(conn, "scheduled", "all")
    with closing(app.connect()) as conn:
        app.restart_crawl_schedule(conn)
    initial, = call("/api/jobs/claim", {"scheduled": True})["jobs"]
    assert initial["id"] != old_job and len(initial["vessels"]) == 100
    assert not call("/api/jobs/claim", {"scheduled": True})["jobs"]
    interrupted = {"id": initial["id"], "claimed_at": initial["claimed_at"]}
    stale = {**interrupted, "claimed_at": initial["claimed_at"] - 1}
    assert not call("/api/jobs/claim", {"scheduled": True, "interrupted": stale})["jobs"]
    with patch.object(app.time, "time", return_value=initial["claimed_at"]):
        resumed, = call("/api/jobs/claim", {"scheduled": True, "interrupted": interrupted})["jobs"]
    assert resumed["id"] == initial["id"] and resumed["claimed_at"] != initial["claimed_at"]
    assert resumed["vessels"] == initial["vessels"]
    assert not call("/api/jobs/claim", {"scheduled": True, "interrupted": interrupted})["jobs"]
    call("/api/ingest", {"run_id": "interrupted-startup", "scheduled_job_id": initial["id"],
                        "scheduled_claimed_at": initial["claimed_at"], "vessels": []})
    assert next(row for row in call("/api/jobs") if row["id"] == resumed["id"])["status"] == "running"
    call("/api/ingest", {"run_id": "startup", "scheduled_job_id": resumed["id"],
                        "scheduled_claimed_at": resumed["claimed_at"], "vessels": []})

    class ScheduleClock:
        now = 100.0
        waits = []

        def wait(self, delay):
            self.waits.append(delay)
            pending = [job for job in call("/api/jobs") if job["status"] == "queued"]
            assert len(pending) == int(len(self.waits) > 1)
            self.now += delay
            return len(self.waits) == 3

    clock = ScheduleClock()
    with patch.object(app.time, "monotonic", lambda: clock.now):
        app.run_crawl_schedule(clock, clock.now)
    assert clock.waits == [900, 900, 900]
    assert not call("/api/jobs/claim", {})["jobs"]

    stamp = datetime.now(timezone.utc)
    t1, t2, t3 = [(stamp + timedelta(seconds=n)).isoformat() for n in (1, 2, 3)]

    def position(vessel, lat, read_at, age=360):
        return {**vessel, "status": "ok", "lat": lat, "lon": 106,
                "position_read_at": read_at, "ais_age_seconds_at_read": age}

    manual, = call("/api/jobs/position", {"mmsis": [first["mmsi"]]})["jobs"]
    claimed_manual, = call("/api/jobs/claim", {})["jobs"]
    assert claimed_manual["id"] == manual
    call("/api/ingest", {"run_id": "before-scheduled", "collected_at": t1, "vessels": [
        position(first, 17, t1), position(second, 18, t1),
    ]})

    job, = call("/api/jobs/claim", {"scheduled": True})["jobs"]
    assert job["id"] > initial["id"] and job["kind"] == "scheduled" and len(job["vessels"]) == 100
    assert {"574000111", "574952599"} <= {vessel["mmsi"] for vessel in job["vessels"]}
    assert not call("/api/jobs/claim", {"scheduled": True})["jobs"]
    run_id = "run-2026-12-20-001500-19"
    recovered = {"run_id": run_id, "source": app.CHROME_RUN_SOURCE, "collected_at": t2,
                 "scheduled_job_id": job["id"], "scheduled_claimed_at": job["claimed_at"], "vessels": [
        position(first, 19, t2), {**second, "status": "error", "error": "timeout"},
    ]}
    recovered_path = downloads / f"{run_id} (1).json"
    recovered_path.write_text(json.dumps(recovered), encoding="utf-8")
    partial = downloads / "run-2026-12-20-001501-19.json"
    partial.write_text('{"run_id":', encoding="utf-8")
    unfinished = downloads / f"{run_id}.json.crdownload"
    unfinished.write_text(json.dumps(recovered), encoding="utf-8")
    unrelated = downloads / "run-2026-12-20-001502-19.json"
    unrelated.write_text(json.dumps({**recovered, "source": "test", "run_id": unrelated.stem}), encoding="utf-8")
    legacy = downloads / "run-2026-12-19-2058.json"
    legacy.write_text(json.dumps({**recovered, "run_id": legacy.stem}), encoding="utf-8")
    app.collect_downloads(downloads)
    assert not recovered_path.exists() and (app.INBOX / f"{run_id}.json").exists()
    assert all(path.exists() for path in (partial, unfinished, unrelated, legacy))
    with closing(app.connect()) as conn:
        result, = app.ingest_inbox(conn)
        assert result["inserted"] == 2 and result["errors"] == 1
        assert not app.ingest_inbox(conn)
    jobs = {row["id"]: row for row in call("/api/jobs")}
    assert jobs[job["id"]]["status"] == "done" and jobs[job["id"]]["result"]["run_id"] == run_id
    assert call(f"/api/vessels/{second['mmsi']}")["lat"] == 18

    duplicate = call("/api/ingest", {**recovered, "collected_at": t3, "vessels": [position(first, 20, t3)]})
    assert duplicate["duplicate_run"] and duplicate["inserted"] == 0
    call("/api/ingest", {"run_id": "late", "collected_at": t3, "vessels": [
        position(first, 16, t1), position(second, 21, t2, 120),
    ]})
    a = call(f"/api/vessels/{first['mmsi']}")
    b = call(f"/api/vessels/{second['mmsi']}")
    assert (a["lat"], b["lat"]) == (19, 21) and a["position_read_at"] == b["position_read_at"] == t2
    assert a["ais_position_epoch_ms"] + 240_000 == b["ais_position_epoch_ms"]
    with closing(app.connect()) as conn:
        original = conn.execute("SELECT payload_json FROM raw_payloads WHERE run_id=?", (run_id,)).fetchone()
        assert json.loads(original["payload_json"]) == recovered
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    print("OK: immediate startup crawl, interrupted claims, cadence, manual jobs, Downloads recovery, duplicate and late runs")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ais-hub-mvp-") as tmp:
        app.DB_PATH = Path(tmp) / "test.db"
        os.environ["INGEST_TOKEN"] = "test-mvp"
        with ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                check(base)
                check_schedule_and_recovery(base, Path(tmp))
            finally:
                server.shutdown()
                thread.join()
