"""The HTTPS service, over real TLS, with a pretend root helper."""
import contextlib, http.client, importlib, io, json, os, socket, ssl, subprocess, sys, tempfile, threading, time, types, unittest, urllib.request
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); UI = os.path.join(HERE, "..", "putt-ui"); sys.path.insert(0, UI)
import birdy_admin as A
A.HELPER = [sys.executable, os.path.join(HERE, "fake_helper.py")]
TLS = tempfile.TemporaryDirectory(); CERT, KEY = os.path.join(TLS.name, "c.pem"), os.path.join(TLS.name, "k.pem")
def setUpModule(): subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "30", "-subj", "/CN=openflight-birdy", "-keyout", KEY, "-out", CERT], check=True, capture_output=True)
def tearDownModule(): TLS.cleanup()


class Base(unittest.TestCase):
    PAIRED = True
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup); self.d = t.name; os.environ["FAKE_DIR"] = self.d; self.state, self.run_ = os.path.join(self.d, "state"), os.path.join(self.d, "run"); self.repo = os.path.join(self.d, "repo")
        for p in (self.state, self.run_, os.path.join(self.repo, "putt-ui")): os.makedirs(p)
        for p, s in ((os.path.join(self.state, "id"), "3f9c0a7be1d24c55"), (os.path.join(self.repo, "VERSION"), "1.1.0\n")): open(p, "w").write(s)
        self.net(mode="client", ssid="Home", signal=71, wired=False, networks=[{"ssid": "Home", "priority": 0}, {"ssid": "OpenFlight", "priority": 0}], job=None)
        self.t = 1000.; self.wall = 1.8e9; self.log = io.StringIO(); r = contextlib.redirect_stdout(self.log); r.__enter__(); self.addCleanup(r.__exit__, None, None, None); self.srv = None; self.start(); self.addCleanup(self.stop); self.key = None
        if self.PAIRED: self.key = self.call("POST", "pair", {"name": "OpenFlight Manager"})[1]["key"]
    def net(self, **k): p = os.path.join(self.d, "net.json"); o = json.load(open(p)) if os.path.exists(p) else {}; o.update(k); json.dump(o, open(p, "w"))
    def start(self):
        self.acc = A.Access(self.state, self.run_, lambda: self.t, lambda: self.wall); self.dev = A.Device(self.state, self.repo, delay=.05); self.srv = A.Server(("127.0.0.1", 0), self.acc, self.dev, CERT, KEY); self.port = self.srv.server_address[1]; threading.Thread(target=self.srv.serve_forever, args=(.02,), daemon=True).start()
    def stop(self): self.srv.shutdown(); self.srv.server_close()
    def restart(self): self.stop(); self.start()
    def raw(self, method, path, body=None, headers=()):
        c = ssl.create_default_context(cafile=CERT); c.check_hostname = False; h = http.client.HTTPSConnection("127.0.0.1", self.port, context=c, timeout=10)
        try: h.request(method, path, body, dict(headers)); r = h.getresponse(); return r.status, r.read(), r.headers
        finally: h.close()
    def call(self, method, name, d=None, key=0):
        key = self.key if key == 0 else key; h = {"Authorization": "Bearer " + key} if key else {}
        if method == "POST": h["Content-Type"] = "application/json"
        s, b, hd = self.raw(method, "/api/v1/" + name, json.dumps(d) if method == "POST" else None, h); self.assertEqual((hd["Cache-Control"], hd["Content-Type"], hd["Access-Control-Allow-Origin"]), ("no-store", "application/json", None)); return s, json.loads(b)
    def err(self, r, status, code): self.assertEqual((r[0], r[1].get("error")), (status, code)); self.assertTrue(r[1]["message"])
    def calls(self): p = os.path.join(self.d, "calls.txt"); return [json.loads(l) for l in open(p)] if os.path.exists(p) else []
    def wait(self, f):
        for _ in range(200):
            if f(): return
            time.sleep(.03)
        self.fail("never happened")


