# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
from kk import *
from run2 import norm
import warnings; warnings.filterwarnings('ignore')
for d in (-0.5,-2.0,-2.4,-2.6):
    L,p0=norm(d,1e-4); s,s2,acc,ye=background(d,L,p0=p0,tpost=2e7)
    t=np.linspace(0,8e6,40001); Y=s2.sol(t); BA=np.array([(1-.5*(acc(p,pd,H)[3]*pd*pd+acc(p,pd,H)[2]*acc(p,pd,H)[0]))/(1-.5*H*acc(p,pd,H)[2]*pd) for p,pd,H,N in Y.T])
    A=np.array([1-.5*H*xi1(p,d)*pd for p,pd,H,N in Y.T])
    print("delta %.2f m=%.4g N=%.2f phi_final/(pi f)=%.3f max=%.3f B/A max %.2f min %.2f Amin %.3f"%(d,math.sqrt(L)/f,s.y[3,-1],s2.y[0,-1]/(math.pi*f),s2.y[0].max()/(math.pi*f),BA.max(),BA.min(),A.min()),flush=True)
