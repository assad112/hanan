import json
import os
import posixpath
import shutil
import urllib.parse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ORDERS_FILE = DATA_DIR / "orders.json"
DEFAULT_PAGE = "portfolio-premium.html"


def ensure_data_file():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not ORDERS_FILE.exists():
        ORDERS_FILE.write_text("[]", encoding="utf-8")


def load_orders():
    ensure_data_file()
    try:
        with ORDERS_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_orders(orders):
    ensure_data_file()
    with NamedTemporaryFile("w", delete=False, dir=DATA_DIR, encoding="utf-8") as tmp:
        json.dump(orders, tmp, ensure_ascii=False, indent=2)
        tmp_path = Path(tmp.name)
    tmp_path.replace(ORDERS_FILE)


class StudioHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def send_json(self, data, status=HTTPStatus.OK):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_json_error(self, message, status=HTTPStatus.BAD_REQUEST):
        self.send_json({"error": message}, status=status)

    def parse_json_body(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length) if content_length > 0 else b"{}"
        try:
            return json.loads(raw_body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return None

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/orders":
            orders = load_orders()
            self.send_json(orders)
            return

        super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/orders":
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        payload = self.parse_json_body()
        if payload is None:
            self.send_json_error("بيانات الطلب غير صالحة", HTTPStatus.BAD_REQUEST)
            return

        name = str(payload.get("name", "")).strip()
        email = str(payload.get("email", "")).strip()
        service = str(payload.get("service", "other")).strip() or "other"
        message = str(payload.get("message", "")).strip()

        if not name or not email or not message:
            self.send_json_error("الاسم والبريد والرسالة مطلوبة", HTTPStatus.BAD_REQUEST)
            return

        orders = load_orders()
        order = {
            "id": int(time() * 1000),
            "name": name,
            "email": email,
            "service": service,
            "message": message,
            "status": "new",
            "createdAt": payload.get("createdAt") or datetime.now(timezone.utc).isoformat()
        }
        orders.insert(0, order)
        save_orders(orders)
        self.send_json(order, status=HTTPStatus.CREATED)

    def do_PATCH(self):
        parsed = urllib.parse.urlparse(self.path)
        if not parsed.path.startswith("/api/orders/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        order_id = parsed.path.rsplit("/", 1)[-1]
        payload = self.parse_json_body()
        if payload is None:
            self.send_json_error("بيانات التحديث غير صالحة", HTTPStatus.BAD_REQUEST)
            return

        status = str(payload.get("status", "")).strip()
        if status not in {"new", "reviewed"}:
            self.send_json_error("حالة الطلب غير صالحة", HTTPStatus.BAD_REQUEST)
            return

        orders = load_orders()
        updated = None
        for order in orders:
            if str(order.get("id")) == order_id:
                order["status"] = status
                updated = order
                break

        if updated is None:
            self.send_json_error("الطلب غير موجود", HTTPStatus.NOT_FOUND)
            return

        save_orders(orders)
        self.send_json(updated)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        if not parsed.path.startswith("/api/orders/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        order_id = parsed.path.rsplit("/", 1)[-1]
        orders = load_orders()
        remaining = [order for order in orders if str(order.get("id")) != order_id]

        if len(remaining) == len(orders):
            self.send_json_error("الطلب غير موجود", HTTPStatus.NOT_FOUND)
            return

        save_orders(remaining)
        self.send_response(HTTPStatus.NO_CONTENT)
        self.end_headers()

    def translate_path(self, path):
        parsed = urllib.parse.urlparse(path)
        cleaned = posixpath.normpath(urllib.parse.unquote(parsed.path))
        parts = [part for part in cleaned.split("/") if part and part not in {".", ".."}]
        resolved = BASE_DIR
        for part in parts:
            resolved = resolved / part
        return str(resolved)

    def send_head(self):
        parsed = urllib.parse.urlparse(self.path)
        request_path = parsed.path

        if request_path == "/":
            self.path = f"/{DEFAULT_PAGE}"
        elif request_path and not Path(self.translate_path(request_path)).exists():
            self.path = f"/{DEFAULT_PAGE}"

        return super().send_head()

    def copyfile(self, source, outputfile):
        shutil.copyfileobj(source, outputfile)


def run():
    ensure_data_file()
    port = int(os.environ.get("PORT", "80"))
    server = ThreadingHTTPServer(("0.0.0.0", port), StudioHandler)
    print(f"Creative Studio server running on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
