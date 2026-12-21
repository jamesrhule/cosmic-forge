# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
import math
src=open('run3.py').read().split('if __name__')[0]; ns={}; exec(src,ns); np=ns['np']; m=ns['m']; H=ns['H0']; td=ns['td0']
g=106.75; s=(2*math.pi**2/45)*g*(3*H*H*30/(math.pi**2*g))**.75
print("H*=%.3e thd/H=%.3f s*=%.3e (2.3 g^.25 H^1.5=%.3e)"%(H,td/H,s,2.3*g**.25*H**1.5))
def y22(mu,Xi): return 3/(64*math.pi**4)*H*H*td*mu**3/Xi*math.exp(2*Xi*mu)/s
def y23(mu,Xi,r=None,HH=None): 
    r=td/H if r is None else r; HH=H if HH is None else HH
    return 1e-4*math.exp(2*Xi*mu)/Xi*r*HH**1.5*mu**3
M=2.44e18
print("paper's rounded text numbers: Eq23 with (H/M)^1.5=1e-9, thd/H=1, Xi=2e5, mu=25m, m=5e-6 : %.2e ; with Xi=3.0e5: %.2e"%(1e-4*math.exp(2*2e5*1.25e-4)/2e5*1e-9*1.25e-4**3, 1e-4*math.exp(2*3e5*1.25e-4)/3e5*1e-9*1.25e-4**3))
for Xi in (2e5,3.0e5):
    print("Xi %.1e computed H*,thd*: mu=25m  Eq22/s %.2e  Eq23 printed %.2e"%(Xi,y22(25*m,Xi),y23(25*m,Xi)))
    from scipy.optimize import brentq
    mu=brentq(lambda u: math.log(y22(u,Xi)/2.4e-10),1e-6,1e-3); print("   mu giving nL/s=2.4e-10 (Eq22): %.3e M_P = %.2e GeV = %.1f m; dlnY/dlnmu = %.1f ; d ln Y for 1%% in Xi %.2f"%(mu,mu*M,mu/m,3+2*Xi*mu,2*Xi*mu*.01))
# direct Eq.17 with solved modes
tev=np.linspace(8.6e6,1e7,1401); ks=np.linspace(2,25,139)*m
D=np.empty((len(ks),len(tev)))
import time; t0=time.time()
for i,k in enumerate(ks): T,v,d,av,h0,x=ns['solve'](k,tev=tev); D[i]=d
print("modes s",time.time()-t0)
for muk in (15,20,25):
    q=ks<=muk*m*1.0001; I=np.trapezoid(ks[q,None]**3*D[q],ks[q],axis=0)*3/(32*math.pi**4)/s
    print("direct Eq17 at late t, kUV=%dm a*: nL a^3/(a*^3 s*) mean %.2e  min %.2e  max %.2e | Eq22/s with Xi=3.0e5: %.2e"%(muk,I.mean(),I.min(),I.max(),y22(muk*m,3e5)))
