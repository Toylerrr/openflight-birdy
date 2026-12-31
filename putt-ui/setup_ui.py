#!/usr/bin/env python3
"""Birdy putting page on port 8080: live view, placement checks and putt speed."""
import glob, json, mmap, os, struct, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np, simplejpeg
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))      # OpenCV for the floor marker
import aim, track
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("BIRDY_PORT", 8080)); RING = os.environ.get("BIRDY_RING", "/dev/shm/birdy.ring")
CAP = os.environ.get("BIRDY_CAP"); PUTTS = os.environ.get("BIRDY_PUTTS", os.path.join(HERE, "..", "putts"))
W, H, HDR = 640, 400, 16384
IDLE, IDLE_BALL, KEEP = 15, 1800, 30       # release camera after 15 s, or 30 min if a ball is marked
opts = {"exp": 500, "gain": 8.0, "flip": True, "ltr": True, "auto": True}          # Birdy is mounted upside down
OPTS = os.environ.get("BIRDY_OPTS", os.path.join(HERE, "..", "settings.json"))
S = {"want": 0.0, "phase": "off", "msg": "", "ball": None, "tap": None, "err": "", "putts": [], "strobe": {}, "id": 0, "setup": False, "seen": False, "here": False, "hold": 0.}
CAL = os.environ.get("BIRDY_CAL", os.path.join(HERE, "..", "aim.json")); cal = {}
lock = threading.Lock(); ring = None
STATE = os.environ.get("BIRDY_STATE", "/var/lib/birdy")      # made by install-admin.sh
try: VERSION = open(os.path.join(HERE, "..", "VERSION")).read().strip()
except OSError: VERSION = "unknown"
BUF = np.ones((480, 200, W), np.uint8)       # clip memory, set aside once: asking for it mid-putt can stall long enough to lose the frames


def jpeg(y): return simplejpeg.encode_jpeg(np.ascontiguousarray(y)[:, :, None], quality=88, colorspace="GRAY")
def flip(a): return a[::-1, ::-1] if opts["flip"] else a
def fxy(x, y): return (W - 1 - x, H - 1 - y) if opts["flip"] else (x, y)


class Ring:
    def __init__(self):
        f = open(RING, "rb"); self.m = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ); f.close()
        self.rn = struct.unpack_from("Q", self.m, 16)[0]
        self.ts = np.frombuffer(self.m, np.int64, 1024, 40)
        self.fr = np.frombuffer(self.m, np.uint8, self.rn * W * H, HDR).reshape(self.rn, H, W)
    @property
    def count(self): return struct.unpack_from("Q", self.m, 8)[0]
    def last(self): return self.fr[(self.count - 1) % self.rn]
    def clip(self, t0, t1, y0, y1):
        c = self.count; idx = np.arange(max(0, c - self.rn + 25), c); t = self.ts[idx % self.rn]
        idx = idx[(t >= t0) & (t <= t1)]
        idx = idx[:len(BUF)]; out = BUF[:len(idx)]; t_c = time.monotonic()
        ts = self.ts[idx % self.rn].copy(); bad = 0
        for k, i in enumerate(idx):                           # oldest first; keep every frame copied before it was overwritten
            out[k] = self.fr[i % self.rn, y0:y1]
            if self.count - i >= self.rn - 1: bad = k + 1
        if bad: print("clip lost its first", bad, "of", len(idx), "frames", flush=True)
        if time.monotonic() - t_c > .5: print("slow clip copy: %.1f s" % (time.monotonic() - t_c), flush=True)
        return out[bad:], ts[bad:]


def put_json(path, o):
    with open(path + ".new", "w") as f: json.dump(o, f); f.flush(); os.fsync(f.fileno())     # survive a pulled cable
    os.replace(path + ".new", path)


def cal_save(): put_json(CAL, cal)


