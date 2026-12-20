#!/usr/bin/env python3
"""Read-only Mapbox GL preview server (stdlib Python 3.11, loopback only)."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

PREVIEW_DIR = Path(__file__).resolve().parent
REPO_DIR = PREVIEW_DIR.parent
ENV_PATH = REPO_DIR / ".env"
DB_PATH = REPO_DIR / "data" / "vessels.db"
LIVE_API_URL = "http://127.0.0.1:8770/api/vessels?all=1&view=ui"
LIVE_TIMEOUT_SECONDS = 3.0
DEFAULT_PORT = 8771
LOOPBACK_ADDRS = ("127.0.0.1", "::1")


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1].strip()
    return value


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ""
    if val[0] in ("'", '"'):
        quote = val[0]
        end = val.find(quote, 1)
        if end != -1:
            return val[1:end].strip()
        return val[1:].strip()
    if "#" in val:
        val = val.split("#", 1)[0]
    return val.strip()


def load_mapbox_token() -> str:
    env_val = _strip_quotes(os.environ.get("MAPBOX_TOKEN", ""))
    if env_val:
        return env_val
    if not ENV_PATH.is_file():
        return ""
    try:
        text = ENV_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.strip() != "MAPBOX_TOKEN":
            continue
        return _parse_env_value(val)
    return ""


def _fetch_live_vessels() -> list[dict]:
    req = Request(LIVE_API_URL, headers={"Accept": "application/json"}, method="GET")
    with urlopen(req, timeout=LIVE_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise RuntimeError("live_api_status")
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError("live_api_format")
    return payload


def _fetch_sqlite_ro_vessels() -> list[dict]:
    repo_str = str(REPO_DIR)
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)
    import app as main_app  # type: ignore[import-not-found]

    db_uri = f"{DB_PATH.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(db_uri, uri=True, timeout=3.0)) as conn:
        conn.row_factory = sqlite3.Row
        vessels = main_app.latest_vessels(conn, include_untracked=True)
    fields = main_app.UI_VESSEL_FIELDS
    return [{k: v.get(k) for k in fields} for v in vessels]


def load_vessels_readonly() -> tuple[list[dict], str]:
    try:
        return _fetch_live_vessels(), "live_8770"
    except Exception:
        return _fetch_sqlite_ro_vessels(), "sqlite_ro"


class PreviewHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port: int) -> None:
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        super().__init__(("127.0.0.1", port), PreviewRequestHandler)


class PreviewRequestHandler(BaseHTTPRequestHandler):
    server: PreviewHTTPServer

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")

    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self._send_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body)

    def _send_file(self, filename: str, content_type: str) -> None:
        target = PREVIEW_DIR / filename
        if not target.is_file():
            self._send_json(404, {"error": "not_found"})
            return
        try:
            body = target.read_bytes()
        except OSError:
            self._send_json(500, {"error": "internal_error"})
            return
        self._send_bytes(200, content_type, body)

    def _check_access(self) -> bool:
        client_ip = self.client_address[0] if self.client_address else ""
        host = (self.headers.get("Host") or "").strip().lower()
        if client_ip not in LOOPBACK_ADDRS or host not in self.server.allowed_hosts:
            self._send_json(403, {"error": "forbidden"})
            return False
        return True

    def _method_not_allowed(self) -> None:
        if not self._check_access():
            return
        self._send_json(405, {"error": "method_not_allowed"})

    def do_GET(self) -> None:
        if not self._check_access():
            return
        path = urlparse(self.path).path
        if path == "/":
            self._send_file("index.html", "text/html; charset=utf-8")
        elif path == "/preview.js":
            self._send_file("preview.js", "application/javascript; charset=utf-8")
        elif path == "/favicon.ico":
            self.send_response(204)
            self._send_security_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path == "/health":
            self._send_json(200, {"status": "ok", "mode": "preview-mapbox"})
        elif path == "/api/config":
            token = load_mapbox_token()
            self._send_json(200, {"mapbox_token": token, "has_token": bool(token)})
        elif path == "/api/vessels":
            try:
                vessels, origin = load_vessels_readonly()
            except Exception:
                self._send_json(500, {"error": "vessels_unavailable"})
                return
            self._send_json(
                200,
                {"vessels": vessels, "origin": origin, "count": len(vessels)},
            )
        else:
            self._send_json(404, {"error": "not_found"})

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_HEAD = _method_not_allowed
    do_OPTIONS = _method_not_allowed


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Mapbox GL preview server")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="TCP port (default: 8771)")
    args = parser.parse_args()

    token_status = "OK" if load_mapbox_token() else "THIEU"
    server = PreviewHTTPServer(args.port)
    print(
        f"Mapbox GL Preview: http://127.0.0.1:{args.port} "
        f"(read-only, khong dung cong 8770) | Token: {token_status}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
