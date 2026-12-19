#!/usr/bin/env python3
"""
MVP server local theo doi tau - chi dung thu vien chuan Python 3.10+.

Khong can pip install gi ca: http.server + sqlite3 co san trong Python.

Cach dung:
    python app.py serve              # mo server http://127.0.0.1:8765
    python app.py ingest             # nap moi file JSON trong data/inbox/
    python app.py ingest <file.json> # nap mot file cu the
    python app.py init               # tao database + nap danh sach tau

Luon du lieu (phuong an chinh):
    Muse cron moi gio -> doc MarineTraffic -> ghi JSON vao repo GitHub private
    -> may local pull ve data/inbox/ -> python app.py ingest -> SQLite -> web local

Dinh dang file run JSON: xem data/inbox/sample-run-2026-12-19-1536.json
Chong trung: observation khoa (mmsi, ais_received_at); nap lai cung file khong nhan doi.
Bao mat: server mac dinh chi nghe 127.0.0.1. POST /api/ingest: neu dat bien
moi truong INGEST_TOKEN thi phai gui header X-Ingest-Token trung khop; neu
chua dat token thi chi chap nhan ket noi tu 127.0.0.1/::1 (Chrome extension
local). GET /api/danh-sach tra danh sach tau tu data/danh-sach-tau.txt.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "vessels.db"
INBOX = BASE / "data" / "inbox"
VESSELS_FILE = BASE / "data" / "vessels.json"
VESSELS_TXT = BASE / "data" / "danh-sach-tau.txt"

SCHEMA = """
CREATE TABLE IF NOT EXISTS vessels (
    mmsi TEXT PRIMARY KEY,
    name TEXT, flag TEXT, vessel_type TEXT,
    length_m REAL, width_m REAL,
    shipid TEXT, note TEXT,
    tracking INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT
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
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def upsert_vessel(conn: sqlite3.Connection, v: dict) -> None:
    conn.execute(
        """
        INSERT INTO vessels (mmsi, name, flag, vessel_type, length_m, width_m,
                             shipid, note, tracking, updated_at)
        VALUES (:mmsi, :name, :flag, :vessel_type, :length_m, :width_m,
                :shipid, :note, :tracking, :updated_at)
        ON CONFLICT(mmsi) DO UPDATE SET
            name = COALESCE(excluded.name, vessels.name),
            flag = COALESCE(excluded.flag, vessels.flag),
            vessel_type = COALESCE(excluded.vessel_type, vessels.vessel_type),
            length_m = COALESCE(excluded.length_m, vessels.length_m),
            width_m = COALESCE(excluded.width_m, vessels.width_m),
            shipid = COALESCE(excluded.shipid, vessels.shipid),
            note = COALESCE(excluded.note, vessels.note),
            updated_at = excluded.updated_at
        """,
        {
            "mmsi": str(v["mmsi"]),
            "name": v.get("name"),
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


def parse_vessels_txt(path: Path = VESSELS_TXT) -> list[dict]:
    """Doc danh sach tau tu file txt, moi dong: MMSI | Ten tau | shipid (tuy chon).

    Chap nhan ca dau phay/tab lam dau phan cach. Dong # la ghi chu.
    Chi can MMSI o cot dau; ten va shipid co the bo trong.
    """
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
    vessels = parse_vessels_txt()
    seen = {v["mmsi"] for v in vessels}
    if VESSELS_FILE.exists():
        data = json.loads(VESSELS_FILE.read_text(encoding="utf-8"))
        extra = data.get("vessels", data) if isinstance(data, dict) else data
        for v in extra:
            if str(v.get("mmsi")) not in seen:
                vessels.append(v)
            else:
                # Giu thong tin chi tiet (co, kich thuoc...) tu JSON cho tau trung
                upsert_vessel(conn, v)
    for v in vessels:
        upsert_vessel(conn, v)
    conn.commit()
    return len(vessels)


def ingest_payload(conn: sqlite3.Connection, payload: dict) -> dict:
    """Nap mot run JSON vao database. Tra ve thong ke."""
    run_id = str(payload.get("run_id") or payload.get("collected_at") or now_iso())
    collected_at = payload.get("collected_at") or now_iso()
    vessels = payload.get("vessels", [])
    ok = err = inserted = duplicates = 0

    conn.execute(
        "INSERT OR REPLACE INTO raw_payloads (run_id, payload_json) VALUES (?, ?)",
        (run_id, json.dumps(payload, ensure_ascii=False)),
    )
    for v in vessels:
        if not v.get("mmsi"):
            err += 1
            continue
        upsert_vessel(conn, v)
        status = v.get("status", "ok")
        ais_at = v.get("ais_received_at") or collected_at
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
            WHERE observations.status != 'ok' AND excluded.status = 'ok'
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
        else:
            err += 1

    conn.execute(
        """
        INSERT INTO collection_runs
            (run_id, collected_at, source, vessel_count, ok_count, error_count, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET
            collected_at = excluded.collected_at, source = excluded.source,
            vessel_count = excluded.vessel_count, ok_count = excluded.ok_count,
            error_count = excluded.error_count, ingested_at = excluded.ingested_at
        """,
        (run_id, collected_at, payload.get("source"), len(vessels), ok, err, now_iso()),
    )
    conn.commit()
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
            results.append(ingest_file(conn, path))
        except Exception as exc:
            results.append({"file": path.name, "error": str(exc)})
    return results


def latest_vessels(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT v.*, o.ais_received_at, o.collected_at, o.lat, o.lon,
               o.coordinate_source, o.speed_kn, o.course_deg, o.heading_deg,
               o.nav_status, o.draught_m, o.origin_port, o.atd,
               o.destination_port, o.eta, o.status, o.error
        FROM vessels v
        LEFT JOIN observations o ON o.id = (
            SELECT id FROM observations
            WHERE mmsi = v.mmsi AND status = 'ok' AND lat IS NOT NULL
            ORDER BY ais_received_at DESC, id DESC LIMIT 1
        )
        WHERE v.tracking = 1
        ORDER BY v.name, v.mmsi
        """
    ).fetchall()
    out = []
    now = datetime.now(timezone.utc)
    for r in rows:
        d = dict(r)
        age_hours = None
        if d.get("ais_received_at"):
            try:
                ais = datetime.fromisoformat(d["ais_received_at"])
                if ais.tzinfo is None:
                    ais = ais.replace(tzinfo=timezone.utc)
                age_hours = round((now - ais).total_seconds() / 3600, 2)
            except ValueError:
                pass
        d["ais_age_hours"] = age_hours
        out.append(d)
    return out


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
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        conn = connect()
        try:
            if path == "/":
                ui_file = BASE / "ui.html"
                body = (ui_file.read_bytes() if ui_file.exists()
                        else INDEX_HTML.encode("utf-8"))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/api/danh-sach":
                self.send_json({"vessels": parse_vessels_txt()})
            elif path == "/api/vessels":
                self.send_json(latest_vessels(conn))
            elif path == "/api/runs":
                rows = conn.execute(
                    "SELECT * FROM collection_runs ORDER BY collected_at DESC LIMIT 30"
                ).fetchall()
                self.send_json([dict(r) for r in rows])
            elif path == "/api/runs/latest":
                row = conn.execute(
                    "SELECT * FROM collection_runs ORDER BY collected_at DESC LIMIT 1"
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
                    self.send_json([dict(r) for r in rows])
                else:
                    vessel = [v for v in latest_vessels(conn) if v["mmsi"] == mmsi]
                    self.send_json(vessel[0] if vessel else {"error": "not found"},
                                   200 if vessel else 404)
            elif path == "/health":
                self.send_json({"status": "ok"})
            else:
                self.send_json({"error": "not found"}, 404)
        finally:
            conn.close()

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/api/them-tau":
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                self.send_json({"error": "bad json"}, 400)
                return
            mmsi = str(payload.get("mmsi", "")).strip()
            name = str(payload.get("name", "")).strip().replace("|", " ")
            if not (mmsi.isdigit() and len(mmsi) == 9):
                self.send_json({"error": "MMSI phai la 9 chu so"}, 400)
                return
            existing = VESSELS_TXT.read_text(encoding="utf-8") if VESSELS_TXT.exists() else ""
            if any(line.split("|")[0].strip() == mmsi
                   for line in existing.splitlines() if line.strip()
                   and not line.strip().startswith("#")):
                self.send_json({"error": "Tau da co trong danh sach"}, 409)
                return
            with VESSELS_TXT.open("a", encoding="utf-8") as fh:
                fh.write(f"{mmsi} | {name} |\n")
            conn = connect()
            try:
                load_vessel_list(conn)
            finally:
                conn.close()
            self.send_json({"ok": True, "mmsi": mmsi})
            return
        if path != "/api/ingest":
            self.send_json({"error": "not found"}, 404)
            return
        token = os.environ.get("INGEST_TOKEN")
        if token:
            if self.headers.get("X-Ingest-Token") != token:
                self.send_json({"error": "bad token"}, 403)
                return
        elif self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_json({"error": "ingest chi cho phep tu 127.0.0.1 khi chua dat INGEST_TOKEN"}, 403)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            self.send_json({"error": f"bad json: {exc}"}, 400)
            return
        conn = connect()
        try:
            self.send_json(ingest_payload(conn, payload))
        finally:
            conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="MVP server local theo doi tau")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("init", help="Tao database + nap danh sach tau")
    p_ingest = sub.add_parser("ingest", help="Nap JSON tu data/inbox/ hoac mot file")
    p_ingest.add_argument("file", nargs="?", default=None)
    p_serve = sub.add_parser("serve", help="Chay server local")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--watch-minutes", type=int, default=60,
                         help="Tu nap lai data/inbox/ moi N phut (0 = tat)")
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

    # Mac dinh: serve (tu nap inbox truoc khi mo server)
    conn = connect()
    try:
        for r in ingest_inbox(conn):
            print("ingest:", json.dumps(r, ensure_ascii=False))
    finally:
        conn.close()
    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8765)
    watch_minutes = getattr(args, "watch_minutes", 60)
    if watch_minutes and watch_minutes > 0:
        def _watch():
            while True:
                time.sleep(watch_minutes * 60)
                c = connect()
                try:
                    load_vessel_list(c)
                    for r in ingest_inbox(c):
                        print(now_iso(), "ingest:", json.dumps(r, ensure_ascii=False))
                except Exception as exc:
                    print(now_iso(), "ingest loi:", exc)
                finally:
                    c.close()
        threading.Thread(target=_watch, daemon=True).start()
        print(f"Tu nap lai data/inbox/ moi {watch_minutes} phut.")
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Server local: http://{host}:{port}  (Ctrl+C de dung)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDa dung server.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
