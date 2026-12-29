"""The root helper's checks and Wi-Fi logic, against a pretend NetworkManager."""
import importlib.machinery, importlib.util, io, json, os, re, sys, tempfile, unittest
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "putt-ui", "birdy-admin")


class FakeNM:
    """Saved networks, networks in range, and what happens when Birdy tries to join each."""
    def __init__(self, h, dir_):
        self.h = h; self.t = 0.; self.saved = {}; self.n = 0; self.air = {}; self.on = None; self.result = {}; self.calls = []; self.dir = dir_; self.ups = []; self.lastscan = 0; self.wired = False; self.at = []; self.iw = None
        self.add("birdy-hotspot", b"Birdy", "u-hot", mode="ap")
    def add(self, id_, ssid, uuid, mode="infrastructure", priority=0, psk=None): self.n += 1; self.saved["/s/%d" % self.n] = dict(id=id_, ssid=ssid, uuid=uuid, mode=mode, priority=priority, psk=psk); return uuid
    def tick(self, s):
        self.t += s
        for when, f in [a for a in self.at if a[0] <= self.t]: self.at.remove((when, f)); f()
    def cur(self): return next((e for e in self.saved.values() if e["uuid"] == self.on), None)
    def objects(self):
        aps = {"/ap/%d" % i: {"AccessPoint": {"Ssid": list(s), "Strength": g, "Flags": 1, "WpaFlags": 0, "RsnFlags": 0, "LastSeen": 10 ** 9}} for i, (s, g) in enumerate(self.air.items())}
        c = self.cur(); path = next((p for p, e in self.saved.items() if e["uuid"] == self.on), "/")
        o = {p: {"Settings.Connection": {}} for p in self.saved}; o.update(aps)
        o["/d/w"] = {"Device": {"Interface": "wlan0", "State": 100 if c else 30, "ActiveConnection": "/a" if c else "/", "Ip4Config": "/ip" if c else "/", "DeviceType": 2},
                     "Device.Wireless": {"AccessPoints": list(aps), "LastScan": self.lastscan, "ActiveAccessPoint": next((p for p, a in aps.items() if c and bytes(a["AccessPoint"]["Ssid"]) == c["ssid"]), "/")}}
        o["/d/e"] = {"Device": {"Interface": "eth0", "State": 100 if self.wired else 20, "ActiveConnection": "/", "Ip4Config": "/ip" if self.wired else "/", "DeviceType": 1}, "Device.Wired": {}}
        o["/a"] = {"Connection.Active": {"Connection": path}}; o["/ip"] = {"IP4Config": {"AddressData": [{"address": {"data": "192.168.1.5"}}]}}; return o
    def settings(self, p):
        e = self.saved[p]; return {"connection": {"id": e["id"], "uuid": e["uuid"], "autoconnect-priority": e["priority"]}, "802-11-wireless": {"ssid": list(e["ssid"]), "mode": e["mode"]}}
    def nmcli(self, *a, timeout=0):
        self.calls.append(a); self.tick(.2)
        if a[:3] == ("dev", "wifi", "rescan"): self.lastscan += 1; return 0, "", ""
        if a[:2] == ("con", "load"): return self.load(a[2])
        if a[:3] == ("con", "delete", "uuid"): self.saved = {p: e for p, e in self.saved.items() if e["uuid"] != a[3]}; return 0, "", ""
        if "up" in a:
            u = a[a.index("uuid") + 1]; e = next(e for e in self.saved.values() if e["uuid"] == u); self.ups.append(e["ssid"]); self.on = None; self.tick(3)
            err = self.result.get(e["ssid"]) or (None if e["mode"] == "ap" or e["ssid"] in self.air else "Error: Connection activation failed: The Wi-Fi network could not be found")
            if err: return 4, "", err
            self.on = u; return 0, "", ""
        raise AssertionError(a)
    def load(self, path):
        d, sec = {}, None
        for l in open(path, encoding="ascii"):
            l = l.rstrip("\n")
            if l.startswith("["): sec = l
            elif "=" in l: k, v = l.split("=", 1); assert (sec, k) not in d; d[sec, k] = v
        ssid = bytes(int(x) for x in d["[wifi]", "ssid"].split(";") if x); u = d["[connection]", "uuid"]
        self.saved = {p: e for p, e in self.saved.items() if e["uuid"] != u}; psk = d.get(("[wifi-security]", "psk"))
        self.add(d["[connection]", "id"], ssid, u, priority=int(d["[connection]", "autoconnect-priority"]), psk=psk and re.sub(r"\\(.)", lambda m: {"s": " "}.get(m[1], m[1]), psk)); return 0, "", ""


