"""Cloud-ready REST API HTTP server for the Blind Massage Shop System."""

from __future__ import annotations

import json
import os
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from api import db, models


def dispatch_request(
    method: str,
    raw_path: str,
    body: dict[str, Any] | None = None,
    db_path: str | None = None,
    api_key: str | None = None,
    provided_key: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Pure request dispatcher shared by the HTTP handler and in-process tests."""
    parsed = urlparse(raw_path)
    path = parsed.path.rstrip("/") or "/"
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

    if api_key and path not in ("/", "/api/health") and provided_key != api_key:
        return 401, {"ok": False, "error": "未授权：缺少或错误的 X-API-Key"}

    conn = db.get_connection(db_path)
    try:
        data, status = _route(method, path, query, body or {}, conn)
        return status, {"ok": True, "data": data}
    except models.APIError as exc:
        return exc.status_code, {"ok": False, "error": exc.message}
    except Exception as exc:  # pragma: no cover
        return 500, {"ok": False, "error": f"服务器内部错误: {exc}"}
    finally:
        conn.close()


def _route(
    method: str,
    path: str,
    query: dict[str, str],
    body: dict[str, Any],
    conn: Any,
) -> tuple[Any, int]:
    # Root & Health
    if method == "GET" and path in ("/", "/api/health"):
        return (
            {
                "service": "盲人按摩店统一云端 API",
                "status": "running",
                "version": "1.0.0",
                "endpoints": [
                    "GET /api/services",
                    "GET /api/therapists",
                    "GET /api/rooms",
                    "GET/POST /api/appointments",
                    "GET/POST /api/orders",
                    "GET /api/therapists/{id}/dashboard",
                    "GET/POST /api/ledger",
                    "GET /api/reports/daily",
                ],
            },
            200,
        )

    # Services
    if path == "/api/services":
        if method == "GET":
            return models.list_services(conn), 200
        if method == "POST":
            return models.create_service(conn, body), 201

    # Rooms
    if path == "/api/rooms" and method == "GET":
        return models.list_rooms(conn), 200
    m = re.fullmatch(r"/api/rooms/(\d+)", path)
    if m and method == "PATCH":
        return models.update_room_status(conn, int(m.group(1)), str(body.get("status", ""))), 200

    # Therapists
    if path == "/api/therapists":
        if method == "GET":
            return models.list_therapists(conn), 200
        if method == "POST":
            return models.create_therapist(conn, body), 201
    m = re.fullmatch(r"/api/therapists/(\d+)/status", path)
    if m and method == "PATCH":
        return models.update_therapist_status(conn, int(m.group(1)), str(body.get("status", ""))), 200
    m = re.fullmatch(r"/api/therapists/(\d+)/dashboard", path)
    if m and method == "GET":
        return models.get_therapist_dashboard(conn, int(m.group(1)), query.get("date")), 200

    # Appointments
    if path == "/api/appointments":
        if method == "GET":
            tid = int(query["therapist_id"]) if "therapist_id" in query else None
            return models.list_appointments(conn, query.get("status"), tid, query.get("date")), 200
        if method == "POST":
            return models.create_appointment(conn, body), 201
    m = re.fullmatch(r"/api/appointments/(\d+)/status", path)
    if m and method == "PATCH":
        return models.update_appointment_status(conn, int(m.group(1)), str(body.get("status", ""))), 200
    m = re.fullmatch(r"/api/appointments/(\d+)/checkin", path)
    if m and method == "POST":
        return models.checkin_appointment(conn, int(m.group(1)), body), 201

    # Orders
    if path == "/api/orders":
        if method == "GET":
            return models.list_orders(conn, query.get("status"), query.get("date")), 200
        if method == "POST":
            return models.create_order(conn, body), 201
    m = re.fullmatch(r"/api/orders/(\d+)/clock-out", path)
    if m and method == "POST":
        return models.clock_out_order(conn, int(m.group(1)), body), 200
    m = re.fullmatch(r"/api/orders/(\d+)/pay", path)
    if m and method == "POST":
        return models.pay_order(conn, int(m.group(1)), body), 200

    # Ledger & Reports
    if path == "/api/ledger":
        if method == "GET":
            return models.list_ledger(conn, query.get("date"), query.get("type")), 200
        if method == "POST":
            return models.create_ledger_entry(conn, body), 201
    if path == "/api/reports/daily" and method == "GET":
        return models.get_daily_report(conn, query.get("date")), 200

    raise models.APIError(f"接口不存在: {method} {path}", 404)


class ShopAPIHandler(BaseHTTPRequestHandler):
    server_version = "BlindMassageAPI/1.0"

    @property
    def db_path(self) -> str:
        return getattr(self.server, "db_path", db.DEFAULT_DB_PATH)

    @property
    def api_key(self) -> str | None:
        return getattr(self.server, "api_key", os.environ.get("API_KEY"))

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if getattr(self.server, "quiet", False):
            return
        super().log_message(format, *args)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise models.APIError("请求体必须为合法的 JSON 格式", 400)
        if not isinstance(data, dict):
            raise models.APIError("请求体 JSON 顶层必须为对象", 400)
        return data

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch("PATCH")

    def _dispatch(self, method: str) -> None:
        try:
            body = self._read_json_body() if method in ("POST", "PATCH") else {}
        except models.APIError as exc:
            self._send_json({"ok": False, "error": exc.message}, exc.status_code)
            return

        status, payload = dispatch_request(
            method=method,
            raw_path=self.path,
            body=body,
            db_path=self.db_path,
            api_key=self.api_key,
            provided_key=self.headers.get("X-API-Key"),
        )
        self._send_json(payload, status)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str | None = None,
    api_key: str | None = None,
    quiet: bool = False,
) -> ThreadingHTTPServer:
    resolved_db = db_path or db.DEFAULT_DB_PATH
    db.init_db(resolved_db, seed=True)
    server = ThreadingHTTPServer((host, port), ShopAPIHandler)
    server.db_path = resolved_db  # type: ignore[attr-defined]
    server.api_key = api_key  # type: ignore[attr-defined]
    server.quiet = quiet  # type: ignore[attr-defined]
    return server


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    db_path = os.environ.get("DB_PATH", db.DEFAULT_DB_PATH)
    api_key = os.environ.get("API_KEY")
    server = create_server(host=host, port=port, db_path=db_path, api_key=api_key)
    print(f"盲人按摩店云端 API 已启动: http://{host}:{port} (DB: {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
