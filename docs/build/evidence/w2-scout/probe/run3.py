# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
from kk import *
import sys
d=-1.0; L=2.09114e-9; p0=12.1800; gamma=1.0
m=math.sqrt(L)/f
s,s2,acc,ye=background(d,L,p0=p0,tpost=1.05e7)
# arrays t in [0,T], with a(0)=1 (a_*=1)
t=np.linspace(0,1.0e7,400001); Y=s2.sol(t); n=len(t)
A0=np.empty(n);B0=np.empty(n);thd=np.empty(n);H=Y[2];a=np.exp(Y[3])
for i,(p,pd,h,N) in enumerate(Y.T):
    pdd,Hd,c,c2=acc(p,pd,h); A0[i]=1-.5*h*c*pd; B0[i]=1-.5*(c2*pd*pd+c*pdd); thd[i]=gamma*pd
e1=thd/(2*a)   # eps_lambda = k*e1
sA,sB,sa,se=[CubicSpline(t,x) for x in (A0,B0,a,e1)]
H0=H[0]; td0=thd[0]
print("m %.4g H* %.4g thetadot* %.4g"%(m,H0,td0))
# local derivative helpers at t=0 from splines
def init(k,g):   # WKB data h,hdot for helicity with CS strength g (A=A0-g k e1)
    T=np.linspace(0,4e4,801); T=T
    A=sA(T)-g*k*se(T); B=sB(T)-g*k*se(T); av=sa(T); F=av*np.sqrt(A)
    sF=CubicSpline(T,F); # F''/F = a^2 (Fddot/F + H Fdot/F)
    HH=CubicSpline(T,np.log(av))(T,1)
    om2=k*k*B/A-av**2*(sF(T,2)/F+HH*sF(T,1)/F); om=np.sqrt(om2)
    som=CubicSpline(T,om); T0=2e3; i=np.argmin(abs(T-T0))
    w=float(som(T0)); wd=float(som(T0,1)); Fv=float(sF(T0)); Fd=float(sF(T0,1)); a0=float(sa(T0))
    v=1/math.sqrt(2*w); vd=(-1j*w/a0-.5*wd/w)*v
    h=2*v/Fv; hd=2*(vd-Fd/Fv*v)/Fv; Av=float(sA(T0)-g*k*se(T0))
    return T0,h,hd,a0**3*Av*hd
def solve(k,tend=1.0e7,tev=None,ic=True):
    T0,h,hd,P=init(k,0.0); G=1e3
    _,hp,_,Pp=init(k,G); _,hm,_,Pm=init(k,-G); dh=(hp-hm)/(2*G) if ic else 0j; dP=(Pp-Pm)/(2*G) if ic else 0j
    def rhs(tt,y):
        A=float(sA(tt));B=float(sB(tt));av=float(sa(tt));e=float(se(tt))*k
        h0=y[0]+1j*y[1];P0=y[2]+1j*y[3];x=y[4]+1j*y[5];q=y[6]+1j*y[7]
        hd=P0/(av**3*A); Pd=-av*k*k*B*h0; xd=(q+av**3*e*hd)/(av**3*A); qd=-av*k*k*(B*x-e*h0)
        return [hd.real,hd.imag,Pd.real,Pd.imag,xd.real,xd.imag,qd.real,qd.imag]
    y0=[h.real,h.imag,P.real,P.imag,dh.real,dh.imag,dP.real,dP.imag] if ic else [h.real,h.imag,P.real,P.imag,0,0,0,0]
    sc=[abs(h)]*2+[abs(P)]*2+[max(abs(dh),1e-30)]*2+[max(abs(dP),1e-30)]*2
    r=solve_ivp(rhs,(T0,tend),y0,method='DOP853',rtol=1e-9,atol=np.array(sc)*1e-10,t_eval=tev)
    h0=r.y[0]+1j*r.y[1];P0=r.y[2]+1j*r.y[3];x=r.y[4]+1j*r.y[5];q=r.y[6]+1j*r.y[7]
    A=sA(r.t);av=sa(r.t);e=se(r.t)*k; hd=P0/(av**3*A); xd=(q+av**3*e*hd)/(av**3*A)
    v=av*np.sqrt(A)*h0/2
    D=4*(av**2*(hd.conj()*xd).real-k*k*(h0.conj()*x).real)
    return r.t,v,D,av,h0,x
if __name__=="__main__":
    tev=np.concatenate([[2e3,1e5,4e5],np.linspace(8.5e6,1e7,1500)])
    ks=np.array([1,3,5,10,15,20,25,30,35])*m; amp=[]
    for k in ks:
        T,v,D,av,h0,x=solve(k,tev=tev)
        late=T>8.4e6
        am=np.max(np.abs(v[late].real)); amp.append(am)
        D18=-H0**2*td0/1.0
        print("k/m %.0f |Re v|max late %.3e  Delta(t~0)/Eq18 %.3f  Delta late: max %.3e min %.3e mean %.3e ; Eq21(Xi=3e5) %.3e"%(k/m,am,D[0]/D18,D[late].max(),D[late].min(),D[late].mean(),D18*math.exp(2*3.0e5*k)))
        sys.stdout.flush()
    p=np.polyfit(ks,np.log(amp),1); print("Xi fit (m..35m) = %.4g ; fit k>=10m: %.4g"%(p[0],np.polyfit(ks[3:],np.log(amp[3:]),1)[0]))
