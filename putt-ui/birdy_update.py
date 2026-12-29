#!/usr/bin/env python3
"""Updates Birdy from GitHub: birdy_update.py check|update|resume STATE_FOLDER REPOSITORY

Started by birdy_admin.py as its own process, because it restarts that service. Only moves forward along the main branch,
and goes back by itself if the new version doesn't start. Never touches the operating system, the kernel or the camera driver."""
import hashlib, json, os, re, ssl, subprocess, sys, time, urllib.request
try: import fcntl
except ImportError: fcntl = None                               # only when the tests run on Windows

RESTART = ["sudo", "-n", "/usr/local/sbin/birdy-admin", "restart-services"]
CC = ["gcc", "-O3", "-mcpu=cortex-a53"]
BUILDS = {"ballfit.so": ("ballfit.c", ["-shared", "-fPIC"], ["-lm"]), "puttcap": ("puttcap.c", [], ["-lpthread"])}
INSTALLED = {"birdy-admin": "/usr/local/sbin/birdy-admin", "birdy-wifi": "/usr/local/sbin/birdy-wifi"}
WAIT_S = 90


class Failed(Exception): pass


class Updater:
    def __init__(self, state, repo):
        self.repo, self.ui, self.path = repo, os.path.join(repo, "putt-ui"), os.path.join(state, "update.json")
        try:
            with open(self.path, encoding="utf-8") as f: self.s = json.load(f)
        except (OSError, ValueError): self.s = {}

    def put(self, **k):
        self.s.update(k); fd = os.open(self.path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(self.s, f); f.flush(); os.fsync(f.fileno())
        os.replace(self.path + ".tmp", self.path)

    def git(self, *a, timeout=120, check=True):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C", LANGUAGE="C")
        try: p = subprocess.run(["git", "-C", self.repo, "-c", "http.lowSpeedLimit=100", "-c", "http.lowSpeedTime=30", *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        except subprocess.TimeoutExpired: raise Failed("The download took too long. Check Birdy's internet connection and try again.")
        except OSError: raise Failed("Git isn't installed. Run install-admin.sh again.")
        if check and p.returncode: self.err = p.stderr; raise Failed("Birdy couldn't read its own copy of the software. Run install-admin.sh again.")
        return p

    def fetch(self):
        p = self.git("fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main", timeout=600, check=False)
        if p.returncode:
            if re.search(r"certificate|SSL", p.stderr): raise Failed("Birdy couldn't make a safe connection to GitHub. Its clock may be wrong; leave it online for a few minutes and try again.")
            if re.search(r"resolve host|[Cc]ould not connect|[Ff]ailed to connect|unreachable|timed out|too slow|Couldn't connect", p.stderr): raise Failed("Birdy has no internet connection.")
            raise Failed("Birdy couldn't download the update from GitHub.")
        new = int(self.git("rev-list", "--count", "HEAD..origin/main").stdout); v = self.git("show", "origin/main:VERSION", check=False)
        self.put(latest=v.stdout.strip() if not v.returncode else None, available=new > 0); return new

    def check(self): self.fetch(); self.put(state="idle", message="")

    def build(self, changed):
        for f in ("cap.sh", "run.sh"):                         # Git on Windows can lose the permission to run
            if os.path.exists(os.path.join(self.ui, f)): os.chmod(os.path.join(self.ui, f), 0o755)
        for out, (src, flags, libs) in BUILDS.items():
            path = os.path.join(self.ui, out)
            if "putt-ui/" + src not in changed and os.path.exists(path): continue
            try: ok = subprocess.run(CC + flags + ["-o", path + ".new", os.path.join(self.ui, src)] + libs, stdin=subprocess.DEVNULL, capture_output=True, timeout=300).returncode == 0
            except (OSError, subprocess.TimeoutExpired): ok = False
            if not ok: raise Failed("The new version couldn't be built.")
            os.replace(path + ".new", path)                    # the camera may be running the old one

    def restart(self):
        try: ok = subprocess.run(RESTART, stdin=subprocess.DEVNULL, capture_output=True, timeout=150).returncode == 0
        except (OSError, subprocess.TimeoutExpired): ok = False
        if not ok: raise Failed("Birdy couldn't restart its own programs.")

    def answers(self):
        """The page and this management service must both be back, on the version now in the folder."""
        with open(os.path.join(self.repo, "VERSION"), encoding="utf-8") as f: want = f.read().strip()
        end = time.monotonic() + WAIT_S; c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE      # this same machine
        while time.monotonic() < end:
            try:
                i = json.load(urllib.request.urlopen("http://127.0.0.1:8080/api/v1/info", timeout=5)); p = json.load(urllib.request.urlopen("https://127.0.0.1:8443/api/v1/pair", timeout=5, context=c))
                if i.get("version") == want and "open" in p: return True
            except (OSError, ValueError): pass
            time.sleep(2)
        return False

    def back(self, old, changed):
        """Hand-made changes were ruled out before the update began, so this only drops what the update brought."""
        lock = os.path.join(self.repo, ".git", "index.lock")
        if os.path.exists(lock): os.unlink(lock)               # left by a power cut
        self.git("reset", "--hard", old); self.build(changed); self.restart(); return self.answers()

    def installer(self):
        """The parts that run as root can't be updated from here."""
        def digest(p):
            with open(p, "rb") as f: return hashlib.sha256(f.read()).digest()
        try: old = any(os.path.exists(b) and digest(os.path.join(self.ui, a)) != digest(b) for a, b in INSTALLED.items())
        except OSError: old = False
        return " To finish, run the installer again: sudo bash %s" % os.path.join(self.ui, "install-admin.sh") if old else ""

    def update(self):
        dirty = [l[3:] for l in self.git("status", "--porcelain", "--untracked-files=no").stdout.splitlines()]
        if dirty: raise Failed("Files were changed by hand, so Birdy left them alone: %s." % ", ".join(dirty[:3] + (["and more"] if len(dirty) > 3 else [])))
        if not self.fetch(): self.put(state="done", message="Birdy is up to date."); return
        if self.git("merge-base", "--is-ancestor", "HEAD", "origin/main", check=False).returncode: raise Failed("Birdy's copy has changes of its own, so it can't be updated by itself.")
        old = self.git("rev-parse", "HEAD").stdout.strip(); changed = self.git("diff", "--name-only", "HEAD", "origin/main").stdout.splitlines()
        self.put(state="updating", **{"from": old, "changed": changed}); why = None
        try:
            if self.git("merge", "--ff-only", "origin/main", check=False).returncode: raise Failed("The new files couldn't be put in place.")
            self.build(changed); self.restart()
            if not self.answers(): raise Failed("The new version didn't start.")
        except Failed as e: why = str(e)
        if why:
            try: ok = self.back(old, changed)
            except Failed: ok = False
            raise Failed(why + (" Birdy went back to the version it had." if ok else " Going back didn't work either. Restart Birdy, then run install-admin.sh again."))
        self.put(state="done", available=False, message="Birdy was updated to %s.%s" % (self.s.get("latest") or "the newest version", self.installer()), **{"from": None, "changed": None})

    def resume(self):
        ok = self.back(self.s["from"], self.s.get("changed") or [])
        raise Failed("Birdy lost power during the update." + (" It went back to the version it had. Try again." if ok else " Run install-admin.sh again."))


def main(what, state, repo):
    u = Updater(state, repo)
    if fcntl:
        lock = open(os.path.join(state, "update.lock"), "a")
        for _ in range(20):                                    # the admin service holds it for an instant to see if we are alive
            try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except OSError: time.sleep(.1)
        else: return
    try: {"check": u.check, "update": u.update, "resume": u.resume}[what]()
    except Failed as e: u.put(state="failed", message=str(e), **{"from": None, "changed": None})
    except Exception as e: print("update:", type(e).__name__, flush=True); u.put(state="failed", message="Something went wrong during the update.", **{"from": None, "changed": None})
    print("update", what, u.s.get("state"), flush=True)


if __name__ == "__main__": main(*sys.argv[1:4])
