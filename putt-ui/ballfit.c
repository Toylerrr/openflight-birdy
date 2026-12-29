// Circle finder: walk outward from a point in the ball to the bright-to-dark rim, then fit a circle.
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#define K 72
static double co[K],si[K]; static int init;
static int cmp(const void*a,const void*b){double x=*(double*)a,y=*(double*)b;return (x>y)-(x<y);}
static inline double S(const uint8_t*g,int W,int H,double x,double y){int i=(int)floor(x),j=(int)floor(y);
 if(i<0||j<0||i>=W-1||j>=H-1)return -1;double a=x-i,b=y-j;const uint8_t*p=g+(size_t)j*W+i;
 return (p[0]*(1-a)+p[1]*a)*(1-b)+(p[W]*(1-a)+p[W+1]*a)*b;}
static int fit(const uint8_t*g,int W,int H,double cx,double cy,double rmin,double rmax,int need,double*o){
 for(int pass=0;pass<4;pass++){double X[K],Y[K],R[K],t[K];int n=0;
  double lo=pass<2?fmax(3,.4*rmin):.75*rmin,hi=pass<2?1.6*rmax:1.25*rmax;
  for(int k=0;k<K;k++){double bd=0,br=0;for(double r=lo;r<=hi;r+=1){
    double a=S(g,W,H,cx+co[k]*(r-1.5),cy+si[k]*(r-1.5)),b=S(g,W,H,cx+co[k]*(r+1.5),cy+si[k]*(r+1.5));
    if(a<0||b<0)break;if(a-b>bd){bd=a-b;br=r;}}
   if(bd>8){X[n]=cx+co[k]*br;Y[n]=cy+si[k]*br;R[n]=t[n]=br;n++;}}
  if(n<need)return 0;qsort(t,n,sizeof*t,cmp);double m=t[n/2],tol=pass?fmax(2,m*.15):m*.6,mx=0,my=0;int u=0;
  for(int i=0;i<n;i++)if(fabs(R[i]-m)<tol){X[u]=X[i];Y[u]=Y[i];mx+=X[i];my+=Y[i];u++;}
  if(u<need)return 0;mx/=u;my/=u;double uu=0,vv=0,uv=0,a=0,b=0;
  for(int i=0;i<u;i++){double p=X[i]-mx,q=Y[i]-my,z=p*p+q*q;uu+=p*p;vv+=q*q;uv+=p*q;a+=p*z/2;b+=q*z/2;}
  double D=uu*vv-uv*uv;if(fabs(D)<1e-6)return 0;double p=(a*vv-b*uv)/D,q=(b*uu-a*uv)/D;cx=mx+p;cy=my+q;
  if(pass==3){double r=sqrt(p*p+q*q+(uu+vv)/u);int good=0;for(int i=0;i<u;i++)good+=fabs(hypot(X[i]-cx,Y[i]-cy)-r)<1.5;
   if(good<need||r<rmin||r>rmax)return 0;o[0]=cx;o[1]=cy;o[2]=r;o[3]=good;return 1;}}
 return 0;}
// Try a grid of starting points round (px,py) and keep the most complete circle.
int best(const uint8_t*g,int W,int H,double px,double py,double sx,double sy,int nx,int ny,double rmin,double rmax,int need,double maxd,double*out){
 if(!init){for(int k=0;k<K;k++){co[k]=cos(k*M_PI/36);si[k]=sin(k*M_PI/36);}init=1;}
 double bs=0,o[4];
 // Size already known: one good circle from the middle is enough.
 if(rmax<1.5*rmin&&fit(g,W,H,px,py,rmin,rmax,need,o)&&o[3]>=50&&hypot(o[0]-px,o[1]-py)<=maxd){for(int k=0;k<4;k++)out[k]=o[k];return 1;}
for(int i=-nx;i<=nx;i++)for(int j=-ny;j<=ny;j++)if(fit(g,W,H,px+i*sx,py+j*sy,rmin,rmax,need,o)&&hypot(o[0]-px,o[1]-py)<=maxd&&o[3]+o[2]>bs){
  bs=o[3]+o[2];for(int k=0;k<4;k++)out[k]=o[k];}
 return bs>0;}
// How well a circle of known size matches the ball's outline: edges count whichever side is brighter, so a shaded underside still helps.
static double rim(const uint8_t*g,int W,int H,double x,double y,double r){double s=0;int n=0;
 for(int k=0;k<K;k++){double a=S(g,W,H,x+co[k]*(r-1.5),y+si[k]*(r-1.5)),b=S(g,W,H,x+co[k]*(r+1.5),y+si[k]*(r+1.5));
  if(a<0||b<0)continue;double d=fabs(a-b);s+=d>12?12:d;n++;}
 return n<K*2/3?0:s/n;}
double refine(const uint8_t*g,int W,int H,double x,double y,double r0,double r1,double span,double*o){
 if(!init){for(int k=0;k<K;k++){co[k]=cos(k*M_PI/36);si[k]=sin(k*M_PI/36);}init=1;}
 double b=-1,bx=x,by=y,br=(r0+r1)/2,cx=x,cy=y,cr=br,hr=(r1-r0)/2;
 for(double st=1.5;st>.1;st/=2){int n=st==1.5?(int)(span/st+.5):2,m=hr<.01?0:(st==1.5?(int)(hr/st+.5):2);
  for(int i=-n;i<=n;i++)for(int j=-n;j<=n;j++)for(int l=-m;l<=m;l++){double r=cr+l*st;if(m&&(r<r0||r>r1))continue;
   double q=rim(g,W,H,cx+i*st,cy+j*st,r);if(q>b){b=q;bx=cx+i*st;by=cy+j*st;br=r;}}
  cx=bx;cy=by;cr=br;}
 int f=0;for(int k=0;k<K;k++){double a=S(g,W,H,bx+co[k]*(br-1.5),by+si[k]*(br-1.5)),c=S(g,W,H,bx+co[k]*(br+1.5),by+si[k]*(br+1.5));f+=a>=0&&c>=0&&fabs(a-c)>6;}
 o[0]=bx;o[1]=by;o[2]=br;o[3]=f/(double)K;return b;}   // o[3]: share of the outline with a visible edge
