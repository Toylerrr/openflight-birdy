#!/usr/bin/env python3
"""Birdy putting setup page: live camera view on port 8080. The camera is released when nobody is watching."""
import io, json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
from picamera2 import Picamera2
try:
    import simplejpeg
    def jpeg(y): return simplejpeg.encode_jpeg(y[:, :, None], quality=88, colorspace="GRAY")
except ImportError:
    from PIL import Image
    def jpeg(y):
        b = io.BytesIO(); Image.fromarray(y).save(b, "JPEG", quality=88); return b.getvalue()

W, H, IDLE = 640, 400, 15
HERE = os.path.dirname(os.path.abspath(__file__))
opts = {"exp": 500, "gain": 8.0, "flip": False}
cv = threading.Condition()
state = {"jpg": None, "n": 0, "want": 0.0, "dirty": False, "err": ""}


def worker():
    while True:
        with cv:
            cv.wait_for(lambda: time.monotonic() - state["want"] < IDLE, timeout=None)
        cam = None
        try:
            cam = Picamera2()
            cam.configure(cam.create_video_configuration(
                main={"size": (320, 200), "format": "YUV420"}, raw={"size": (W, H), "format": "R8"},
                sensor={"output_size": (W, H), "bit_depth": 8}, buffer_count=4, display=None, encode=None,
                controls={"AeEnable": False, "ExposureTime": opts["exp"], "AnalogueGain": opts["gain"],
                          "FrameDurationLimits": (50000, 50000)}))
            cam.start()
            state["err"] = ""
            while time.monotonic() - state["want"] < IDLE:
                if state["dirty"]:
                    state["dirty"] = False
                    cam.set_controls({"ExposureTime": opts["exp"], "AnalogueGain": opts["gain"]})
                y = cam.capture_array("raw").reshape(H, -1)[:, :W]   # raw, so brightness matches recordings
                j = jpeg(np.ascontiguousarray(y[::-1, ::-1] if opts["flip"] else y))
                with cv:
                    state["jpg"] = j; state["n"] += 1; cv.notify_all()
        except Exception as e:                      # e.g. a recording has the camera
            state["err"] = "Camera is busy or not responding"
            print("camera:", repr(e), flush=True)
            time.sleep(2)
        finally:
            if cam is not None:
                try: cam.close()
                except Exception: pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *a): pass

    def reply(self, code, kind, body, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra: self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            self.reply(200, "text/html; charset=utf-8", open(os.path.join(HERE, "setup.html"), "rb").read())
        elif path == "/settings":
            self.reply(200, "application/json", json.dumps(opts).encode())
        elif path == "/frame.jpg":
            with cv:
                n = state["n"]; state["want"] = time.monotonic(); cv.notify_all()
                ok = cv.wait_for(lambda: state["n"] > n, timeout=5)
                j = state["jpg"]
            if ok: self.reply(200, "image/jpeg", j)
            else: self.reply(503, "text/plain", (state["err"] or "Camera is starting").encode())
        else:
            self.reply(404, "text/plain", b"not found")

    def do_POST(self):
        try:
            # JSON only: stops other web pages from posting here through your browser.
            if self.path != "/settings" or self.headers.get("Content-Type") != "application/json": raise ValueError
            d = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 1000)))
            new = {"exp": max(50, min(3000, int(d["exp"]))), "gain": max(1.0, min(15.9, float(d["gain"]))), "flip": bool(d["flip"])}
        except Exception:
            self.close_connection = True
            return self.reply(400, "text/plain", b"bad settings")
        opts.update(new); state["dirty"] = True
        self.reply(200, "application/json", json.dumps(opts).encode())


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    print("Birdy setup page on port 8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