def cal_step(d):
    """Direction setup: begin, paper corners, line start, line end. Points arrive as shown on screen."""
    step = d["step"]
    if step == "begin": S["setup"] = True; S["seen"] = False; return
    if step == "cancel": S["setup"] = False; return
    if step == "ft":
        cal["ft"] = max(1., min(60., float(d["ft"]))); cal["stimp"] = max(4., min(16., float(d["stimp"]))); cal_save()
        return
    if step == "clear": cal.clear(); S["setup"] = False; S["moved"] = None; cal_save(); auto_aim(); return
    if step == "paper":
        pts = [fxy(float(x), float(y)) for x, y in d["pts"]]
        if len(pts) != 4: raise ValueError("Tap all four corners.")
        S["draft"] = {"lens": 1, "H": aim.homography(pts, d["paper"]).tolist(), "ft": cal.get("ft", 8.), "stimp": cal.get("stimp", 10.)}; return
    if step == "marker":
        m = marker_now()
        if m is None: raise ValueError("I can't see the marker. Lay it flat with the whole square in view, and check the light.")
        S["draft"] = {"lens": 1, "H": aim.marker_floor(m).tolist(), "m": m.tolist(), "ft": cal.get("ft", 8.), "stimp": cal.get("stimp", 10.)}; return
    if not S["seen"] or not S["ball"]: raise ValueError("I can't see the ball clearly. Tap it, then try again.")
    b = S["ball"]; dr = S["draft"]; fl = aim.floor(dr["H"], b[:2])[0].tolist()
    if step == "start": dr.update(a=fl, ia=list(b[:2]))
    elif step == "line":
        if np.hypot(fl[0] - dr["a"][0], fl[1] - dr["a"][1]) < 250: raise ValueError("Move the ball farther along the line, at least 25 cm (10 in).")
        dr.update(b=fl, ib=list(b[:2])); cal.clear(); cal.update(dr); cal_save(); S["setup"] = False
    else: raise ValueError("Unknown step.")


def marker_now():
    r = ring
    if r is None: return None
    n = r.count; return aim.find_marker([r.fr[(n - 1 - i) % r.rn] for i in range(8)])


def auto_aim():
    """No line set by hand: use the marker in view. Its edge is the aim line, so it is read fresh before every putt."""
    m = marker_now()
    if m is None: return
    keep = {k: cal[k] for k in ("ft", "stimp") if k in cal}; new = np.abs(m - np.array(cal.get("m", m + 9))).max() > 1.5
    if new: H = aim.marker_floor(m).tolist(); cal.clear(); cal.update({"ft": 8., "stimp": 10.}, **keep, lens=1, H=H, m=m.tolist()); cal_save(); print("marker edge is the aim line", flush=True)


def aim_view(b):
    """What the page needs to draw the aim."""
    if cal.get("b"): return {"a": fxy(*cal["ia"]), "b": fxy(*cal["ib"]), "ft": cal["ft"], "stimp": cal.get("stimp", 10.), "marker": bool(cal.get("m")), "auto": False, "moved": S.get("moved")}
    if not cal.get("m"): return None
    e = {"a": None, "b": None, "ft": cal["ft"], "stimp": cal["stimp"], "marker": True, "auto": True, "moved": None}
    if b:                                                     # line through the ball along the marker edge that runs most across the picture
        o = aim.floor(cal["H"], b[:2])[0]; best = None
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = aim.pic(cal["H"], o + np.array(d) * 60.)[0] - np.array(b[:2]); s = abs(q[0]) / (np.hypot(*q) + 1e-9)
            toward = q[0] * (W / 2 - b[0]) > 0                 # the hole is on the far side of the view from the ball
            if toward and (best is None or s > best[0]): best = (s, d)
        if best: e["a"] = fxy(*b[:2]); e["b"] = fxy(*aim.pic(cal["H"], o + np.array(best[1]) * 350.)[0])
    return e


def fresh_marker():
    """Read the marker while waiting for the ball, so the expected ball size is right after Birdy or the marker moves."""
    try: follow_marker()
    except Exception as e: print("marker:", repr(e), flush=True)


def follow_marker():
    """If Birdy was bumped, work out the new view from the marker. The target line is fixed to the floor, so it stays valid."""
    if not cal.get("b"): return auto_aim()
    if not cal.get("m"): return
    m = marker_now()
    if m is None: return
    d = np.abs(m - np.array(cal["m"])).max()
    if d < 1.5: return
    H = aim.marker_floor(m); a, b = aim.pic(H, [cal["a"], cal["b"]]).tolist()
    cal.update(H=H.tolist(), m=m.tolist(), ia=a, ib=b); cal_save(); S["moved"] = time.strftime("%H:%M")
    print("view moved %.1f px, direction corrected" % d, flush=True)


