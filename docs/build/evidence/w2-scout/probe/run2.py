# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
from kk import *
import kk
d=-1.0
# Lambda from A_s at 60 e-folds before the end of the GB trajectory: A_s=H^2/(8 pi^2 eps), eps=.5(phidot/H)^2
def norm(d,tol=1e-6):
    L=kk.L4
    for it in range(30):
        # find p0 with N_infl=60
        lo,hi=8.0,18.0
        for _ in range(40):
            p0=.5*(lo+hi); s,s2,acc,ye=background(d,L,p0=p0,tpost=1e3)
            if s.y[3,-1]>60: lo=p0
            else: hi=p0
            if hi-lo<1e-7: break
        p,pd,H,N=s.y[:,0]; eps=.5*(pd/H)**2; A=H*H/(8*math.pi**2*eps)
        r=As/A
        if abs(r-1)<tol: return L,p0
        L*=r
    return L,p0
if __name__=="__main__":
    for d in (0.,-1.0):
        L,p0=norm(d); print("delta",d,"L4 %.6g Lam %.6g m=%.4g p0=%.4f"%(L,L**.25,math.sqrt(L)/f,p0))
        s,s2,acc,ye=background(d,L,p0=p0)
        t=np.linspace(0,8e6,160001); Y=s2.sol(t); BA=np.empty_like(t)
        for i,(p,pd,H,N) in enumerate(Y.T):
            pdd,Hd,c,c2=acc(p,pd,H); BA[i]=(1-0.5*(c2*pd*pd+c*pdd))/(1-0.5*H*c*pd)
        sg=np.where(np.diff(np.sign(BA)))[0]
        print(" N",s.y[3,-1],"H_end %.4g phidot %.4g"%(ye[2],ye[1]),"max/min BA %.3f %.3f"%(BA.max(),BA.min()),"crossings",t[sg][:6], "WKB Xi %.4g"%np.trapezoid(np.sqrt(np.maximum(-BA,0))*np.exp(-Y[3]),t))
