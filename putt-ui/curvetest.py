import os;os.environ['BIRDY_K1']='0'
import numpy as np,aim,json
k=1/1.35; cal={"H":[[1/k,0,0],[0,1/k,0],[0,0,1]],"a":[100,200],"b":[700,200],"ft":8}; out=[]
for bend in (0,25,40,-40):
  D=[]
  for seed in range(40):
    g=np.random.default_rng(seed); n=np.linspace(0,600,150); y=200+n*np.tan(np.radians(1.5))+bend*(n/600)**2
    tr=np.c_[n/600,(100+n)*k+g.normal(0,.3,150),y*k+g.normal(0,.3,150),np.full(150,15.8)]; r=aim.direction(cal,tr,(100*k,200*k),15.8); D.append((r["deg"],r["bend_in"],r["miss_in"]))
  D=np.array(D); print("curve %+.1f in, start 1.5 deg -> start %.2f (worst %.2f), curve %+.2f, miss %.1f"%(bend/25.4,D[:,0].mean(),np.abs(D[:,0]-1.5).max(),D[:,1].mean(),D[:,2].mean())); out.append(r)
