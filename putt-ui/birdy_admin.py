#!/usr/bin/env python3
"""Birdy's device management on port 8443 (HTTPS): pairing, Wi-Fi, updates, restart. The API is in docs/API.md.

A separate program from the putting page, so nothing here can hold up the camera. Python standard library only."""
import hashlib, hmac, json, os, re, secrets, socket, ssl, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
try: import fcntl
except ImportError: fcntl = None                               # only when the tests run on Windows

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
HELPER = ["sudo", "-n", "/usr/local/sbin/birdy-admin"]
PORT, OPEN_S, KEYS, WEB_KEYS, WEB_S, BODY = 8443, 120, 8, 20, 30 * 86400, 4096
HTTP = {"bad_request": 400, "unauthorized": 401, "pairing_closed": 403, "not_found": 404, "in_use": 409, "busy": 409, "too_many": 429, "failed": 500}


class Err(Exception):
    def __init__(self, code, message): self.code, self.message = code, message; super().__init__(code)


def log(*a): print(*a, flush=True)
def sha(key): return hashlib.sha256(key.encode()).hexdigest()


def put_json(path, o):
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(o, f); f.flush(); os.fsync(f.fileno())
    os.replace(path + ".new", path)


def get_json(path, default):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return default


def read(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f: return f.read().strip("\0\n ")
    except OSError: return default


def helper(cmd, data=None, timeout=70):
    """Ask the root helper. Values go in on stdin, so they never show in the process list."""
    try: p = subprocess.Popen(HELPER + [cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError: raise Err("failed", "Birdy's helper isn't installed. Run install-admin.sh again.")
    try: out, _ = p.communicate(json.dumps(data or {}).encode(), timeout)
    except subprocess.TimeoutExpired: raise Err("failed", "Birdy took too long.")      # it runs as root, so it can't be stopped from here; it has its own time limit
    try: r = json.loads(out)
    except ValueError: raise Err("failed", "Birdy's helper didn't answer. Run install-admin.sh again.")
    if "error" in r: raise Err(r["error"] if r["error"] in HTTP else "failed", str(r.get("message", "")))
    return r


class Access:
    """Pairing, keys and the web password."""
    def __init__(self, state, run, clock=time.monotonic, wall=time.time):
        self.state, self.clock, self.wall = state, clock, wall; self.lock = threading.RLock(); self.slow = threading.Lock()
        self.kpath, self.ppath, self.bpath = os.path.join(state, "keys.json"), os.path.join(state, "password.json"), os.path.join(run, "boot.json")
        self.k = get_json(self.kpath, {}); self.k = {"paired_ever": self.k.get("paired_ever", False), "keys": self.k.get("keys", []), "web": self.k.get("web", [])}
        self.pw = get_json(self.ppath, None); self.boot = get_json(self.bpath, None); self.wrong = 0; self.until = 0
        if not self.boot: self.boot = {"start": clock(), "paired": False}; put_json(self.bpath, self.boot)      # in /run: gone after a restart of the Pi, kept when only this service restarts

    def pairing(self):
        with self.lock:
            if self.boot["paired"]: return {"open": False, "seconds_left": 0}
            if not self.k["paired_ever"] and not self.pw: return {"open": True, "seconds_left": None}
            left = max(0, int(self.boot["start"] + OPEN_S - self.clock() + .999)); return {"open": left > 0, "seconds_left": left}

    def _add(self, group, entry, most):
        key = secrets.token_hex(32); k = dict(self.k); k[group] = (k[group] + [dict(entry, sha256=sha(key))])[-most:]
        if group == "keys": k["paired_ever"] = True
        put_json(self.kpath, k); self.k = k; return key

    def pair(self, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64 or not name.isprintable(): raise Err("bad_request", "Give a name of 1 to 64 characters.")
        with self.lock:
            if not self.pairing()["open"]: raise Err("pairing_closed", "Pairing is closed. Unplug Birdy, plug it back in and pair within 2 minutes.")
            key = self._add("keys", {"name": name.strip(), "date": time.strftime("%Y-%m-%d", time.gmtime(self.wall()))}, KEYS)
            self.boot = dict(self.boot, paired=True); put_json(self.bpath, self.boot); return key

    def check(self, key):
        """True if this key is good. Compares with every stored key, so the time taken says nothing."""
        h = sha(key); ok = False
        with self.lock:
            for e in self.k["keys"] + [w for w in self.k["web"] if w["expires"] > self.wall()]: ok |= hmac.compare_digest(e["sha256"], h)
        return ok

    def drop(self, key):
        h = sha(key)
        with self.lock:
            k = {g: [e for e in v if e["sha256"] != h] if isinstance(v, list) else v for g, v in self.k.items()}; put_json(self.kpath, k); self.k = k

    @staticmethod
    def _hash(pw, salt): return hashlib.scrypt(pw.encode("utf-8", "surrogatepass"), salt=salt, n=2 ** 14, r=8, p=1).hex()

    def set_password(self, pw, key):
        if not isinstance(pw, str) or not 8 <= len(pw) <= 200: raise Err("bad_request", "The password needs at least 8 characters.")
        with self.slow:                                       # one at a time: each hash needs 16 MB
            salt = secrets.token_bytes(16); h = self._hash(pw, salt)
            with self.lock:
                if not (key and self.check(key)) and (self.pw or not self.pairing()["open"]): raise Err("unauthorized", "Sign in first.")
                new = {"salt": salt.hex(), "scrypt": h}; put_json(self.ppath, new); self.pw = new
                keep = sha(key) if key else ""; k = dict(self.k, web=[w for w in self.k["web"] if w["sha256"] == keep]); put_json(self.kpath, k); self.k = k      # a new password signs other browsers out

    def login(self, pw):
        if not isinstance(pw, str) or len(pw) > 200: raise Err("bad_request", "Give a password.")
        with self.slow:
            if self.clock() < self.until: raise Err("too_many", "Too many wrong passwords. Wait a minute and try again.")
            ok = bool(self.pw) and hmac.compare_digest(self._hash(pw, bytes.fromhex(self.pw["salt"])), self.pw["scrypt"])
            if not ok:
                self.wrong += 1
                if self.wrong >= 5: self.wrong = 0; self.until = self.clock() + 60
                raise Err("unauthorized", "That password isn't right.")
            self.wrong = 0
            with self.lock:
                self.k["web"] = [w for w in self.k["web"] if w["expires"] > self.wall()]
                return self._add("web", {"expires": int(self.wall()) + WEB_S}, WEB_KEYS)


class Device:
    """Wi-Fi, updates and power. Only one join or update runs at a time."""
    def __init__(self, state, repo=REPO, delay=2):
        self.state, self.repo, self.delay = state, repo, delay; self.lock = threading.RLock(); self.scanning = threading.Lock(); self.last_scan = (-1e9, None)
        self.version = read(os.path.join(repo, "VERSION"), "unknown"); self.commit = self._commit(); self.id = read(os.path.join(state, "id"), "")
        self.job = None; self.joining = False; self.up = None; self.upath = os.path.join(state, "update.json"); self.leaving = False
        u = get_json(self.upath, {})
        if u.get("state") in ("checking", "updating") and not self._updater_alive():      # the power went during an update
            if u.get("from"): self._updater("resume")
            else: put_json(self.upath, dict(u, state="failed", message="Birdy was restarted before that finished. Try again."))

    def _commit(self):
        try: return subprocess.run(["git", "-C", self.repo, "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or None
        except (OSError, subprocess.TimeoutExpired): return None

    def later(self, f):
        t = threading.Timer(self.delay, f); t.daemon = True; t.start()

    # power
    def system(self):
        temp = read("/sys/class/thermal/thermal_zone0/temp"); up = read("/proc/uptime")
        return {"id": self.id, "name": "Birdy", "version": self.version, "commit": self.commit, "hostname": socket.gethostname(), "model": read("/proc/device-tree/model"),
                "temp_c": round(int(temp) / 1000, 1) if temp else None, "uptime_s": int(float(up.split()[0])) if up else None}

    def power(self, what):
        with self.lock:
            if self.updating(): raise Err("busy", "An update is running. Wait for it to finish.")
            self.leaving = True

        def go():
            try: helper(what)
            except Err as e: self.leaving = False; log(what, "failed:", e.code)
        self.later(go)

    # Wi-Fi
    def wifi(self, raw=False):
        s = helper("wifi-status")
        with self.lock:
            j = self.job
            if j is None:                                     # from before this service last started
                j = s.get("job")
                if j and j["state"] in ("waiting", "joining") and not s.get("locked"): j = dict(j, state="failed", error="other", message="That was interrupted. Try again.")
            s["job"] = j; s["busy"] = self.joining or bool(j and j["state"] in ("waiting", "joining"))
        return s if raw else {k: s[k] for k in ("mode", "ssid", "signal", "wired", "networks", "job")}

    def scan(self):
        with self.scanning:
            if time.monotonic() - self.last_scan[0] > 3: r = helper("wifi-scan"); self.last_scan = (time.monotonic(), r)
            return self.last_scan[1]

    def save(self, d): return helper("wifi-save", {"ssid": d.get("ssid"), "password": d["password"] if "password" in d else 0, "priority": d.get("priority", 0)})

    def forget(self, d):
        s = self.wifi(True)
        if s["busy"] and s["job"] and s["job"]["ssid"] == d.get("ssid"): raise Err("busy", "Birdy is joining that network now.")
        return helper("wifi-forget", {"ssid": d.get("ssid")})

    def join(self, d):
        ssid, wait = d.get("ssid"), d.get("wait_s", 0)
        if not isinstance(ssid, str) or not ssid: raise Err("bad_request", "Give the network's name.")
        if type(wait) is not int or not 0 <= wait <= 300: raise Err("bad_request", "The wait must be a whole number from 0 to 300.")
        with self.lock:
            if self.joining or self.updating() or self.leaving: raise Err("busy", "Birdy is busy with another change. Try again when it's done.")
            self.joining = True
        try:
            s = self.wifi(True)
            if s["job"] and self.job is None and s["job"]["state"] in ("waiting", "joining"): raise Err("busy", "Birdy is already joining a network.")
            if ssid not in [n["ssid"] for n in s["networks"]]: raise Err("not_found", "That network isn't saved. Save it first.")
        except BaseException: self.joining = False; raise
        there = s["mode"] == "client" and s["ssid"] == ssid
        self.job = {"ssid": ssid, "state": "joined" if there else "waiting", "error": None, "message": ""}
        if there: self.joining = False; return
        self.later(lambda: self._join(ssid, wait))

    def _join(self, ssid, wait):
        try:
            p = subprocess.Popen(HELPER + ["wifi-join"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
            p.stdin.write(json.dumps({"ssid": ssid, "wait_s": wait}).encode()); p.stdin.close()
            for line in p.stdout:                             # one line each time something changes
                try: j = json.loads(line)
                except ValueError: continue
                if "state" in j: self.job = {k: j.get(k) for k in ("ssid", "state", "error", "message")}
            p.wait()
        except OSError: pass
        finally:
            with self.lock:
                if self.job["state"] in ("waiting", "joining"): self.job = dict(self.job, state="failed", error="other", message="Birdy couldn't join that network.")
                self.joining = False
            log("join finished:", self.job["state"], self.job["error"] or "")

    # updates
    def _updater_alive(self):
        if self.up and self.up.poll() is None: return True
        if not fcntl: return False
        with open(os.path.join(self.state, "update.lock"), "a") as f:
            try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB); return False
            except OSError: return True

    def _updater(self, what):
        # Its own process: it must outlive this service, which it restarts.
        self.up = subprocess.Popen([sys.executable, os.path.join(self.repo, "putt-ui", "birdy_update.py"), what, self.state, self.repo], stdin=subprocess.DEVNULL, start_new_session=True)

    def updating(self): return get_json(self.upath, {}).get("state") in ("checking", "updating") and self._updater_alive()

    def update(self):
        with self.lock:
            u = get_json(self.upath, {}); st = u.get("state", "idle")
            if st in ("checking", "updating") and not self._updater_alive():
                u = get_json(self.upath, {}); st = u.get("state", "idle")      # it may have finished just now
                if st in ("checking", "updating"): st = "failed"; u = dict(u, state=st, message="The update stopped unexpectedly. Try again."); put_json(self.upath, u)
            return {"state": st, "version": self.version, "latest": u.get("latest"), "available": bool(u.get("available")), "message": u.get("message", "")}

    def start_update(self, what):
        with self.lock:
            if self.updating() or self.joining or self.leaving: raise Err("busy", "Birdy is busy with another change. Try again when it's done.")
            u = get_json(self.upath, {}); put_json(self.upath, dict(u, state="checking" if what == "check" else "updating", message="", **{"from": None}))
            try: self._updater(what)
            except OSError: put_json(self.upath, dict(u, state="failed", message="Birdy couldn't start the update.")); raise Err("failed", "Birdy couldn't start the update.")


def routes(access, device):
    """(method, path): (needs a key, reply code, what to do with the request's data and key)"""
    OK = {"ok": True}
    def did(f, *a): f(*a); return OK
    return {
        ("GET", "pair"): (False, 200, lambda d, k: access.pairing()),
        ("POST", "pair"): (False, 200, lambda d, k: {"key": access.pair(d.get("name")), "id": device.id, "name": "Birdy"}),
        ("POST", "unpair"): (True, 200, lambda d, k: did(access.drop, k)),
        ("POST", "password"): (False, 200, lambda d, k: did(access.set_password, d.get("password"), k)),
        ("POST", "login"): (False, 200, lambda d, k: {"key": access.login(d.get("password"))}),
        ("GET", "system"): (True, 200, lambda d, k: device.system()),
        ("POST", "system/restart"): (True, 202, lambda d, k: did(device.power, "restart")),
        ("POST", "system/shutdown"): (True, 202, lambda d, k: did(device.power, "shutdown")),
        ("GET", "update"): (True, 200, lambda d, k: device.update()),
        ("POST", "update/check"): (True, 202, lambda d, k: did(device.start_update, "check")),
        ("POST", "update/start"): (True, 202, lambda d, k: did(device.start_update, "update")),
        ("GET", "wifi"): (True, 200, lambda d, k: device.wifi()),
        ("GET", "wifi/scan"): (True, 200, lambda d, k: device.scan()),
        ("POST", "wifi/save"): (True, 200, lambda d, k: device.save(d)),
        ("POST", "wifi/join"): (True, 202, lambda d, k: did(device.join, d)),
        ("POST", "wifi/forget"): (True, 200, lambda d, k: device.forget(d))}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"; server_version = "Birdy"; sys_version = ""; timeout = 10
    def log_message(self, *a): pass                            # the default would log whatever address a stranger sends

    def reply(self, code, body, kind="application/json"):
        self.close_connection = True; self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        for h in (("Cache-Control", "no-store"), ("Connection", "close"), ("X-Content-Type-Options", "nosniff")): self.send_header(*h)
        if kind != "application/json": self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers(); self.wfile.write(body)

    def js(self, code, o): self.reply(code, json.dumps(o).encode())
    def send_error(self, code, message=None, explain=None): self.js(400, {"error": "bad_request", "message": "Birdy didn't understand that."})

    def key(self):
        kind, _, key = (self.headers.get("Authorization") or "").partition(" "); key = key.strip()
        return key if kind.lower() == "bearer" and re.fullmatch(r"[0-9a-f]{64}", key) else None

    def data(self):
        """The request's JSON, or None. Always reads what was sent, so the reply isn't lost."""
        n = self.headers.get("Content-Length", ""); n = int(n) if re.fullmatch(r"[0-9]{1,9}", n) else -1
        raw = self.rfile.read(min(n, 65536)) if n > 0 else b""
        if not 0 < n <= BODY or len(raw) != n or (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json": return None
        try: d = json.loads(raw)
        except (ValueError, RecursionError): return None
        return d if isinstance(d, dict) else None

    def serve(self):
        path = self.path.partition("?")[0]; name = path[8:] if path.startswith("/api/v1/") else None; code = 500
        d = self.data() if self.command == "POST" else {}
        try:
            if self.command == "GET" and path == "/":
                with open(os.path.join(HERE, "admin.html"), encoding="utf-8") as f: page = f.read().replace('data-password=""', 'data-password="%s"' % ("set" if self.server.access.pw else "none"), 1)
                code = 200; self.reply(200, page.encode(), "text/html; charset=utf-8"); return
            r = self.server.routes.get((self.command, name))
            if not r: name = "?"; raise Err("not_found", "Birdy has nothing at that address.")
            need, ok, do = r; key = self.key()
            if need and not (key and self.server.access.check(key)): raise Err("unauthorized", "Birdy doesn't know this key. Pair or sign in again.")
            if d is None: raise Err("bad_request", "Birdy didn't understand that request.")
            out = do(d, key); code = ok; self.js(ok, out)
        except Err as e: code = HTTP[e.code]; self.js(code, {"error": e.code, "message": e.message})
        except OSError as e: log("connection:", type(e).__name__)
        except Exception as e:                                 # the kind of error only: its text could hold a password
            log("error in", name, type(e).__name__); self.js(500, {"error": "failed", "message": "Something went wrong on Birdy."})
        finally:
            if self.command == "POST" or code >= 400: log(self.client_address[0], self.command, name, code)
    do_GET = do_POST = serve


class Server(ThreadingHTTPServer):
    daemon_threads = True; request_queue_size = 32; MOST, EACH, LIFE = 40, 12, 60

    def __init__(self, addr, access, device, cert, key):
        self.access, self.device, self.routes = access, device, routes(access, device); self.open = {}; self.olock = threading.Lock()
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); self.tls.minimum_version = ssl.TLSVersion.TLSv1_2; self.tls.load_cert_chain(cert, key)
        super().__init__(addr, Handler)

    def process_request(self, sock, addr):
        with self.olock:
            full = sum(self.open.values()) >= self.MOST or self.open.get(addr[0], 0) >= self.EACH
            if not full: self.open[addr[0]] = self.open.get(addr[0], 0) + 1
        if full: self.shutdown_request(sock)
        else: super().process_request(sock, addr)

    def process_request_thread(self, sock, addr):
        """Everything slow, the TLS handshake included, happens in this connection's own thread, with a time limit."""
        def cut():
            for s in box:
                try: s.shutdown(socket.SHUT_RDWR)
                except OSError: pass
        box = [sock]; t = threading.Timer(self.LIFE, cut); t.daemon = True; t.start()
        try:
            sock.settimeout(8); s = self.tls.wrap_socket(sock, server_side=True, do_handshake_on_connect=False); box.append(s); s.do_handshake(); self.finish_request(s, addr)
        except (OSError, ValueError): pass
        finally:
            t.cancel()
            for s in reversed(box):
                try: s.close()
                except OSError: pass
            with self.olock:
                self.open[addr[0]] -= 1
                if not self.open[addr[0]]: del self.open[addr[0]]

    def handle_error(self, request, client_address): log("connection error:", sys.exc_info()[0].__name__)


if __name__ == "__main__":
    os.umask(0o077); state = os.environ.get("STATE_DIRECTORY", "/var/lib/birdy"); run = os.environ.get("RUNTIME_DIRECTORY", "/run/birdy")
    s = Server(("0.0.0.0", PORT), Access(state, run), Device(state), os.path.join(state, "cert.pem"), os.path.join(state, "key.pem"))
    log("Birdy admin on port", PORT, "version", s.device.version); s.serve_forever()
