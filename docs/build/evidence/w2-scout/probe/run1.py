# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
from kk import *
m=math.sqrt(L4)/f
print("Lambda=%.5g m=%.4g 1/m=%.4g ps(from hilltop)=%.4f"%(L4**.25,m,1/m,math.pi*f-ps))
for d in (0.,-0.5,-1.,-2.):
    s,s2,acc,ye=background(d,L4)
    print("delta",d,"N_infl %.3f phi_end %.4f (pi f=%.3f) H_end %.4g phidot_end %.4g phidot/H %.3f"%(s.y[3,-1],ye[0],math.pi*f,ye[2],ye[1],ye[1]/ye[2]), s2.message[:40])
    t=np.linspace(0,min(8e6,s2.t[-1]),160001); Y=s2.sol(t)
    BA=np.empty_like(t); A=np.empty_like(t)
    for i,(p,pd,H,N) in enumerate(Y.T):
        pdd,Hd,c,c2=acc(p,pd,H); A[i]=1-0.5*H*c*pd; BA[i]=(1-0.5*(c2*pd*pd+c*pdd))/A[i]
    sg=np.where(np.diff(np.sign(BA)))[0]
    print("   B/A at 0: %.3f max %.3f min %.3f Amin %.3f  sign changes t:"%(BA[0],BA.max(),BA.min(),A.min()), t[sg][:8])
    if len(sg)>=2:
        neg=np.where(BA<0,np.sqrt(np.abs(np.minimum(BA,0))),0)*np.exp(-Y[3])
        w=(t<t[-1]); print("   WKB Xi = int sqrt(-B/A) a*/a dt: first %.4g total %.4g"%(np.trapezoid(neg[:sg[1]+2],t[:sg[1]+2]),np.trapezoid(neg,t)))
