"""Network timeout bounds are exercised against a local server, never Azure."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import subprocess
import threading
import time
import pytest
from backend.services.rag.generation_transport import complete


def test_slow_response_is_terminated_by_wall_clock_deadline():
    class SlowResponse(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(2)
    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowResponse)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    started = time.monotonic()
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            complete({"endpoint": f"http://127.0.0.1:{server.server_port}", "deployment": "demo"}, {}, "test", 0.5)
        assert time.monotonic() - started < 1.5
    finally:
        server.shutdown()
        server.server_close()


def test_transport_performs_one_request_without_retry():
    calls = []
    class Response(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_POST(self):
            calls.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(429)
            self.end_headers()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Response)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(RuntimeError):
            complete({"endpoint": f"http://127.0.0.1:{server.server_port}", "deployment": "demo"}, {}, "test", 5)
        assert len(calls) == 1
    finally:
        server.shutdown()
        server.server_close()