def wanted():
    return time.monotonic() - S["want"] < (IDLE_BALL if S["ball"] else IDLE)


def camera():
    """Keep the capture program running while wanted, and restart it if it stalls."""
    global ring
    while True:
        if not wanted(): time.sleep(.1); continue
        if os.path.exists(RING): os.unlink(RING)
        p = subprocess.Popen(CAP.split() + [RING] if CAP else [HERE + "/cap.sh", RING, str(opts["exp"]), str(opts["gain"])])
        try:
            end = time.monotonic() + (60 if CAP else 8)
            while time.monotonic() < end and p.poll() is None:
                try:
                    r = Ring()
                    if r.count > 5: ring = r; S["err"] = ""; break
                except (OSError, ValueError, struct.error): pass
                time.sleep(.05)
            n, seen = 0, time.monotonic()
            while ring and wanted() and p.poll() is None and time.monotonic() - seen < 2:
                if ring.count != n: n, seen = ring.count, time.monotonic()
                time.sleep(.1)
        finally:
            if wanted(): S["err"] = "Camera stopped, restarting"
            ring = None
            if p.poll() is None: p.terminate()
            p.wait()
            if wanted(): time.sleep(1)
            else: S["phase"] = "off"


def corr(a, b):
    a = a.astype(np.float32); a -= a.mean(); return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def watch():
    """Arm on a still ball, notice it leaving, then measure the putt."""
    while True:
        try: watch_once()
        except Exception as e: print("watch:", repr(e), flush=True); time.sleep(.5)


def still(r, n=6):
    """Average of the last few frames: less noise than one."""
    c = r.count; return np.mean([r.fr[(c - 1 - i) % r.rn] for i in range(n)], 0, dtype=np.float32).astype(np.uint8)


def sizer(y0=0):
    """Expected ball size at a spot, if the marker has been read."""
    return (lambda x, y: aim.ball_px(cal["H"], x, y + y0)) if cal.get("m") and cal.get("H") else None


def look(g):
    """Find the ball by itself inside the green square drawn on the page."""
    a = .1 if opts["ltr"] else .7; (xa, ya), (xb, yb) = fxy(a * W, .45 * H), fxy((a + .2) * W, .8 * H)
    box = min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb); sz = sizer()
    f = track.spot_sized(g, *box, sz) if sz else track.spot(g, *box); return f and f[:3]


def light(r, ball=None):
    """Automatic brightness, only ever used while waiting. True if the camera was changed."""
    if not opts["auto"] or time.monotonic() - S.get("lit", 0) < 1: return False
    g = still(r, 12).astype(np.float32)                       # 12 frames span several flickers of a mains lamp
    if ball:
        x, y, rad = ball; m = int(rad * .8); p = g[max(0, int(y) - m):int(y) + m, max(0, int(x) - m):int(x) + m]; goal = 150.; top = p
    else: p = flip(g)[int(.4 * H):]; goal = 75.; top = p      # floor half of the picture
    now_ = max(1., float(np.median(p)) - 16); k = (goal - 16) / now_
    hot = float(np.percentile(top, 99)) - 16                  # keep whites, like the marker, below clipping
    k = min(k, 214 / max(1., hot)) if hot < 225 else min(k, .6)
    S["lit"] = time.monotonic()
    S["dark"] = k > 1.6 and opts["exp"] * opts["gain"] > 2900 * 15.9      # nothing left to turn up
    if .75 < k < 1.35: return False
    total = float(np.clip(opts["exp"] * opts["gain"] * np.clip(k, .2, 5), 100, 3000 * 15.9))
    exp = 1000 if 4000 <= total <= 15900 else total / 15.9 if total > 15900 else max(100, total / 4)      # short exposure keeps a rolling ball sharp
    new = {"exp": int(exp), "gain": round(float(np.clip(total / int(exp), 1, 15.9)), 1)}
    if new["exp"] == opts["exp"] and abs(new["gain"] - opts["gain"]) < .3: return False
    with lock:
        opts.update(new); put_json(OPTS, opts)
        if not CAP: subprocess.run([HERE + "/cap.sh", "set", str(opts["exp"]), str(opts["gain"])], timeout=5)
    print("brightness: exposure %d gain %.1f" % (opts["exp"], opts["gain"]), flush=True); time.sleep(.15); return True


