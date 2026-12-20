#!/usr/bin/env python3
"""
Runner chay lien tuc tren may local cho he thong theo doi tau.

Hai che do:
1. cron-github (mac dinh, mien phi): Chrome gui JSON truc tiep den server local.
   Muse co the kich hoat Chrome bang trigger trong repo GitHub private.
   Runner phuc vu web, git pull va nap cac tep du phong tu data/inbox.
2. useapi (tuy chon, tra phi ben thu ba): runner tu goi Muse qua useapi.net
   moi gio, yeu cau Muse chia subagent doc MarineTraffic theo lo tau, nhan
   JSON ve, nap database. Can bien moi truong USEAPI_TOKEN.

Cach dung:
    python runner.py                 # chay lien tuc theo config.json
    python runner.py --once          # chay mot chu ky roi thoat
    python runner.py --once --dry-run  # in prompt se gui Muse, khong goi API
    python runner.py --mode useapi --once
"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import app as vessel_app
from muse_api_client import ask_muse, extract_run_json

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"


def load_config() -> dict:
    cfg = {
        "mode": "cron-github",
        "interval_minutes": 60,
        "batch_size": 5,
        "host": "127.0.0.1",
        "port": 8770,
        "git_pull": True,
    }
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    return cfg


def build_prompt(vessels: list[dict], collected_at: str) -> str:
    lines = []
    for v in vessels:
        shipid = v.get("shipid") or "chua biet, hay tim theo MMSI"
        lines.append(f"- {v.get('name') or '?'} | MMSI {v['mmsi']} | shipid {shipid}")
    vessel_block = "\n".join(lines)
    return f"""Ban la Muse dieu phoi thu thap du lieu tau. Hay chia subagent song song, moi subagent phu trach mot tau (toi da {len(vessels)} tau trong lo nay), mo MarineTraffic phien mien phi khong dang nhap, doc thong tin tung tau theo dung cac buoc:
1. Mo thang trang chi tiet theo shipid neu biet; xac nhan ten tau va MMSI khop.
2. Doc bang thong tin: thoi gian AIS gan nhat, toc do, course/heading, trang thai, draught, cang khoi hanh/den, ETA, loai tau, co, kich thuoc.
3. Toa do: phong ban do zoom 17-18, tro chuot dung tam bieu tuong tau, doc hop toa do goc duoi ben phai, lam tron 4 chu so thap phan. Khong dung centerx/centery lam toa do. Truong Lat/Long bi khoa thi ghi ro, khong dang nhap, khong mua goi, khong ne chong bot. Bi Cloudflare chan thi ghi status error.
4. Khong ngoai suy vi tri hien tai tu toc do/huong cu. Truong trong de null, khong doan.

Danh sach tau:
{vessel_block}

Tra loi DUY NHAT mot object JSON dung dinh dang sau, khong giai thich them:
{{"run_id": "{collected_at}", "collected_at": "{collected_at}", "source": "MarineTraffic via Muse API", "vessels": [{{"mmsi": "...", "name": "...", "shipid": "...", "flag": "...", "vessel_type": "...", "length_m": 0, "width_m": 0, "status": "ok", "ais_received_at": "ISO8601+07:00", "lat": 0.0, "lon": 0.0, "coordinate_source": "map coordinate box (approx, ±30-50 m)", "speed_kn": 0.0, "course_deg": 0, "heading_deg": null, "nav_status": "...", "draught_m": null, "origin_port": "...", "atd": null, "destination_port": null, "eta": null}}]}}
Tau loi thi status "error" va them khoa "error" mo ta ngan gon."""


def cycle_cron_github(cfg: dict) -> None:
    if cfg.get("git_pull") and (BASE / ".git").exists():
        print("git pull...")
        subprocess.run(["git", "pull", "--ff-only"], cwd=BASE, check=False)
    conn = vessel_app.connect()
    try:
        vessel_app.load_vessel_list(conn)
        for r in vessel_app.ingest_inbox(conn):
            print("ingest:", json.dumps(r, ensure_ascii=False))
    finally:
        conn.close()


def cycle_useapi(cfg: dict, dry_run: bool = False) -> None:
    vessels = vessel_app.parse_vessels_txt()
    if not vessels:
        print("danh-sach-tau.txt trong, khong co tau nao de crawl.")
        return
    collected_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    batch_size = int(cfg.get("batch_size", 5))
    all_results = []
    for i in range(0, len(vessels), batch_size):
        batch = vessels[i:i + batch_size]
        prompt = build_prompt(batch, collected_at)
        print(f"Lo {i // batch_size + 1}: {len(batch)} tau, prompt {len(prompt)} ky tu")
        if dry_run:
            print(prompt)
            print("-" * 60)
            continue
        text = ask_muse(prompt)
        run = extract_run_json(text)
        all_results.extend(run.get("vessels", []))
    if dry_run:
        return
    payload = {
        "run_id": collected_at,
        "collected_at": collected_at,
        "source": "MarineTraffic via Muse API (useapi.net)",
        "vessels": all_results,
    }
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    out = vessel_app.INBOX / f"run-{stamp}.json"
    vessel_app.INBOX.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Da ghi {out.name} voi {len(all_results)} tau")
    conn = vessel_app.connect()
    try:
        vessel_app.load_vessel_list(conn)
        print("ingest:", json.dumps(vessel_app.ingest_file(conn, out), ensure_ascii=False))
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Runner lien tuc he thong theo doi tau")
    ap.add_argument("--mode", choices=["cron-github", "useapi"], default=None)
    ap.add_argument("--once", action="store_true", help="Chay mot chu ky roi thoat")
    ap.add_argument("--dry-run", action="store_true",
                    help="Chi in prompt se gui Muse, khong goi API")
    ap.add_argument("--no-serve", action="store_true", help="Khong mo web local")
    args = ap.parse_args()

    cfg = load_config()
    if args.mode:
        cfg["mode"] = args.mode
    interval = int(cfg.get("interval_minutes", 60)) * 60

    def cycle():
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        print(f"\n[{stamp}] Chu ky mode={cfg['mode']}")
        try:
            if cfg["mode"] == "useapi":
                cycle_useapi(cfg, dry_run=args.dry_run)
            else:
                cycle_cron_github(cfg)
        except Exception as exc:
            print("LOI chu ky:", exc)

    if args.once or args.dry_run:
        cycle()
        return 0

    if not args.no_serve:
        server = ThreadingHTTPServer((cfg["host"], int(cfg["port"])), vessel_app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"Web local: http://{cfg['host']}:{cfg['port']}")

    print(f"Runner lien tuc, chu ky {cfg.get('interval_minutes', 60)} phut. Ctrl+C de dung.")
    try:
        while True:
            cycle()
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nDa dung runner.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
