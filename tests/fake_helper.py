"""Stands in for the root helper: answers from a JSON file and writes down what it was asked."""
import json, os, sys, time
d = os.environ["FAKE_DIR"]; cmd = sys.argv[1]; data = json.loads(sys.stdin.read() or "null"); path = os.path.join(d, "net.json"); n = json.load(open(path))
with open(os.path.join(d, "calls.txt"), "a") as f: f.write(json.dumps([sys.argv[1:], data]) + "\n")
def out(o): print(json.dumps(o), flush=True)
def save(): json.dump(n, open(path + ".new", "w")); os.replace(path + ".new", path)
if cmd == "wifi-status": out(dict(n, locked=n.get("locked", False), hotspot="Birdy"))
elif cmd == "wifi-scan": out({"networks": [{"ssid": "Home", "signal": 71, "secure": True}]})
elif cmd == "wifi-save":
    if not isinstance(data["password"], str): out({"error": "bad_request", "message": "The password."})
    else: n["networks"] = [x for x in n["networks"] if x["ssid"] != data["ssid"]] + [{"ssid": data["ssid"], "priority": data["priority"]}]; save(); out({"ok": True})
elif cmd == "wifi-forget": out({"error": "in_use", "message": "Birdy is using that network now."} if data["ssid"] == n["ssid"] else {"ok": True})
elif cmd == "wifi-join":
    for s in (("waiting", None), ("joining", None), n.get("result", ["joined", None])): out({"ssid": data["ssid"], "state": s[0], "error": s[1], "message": ""}); time.sleep(.25)
else: out({"ok": True})
