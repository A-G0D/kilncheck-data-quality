"""Loopback-only editor. No file paths or user code accepted."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
import sqlite3

from .engine import check, encode
from .records import LIMIT, infer, loads, require

ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/app.css": ("app.css", "text/css")}


class Editor(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def reply(self, status, content, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(content)

    def local(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local() or self.path not in ASSETS:
            return self.reply(404, b"{}")
        name, mime = ASSETS[self.path]
        self.reply(200, (Path(__file__).parent / name).read_bytes(), mime)

    def do_POST(self):
        if (not self.local() or self.path not in ("/infer", "/check")
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get_content_type() != "application/json"):
            return self.reply(403, b'{"error":"Use the local editor"}')
        try:
            size = int(self.headers.get("Content-Length", "0"))
            require(0 < size <= 6 * LIMIT, "invalid request size")
            body = loads(self.rfile.read(size).decode("utf8"))
            require(type(body) is dict and all(type(body.get(k)) is str for k in
                    ("data", "contract", "format", "delimiter")), "invalid request")
            data = body["data"].encode("utf8")
            require(len(data) <= LIMIT and len(body["contract"].encode("utf8")) <= LIMIT,
                    "Editor limit is 1 MiB per file. Use the CLI for larger inputs.")
            args = (body["format"], body["delimiter"])
            if self.path == "/infer":
                result = infer(BytesIO(data), *args)
            else:
                result = check(BytesIO(data), loads(body["contract"].removeprefix("\ufeff")),
                               *args, limit=100)
            self.reply(200, encode(result).encode())
        except ValueError as error:
            self.reply(400, encode({"error": str(error)}).encode())
        except (OSError, sqlite3.Error):
            self.reply(500, b'{"error":"Local I/O failed. Check temporary storage."}')


def serve(port):
    with HTTPServer(("127.0.0.1", port), Editor) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
