"""Tiny JSON API using only the standard library:  python main.py serve --port 8000"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

import config
from logging_config.logger import get_logger
from .routes import ROUTES


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        fn = ROUTES.get(path)
        try:
            if fn is None:
                body, code = {"handover_ref": config.HANDOVER_REF, "error": "not found",
                              "routes": sorted(ROUTES)}, 404
            else:
                body, code = fn(), 200
        except Exception as exc:                       # never leak a traceback to the client
            get_logger("errors").error("API error on %s: %s", path, exc)
            body, code = {"handover_ref": config.HANDOVER_REF, "error": "internal error"}, 500
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):                         # we log through our own logger
        pass


def serve(port=8000):
    print(f"NOC PULSE API on http://127.0.0.1:{port}  routes: {', '.join(sorted(ROUTES))}")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
