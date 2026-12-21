# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
# robustness: refine onset time (paper 413632) and Xi under fit choices
from kk import *
from run2 import norm
from scipy.optimize import brentq
L,p0=norm(-1.0,1e-7); s,s2,acc,ye=background(-1.0,L,p0=p0,tpost=2e6)
def B(t):
    p,pd,H,N=s2.sol(t); pdd,Hd,c,c2=acc(p,pd,H); return 1-.5*(c2*pd*pd+c*pdd)
print("L4 %.7g m %.5g onset (gamma=0) t=%.1f"%(L,math.sqrt(L)/f,brentq(B,3.5e5,4.5e5)))
def Bp(t,k=20*math.sqrt(L)/f,lam=1):
    p,pd,H,N=s2.sol(t); return B(t)-lam*k*pd/(2*math.exp(N))
print("onset with gamma=1,k=20m: %.1f"%brentq(Bp,3.5e5,4.5e5))
