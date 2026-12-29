"""Simulated putts of known speed. 'sim.py' checks the tracker; 'sim.py RINGFILE' pretends to be the camera."""
import os,sys; sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)),'lib'))
import time,numpy as np,struct,mmap
W,H,FPS=640,400,288.5; rng=np.random.default_rng(3); yy,xx=np.mgrid[0:400,0:640].astype(np.float32)
R=17.3; X0,Y0=120.4,(200.3 if os.environ.get('BIRDY_SIMMARK') else 260.3); MM=42.67/(2*R)
def noise(s): return rng.normal(0,s,(H,W)).astype(np.float32)
BG=np.where(yy>Y0+R,62,42).astype(np.float32)
if os.environ.get("BIRDY_SIMMARK"):      # straight-down view with the floor marker below the ball's path
    BG[:]=70; import cv2; n=round(100/MM); a=cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),7,n); q=n//6
    BG[300-q+6:min(400,306+n+q),250-q:250+n+q]=170; e=min(400-306,n); BG[306:306+e,250:250+n]=np.where(a[:e]>0,170,25)
def scene(x,put,light=1.,amb=1.,exp_px=0.,ang=0.,y=Y0,n=4.):
    g=BG.copy()
    if put is not None: a,b=max(0,int(put-26)),max(0,int(put)); g[int(Y0)-12:int(Y0)+17,a:b]=95; g[:int(Y0)-12,max(0,int(put-15)):max(0,int(put-11))]=80
    if x is not None and x<W+R:
        i0=max(0,int(x-R-30)); w=np.s_[int(y-R-4):int(y+R+5),i0:int(x+R+30)]; xs,ys=xx[w],yy[w]
        subs=np.linspace(-.5,.5,max(1,int(abs(exp_px)*2)+1))*exp_px; cov=0
        for s in subs:
            d=np.hypot(xs-x-s,ys-y); cov=cov+np.clip(R-d+.5,0,1)
        cov/=len(subs); sh=(150-45*(ys-y)/R*.5)*light
        li=np.abs((xs-x)*np.cos(ang)+(ys-y)*np.sin(ang))<1.3; sh=np.where(li,45,sh); g[w]=g[w]*(1-cov)+sh*cov
    return (g*amb).clip(0,255)
def pos(t,v,mu=.12):   # px travelled t s after impact at v m/s, slowing gently
    if t<=0:return 0.
    t=min(t,v/(mu*9.81)); return (v*t-.5*mu*9.81*t*t)*1000/MM
def putt(v,t,exp=500e-6,flick=0.):
    d=pos(t,v); put=X0-R+(min(v*.6*t,.25)*1000/MM if t<0 else min(v*.55*t,.12)*1000/MM)
    return scene(X0+d,put if put>-40 else None,exp_px=(v*exp*1000/MM if t>0 else 0),ang=d/R,amb=1+flick*np.sin(2*np.pi*120*t))
if __name__=="__main__" and (len(sys.argv)<2 or "slow" in sys.argv):
    import track
    for v,exp,fl,ns in ((.4,5e-4,0,4),) if "slow" in sys.argv else ((.4,5e-4,0,4),(.8,5e-4,.15,4),(1.5,5e-4,0,4),(2.2,1e-3,.15,8),(3.2,5e-4,0,4),(4.5,1e-3,0,4)):
        ts=np.arange(-.25,1.0,1/FPS); nz=[rng.normal(0,ns,(200,W)).astype(np.float32) for _ in range(5)]
        fr=np.stack([(putt(v,t,exp,fl)[140:340]+nz[i%5]).clip(0,255).astype(np.uint8) for i,t in enumerate(ts)])
        t0=time.time(); f=track.best(fr[0],X0+3,Y0-140-4)
        p=track.follow(fr,((ts-ts[0])*1e9).astype(np.int64),f[0],f[1],f[2]); m=track.measure(p,f[0],f[2]); dt=time.time()-t0
        true=(pos(.15,v)-pos(.008,v))*MM/1000/.142
        print(f"true {true*2.23694:5.2f} mph ->",(f"{m['mph']:5.2f} mph  err {100*(m['mps']/true-1):+.1f}%  r {m['r']:.2f}/{R} frames {m['frames']}" if "mps" in m else m),f"{dt:.2f}s",flush=True)
elif __name__=="__main__":
    # Script: still, waggle (no putt), putt, ball replaced; repeated for several speeds. Frames are prepared, then played in real time.
    f=open(sys.argv[-1],"w+b"); RN=640; f.truncate(16384+RN*W*H); m=mmap.mmap(f.fileno(),0); fr=np.frombuffer(m,np.uint8,RN*W*H,16384).reshape(RN,H,W)
    ts=np.frombuffer(m,np.int64,1024,40); struct.pack_into("4Q",m,16,RN,W,H,0)
    N=[noise(4).astype(np.int8) for _ in range(6)]
    def fin(g): return g.astype(np.uint8)
    rest=fin(scene(X0,None)); empty=fin(scene(None,None)); wag=[fin(scene(X0,X0-60+80*np.sin(np.pi*i/60))) for i in range(0,61)]
    clips=[]
    for v in (1.2,2.0,3.5): clips.append([fin(putt(v,t)) for t in np.arange(-.12,min(1.15,(W-X0+40)*MM/1000/v*1.6),1/FPS)])
    def play():
        yield from (rest for _ in range(int(5*FPS)))
        for c in clips:
            yield from wag; yield from (rest for _ in range(int(3*FPS))); yield from c; yield from (empty for _ in range(int(4.5*FPS))); yield from (rest for _ in range(int(3.5*FPS)))
        while True: yield rest
    t0=time.monotonic(); n=0
    for g in play():
        if n%200==0 and os.getppid()==1: sys.exit()      # page has gone: don't linger
        d=t0+n/FPS-time.monotonic()
        if d>0: time.sleep(d)
        k=N[n%6]; np.add(g,k.view(np.uint8),out=fr[n%RN]); ts[n%RN]=time.monotonic_ns(); n+=1; struct.pack_into("Q",m,8,n)
