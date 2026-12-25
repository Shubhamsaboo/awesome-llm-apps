"""Watch the recorded run, or your last one, in a browser. Standard library only."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "recordings" / "sample.json"
LAST_RUN = ROOT / ".runs" / "last.json"


class Viewer(SimpleHTTPRequestHandler):
    def __init__(self, *args, recording, **kwargs):
        self.recording = recording
        super().__init__(*args, directory=ROOT / "static", **kwargs)

    def do_GET(self):
        if self.path != "/run.json":
            return super().do_GET()
        body = self.recording.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(recording, port=8175):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Viewer, recording=recording))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--last", action="store_true", help="show your last run")
    parser.add_argument("--port", type=int, default=8175)
    args = parser.parse_args()
    recording = LAST_RUN if args.last else SAMPLE
    if not recording.exists():
        parser.error("No run yet. Try: fork.py run")
    with serve(recording, args.port) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
