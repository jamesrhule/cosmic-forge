# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
"""Probe: Kawai-Kim 1702.07689 benchmark on its own terms (M_P=1).
V = L4 (1+cos(phi/f)), xi = -delta ln[2 e^phi eta^4(i e^phi)], theta = gamma phi. Eqs 3,4,7."""
import numpy as np, math, sys, time
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline
f=8.7; As=2.207e-9; Ne=60.
def E2(y):
    q=math.exp(-2*math.pi*y) if y<120 else 0.0
    if q==0: return 1.0
    if y<0.9:  # modular: E2(i/y)= -y^2... use E2(iy) = -E2(i/y)/y^2 + 6/(pi y)
        return -E2(1/y)/y**2 + 6/(math.pi*y)
    s=0.; 
    for n in range(1,60):
        t=n*q**n/(1-q**n); s+=t
        if t<1e-18: break
    return 1-24*s
def dE2(y):   # dE2/dy = -2pi * (E2^2-E4)/12
    q=math.exp(-2*math.pi*y) if y<120 else 0.0
    if q==0: return 0.0
    h=1e-5*y; return (E2(y+h)-E2(y-h))/(2*h)
def xi1(p,d):
    y=math.exp(p); return -d*(1-(math.pi/3)*y*E2(y))
def xi2(p,d):
    y=math.exp(p); return d*(math.pi/3)*(y*E2(y)+y*y*dE2(y))
def eps_V(p): return 0.5*(math.sin(p/f)/f/(1+math.cos(p/f)))**2
# slow-roll pivot (repo closed forms, phi -> pi f - phi)
pe=2*f*math.atan(1/(math.sqrt(2)*f)); ce=math.cos(pe/(2*f))
ps=2*f*math.acos(ce*math.exp(-Ne/(2*f*f)))
L4=24*math.pi**2*As/(2*f*f*math.tan(ps/(2*f))**2)/(1-math.cos(ps/f))
def rhs_factory(d,L4):
    def acc(p,pd,H):
        V1=-L4/f*math.sin(p/f); c=xi1(p,d); c2=xi2(p,d)
        xd=c*pd
        # unknown pdd, Hd: pdd + 1.5H^2 c Hd = -3H pd - V1 - 1.5 H^4 c
        # 2Hd(1-H xd/2) = -pd^2 + .5H^2(c2 pd^2 + c pdd - H xd)
        A=np.array([[1,1.5*H*H*c],[-0.5*H*H*c, 2*(1-0.5*H*xd)]])
        b=np.array([-3*H*pd-V1-1.5*H**4*c, -pd*pd+0.5*H*H*(c2*pd*pd-H*xd)])
        det=A[0,0]*A[1,1]-A[0,1]*A[1,0]
        pdd=(b[0]*A[1,1]-A[0,1]*b[1])/det; Hd=(A[0,0]*b[1]-A[1,0]*b[0])/det
        return pdd,Hd,c,c2
    def rhs(t,y):
        p,pd,H,N=y
        pdd,Hd,_,_=acc(p,pd,H)
        return [pd,pdd,Hd,H]
    return rhs,acc
def H0_of(p,pd,d,L4):
    V=L4*(1+math.cos(p/f)); c=xi1(p,d)
    r=np.roots([1.5*c*pd,-3,0,0.5*pd*pd+V]); r=r[(abs(r.imag)<1e-9)&(r.real>0)].real
    H=math.sqrt((0.5*pd*pd+V)/3); return r[np.argmin(abs(r-H))]
def background(d,L4,p0=None,tpost=1.2e7):
    p0=math.pi*f-ps if p0 is None else p0
    V=L4*(1+math.cos(p0/f)); H=math.sqrt(V/3); V1=-L4/f*math.sin(p0/f)
    pd=-(V1+1.5*H**4*xi1(p0,d))/(3*H); H=H0_of(p0,pd,d,L4)
    rhs,acc=rhs_factory(d,L4)
    def end(t,y):
        _,Hd,_,_=acc(y[0],y[1],y[2]); return -Hd/y[2]**2-1
    end.terminal=True; end.direction=1
    s=solve_ivp(rhs,(0,5e8),[p0,pd,H,0.],method='DOP853',rtol=1e-11,atol=[1e-12,1e-17,1e-17,1e-10],events=end)
    ye=s.y[:,-1]; te=s.t[-1]
    s2=solve_ivp(rhs,(0,tpost),[ye[0],ye[1],ye[2],0.],method='DOP853',rtol=1e-11,atol=[1e-12,1e-17,1e-17,1e-10],dense_output=True,max_step=2e4)
    return s,s2,acc,ye
