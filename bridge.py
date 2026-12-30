"""Three planar facets. Pose and camera rays depend on physical location, never progress."""
import math
import numpy as np

class Bridge:
    def __init__(self,p,d,width,mark):
        a=math.radians(mark.get('angle',15))
        self.z=mark.get('height',.08)
        self.flat=mark.get('platform',.24)/2
        r=mark.get('radius',.1)
        if not (0<a<=math.pi/6 and 0<self.z<=1 and 0<self.flat<=5 and .1<=r<=10):
            raise ValueError('坡桥参数超出范围')
        # Match the editor's footprint, approximate the fillets by a constant slope.
        rise=self.z/math.tan(a)+2*math.tan(a/2)*r
        self.end=self.flat+rise
        self.slope=self.z/rise
        self.w=width/2
        self.x,self.y=map(float,p)
        self.u,self.v=map(float,d)
        self.poly=[(p+d*i*self.end+np.array([-d[1],d[0]])*j*self.w).tolist()
                   for i,j in ((-1,-1),(-1,1),(1,1),(1,-1))]

    def local(self,x,y):
        x,y=x-self.x,y-self.y
        return x*self.u+y*self.v,y*self.u-x*self.v

    def pose(self,x,y,h):
        s,l=self.local(x,y)
        if abs(l)>self.w or abs(s)>=self.end: return 0.,0.
        if abs(s)<=self.flat: return self.z,0.
        along=self.u*math.cos(h)+self.v*math.sin(h)
        return (self.end-abs(s))*self.slope,math.atan(-math.copysign(self.slope,s)*along)

    def rays(self,x,y,h,f,r,height):
        # f and r are metric coordinates of the nominal intersection on flat ground.
        s,l=self.local(x,y)
        a,b=math.cos(h),math.sin(h)
        if abs(s)>self.end+3 or abs(l)>self.w+2: return None
        z,pitch=self.pose(x,y,h)
        cp,sp=math.cos(pitch),math.sin(pitch)
        df=cp*f+sp*height
        dz=sp*f-cp*height
        dx,dy=df*a+r*b,df*b-r*a
        ds,dl=dx*self.u+dy*self.v,dy*self.u-dx*self.v
        z+=height
        with np.errstate(divide='ignore',invalid='ignore'):
            t=np.where(dz<0,-z/dz,np.inf)
            for lo,hi,slope,z0 in ((-self.end,-self.flat,self.slope,self.z),
                                  (-self.flat,self.flat,0.,self.z),
                                  (self.flat,self.end,-self.slope,self.z)):
                anchor=lo if slope<0 else hi
                k=(z0+slope*(s-anchor)-z)/(dz-slope*ds)
                at=s+k*ds
                hit=(k>0)&(k<t)&(at>=lo)&(at<=hi)&(np.abs(l+k*dl)<=self.w)
                t[hit]=k[hit]
        t=np.where(t<=15,t,-1000.)
        return dx*t,dy*t