class Pairing(Base):
    PAIRED = False
    def pair(self): return self.call("POST", "pair", {"name": "M"}, None)
    def later_boot(self):
        """Paired before, and now started again."""
        self.assertEqual(self.pair()[0], 200); self.stop(); os.unlink(os.path.join(self.run_, "boot.json")); self.t = 20.; self.start()
    def test_new_birdy_stays_open(self): self.t += 9999; self.assertEqual(self.call("GET", "pair"), (200, {"open": True, "seconds_left": None})); s, r = self.pair(); self.assertEqual((s, r["id"], r["name"], len(r["key"])), (200, "3f9c0a7be1d24c55", "Birdy", 64)); self.assertEqual(self.call("GET", "wifi", key=r["key"])[0], 200)
    def test_one_pairing_closes_it(self): self.pair(); self.err(self.pair(), 403, "pairing_closed"); self.assertEqual(self.call("GET", "pair")[1], {"open": False, "seconds_left": 0}); self.restart(); self.err(self.pair(), 403, "pairing_closed")
    def test_open_for_120_seconds(self):
        self.later_boot(); self.assertEqual(self.call("GET", "pair")[1], {"open": True, "seconds_left": 120}); self.t += 119; self.assertEqual(self.call("GET", "pair")[1], {"open": True, "seconds_left": 1}); self.t += 1; self.assertFalse(self.call("GET", "pair")[1]["open"]); self.err(self.pair(), 403, "pairing_closed")
    def test_service_restart_does_not_reopen(self): self.later_boot(); self.t += 121; self.restart(); self.err(self.pair(), 403, "pairing_closed")
    def test_unpairing_does_not_reopen_for_good(self): k = self.pair()[1]["key"]; self.call("POST", "unpair", {}, k); self.stop(); os.unlink(os.path.join(self.run_, "boot.json")); self.start(); self.t += 121; self.err(self.pair(), 403, "pairing_closed")
    def test_password_ends_the_open_state(self):
        self.assertEqual(self.call("POST", "password", {"password": "correct horse"}, None), (200, {"ok": True})); self.t += 121; self.assertFalse(self.call("GET", "pair")[1]["open"]); self.err(self.call("POST", "password", {"password": "another one"}, None), 401, "unauthorized")
    def test_password_needs_pairing_open(self): self.later_boot(); self.t += 121; self.err(self.call("POST", "password", {"password": "correct horse"}, None), 401, "unauthorized")
    def test_names(self):
        for n in (None, "", " ", 5, "x" * 65, "a\nb"): self.err(self.call("POST", "pair", {"name": n}, None), 400, "bad_request")
    def test_eight_keys(self):
        ks = []
        for _ in range(9): self.acc.boot["paired"] = False; self.acc.boot["start"] = self.t; ks.append(self.pair()[1]["key"])
        self.assertEqual([self.call("GET", "wifi", key=k)[0] for k in ks], [401] + [200] * 8); self.assertFalse(any(k in open(os.path.join(self.state, "keys.json")).read() for k in ks))
    def test_two_at_once(self):
        r = []; ts = [threading.Thread(target=lambda: r.append(self.pair()[0])) for _ in range(6)]; [t.start() for t in ts]; [t.join() for t in ts]; self.assertEqual(sorted(r), [200] + [403] * 5)


