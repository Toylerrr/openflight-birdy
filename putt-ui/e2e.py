import json,os,shutil,subprocess,sys,time,urllib.request as u
T="m" if "mark" in sys.argv else "a"; P2="8082" if T=="m" else "8081"; shutil.rmtree("/tmp/simputts"+T+T,ignore_errors=True)
env=dict(os.environ,BIRDY_K1="0",BIRDY_PORT=P2,BIRDY_RING="/dev/shm/birdy-sim%s.ring"%T,BIRDY_CAP="python3 sim.py",BIRDY_PUTTS="/tmp/simputts"+T,BIRDY_CAL="/tmp/simaim%s.json"%T,BIRDY_OPTS="/tmp/simopts%s.json"%T)
json.dump({"flip":False},open("/tmp/simopts%s.json"%T,"w"))
k=.8108; json.dump({"lens":1,"H":[[1/k,0,0],[0,1/k,0],[0,0,1]],"ft":8,"a":[120.4/k,260.3/k],"b":[(120.4+400)/k,(260.3+400*.034921)/k],"ia":[120.4,260.3],"ib":[520.4,274.3]},open("/tmp/simaim%s.json"%T,"w"))
import sys
P2="8082" if "mark" in sys.argv else "8081"
if "noaim" in sys.argv or T=="m": os.unlink("/tmp/simaim%s.json"%T)
if T=="m": env["BIRDY_SIMMARK"]="1"
p=subprocess.Popen(["python3","-u","setup_ui.py"],env=env); B="http://127.0.0.1:"+P2
def post(d): return u.urlopen(u.Request(B+"/ball",json.dumps(d).encode(),{"Content-Type":"application/json"})).read()
try:
    time.sleep(1.5)
    while True:
        try: u.urlopen(B+"/frame.jpg",timeout=8).read(); break
        except Exception: pass
    t0=time.time(); "auto" in sys.argv or post({"x":123,"y":257}); last=None; c0=os.times()
    while time.time()-t0<(27 if 'noaim' in sys.argv else 14):
        s=json.load(u.urlopen(B+"/state")); k=(s["phase"],len(s["putts"]))
        if k!=last: print("%5.1fs"%(time.time()-t0),s["phase"],"|",s["msg"],"|",s["putts"][:1],flush=True); last=k
        time.sleep(.1)
    n=s["putts"][0]["id"] if s["putts"] else 0
    if n: open("/tmp/strobe.jpg","wb").write(u.urlopen(B+"/strobe.jpg?%d"%n).read())
    print("putts",[(q.get("mph",q.get("why")),q.get("deg"),q.get("miss_in"),q.get("in")) for q in s["putts"]][::-1]); print(open("/proc/%d/status"%p.pid).read().split("VmHWM:")[1].split("\n")[0].strip())
finally:
    p.terminate(); p.wait(); time.sleep(.5)
    if os.path.exists("/dev/shm/birdy-sim%s.ring"%T): os.unlink("/dev/shm/birdy-sim%s.ring"%T)
