"""Updates, with real git repositories and pretend builds and restarts."""
import json, os, shutil, subprocess, sys, tempfile, unittest
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "putt-ui"))
import birdy_update as U
ID = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]


@unittest.skipUnless(shutil.which("git"), "needs git")
class Update(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup); self.d = t.name; self.up, self.repo, self.state = (os.path.join(self.d, x) for x in ("up", "repo", "state")); os.mkdir(self.state); os.makedirs(os.path.join(self.up, "putt-ui"))
        self.git(self.up, "init", "-q", "-b", "main"); self.push({"VERSION": "1.1.0\n", "putt-ui/ballfit.c": "1", "putt-ui/puttcap.c": "1", "putt-ui/birdy-admin": "h1", "putt-ui/birdy-wifi": "w", ".gitignore": "*.so\nputt-ui/puttcap\naim.json\n"})
        subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", self.up, self.repo], check=True, capture_output=True); self.git(self.repo, "config", "core.autocrlf", "false")
        for f in ("putt-ui/ballfit.so", "putt-ui/puttcap", "aim.json"): self.write(self.repo, f, "old")
        self.restarts = []; self.good = lambda v: True; self.built = []; test = self

        class T(U.Updater):
            def restart(self): test.restarts.append(self.git("rev-parse", "HEAD").stdout.strip())
            def answers(self): return test.good(open(os.path.join(self.repo, "VERSION")).read().strip())
        self.old_cls, U.Updater = U.Updater, T; self.addCleanup(setattr, U, "Updater", self.old_cls); cc = os.path.join(self.d, "cc.py")
        open(cc, "w").write("import sys\na=sys.argv;o=a[a.index('-o')+1];s=open(a[a.index('-o')+2]).read()\nif s=='bad':sys.exit(1)\nopen(o,'w').write('built '+s)"); old = U.CC, U.INSTALLED; U.CC = [sys.executable, cc]; self.root = os.path.join(self.d, "root-helper"); open(self.root, "w").write("h1"); U.INSTALLED = {"birdy-admin": self.root}
        self.addCleanup(lambda: (setattr(U, "CC", old[0]), setattr(U, "INSTALLED", old[1])))
    def git(self, d, *a): return subprocess.run(["git", "-C", d, *ID, *a], check=True, capture_output=True, text=True).stdout.strip()
    def write(self, d, f, s): open(os.path.join(d, f), "w", newline="").write(s)
    def read(self, f): return open(os.path.join(self.repo, f)).read()
    def push(self, files): [self.write(self.up, f, s) for f, s in files.items()]; self.git(self.up, "add", "-A"); self.git(self.up, "commit", "-qm", "x"); return self.git(self.up, "rev-parse", "HEAD")
    def go(self, what="update"): U.main(what, self.state, self.repo); return json.load(open(os.path.join(self.state, "update.json")))
    def head(self): return self.git(self.repo, "rev-parse", "HEAD")
    def test_check(self):
        s = self.go("check"); self.assertEqual((s["state"], s["latest"], s["available"]), ("idle", "1.1.0", False)); self.push({"VERSION": "1.2.0\n"}); old = self.head(); s = self.go("check"); self.assertEqual((s["state"], s["latest"], s["available"], self.head()), ("idle", "1.2.0", True, old))
    def test_success(self):
        new = self.push({"VERSION": "1.2.0\n", "putt-ui/ballfit.c": "2"}); s = self.go(); self.assertEqual((s["state"], s["available"], self.head(), self.restarts), ("done", False, new, [new])); self.assertEqual((self.read("putt-ui/ballfit.so"), self.read("putt-ui/puttcap"), self.read("aim.json")), ("built 2", "old", "old")); self.assertNotIn("installer", s["message"])
    def test_nothing_new(self): s = self.go(); self.assertEqual((s["state"], s["message"], self.restarts), ("done", "Birdy is up to date.", []))
    def test_newer_helper_is_mentioned(self): self.push({"putt-ui/birdy-admin": "h2"}); s = self.go(); self.assertEqual(s["state"], "done"); self.assertIn("install-admin.sh", s["message"])
    def test_no_internet(self):
        self.git(self.repo, "remote", "set-url", "origin", "https://birdy-test.invalid/x.git"); s = self.go("check"); self.assertEqual((s["state"], s["message"]), ("failed", "Birdy has no internet connection.")); self.assertEqual(self.go()["state"], "failed")
    def test_hand_changes(self): self.push({"VERSION": "1.2.0\n"}); self.write(self.repo, "putt-ui/ballfit.c", "mine"); s = self.go(); self.assertEqual(s["state"], "failed"); self.assertIn("putt-ui/ballfit.c", s["message"]); self.assertEqual((self.read("putt-ui/ballfit.c"), self.restarts), ("mine", []))
    def test_own_commits(self): self.push({"VERSION": "1.2.0\n"}); self.write(self.repo, "VERSION", "9"); self.git(self.repo, "commit", "-qam", "mine"); old = self.head(); self.assertEqual((self.go()["state"], self.head()), ("failed", old))
    def test_rolls_back(self):
        old = self.head(); new = self.push({"VERSION": "1.2.0\n", "putt-ui/ballfit.c": "2"}); self.good = lambda v: v == "1.1.0"; s = self.go(); self.assertEqual((s["state"], s["available"], self.head(), self.restarts, self.read("putt-ui/ballfit.so")), ("failed", True, old, [new, old], "built 1")); self.assertIn("went back", s["message"])
    def test_build_fails(self): old = self.head(); self.push({"VERSION": "1.2.0\n", "putt-ui/puttcap.c": "bad"}); s = self.go(); self.assertEqual((s["state"], self.head(), self.restarts, self.read("putt-ui/puttcap")), ("failed", old, [old], "built 1"))
    def test_resume_after_power_loss(self):
        old = self.head(); self.push({"VERSION": "1.2.0\n"}); self.git(self.repo, "pull", "-q", "--ff-only"); self.write(self.repo, "VERSION", "half"); self.write(self.repo, ".git/index.lock", ""); json.dump({"state": "updating", "from": old, "changed": ["VERSION"]}, open(os.path.join(self.state, "update.json"), "w")); s = self.go("resume"); self.assertEqual((s["state"], s["from"], self.head(), self.read("VERSION")), ("failed", None, old, "1.1.0\n"))
    def test_file_in_the_way(self): self.push({"new.txt": "a"}); self.write(self.repo, "new.txt", "mine"); s = self.go(); self.assertEqual((s["state"], self.read("new.txt")), ("failed", "mine"))


if __name__ == "__main__": unittest.main()
