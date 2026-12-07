from __future__ import annotations

import json
import mimetypes
import queue
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..events import DIRECTOR_ACTIONS
from ..model import load_script
from ..paths import ASSETS, WEB
from .hub import Hub
from .media import cue_info

STATIC = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}


def script_payload(hub: Hub) -> bytes:
    script = hub.script
    return json.dumps({
        "rows": [{"idx": r.idx, "scene_id": r.scene_id, "speaker": r.speaker, "text": r.text,
                  "spoken": r.spoken, "cues": r.cues} for r in script.rows],
        "cues": {cid: cue_info(script, hub.media, cid) for cid in script.cues},
        "scenes": [s.scene_id for s in script.scenes],
    }).encode()


def make_handler(hub: Hub):
    payload = script_payload(hub)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def handle(self) -> None:
            try:
                super().handle()
            except ConnectionResetError:
                pass

        def send(self, code: int, body: bytes, ctype: str, headers: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in STATIC:
                name = STATIC[path]
                ctype = mimetypes.guess_type(name)[0] or "text/plain"
                return self.send(200, (WEB / name).read_bytes(), f"{ctype}; charset=utf-8")
            if path == "/api/script":
                return self.send(200, payload, "application/json")
            if path == "/api/stream":
                return self.stream()
            if path.startswith("/assets/"):
                return self.asset(unquote(path[len("/assets/"):]))
            self.send(404, b"not found", "text/plain")

        def asset(self, rel: str) -> None:
            target = (ASSETS / rel).resolve()
            if ASSETS.resolve() not in target.parents or not target.is_file():
                return self.send(404, b"not found", "text/plain")
            data = target.read_bytes()
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            byte_range = self.headers.get("Range")
            if byte_range and byte_range.startswith("bytes="):
                first, _, last = byte_range[6:].partition("-")
                start = int(first or 0)
                chunk = data[start:(int(last) if last else len(data) - 1) + 1]
                return self.send(206, chunk, ctype, {
                    "Content-Range": f"bytes {start}-{start + len(chunk) - 1}/{len(data)}",
                    "Accept-Ranges": "bytes"})
            self.send(200, data, ctype, {"Accept-Ranges": "bytes"})

        def stream(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = hub.subscribe()
            try:
                while True:
                    try:
                        self.wfile.write(f"data: {json.dumps(q.get(timeout=10))}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                hub.unsubscribe(q)

        def do_POST(self) -> None:
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            path = urlparse(self.path).path
            scene = body.get("scene", "foyer")
            if path == "/api/say":
                hub.say(str(body.get("text", "")), bool(body.get("final", True)), str(body.get("source", "mic")))
            elif path == "/api/director":
                action = str(body.get("action", "fire"))
                if action not in DIRECTOR_ACTIONS:
                    return self.send(400, b'{"error":"unknown action"}', "application/json")
                hub.director(action, body.get("cue") and str(body["cue"]), body.get("marker") and str(body["marker"]))
            elif path in ("/api/reset", "/api/stop"):
                hub.reset(scene, float(body.get("speed", 1)))
            elif path == "/api/play":
                hub.play(body.get("noise", "low"), int(body.get("seed", 0)), float(body.get("speed", 10)),
                         scene, bool(body.get("tts", False)))
            elif path == "/api/listen":
                hub.listen(bool(body.get("on")))
            elif path == "/api/voice":
                hub.set_voice_auto(bool(body.get("auto")))
            elif path == "/api/pithos":
                row = body.get("row")
                hub.pithos(bool(body.get("speaking")), row if isinstance(row, int) else None, str(body.get("text", "")))
            else:
                return self.send(404, b'{"error":"unknown"}', "application/json")
            self.send(200, b'{"ok":true}', "application/json")

    return Handler


class PortInUseError(OSError):
    pass


class DemoServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"


def bind(port: int, hub: Hub) -> DemoServer:
    try:
        return DemoServer(("127.0.0.1", port), make_handler(hub))
    except OSError as exc:
        raise PortInUseError(f"port {port} is in use. Stop the other demo server, or add --port 8800.") from exc


def serve(port: int = 8765, open_browser: bool = True, sessions_root: Path | None = None, voice=None,
          gm=None, gm_config=None) -> None:
    hub = Hub(load_script(), sessions_root, gm, gm_config)
    try:
        server = bind(port, hub)
        if voice is not None:
            from ..voice.rig import VoiceRig

            rig = VoiceRig(voice, hub.script, hub)
            hub.attach_voice(rig)
            print(f"Voice: listening on {rig.input_label}, speaking on {rig.output_label} with {rig.voice_name}")
    except BaseException:
        if "server" in locals():
            server.server_close()
        with hub.lock:
            hub.session.close()
        raise

    def ticker() -> None:
        while True:
            hub.tick()
            time.sleep(0.05)

    threading.Thread(target=ticker, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    print(f"Pithos cue demo at {url} (Ctrl+C to stop). Use Chrome or Edge for the microphone.")
    if gm is not None:
        print(f"Game master: {hub.gm_config.model}, starts when the show does")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if hub.rig is not None:
            hub.rig.close()
        with hub.lock:
            hub.session.close()
