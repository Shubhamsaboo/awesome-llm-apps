"""Read-only, loopback-only viewer. Running it never starts a cluster or model."""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
LIVE = ROOT / ".runs/live.json"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css"),
    "/app.mjs": ("app.mjs", "text/javascript"),
    "/flow.mjs": ("flow.mjs", "text/javascript"),
    "/replay.mjs": ("replay.mjs", "text/javascript"),
    "/sample.json": ("sample.json", "application/json"),
    "/handoff.vtt": ("handoff.vtt", "text/vtt"),
    **{
        f"/{name}.webp": (f"{name}.webp", "image/webp")
        for name in [
            "socket",
            "jade",
            "ice",
            "orchid",
            "peach",
            "honey",
            "cobalt",
            "porcelain",
            "handoff",
        ]
    },
    **{
        f"/{name}.woff": (f"{name}.woff", "font/woff")
        for name in ("dm-sans", "instrument")
    },
}


class Viewer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def end_headers(self):
        self.send_header(
            "Cache-Control", "no-store" if self.path == "/live.json" else "no-cache"
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        super().end_headers()

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_error(403)
            return
        if self.path == "/live.json":
            try:
                with LIVE.open("rb") as source:
                    data = source.read(256 * 1024 + 1)
                if len(data) > 256 * 1024:
                    raise ValueError("Oversized event file")
                json.loads(data)
            except FileNotFoundError:
                data = b"null"
            except (ValueError, OSError):
                self.send_error(503)
                return
            kind = "application/json"
        elif self.path == "/live/README.md":
            data = (ROOT / "live" / "README.md").read_bytes()
            kind = "text/plain; charset=utf-8"
        elif self.path == "/config.json":
            data = json.dumps({"film": self.server.film is not None}).encode()
            kind = "application/json"
        elif self.path == "/film.mp4" and self.server.film:
            return self.send_film()
        elif self.path in ASSETS:
            name, kind = ASSETS[self.path]
            data = (STATIC / name).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_film(self):
        # Serve only the operator-selected MP4, including browser seek requests.
        path = self.server.film
        size = path.stat().st_size
        start, stop = 0, size
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=(\d{1,15})-(\d{0,15})", requested)
            if match:
                start = int(match[1])
                if match[2]:
                    stop = min(size, int(match[2]) + 1)
            if not match or start >= stop:
                self.send_error(416)
                return
        self.send_response(206 if requested else 200)
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{size}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(stop - start))
        self.end_headers()
        with path.open("rb") as source:
            source.seek(start)
            while source.tell() < stop:
                chunk = source.read(min(65536, stop - source.tell()))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break


def serve(port=8174, film=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Viewer)
    server.film = film
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8174)
    parser.add_argument(
        "--film",
        type=Path,
        help="Optional local MP4 to play instead of the silent preview",
    )
    args = parser.parse_args()
    if args.film and (not args.film.is_file() or args.film.suffix.lower() != ".mp4"):
        parser.error("--film needs a local MP4 file")
    with serve(args.port, args.film) as viewer:
        print(f"Agent Substrate · http://127.0.0.1:{viewer.server_port}/", flush=True)
        try:
            viewer.serve_forever()
        except KeyboardInterrupt:
            pass