class Api(Base):
    def test_every_address_needs_a_key(self):
        gone = self.key; self.acc.boot["paired"] = False; self.acc.boot["start"] = self.t; self.key = self.call("POST", "pair", {"name": "2"})[1]["key"]; self.assertEqual(self.call("POST", "unpair", {}, gone), (200, {"ok": True})); n = 0
        for (m, p), (need, _, _) in self.srv.routes.items():
            if not need: self.assertIn(p, ("pair", "login", "password")); continue
            for k in (None, "0" * 64, gone, "x", gone[:-1]): self.err(self.call(m, p, {}, k), 401, "unauthorized"); n += 1
        self.assertEqual(n, 12 * 5)
        for h in ("Basic " + self.key, self.key, "Bearer", "Bearer " + self.key.upper()): self.assertEqual(self.raw("GET", "/api/v1/wifi", None, {"Authorization": h})[0], 401)
    def test_malformed(self):
        h = {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"}
        for body, hd in ((b"{", h), (b"[]", h), (b"", h), (b"[" * 4000, h), (b'{"ssid":"%s"}' % (b"x" * 5000), h), (b"{}", dict(h, **{"Content-Type": "text/plain"}))): s, b, _ = self.raw("POST", "/api/v1/wifi/save", body, hd); self.assertEqual((s, json.loads(b)["error"]), (400, "bad_request"), body[:20])
        for m, p in (("GET", "/api/v1/nope"), ("GET", "/nope"), ("GET", "/api/v1/unpair"), ("POST", "/"), ("GET", "/../../etc/passwd")): s, b, _ = self.raw(m, p, b"{}" if m == "POST" else None, h); self.assertEqual((s, json.loads(b)["error"]), (404, "not_found"), p)
        self.assertEqual(self.raw("DELETE", "/api/v1/wifi", None, h)[0], 400)
    def test_system(self): s, r = self.call("GET", "system"); self.assertEqual((s, r["id"], r["name"], r["version"]), (200, "3f9c0a7be1d24c55", "Birdy", "1.1.0")); self.assertEqual(set(r), {"id", "name", "version", "commit", "hostname", "model", "temp_c", "uptime_s"})
    def test_power(self):
        for p in ("restart", "shutdown"): self.assertEqual(self.call("POST", "system/" + p, {}), (202, {"ok": True})); self.wait(lambda: [[p], {}] in self.calls())
    def test_wifi(self):
        s, r = self.call("GET", "wifi"); self.assertEqual((s, set(r)), (200, {"mode", "ssid", "signal", "wired", "networks", "job"})); self.assertEqual(self.call("GET", "wifi/scan")[1], {"networks": [{"ssid": "Home", "signal": 71, "secure": True}]})
        for n in ('q"\'', "a\nb", "x;reboot", "Café 高"): self.assertEqual(self.call("POST", "wifi/save", {"ssid": n, "password": "secret123"}), (200, {"ok": True})); self.assertEqual(self.calls()[-1], [["wifi-save"], {"ssid": n, "password": "secret123", "priority": 0}])
        self.err(self.call("POST", "wifi/save", {"ssid": "N"}), 400, "bad_request"); self.err(self.call("POST", "wifi/forget", {"ssid": "Home"}), 409, "in_use")
    def test_join(self):
        self.err(self.call("POST", "wifi/join", {"ssid": "Nope"}), 404, "not_found"); self.err(self.call("POST", "wifi/join", {"ssid": "Home", "wait_s": 301}), 400, "bad_request")
        self.assertEqual(self.call("POST", "wifi/join", {"ssid": "OpenFlight", "wait_s": 9}), (202, {"ok": True})); self.assertIn(self.call("GET", "wifi")[1]["job"]["state"], ("waiting", "joining")); self.err(self.call("POST", "wifi/join", {"ssid": "OpenFlight"}), 409, "busy"); self.err(self.call("POST", "update/check", {}), 409, "busy"); self.err(self.call("POST", "wifi/forget", {"ssid": "OpenFlight"}), 409, "busy")
        self.wait(lambda: self.call("GET", "wifi")[1]["job"]["state"] == "joined"); self.assertIn([["wifi-join"], {"ssid": "OpenFlight", "wait_s": 9}], self.calls()); self.wait(lambda: not self.dev.joining)
        self.net(result=["failed", "wrong_password"]); self.call("POST", "wifi/join", {"ssid": "OpenFlight"}); self.wait(lambda: self.call("GET", "wifi")[1]["job"]["state"] == "failed"); self.assertEqual(self.call("GET", "wifi")[1]["job"]["error"], "wrong_password")
    def test_join_where_it_is(self): self.assertEqual(self.call("POST", "wifi/join", {"ssid": "Home"})[0], 202); self.assertEqual(self.call("GET", "wifi")[1]["job"], {"ssid": "Home", "state": "joined", "error": None, "message": ""})
    def test_join_across_a_service_restart(self):
        self.net(job={"ssid": "OpenFlight", "state": "waiting", "error": None, "message": ""}, locked=True); self.restart(); self.assertEqual(self.call("GET", "wifi")[1]["job"]["state"], "waiting"); self.err(self.call("POST", "wifi/join", {"ssid": "OpenFlight"}), 409, "busy")
        self.net(locked=False); self.assertEqual(self.call("GET", "wifi")[1]["job"]["state"], "failed"); self.assertEqual(self.call("POST", "wifi/join", {"ssid": "OpenFlight"})[0], 202); self.wait(lambda: not self.dev.joining)
    def test_login(self):
        self.err(self.call("POST", "login", {"password": "correct horse"}, None), 401, "unauthorized"); self.err(self.call("POST", "password", {"password": "short"}), 400, "bad_request"); self.assertEqual(self.call("POST", "password", {"password": "correct horse"})[0], 200)
        k = self.call("POST", "login", {"password": "correct horse"}, None)[1]["key"]; self.assertEqual(self.call("GET", "wifi", key=k)[0], 200); self.restart(); self.assertEqual(self.call("GET", "wifi", key=k)[0], 200); self.wall += 31 * 86400; self.err(self.call("GET", "wifi", key=k), 401, "unauthorized"); self.assertEqual(self.call("GET", "wifi")[0], 200)
        for _ in range(4): self.err(self.call("POST", "login", {"password": "wrong wrong"}, None), 401, "unauthorized")
        self.call("POST", "login", {"password": "correct horse"}, None)
        for _ in range(5): self.err(self.call("POST", "login", {"password": "wrong wrong"}, None), 401, "unauthorized")
        self.err(self.call("POST", "login", {"password": "correct horse"}, None), 429, "too_many"); self.t += 61; self.assertEqual(self.call("POST", "login", {"password": "correct horse"}, None)[0], 200)
    def test_new_password_signs_others_out(self): self.call("POST", "password", {"password": "correct horse"}); a, b = (self.call("POST", "login", {"password": "correct horse"}, None)[1]["key"] for _ in "ab"); self.call("POST", "password", {"password": "battery staple"}, a); self.assertEqual([self.call("GET", "wifi", key=k)[0] for k in (a, b, self.key)], [200, 401, 200])
    def test_nothing_secret_in_the_log(self):
        self.call("POST", "password", {"password": "web-pass-SECRET"}); k = self.call("POST", "login", {"password": "web-pass-SECRET"}, None)[1]["key"]; self.call("POST", "login", {"password": "web-pass-WRONG"}, None); self.call("POST", "wifi/save", {"ssid": "N", "password": "wifi-SECRET"}); self.raw("GET", "/api/v1/wifi?key=" + k); self.raw("GET", "/" + k); self.acc.login = lambda p: {}[p]; self.call("POST", "login", {"password": "crash-SECRET"}, None)
        l = self.log.getvalue(); self.assertIn("login 500", l); self.assertFalse([s for s in ("SECRET", "WRONG", k, self.key) if s in l], l)
        everything = "".join(open(os.path.join(self.state, f)).read() for f in os.listdir(self.state)); self.assertFalse([s for s in ("SECRET", k, self.key) if s in everything])
    def test_stuck_clients_do_not_block(self):
        socks = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(10)]; t = time.time(); self.assertEqual(self.call("GET", "wifi")[0], 200); self.assertLess(time.time() - t, 2); [s.close() for s in socks]
        self.wait(lambda: not self.srv.open); many = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(30)]; time.sleep(.3); self.assertLessEqual(self.srv.open["127.0.0.1"], 12); [s.close() for s in many]; self.wait(lambda: not self.srv.open); self.assertEqual(self.call("GET", "wifi")[0], 200)
    def test_plain_http_and_old_tls(self):
        with self.assertRaises((http.client.HTTPException, OSError)): c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5); c.request("GET", "/api/v1/pair"); c.getresponse()
        self.assertEqual(self.srv.tls.minimum_version, ssl.TLSVersion.TLSv1_2)
    def test_page(self):
        s, b, h = self.raw("GET", "/"); self.assertEqual(s, 200); self.assertIn(b'data-password="none"', b); self.assertIn("frame-ancestors 'none'", h["Content-Security-Policy"]); self.assertNotIn(b"innerHTML", b); self.call("POST", "password", {"password": "correct horse"}); self.assertIn(b'data-password="set"', self.raw("GET", "/")[1])
    def test_update_states(self):
        self.assertEqual(self.call("GET", "update")[1], {"state": "idle", "version": "1.1.0", "latest": None, "available": False, "message": ""}); p = os.path.join(self.repo, "putt-ui", "birdy_update.py"); u = os.path.join(self.state, "update.json").replace("\\", "/")
        open(p, "w").write("import time,json;time.sleep(.6);json.dump({'state':'done','latest':'1.2.0','available':False,'message':'ok'},open(%r,'w'))" % u)
        self.assertEqual(self.call("POST", "update/start", {}), (202, {"ok": True})); self.assertEqual(self.call("GET", "update")[1]["state"], "updating"); self.err(self.call("POST", "update/start", {}), 409, "busy"); self.err(self.call("POST", "wifi/join", {"ssid": "OpenFlight"}), 409, "busy"); self.err(self.call("POST", "system/restart", {}), 409, "busy")
        self.wait(lambda: self.call("GET", "update")[1]["state"] == "done"); self.restart(); self.assertEqual(self.call("GET", "update")[1]["latest"], "1.2.0"); open(p, "w").write("raise SystemExit"); self.call("POST", "update/check", {}); self.wait(lambda: self.call("GET", "update")[1]["state"] == "failed")
    def test_power_lost_during_an_update(self):
        p = os.path.join(self.repo, "putt-ui", "birdy_update.py"); open(p, "w").write("import sys;open(sys.argv[2]+'/ran','w').write(sys.argv[1])"); A.put_json(os.path.join(self.state, "update.json"), {"state": "updating", "from": "abc"}); self.restart(); self.wait(lambda: os.path.exists(os.path.join(self.state, "ran"))); self.dev.up.wait(); self.assertEqual(open(os.path.join(self.state, "ran")).read(), "resume")


