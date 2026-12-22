# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
import sys,time
sys.path.insert(0,sys.argv[1])
import ucgle_f1; print(ucgle_f1.__file__)
from ucgle_f1.domain import *
from ucgle_f1.m7_infer.pipeline import *
from ucgle_f1.m7_infer.pipeline import _budget_total
from ucgle_f1.m7_infer.audit import run_audit
import json
fx=json.load(open(sys.argv[2])); 
cfgs={}
c=dict(fx['config']); c['precision']='fast'; cfgs['fixture-fast']=RunConfig.model_validate(c)
c2=dict(c); c2['precision']='standard'; cfgs['fixture-standard']=RunConfig.model_validate(c2)
cfgs['audit-kk']=RunConfig(potential=Potential(kind="natural", params={"f_a": 1.0, "Lambda": 1.0e-3}) ,couplings=Couplings(xi=1.0e-3, theta_grav=1.0e-3, f_a=1.0e17,M_star=1.0e18, M1=1.0e12, S_E2=1.0),reheating=Reheating(Gamma_phi=1.0e-6, T_reh_GeV=1.0e13),precision="fast")
for n,cfg in cfgs.items():
    t=time.time()
    try: pr=RunPipeline(seed=0).run(cfg)
    except Exception as e: print(n,'ERR',e); continue
    print("==",n,"%.1fs"%(time.time()-t),pr.module_seconds)
    a=pr.anomaly; print(" dN_L",a.delta_N_L,"V4",a.delta_Q_A_V4,"dis",a.v4_rel_disagreement,"uv",a.uv_band_sensitivity,"norm",a.normalisation_residual,"err",a.physical_error); print(" refusal:",eta_B_refusal(pr)); print(" budget",_budget_total(pr))
    print("  "," ".join(f"{x.id}:{x.verdict}({x.value if x.value is None else '%.3g'%x.value})" for x in run_audit(pr)))
