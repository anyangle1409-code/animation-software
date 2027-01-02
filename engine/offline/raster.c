/* CPU orthographic triangle renderer. Input vertices are in pixel space
   with increasing depth towards the camera. The caller validates all arrays. */
#include <stdint.h>
#include <math.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

static float sat(float x){return fminf(1.f,fmaxf(0.f,x));}
API void draw(int w,int h,uint8_t *rgb,float *depth,int count,
              const uint32_t *faces,const float *vertices,
              int tw,int th,const uint8_t *map,const float *color){
    for(int k=0;k<count;k++){
        const float *a=vertices+8*faces[3*k],*b=vertices+8*faces[3*k+1],
                    *c=vertices+8*faces[3*k+2];
        float bx=b[0]-a[0],by=b[1]-a[1],cx=c[0]-a[0],cy=c[1]-a[1];
        float det=bx*cy-cx*by;
        if(fabsf(det)<1e-7f)continue;
        int x0=fmaxf(0,floorf(fminf(a[0],fminf(b[0],c[0]))));
        int x1=fminf(w-1,ceilf(fmaxf(a[0],fmaxf(b[0],c[0]))));
        int y0=fmaxf(0,floorf(fminf(a[1],fminf(b[1],c[1]))));
        int y1=fminf(h-1,ceilf(fmaxf(a[1],fmaxf(b[1],c[1]))));
        for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
            float dx=x+.5f-a[0],dy=y+.5f-a[1];
            float s=(dx*cy-dy*cx)/det,t=(dy*bx-dx*by)/det,r=1-s-t;
            if(r<-.00001f||s<-.00001f||t<-.00001f)continue;
            #define ATTR(i) (r*a[i]+s*b[i]+t*c[i])
            int idx=y*w+x;
            float z=ATTR(2);
            if(z<=depth[idx])continue;
            depth[idx]=z;
            float nx=ATTR(3),ny=ATTR(4),nz=ATTR(5);
            float inv=1/sqrtf(nx*nx+ny*ny+nz*nz+1e-10f);
            float diffuse=sat((nx*.19f+ny*.63f+nz*.75f)*inv);
            float fill=sat((nx*.84f+ny*.2f-nz*.49f)*inv);
            float light=.49f+.57f*diffuse+.25f*fill;
            float u=sat(ATTR(6))*(tw-1),v=sat(ATTR(7))*(th-1);
            int ix=(int)u,iy=(int)v,j=3*(iy*tw+ix);
            int du=ix+1<tw?3:0,dv=iy+1<th?3*tw:0;
            float fu=u-ix,fv=v-iy;
            for(int i=0;i<3;i++,j++){
                float top=map[j]*(1-fu)+map[j+du]*fu;
                float bottom=map[j+dv]*(1-fu)+map[j+dv+du]*fu;
                rgb[idx*3+i]=(uint8_t)fminf(255,light*color[i]*(top*(1-fv)+bottom*fv)+.5f);
            }
        }
    }
}