def say(phase, msg): S["phase"], S["msg"] = phase, msg


def watch_once():
    r = ring
    if r is None: time.sleep(.1); return
    tap = S["tap"]
    if tap:
        S["tap"] = None; g = still(r); sz = sizer(); f = track.near(g, *tap, 0, .9, sz) if sz else track.best(g, *tap)
        if not f: S["ball"] = None; S["here"] = False; S["hold"] = time.monotonic() + 4; say("none", "No clear ball there. Add light, or put the ball in the green square."); return
        S["ball"] = f[:3]
    if not S["ball"] and S["setup"]:
        S["ball"] = look(still(r)); S["here"] = bool(S["ball"]); say("setup", "Put the ball in the green square, or tap it."); time.sleep(.3); return
    if S["setup"]:                                            # ball is being moved by hand: follow it, don't record putts
        x, y, rad = S["ball"]; sz = sizer(); f = track.near(still(r), x, y, rad, 1.5, sz) if sz else track.best(r.last().copy(), x, y, (rad * .7,) * 2, (3, 3), (rad * .7, rad * 1.4), 38, 50)
        S["seen"] = S["here"] = bool(f); S["ball"] = f[:3] if f and not S["tap"] else S["ball"]
        say("setup", "Setting up direction. Putts aren't recorded until you finish."); time.sleep(.2); return
    # Wait for a ball of the same size to sit still near the marked spot.
    cur = S["ball"]; same = lost = 0; prev = None
    def looking(): say("wait" if S["ball"] else "none", "Put the ball in the green square and keep it still.")
    if S["phase"] != "ready" and time.monotonic() > S["hold"]: looking()
    while same < 6:
        if S["tap"] or ring is not r: return
        if lost > 3 or not cur: light(r)
        g = still(r); f = None
        if lost == 0 and not cur or lost % 10 == 5: fresh_marker()
        if cur: x, y, rad = cur; f = track.near(g, x, y, rad, 1.5, sizer())
        lost = 0 if f else lost + 1
        if lost > 3 or not cur:                               # not at the last spot: search the whole green square
            S["here"] = False; f = look(g); cur = f or S["ball"]; time.sleep(.2)
            if lost == 8: looking()
        same = same + 1 if f and prev and np.hypot(f[0] - prev[0], f[1] - prev[1]) < 1 else 0
        prev = f; time.sleep(.1)
        if S["setup"]: return
    S["ball"] = x, y, rad = prev[:3]; S["here"] = True
    if light(r, prev): return                                 # look again in the new light before getting ready
    fresh_marker(); sz = sizer()
    if sz and not .8 < rad / sz(x, y) < 1.25: S["ball"] = None; S["here"] = False; return      # not ball-sized
    m = int(rad * 1.3); x0, y0 = max(0, int(x) - m), max(0, int(y) - m); box = np.s_[y0:y0 + 2 * m, x0:x0 + 2 * m]
    ref = np.mean([r.fr[(r.count - 1 - i) % r.rn][box] for i in range(12)], 0, dtype=np.float32); ref -= ref.mean()
    base = np.median([corr(r.fr[(r.count - 1 - i) % r.rn][box], ref) for i in range(40, 60)])
    if not track.near(still(r), x, y, rad, .3, sz): return      # picked up again meanwhile
    say("ready", "Ready. Putt when you like."); low = 0; t_check = time.monotonic()
    while low < 2:
        if S["tap"] or S["setup"] or ring is not r or not S["ball"]: return
        low = low + 1 if corr(r.last()[box], ref) < base - .25 else 0
        if time.monotonic() - t_check > 20: return           # refresh the reference as light drifts
        time.sleep(.012)
    now = time.monotonic_ns(); time.sleep(.15)
    f = track.near(r.last().copy(), x, y, rad, .3, sz)
    if f: return                                              # only a shadow or the putter passing
    S["here"] = False; say("busy", "Reading the putt…"); time.sleep(max(0, now / 1e9 + 1.21 - time.monotonic()))
    y0 = int(np.clip(y - 120, 0, H - 200)); fr, ts = r.clip(now - 350_000_000, now + 1_200_000_000, y0, y0 + 200)
    if len(fr) < 50: print("no clip:", len(fr), "frames", flush=True); say("wait", "Missed that one."); return
    t = time.monotonic(); sz = sizer(y0); p = track.follow_sized(fr, ts, x, y - y0, rad, sz) if sz else track.follow(fr, ts, x, y - y0, rad); res = track.measure(p, x, rad)
    print("putt", {k: v for k, v in res.items()}, "found", len(p), "of", len(fr), "in %.2fs" % (time.monotonic() - t), flush=True)
    if res.get("still"): return
    if len(p) < 10 or np.abs(p[:, 1] - x).max() < 4 * rad or "up or down" in res.get("why", ""):    # lifted or nudged by hand, not rolled
        S["hold"] = time.monotonic() + 4; say("wait", "The ball was moved, not putted, so that isn't counted."); save({"at": time.strftime("%H:%M:%S"), "moved": True, "why": res.get("why", "")}, fr, ts, p, (x, y - y0, rad), y0); return
    S["id"] += 1; pid = S["id"]; rec = {"id": pid, "at": time.strftime("%H:%M:%S")}
    if "mps" in res: rec.update(mph=round(res["mph"], 1), mps=round(res["mps"], 2))
    else: rec["why"] = res["why"]
    if "mps" in res and cal.get("H"):
        try:                                                  # direction is an extra: never lose the speed because of it
            q = p.copy(); q[:, 2] += y0; v = aim.floor_speed(cal, q, (x, y), rad)
            if v and .6 < v / res["mps"] < 2.5: res["mps"] = v; rec.update(mph=round(v * 2.23694, 1), mps=round(v, 2))
            dr = aim.direction(cal, q, (x, y), rad)
            if dr and not dr.get("unsure"): rec.update(dr, ft=cal["ft"], stimp=cal.get("stimp", 10.), roll_ft=aim.roll_ft(res["mps"], cal.get("stimp", 10.)))
            elif dr: rec["unsure"] = True
            print("direction", dr and dr.get("deg", "unsure"), flush=True)
        except Exception as e: print("direction:", repr(e), flush=True)
    st, lastx = fr[0].copy(), x                                # composite picture of the roll
    for q in p:
        if abs(q[1] - lastx) > 2.5 * rad:
            i = int(np.argmin(np.abs((ts - ts[0]) / 1e9 - q[0]))); a, b = max(0, int(q[1] - rad - 2)), int(q[1] + rad + 3)
            c, d = max(0, int(q[2] - rad - 2)), int(q[2] + rad + 3); st[c:d, a:b] = fr[i, c:d, a:b]; lastx = q[1]
    st = np.clip(st * min(4., 235 / max(1., np.percentile(st, 99.7))), 0, 255).astype(np.uint8)
    S["strobe"] = {k: v for k, v in S["strobe"].items() if k > pid - 10}; S["strobe"][pid] = jpeg(flip(st))
    S["putts"] = [rec] + S["putts"][:9]; S["hold"] = time.monotonic() + 3; say("wait", "Put the ball back in the green square for the next putt.")
    save(rec, fr, ts, p, (x, y - y0, rad), y0)