class Base(unittest.TestCase):
    def setUp(self):
        l = importlib.machinery.SourceFileLoader("birdy_helper", SRC); self.h = h = importlib.util.module_from_spec(importlib.util.spec_from_loader("birdy_helper", l)); l.exec_module(h)
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.addCleanup(lambda: h._lock and h._lock.close())
        h.RUN, h.KEYFILES = os.path.join(t.name, "run"), os.path.join(t.name, "keys"); os.mkdir(h.RUN); os.mkdir(h.KEYFILES); self.nm = nm = FakeNM(h, t.name)
        h.objects, h.settings, h.nmcli, h.now, h.sleep, h.iw_scan = nm.objects, nm.settings, nm.nmcli, lambda: nm.t, nm.tick, lambda: nm.iw; self.out = []; h.tell = self.out.append
        self.sys = []; h.run = lambda cmd, timeout: (self.sys.append(cmd), (0, "", ""))[1]
        self.home = nm.add("netplan-wlan0-Home", b"Home", "u-home"); nm.air = {b"Home": 70}; nm.on = "u-home"
    def cmd(self, *argv, data=None):
        self.out.clear(); err = io.StringIO(); old, sys.stderr = sys.stderr, err
        try: self.h.main(list(argv), io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode()))
        finally: sys.stderr = old
        self.err = err.getvalue(); return self.out[-1]
    def join(self, ssid, wait=0): j = self.cmd("wifi-join", data={"ssid": ssid, "wait_s": wait}); self.h._lock and self.h._lock.close(); self.h._lock = None; return j


