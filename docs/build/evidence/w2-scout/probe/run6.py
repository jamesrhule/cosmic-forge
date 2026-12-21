# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
# de Sitter leading coefficient: WKB/exact first-order CS response deep inside the horizon, epsilon=0, constant thetadot
import mpmath as mp
mp.mp.dps=40
# x=-k eta, k=1; a=-1/(H eta); choose H=1. F^2=a^2 A, A_l=B_l=1-l*eps0*x-ish: k thd/(2a)= k*thd*H*(-eta)/2 = thd*x/2 (H=k=1)
def D(x0,thd,l,xi=mp.mpf(4000)):
    A=lambda x:1-l*thd*x/2
    # v''+ (1 - F''/F) v=0 with F=sqrt(A)/x ; integrate from x=xi (WKB) downward in x by adiabatic evaluation: use 4th-order adiabatic Omega at x0
    F=lambda x: mp.sqrt(A(x))/x
    W0=lambda x: 1-mp.diff(F,x,2)/F(x)
    O1=lambda x: mp.sqrt(W0(x))
    O2=lambda x: mp.sqrt(W0(x)+mp.mpf(3)/4*(mp.diff(O1,x)/O1(x))**2-mp.diff(O1,x,2)/O1(x)/2)
    Om=O2(x0); Op=mp.diff(O2,x0,h=mp.mpf('1e-6')) if False else (O2(x0+mp.mpf('1e-3'))-O2(x0-mp.mpf('1e-3')))/mp.mpf('2e-3')
    v=1/mp.sqrt(2*Om); Fp=mp.diff(F,x0)
    h=2*v/F(x0); hp=2*((1j*Om-Op/(2*Om))*v-Fp/F(x0)*v)/F(x0)   # d/dx
    return abs(hp)**2-abs(h)**2
for x0 in (20,60):
    x0=mp.mpf(x0); th=mp.mpf('1e-8')
    d=(D(x0,th,1)-D(x0,th,-1)); a=1/x0
    print("x=%s  Delta/(H^2 thd/a) = %s   (paper Eq.18: -1; V3 Eq.2.30 with f=theta/2: -2)"%(x0,mp.nstr(d/(th/a),6)))
