"""Standard-library HTTP server for :class:`ApiApp`.

    python -m hamvasileh.cli serve --db hamvasileh.db --port 8000 --seed
"""
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from typing import Optional, Tuple, Type

from .app import ApiApp

log = logging.getLogger("hamvasileh.api")
MAX_BODY_BYTES = 1_000_000

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type",
}


def make_handler(api: ApiApp) -> Type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "Hamvasileh/0.3"

        def _dispatch(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                self.send_error(413, "Payload too large")
                return
            body = self.rfile.read(length) if length else b""
            response = api.handle(self.command, self.path, dict(self.headers.items()), body)
            payload = response.payload()
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(payload)))
            for key, value in {**CORS_HEADERS, **response.headers}.items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        do_GET = do_POST = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _dispatch

        def log_message(self, fmt: str, *args) -> None:  # route to logging, not stderr
            log.info("%s - %s", self.address_string(), fmt % args)

    return Handler


def create_server(api: ApiApp, host: str = "127.0.0.1", port: int = 8000,
                  threaded: bool = True) -> HTTPServer:
    cls = ThreadingHTTPServer if threaded else HTTPServer
    return cls((host, port), make_handler(api))


def serve(api: ApiApp, host: str = "127.0.0.1", port: int = 8000) -> None:
    server = create_server(api, host, port)
    address: Tuple[str, int] = server.server_address[:2]  # type: ignore[assignment]
    print(f"هم‌وسیله API روی http://{address[0]}:{address[1]}/api/health آماده است.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def run(platform, host: str = "127.0.0.1", port: int = 8000,
        api: Optional[ApiApp] = None) -> None:
    serve(api or ApiApp(platform), host, port)
