# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
import math
src=open('run3.py').read().split('if __name__')[0]; ns={}; exec(src,ns); np=ns['np']; m=ns['m']
tev=np.linspace(1.0e6,1.8e6,801); ks=np.linspace(2,16,57)*m; E=[]
for k in ks:
    T,v,d,av,h0,x=ns['solve'](k,tend=1.8e6,tev=tev); vd=np.gradient(v,T)*av; E.append((abs(vd)**2+k*k*abs(v)**2)[100:-100])
E=np.array(E); T=tev[100:-100]; av=np.interp(T,ns['t'],ns['a']); H=np.interp(T,ns['t'],ns['H'])
cum=np.array([np.trapezoid(ks[:i+1,None]**2*E[:i+1]/(2*math.pi**2),ks[:i+1],axis=0) for i in range(1,len(ks))])/av**4
r=cum/(3*H**2)
for i in range(0,len(r),4): print("kUV=%.2f m (%.2e GeV): rho_GW/rho_tot over t=1.1-1.7e6: %.2e .. %.2e"%(ks[i+1]/m,ks[i+1]*2.44e18,r[i].min(),r[i].max()))
