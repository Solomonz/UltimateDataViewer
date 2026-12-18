# SPDX-License-Identifier: GPL-3.0-or-later
"""A small web server for this computer: the viewer at /, the converted fighters (the output folder) at /data/."""
import http.server
import os
import posixpath
import urllib.parse

from .config import ROOT

VIEWER = os.path.join(ROOT, "viewer")


def handler(output):
    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                          ".json": "application/json", ".css": "text/css"}

        def translate_path(self, path):
            path = posixpath.normpath(urllib.parse.unquote(urllib.parse.urlsplit(path).path))
            root = VIEWER
            if path == "/data" or path.startswith("/data/"):
                root, path = output, path[len("/data"):]
            parts = [p for p in path.split("/") if p and p not in (".", "..")]
            return os.path.join(root, *parts)

        def end_headers(self):
            self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def log_message(self, fmt, *args):
            pass

    return Handler


def serve(cfg, port, host="127.0.0.1"):
    server = http.server.ThreadingHTTPServer((host, port), handler(cfg["output"]))
    print("Viewer: http://%s:%d/  (Ctrl+C to stop)" % (host, port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
