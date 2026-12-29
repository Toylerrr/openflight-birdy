// Direct V4L2 raw capture test: copies every frame into a shared-memory ring.
// puttcap W H FRAMES RINGFILE
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <poll.h>
#include <pthread.h>
#include <sched.h>
#include <time.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <linux/videodev2.h>
#include <linux/dma-heap.h>
#include <linux/dma-buf.h>
#define NB 32
#define MAXF 200000
#define DIE(x) do{perror(x);exit(1);}while(0)
static int W,H; static size_t FS;

#include <sys/prctl.h>
#include <signal.h>
struct hdr{uint64_t magic,count,rn,w,h;int64_t ts[1024];};
int main(int c,char**v){if(c<5)return 1;W=atoi(v[1]);H=atoi(v[2]);int rn=atoi(v[3]);if(rn>1024)return 1;prctl(PR_SET_PDEATHSIG,SIGTERM);
 int fd=open("/dev/video0",O_RDWR);if(fd<0)DIE("video0");
 struct v4l2_format f={.type=V4L2_BUF_TYPE_VIDEO_CAPTURE};f.fmt.pix.width=W;f.fmt.pix.height=H;f.fmt.pix.pixelformat=V4L2_PIX_FMT_GREY;f.fmt.pix.field=V4L2_FIELD_NONE;
 if(ioctl(fd,VIDIOC_S_FMT,&f))DIE("fmt");
 if((int)f.fmt.pix.width!=W||(int)f.fmt.pix.bytesperline!=W||f.fmt.pix.pixelformat!=V4L2_PIX_FMT_GREY)return 1;
 FS=(size_t)W*H;size_t HS=16384,T=HS+FS*rn;int sh=open(v[4],O_RDWR|O_CREAT,0600);if(sh<0||ftruncate(sh,T))DIE("ring");
 uint8_t*base=mmap(0,T,PROT_READ|PROT_WRITE,MAP_SHARED,sh,0);if(base==MAP_FAILED)DIE("ring map");
 struct hdr*h=(void*)base;h->count=0;h->rn=rn;h->w=W;h->h=H;memset(base+HS,0,FS*rn);h->magic=0xB19D;
 struct v4l2_requestbuffers r={.count=NB,.type=f.type,.memory=V4L2_MEMORY_DMABUF};if(ioctl(fd,VIDIOC_REQBUFS,&r))DIE("reqbufs");
 int hp=open("/dev/dma_heap/linux,cma",O_RDWR|O_CLOEXEC);if(hp<0)hp=open("/dev/dma_heap/default_cma_region",O_RDWR|O_CLOEXEC);if(hp<0)DIE("heap");
 int d[NB];uint8_t*m[NB];size_t L=(f.fmt.pix.sizeimage+4095)&~4095UL;
 for(int i=0;i<(int)r.count&&i<NB;i++){struct dma_heap_allocation_data a={.len=L,.fd_flags=O_RDWR|O_CLOEXEC};if(ioctl(hp,DMA_HEAP_IOCTL_ALLOC,&a))DIE("alloc");d[i]=a.fd;
  m[i]=mmap(0,L,PROT_READ|PROT_WRITE,MAP_SHARED,d[i],0);if(m[i]==MAP_FAILED)DIE("mmap");
  struct v4l2_buffer b={.index=i,.type=f.type,.memory=V4L2_MEMORY_DMABUF,.length=L};b.m.fd=d[i];if(ioctl(fd,VIDIOC_QBUF,&b))DIE("qbuf");}
 int ty=f.type;if(ioctl(fd,VIDIOC_STREAMON,&ty))DIE("streamon");
 for(uint64_t n=0;;n++){struct pollfd p={fd,POLLIN,0};if(poll(&p,1,1500)<=0){fprintf(stderr,"stalled after %llu frames\n",(unsigned long long)n);return 2;}
  struct v4l2_buffer b={.type=f.type,.memory=V4L2_MEMORY_DMABUF};if(ioctl(fd,VIDIOC_DQBUF,&b))DIE("dqbuf");
  struct dma_buf_sync s={DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ};ioctl(d[b.index],DMA_BUF_IOCTL_SYNC,&s);
  memcpy(base+HS+(n%rn)*FS,m[b.index],FS);s.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ;ioctl(d[b.index],DMA_BUF_IOCTL_SYNC,&s);
  h->ts[n%rn]=b.timestamp.tv_sec*1000000000LL+b.timestamp.tv_usec*1000LL;__sync_synchronize();h->count=n+1;
  b.m.fd=d[b.index];b.length=L;if(ioctl(fd,VIDIOC_QBUF,&b))DIE("requeue");}}