def save(rec, fr, ts, p, ball, y0):
    os.makedirs(PUTTS, exist_ok=True)
    np.savez(os.path.join(PUTTS, time.strftime("putt_%Y%m%d_%H%M%S.npz")), frames=fr, ts=ts, track=p, ball=ball, result=json.dumps(rec), opts=json.dumps(opts), y0=y0, cal=json.dumps(cal))
    for old in sorted(glob.glob(os.path.join(PUTTS, "putt_*.npz")))[:-KEEP]: os.unlink(old)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"; timeout = 30
    def log_message(self, *a): pass

    def reply(self, code, kind, body):
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)

    def js(self, o): self.reply(200, "application/json", json.dumps(o).encode())

    def do_GET(self):
        path, _, q = self.path.partition("?")
        if path == "/": self.reply(200, "text/html; charset=utf-8", open(os.path.join(HERE, "setup.html"), "rb").read())
        elif path == "/settings": self.js(opts)
        elif path == "/state":
            S["want"] = time.monotonic(); b = S["ball"] if S["here"] else None
            if b: x, y = fxy(b[0], b[1]); b = {"x": x, "y": y, "r": b[2]}
            self.js({"phase": S["phase"], "msg": S["msg"], "ball": b, "dark": bool(S.get("dark")) and opts["auto"], "blur": opts["exp"] > 1500, "cam": [opts["exp"], opts["gain"], opts["auto"]], "putts": S["putts"], "seen": S["seen"],
                     "aim": aim_view(S["ball"])})
        elif path == "/api/v1/info":                          # who this is; must not wake the camera
            try: self.js({"device": "birdy", "api": 1, "id": open(os.path.join(STATE, "id")).read().strip(), "name": "Birdy", "version": VERSION, "admin_port": 8443})
            except OSError: self.reply(404, "application/json", b'{"error": "not_found", "message": "Device management is not set up on this Birdy."}')
        elif path.startswith("/api/"): self.reply(404, "application/json", b'{"error": "not_found", "message": "Birdy has nothing at that address."}')
        elif path == "/strobe.jpg" and q.isdigit() and int(q) in S["strobe"]: self.reply(200, "image/jpeg", S["strobe"][int(q)])
        elif path == "/frame.jpg":
            S["want"] = time.monotonic(); end = time.monotonic() + 5
            while ring is None and time.monotonic() < end: time.sleep(.05)
            r = ring
            if r is None: self.reply(503, "text/plain", (S["err"] or "Camera is starting").encode())
            else: time.sleep(.03); self.reply(200, "image/jpeg", jpeg(flip(r.last())))
        else: self.reply(404, "text/plain", b"not found")

    def do_POST(self):
        if self.path.startswith("/api/"):                     # passwords and keys are only taken over HTTPS, on port 8443
            n = self.headers.get("Content-Length", ""); self.rfile.read(min(int(n), 4096) if n.isdigit() else 0)
            self.close_connection = True; self.reply(404, "application/json", b'{"error": "not_found", "message": "Birdy has nothing at that address."}'); return
        try:
            # JSON only: stops other web pages from posting here through your browser.
            if self.headers.get("Content-Type") != "application/json": raise ValueError
            d = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 1000)))
            if self.path == "/settings":
                new = {"exp": max(50, min(3000, int(d["exp"]))), "gain": max(1.0, min(15.9, float(d["gain"]))), "flip": bool(d["flip"]), "ltr": bool(d.get("ltr", opts["ltr"])), "auto": bool(d.get("auto", opts["auto"]))}
                if new["auto"]: new["exp"], new["gain"] = opts["exp"], opts["gain"]; S["lit"] = 0
                if (new["flip"], new["ltr"]) != (opts["flip"], opts["ltr"]): S["ball"] = None; S["here"] = False
                with lock:
                    opts.update(new); put_json(OPTS, opts)
                    if ring is not None and not CAP: subprocess.run([HERE + "/cap.sh", "set", str(opts["exp"]), str(opts["gain"])], timeout=5)
                self.js(opts)
            elif self.path == "/ball":
                if d.get("x") is None: S["ball"] = S["tap"] = None; S["here"] = False; say("none", "Looking for the ball in the green square.")
                else:
                    S["tap"] = fxy(max(0., min(W - 1., float(d["x"]))), max(0., min(H - 1., float(d["y"])))); say("wait", "Looking for the ball. Keep it still.")
                self.js({"ok": True})
            elif self.path == "/aim":
                try: cal_step(d); self.js({"ok": True})
                except ValueError as e: self.js({"ok": False, "why": str(e)})
            else: raise ValueError
        except Exception:
            self.close_connection = True; self.reply(400, "text/plain", b"bad request")


def history():
    """Show earlier putts again after a restart."""
    for f in sorted(glob.glob(os.path.join(PUTTS, "putt_*.npz")))[-20:]:
        try: rec = json.loads(str(np.load(f)["result"]))
        except Exception: continue
        if rec.get("moved"): continue
        S["id"] += 1; rec["id"] = S["id"]; S["putts"].insert(0, rec); del S["putts"][10:]


if __name__ == "__main__":
    history()
    for path, o in ((CAL, cal), (OPTS, opts)):
        try: o.update(json.load(open(path)))
        except (OSError, ValueError): pass
    if cal.get("H") and not cal.get("lens"): keep = {k: cal[k] for k in ("ft", "stimp") if k in cal}; cal.clear(); cal.update(keep)      # saved before the lens was corrected
    for f in (camera, watch): threading.Thread(target=f, daemon=True).start()
    print("Birdy page on port", PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
