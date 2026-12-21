# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
from kk import *
phi=ps; e=1/(2*f*f*math.tan(phi/(2*f))**2); eta=(math.cos(phi/f)/f**2)/(1-math.cos(phi/f)); print("slow-roll n_s=%.4f r=%.4f"%(1-6*e+2*eta,16*e))
import warnings; warnings.filterwarnings('ignore')
for d in (0.15,0.2,0.25,0.3,0.4,-2.0,-2.4,-2.5,-2.6,-2.8,-3.0):
    try:
        L=L4; s,s2,acc,ye=background(d,L,p0=13.2,tpost=3e7)
        ended=len(s.t_events[0])>0
        print("delta %5.2f ended=%s N=%.1f phi_end/(pi f)=%.3f  post: phi_final/(pi f)=%.3f max=%.3f"%(d,ended,s.y[3,-1],ye[0]/(math.pi*f),s2.y[0,-1]/(math.pi*f),s2.y[0].max()/(math.pi*f)), s2.status)
    except Exception as ex: print("delta",d,"ERR",repr(ex)[:80])