class Page8080(unittest.TestCase):
    """What the putting page answers, without a camera."""
    def test_info(self):
        for m in ("numpy", "simplejpeg", "aim", "track"):
            f = types.ModuleType(m); f.ones = lambda *a: []; f.uint8 = 0; f.ndarray = object; sys.modules.setdefault("_real_" + m, sys.modules.get(m)); sys.modules[m] = f
        try: U = importlib.import_module("setup_ui")
        finally:
            for m in ("numpy", "simplejpeg", "aim", "track"):
                r = sys.modules.pop("_real_" + m); sys.modules.pop(m)
                if r: sys.modules[m] = r
        with tempfile.TemporaryDirectory() as d:
            U.STATE = d; s = U.ThreadingHTTPServer(("127.0.0.1", 0), U.Handler); threading.Thread(target=s.serve_forever, daemon=True).start()
            def get(p, body=None):
                c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5); c.request("POST" if body else "GET", p, body, {"Content-Type": "application/json"} if body else {}); r = c.getresponse(); b = json.loads(r.read()); c.close(); return r.status, b
            self.assertEqual(get("/api/v1/info")[0], 404); open(os.path.join(d, "id"), "w").write("3f9c0a7be1d24c55\n"); v = open(os.path.join(HERE, "..", "VERSION")).read().strip()
            self.assertEqual(get("/api/v1/info"), (200, {"device": "birdy", "api": 1, "id": "3f9c0a7be1d24c55", "name": "Birdy", "version": v, "admin_port": 8443})); self.assertEqual(U.S["want"], 0.0)
            for p in ("wifi", "system", "pair"): self.assertEqual(get("/api/v1/" + p)[0], 404)
            for p in ("pair", "login", "password", "wifi/save"): self.assertEqual(get("/api/v1/" + p, '{"password":"secret123"}')[0], 404)
            s.shutdown(); s.server_close()


if __name__ == "__main__": unittest.main()
