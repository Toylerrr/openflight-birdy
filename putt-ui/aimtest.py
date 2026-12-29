import os;os.environ['BIRDY_K1']='0'
import numpy as np, aim
rng=np.random.default_rng(5)
def cam(P,h,tilt,f=480,k=0.):
    t=np.radians(tilt); P=np.atleast_2d(P).astype(float); d=P-[0,-h/np.tan(t),h]   # floor X right, Y toward camera foot sign handled below
    X=d[:,0]; Y=d[:,1]; Z=d[:,2]; zc=Y*np.cos(t)-Z*np.sin(t); yc=-Y*np.sin(t)-Z*np.cos(t)
    x,y=X/zc,yc/zc; g=1+k*(x*x+y*y); return np.c_[320+f*x*g,200+f*y*g]
for h,tilt,k in ((600,35,0),(400,25,0),(900,50,0),(600,35,-.08)):
  for jit in (0,2):
    E=[]
    for s in range(60):
        S=1 if s%2 else -1                                   # both rolling directions
        # floor seen from above with Y up here; converting to right-of-travel: heading (S,0) has right = (0,-S)
        c=cam([(-140,108,0),(140,108,0),(140,-108,0),(-140,-108,0)],h,tilt,k=k)+rng.normal(0,jit,(4,2))
        if s%3==0: c=c[[1,0,3,2]]
        H=aim.homography(c,"letter"); A=np.array([-S*300,0,21.]); B=np.array([S*300,0,21.])
        cal={"H":H,"a":aim.floor(H,cam(A,h,tilt,k=k))[0],"b":aim.floor(H,cam(B,h,tilt,k=k))[0],"ft":8}
        true=rng.uniform(-6,6); th=np.radians(true); n=np.linspace(0,600,60)[:,None]
        P=A+n*np.array([S*np.cos(th),-S*np.sin(th),0]); q=cam(P,h,tilt,k=k)
        tr=np.c_[np.arange(60),q+rng.normal(0,.25,q.shape),np.full(60,15.)]
        r=aim.direction(cal,tr,cam(A,h,tilt,k=k)[0],15); E.append((r["deg"]-true, r["miss_in"]-np.tan(th)*8*12))
    E=np.abs(E); print("height %d tilt %d lens %.2f tap error %dpx: angle error avg %.2f max %.2f deg | miss at 8 ft avg %.1f max %.1f in"%(h,tilt,k,jit,E[:,0].mean(),E[:,0].max(),E[:,1].mean(),E[:,1].max()))
