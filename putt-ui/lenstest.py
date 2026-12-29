"""Whole direction+speed chain with Birdy's real lens: marker near Birdy, putts at many angles and speeds."""
import numpy as np, aim
rng=np.random.default_rng(5)
def cam(P,h,tilt,f,k):
    t=np.radians(tilt); P=np.atleast_2d(P).astype(float); d=P-[0,-h/np.tan(t),h]; zc=d[:,1]*np.cos(t)-d[:,2]*np.sin(t); yc=-d[:,1]*np.sin(t)-d[:,2]*np.cos(t)
    u=np.c_[d[:,0]/zc,yc/zc]; return u*(1+k*(u**2).sum(1,keepdims=True))*f+(319.5,199.5),zc
for name,f,k in (("lens as measured",580,-.32),("lens 3% / bend 10% off",597,-.29),("other way",563,-.35)):
    A=[];B=[];V=[];S=[]
    for s in range(60):
        h=rng.uniform(600,850); tilt=rng.uniform(38,55); y0=rng.uniform(-20,40); mx,my=rng.uniform(-150,0),-90-rng.uniform(0,40)
        r=np.radians(rng.uniform(-3,3)); Q=np.array([(-50,50),(50,50),(50,-50),(-50,-50)])@np.array([[np.cos(r),-np.sin(r)],[np.sin(r),np.cos(r)]])+(mx,my)
        c=cam(np.c_[Q,np.zeros(4)],h,tilt,f,k)[0]+rng.normal(0,.15,(4,2)); H=aim.marker_floor(c); e=Q[1]-Q[0]; e=e/np.hypot(*e)
        deg=rng.uniform(-12,12); a=np.radians(deg); u=np.array([e[0]*np.cos(a)+e[1]*np.sin(a),e[1]*np.cos(a)-e[0]*np.sin(a)]); v=rng.uniform(.5,2.5); t=np.arange(-.05,min(1,450/v/1000),1/289)
        P=np.array([-230,y0,21.335])+np.where(t>0,v*t*1000,0)[:,None]*np.r_[u,0]; q,z=cam(P,h,tilt,f,k); tr=np.c_[t-t[0],q+rng.normal(0,.3,q.shape),f*21.335/z*rng.normal(1,.02,len(z))]
        if q[0,1]<20 or q[-1,1]>390 or q[-1,1]<10: continue
        cal={"H":H,"m":c,"ft":8}; g=aim.direction(cal,tr,q[0],tr[0,3]); 
        if not g or g.get("unsure"): print("unread",g,deg); continue
        A.append(g["deg"]-deg); B.append(g["bend_in"]); V.append(aim.floor_speed(cal,tr,q[0],tr[0,3])/v-1); S.append(aim.ball_px(H,*q[-1])/(f*21.335/z[-1])-1)
    A,B,V,S=map(np.abs,(A,B,V,S)); print("%s: %d putts, angle err avg %.2f max %.2f deg | false curve max %.1f in | speed err avg %.1f%% max %.1f%% | ball size err max %.0f%%"%(name,len(A),A.mean(),A.max(),B.max(),100*V.mean(),100*V.max(),100*S.max()))