class Checks(Base):
    def test_only_fixed_commands(self):
        for a in ([], ["rm"], ["wifi-status", "x"], ["restart; ls"], ["--help"]): self.assertEqual(self.cmd(*a)["error"], "bad_request")
        self.assertEqual(self.sys, [])
    def test_power(self):
        for c in ("restart", "shutdown", "restart-services"): self.assertEqual(self.cmd(c), {"ok": True})
        self.assertEqual([c[1] for c in self.sys], ["reboot", "poweroff", "restart"])
    def test_odd_names_are_saved_exactly(self):
        for s in ('a"b\'c', "two\nlines", "[wifi]\npsk=x", "x;reboot;", "$(reboot)`id`", "Müllers Café", "高尔夫", " lead and trail ", "\\s\\n", "-h", "../../etc/x", "a:b%s%n"):
            self.assertEqual(self.cmd("wifi-save", data={"ssid": s, "password": "p;[] \\s\"'x"}), {"ok": True}, s)
            e = next(e for e in self.nm.saved.values() if e["ssid"] == s.encode()); self.assertEqual(e["psk"], "p;[] \\s\"'x")
        self.assertIn("高尔夫", [n["ssid"] for n in self.cmd("wifi-status")["networks"]])
        self.assertTrue(all(f.startswith("birdy-wifi-") for f in os.listdir(self.h.KEYFILES)))
    def test_password_never_on_a_command_line(self):
        self.cmd("wifi-save", data={"ssid": "N", "password": "hunter2hunter2"}); self.assertNotIn("hunter2", repr(self.nm.calls) + repr(self.sys) + repr(self.out) + self.err)
    def test_bad_values(self):
        ok = {"ssid": "N", "password": "12345678"}
        for d in (None, [], "x", {}, {"ssid": "N"}, dict(ok, ssid=""), dict(ok, ssid="é" * 17), dict(ok, ssid=5), dict(ok, ssid="Birdy"), dict(ok, ssid="\ud800"), dict(ok, password="short"), dict(ok, password="x" * 64), dict(ok, password="abc\ndefgh"), dict(ok, password="pässword1"),
                  dict(ok, password=12345678), dict(ok, priority=101), dict(ok, priority=1.5), dict(ok, priority=True), dict(ok, priority="1"), b"{", b"[" * 4000, b" " * 5000): self.assertEqual(self.cmd("wifi-save", data=d)["error"], "bad_request", d)
        for w in (-1, 301, "5", None, True): self.assertEqual(self.cmd("wifi-join", data={"ssid": "Home", "wait_s": w})["error"], "bad_request", w)
        self.assertEqual(os.listdir(self.h.KEYFILES), [])
    def test_open_and_hex(self):
        self.cmd("wifi-save", data={"ssid": "Open", "password": None, "priority": -5}); self.cmd("wifi-save", data={"ssid": "Hex", "password": "aB" * 32})
        e = {e["ssid"]: e for e in self.nm.saved.values()}; self.assertIsNone(e[b"Open"]["psk"]); self.assertEqual((e[b"Open"]["priority"], e[b"Hex"]["psk"]), (-5, "aB" * 32))
    def test_save_replaces(self):
        for pw in ("first-pass", "second-pass"): self.cmd("wifi-save", data={"ssid": "N", "password": pw})
        self.assertEqual([e["psk"] for e in self.nm.saved.values() if e["ssid"] == b"N"], ["second-pass"])
    def test_saving_the_network_in_use_keeps_the_connection(self):
        self.cmd("wifi-save", data={"ssid": "Home", "password": "new-password"}); self.assertEqual((self.nm.on, self.nm.ups), ("u-home", [])); self.assertIn("u-home", [e["uuid"] for e in self.nm.saved.values()])
        self.assertEqual([n["ssid"] for n in self.cmd("wifi-status")["networks"]], ["Home"])
        self.nm.on = None; self.cmd("wifi-status"); self.assertEqual([e["psk"] for e in self.nm.saved.values() if e["ssid"] == b"Home"], ["new-password"])      # the old entry goes once it isn't in use
    def test_a_save_that_fails_leaves_nothing(self):
        self.nm.load = lambda p: (0, "", ""); self.assertEqual(self.cmd("wifi-save", data={"ssid": "N", "password": "12345678"})["error"], "failed"); self.assertEqual(os.listdir(self.h.KEYFILES), [])
    def test_forget(self):
        self.assertEqual(self.cmd("wifi-forget", data={"ssid": "Home"})["error"], "in_use"); self.assertEqual(self.cmd("wifi-forget", data={"ssid": "Nope"})["error"], "not_found"); self.assertEqual(self.cmd("wifi-forget", data={"ssid": "Birdy"})["error"], "not_found")
        self.nm.add("x", b"Old", "u-old"); self.assertEqual(self.cmd("wifi-forget", data={"ssid": "Old"}), {"ok": True}); self.assertNotIn(b"Old", [e["ssid"] for e in self.nm.saved.values()])
    def test_status_and_scan(self):
        s = self.cmd("wifi-status"); self.assertEqual((s["mode"], s["ssid"], s["signal"], s["wired"], s["networks"], s["job"]), ("client", "Home", 70, False, [{"ssid": "Home", "priority": 0}], None))
        self.nm.on = "u-hot"; self.nm.wired = True; s = self.cmd("wifi-status"); self.assertEqual((s["mode"], s["ssid"], s["signal"], s["wired"]), ("hotspot", "Birdy", None, True))
        self.nm.on = None; s = self.cmd("wifi-status"); self.assertEqual((s["mode"], s["ssid"], s["signal"]), ("none", None, None))
        self.nm.air = {b"Home": 40, b"Birdy": 90, b"Loud": 80, b"": 99, b"\xff": 99}; self.assertEqual(self.cmd("wifi-scan"), {"networks": [{"ssid": "Loud", "signal": 80, "secure": True}, {"ssid": "Home", "signal": 40, "secure": True}]})
    def test_iw_output(self):
        h = self.h; l = importlib.machinery.SourceFileLoader("h2", SRC); h = importlib.util.module_from_spec(importlib.util.spec_from_loader("h2", l)); l.exec_module(h)
        h.run = lambda c, t: (0, "BSS aa:bb(on wlan0)\n\tcapability: ESS Privacy (0x0411)\n\tsignal: -55.00 dBm\n\tSSID: Caf\\xc3\\xa9 1\n\tRSN:\t * Version: 1\nBSS cc:dd(on wlan0)\n\tsignal: -90.00 dBm\n\tSSID: Open\n", ""); self.assertEqual(h.iw_scan(), [("Café 1".encode(), 90, True), (b"Open", 20, False)])


