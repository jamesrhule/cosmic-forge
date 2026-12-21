# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
import sys,time,json,math
sys.path.insert(0,sys.argv[1])
import numpy as np
from ucgle_f1.domain import *
from ucgle_f1.m7_infer.couplings import coupling_profile, A_END_H_END
from ucgle_f1.m4_anomaly.physical import *
fx=json.load(open(sys.argv[2])); cfg=RunConfig.model_validate(fx['config'])
def prof(pot=None,cp=None): return coupling_profile(pot or cfg.potential.engine(),cp or cfg.couplings)
t=time.time(); p=prof(); print("profile %.2fs"%(time.time()-t)); bg=TensorBackground(p.arrays); T=cfg.reheating.T_reh_GeV/2.435e18
def Y(k,**kw):
    t=time.time(); r=lepton_number(bg,k,T,uv_probe=False,**kw); return r.Y_L,time.time()-t,r
def grid(n,lo=-1,hi=1): return np.logspace(lo,hi,n)
y8,dt,r=Y(grid(8)); print("nk=8 Y=%.6e  %.2fs"%(y8,dt)); 
for n in (15,29): y,dt,rr=Y(grid(n)); print("nk=%d Y=%.6e  rel to 8: %.3e  %.2fs"%(n,y,y/y8-1,dt)); y8n=y
print("local log-slope of k^3 f at top (k 5->10):", np.log(rr.k[-1]**3*rr.per_mode_time[-1]/(rr.k[-8]**3*rr.per_mode_time[-8]))/np.log(rr.k[-1]/rr.k[-8]))
for rt in (1e-7,1e-8,1e-10): y,dt,_=Y(grid(8),rtol=rt); print("rtol",rt,"rel %.2e %.2fs"%(y/y8-1,dt))
for o in (2,6): 
    try: y,dt,_=Y(grid(8),order=o); print("order",o,"rel %.3e"%(y/y8-1))
    except Exception as e: print("order",o,"ERR",str(e)[:120])
# tau/background grid halving: decimate arrays
from dataclasses import replace
ar=p.arrays; n=len(ar.N); idx=np.unique(np.r_[np.arange(0,n,2),n-1])
ar2=replace(ar,**{f:getattr(ar,f)[idx] for f in ("N","tau","a","H","eps","delta_T","Delta","g")})
b2=TensorBackground(ar2); y=lepton_number(b2,grid(8),T,uv_probe=False).Y_L; print("background halved rel %.2e"%(y/y8-1))
