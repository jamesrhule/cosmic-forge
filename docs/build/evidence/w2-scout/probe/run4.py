# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
# checks: (a) delta=0: is Eq.18 recovered? (b) linear response vs finite gamma for one mode
import re,sys
src=open('run3.py').read()
g0=src.replace('d=-1.0; L=2.09114e-9; p0=12.1800','d=0.0; L=2.65585e-9; p0=12.9050').split('if __name__')[0]
ns={}; exec(g0,ns); np=ns['np']; m=ns['m']; D18=-ns['H0']**2*ns['td0']
for x in (5,20,80,300):
    T,v,D,av,h0,dx=ns['solve'](x*m,tend=3e4,tev=np.linspace(2.0e3,3e4,300)); 
    H=np.interp(T,ns['t'],ns['H']); td=np.interp(T,ns['t'],ns['thd'])
    print("delta=0 k/m",x,"Delta/Eq18(t): first %.3f mean %.3f"%(D[0]/(-H[0]**2*td[0]/av[0]), np.mean(D/(-H**2*td/av))))
# (b)
g1=src.split('if __name__')[0]; ns={}; exec(g1,ns); m=ns['m']; k=20*m
from scipy.integrate import solve_ivp
def full(g,tend=9e6):
    T0,h,hd,P=ns['init'](k,g)
    def rhs(tt,y):
        e=g*k*float(ns['se'](tt)); A=float(ns['sA'](tt))-e;B=float(ns['sB'](tt))-e;av=float(ns['sa'](tt)); h=y[0]+1j*y[1];P=y[2]+1j*y[3]
        hd=P/(av**3*A); Pd=-av*k*k*B*h; return [hd.real,hd.imag,Pd.real,Pd.imag]
    r=solve_ivp(rhs,(T0,tend),[h.real,h.imag,P.real,P.imag],method='DOP853',rtol=1e-11,atol=np.array([abs(h)]*2+[abs(P)]*2)*1e-13)
    y=r.y[:,-1];A=float(ns['sA'](tend))-g*k*float(ns['se'](tend)); av=float(ns['sa'](tend)); hd=(y[2]+1j*y[3])/(av**3*A); h=y[0]+1j*y[1]
    return av**2*abs(hd)**2-k*k*abs(h)**2
G=2e3
fd=(full(G)-full(-G))/G    # Delta per unit gamma
T,v,D,av,h0,dx=ns['solve'](k,tend=9e6,tev=[9e6])
print("k=20m t=9e6: Delta linear response %.5e, finite difference %.5e"%(D[-1],fd))