class Joining(Base):
    def setUp(self): super().setUp(); self.nm.add("n", b"OpenFlight", "u-of")
    def test_success(self): self.nm.air[b"OpenFlight"] = 60; j = self.join("OpenFlight"); self.assertEqual((j["state"], j["error"], self.nm.on), ("joined", None, "u-of")); self.assertEqual(self.cmd("wifi-status")["job"], j)
    def test_already_there(self): self.assertEqual(self.join("Home")["state"], "joined"); self.assertEqual(self.nm.ups, [])
    def test_not_saved(self): self.assertEqual(self.join("Nope")["error"], "not_found")
    def test_never_in_range_stays_put(self):
        t = self.nm.t; j = self.join("OpenFlight", 60); self.assertEqual((j["state"], j["error"], self.nm.on, self.nm.ups), ("failed", "out_of_range", "u-home", [])); self.assertTrue(60 <= self.nm.t - t < 75, self.nm.t - t)
    def test_no_wait(self): j = self.join("OpenFlight"); self.assertEqual((j["error"], self.nm.on, self.nm.ups), ("out_of_range", "u-home", [])); self.assertLess(self.nm.t, 10)
    def test_appears_later(self):
        self.nm.at = [(33, lambda: self.nm.air.update({b"OpenFlight": 50}))]; j = self.join("OpenFlight", 120); self.assertEqual((j["state"], self.nm.on), ("joined", "u-of")); self.assertLess(self.nm.t, 48)
    def test_wrong_password_goes_back(self):
        self.nm.air[b"OpenFlight"] = 60; self.nm.result[b"OpenFlight"] = "Error: Connection activation failed: Secrets were required, but not provided"
        j = self.join("OpenFlight"); self.assertEqual((j["state"], j["error"], self.nm.on), ("failed", "wrong_password", "u-home")); self.assertEqual(self.nm.ups, [b"OpenFlight", b"Home"])
    def test_no_address(self):
        self.nm.air[b"OpenFlight"] = 60; self.nm.result[b"OpenFlight"] = "Error: Connection activation failed: IP configuration could not be reserved (no available address, timeout, etc.)"; self.assertEqual(self.join("OpenFlight")["error"], "no_address"); self.assertEqual(self.nm.on, "u-home")
    def test_falls_to_another_then_the_hotspot(self):
        self.nm.add("w", b"Work", "u-work"); self.nm.air = {b"OpenFlight": 60, b"Work": 30, b"Home": 70}; self.nm.result = {b"OpenFlight": "x", b"Home": "x"}
        self.join("OpenFlight"); self.assertEqual((self.nm.on, self.nm.ups), ("u-work", [b"OpenFlight", b"Home", b"Work"]))
        self.nm.result[b"Work"] = "x"; self.nm.on = "u-home"; self.nm.ups = []; j = self.join("OpenFlight"); self.assertEqual((self.nm.on, self.nm.ups[-1]), ("u-hot", b"Birdy")); self.assertIn("own Wi-Fi", j["message"])
    def test_current_network_disappears_while_waiting(self):
        def gone(): self.nm.on = None; self.nm.air.pop(b"Home")
        self.nm.at = [(20, gone), (50, lambda: self.nm.air.update({b"OpenFlight": 50}))]; self.assertEqual(self.join("OpenFlight", 120)["state"], "joined"); self.assertEqual(self.nm.ups, [b"OpenFlight"])
        self.nm.on = "u-home"; self.nm.air = {b"Home": 60}; self.nm.ups = []; self.nm.at = [(self.nm.t + 10, gone)]; t = self.nm.t; self.assertEqual(self.join("OpenFlight", 60)["error"], "out_of_range"); self.assertEqual(self.nm.on, "u-hot"); self.assertGreater(self.nm.t - t, 60)
    def test_from_its_own_wifi(self):
        self.nm.on = "u-hot"; j = self.join("OpenFlight", 30); self.assertEqual((j["error"], self.nm.on), ("out_of_range", "u-hot"))
        self.nm.iw = [(b"OpenFlight", 60, True)]; self.nm.air = {b"OpenFlight": 60}; t = self.nm.t; self.assertEqual(self.join("OpenFlight", 100)["state"], "joined"); self.assertLess(self.nm.t - t, 10)
    def test_a_slip_still_goes_back(self):
        self.nm.air[b"OpenFlight"] = 60; real = self.h.connect; self.h.connect = lambda e: real(e) if e["ssid"] != b"OpenFlight" else (setattr(self.nm, "on", None), 1 / 0); j = self.join("OpenFlight"); self.assertEqual((j["error"], self.nm.on), ("other", "u-home"))
    @unittest.skipUnless(os.name == "posix", "needs Linux file locks")
    def test_lock_is_seen(self):
        import fcntl
        with open(os.path.join(self.h.RUN, "lock"), "a") as f: fcntl.flock(f, fcntl.LOCK_EX); self.assertTrue(self.cmd("wifi-status")["locked"]); self.assertEqual(self.join("OpenFlight")["error"], "other")
        self.assertFalse(self.cmd("wifi-status")["locked"])


if __name__ == "__main__": unittest.main()
