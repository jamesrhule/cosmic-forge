# UNREVIEWED PROBE RESULT (Decision 23): a short read-only probe from 2026-12-21, not independently
# re-derived. It records what our computation gives; it is not a finding about the papers it cites.
# See README.md here. The code below is unchanged from the run that scout.json quotes.
# Its last line is not Eq. 4.8 as printed: it uses (pi^2/90)^(-1/(1+w)) where V3 prints (pi^2/90)^(1/(1+w)),
# our slip. closed_forms.py evaluates the printed form, which gives scout.json's 1.28e-16.
import mpmath as mp, time
mp.mp.dps=22; Th=mp.mpf('1e-8'); kt=Th/16
def br(x,l):   # l*(|h'|^2-|h|^2) with k=1, eta=-x, a=1/x (H=1), z^2=a^2/2(1+l x Th/8)
    kap=1j*l*kt; nrm=mp.e**(-l*mp.pi*kt/2)
    u=lambda y: nrm*mp.whitw(kap,mp.mpf(3)/2,-2j*y)
    U=u(x); z2=(1+l*x*Th/8)/(2*x*x); zl=-1/x+l*Th/16/(1+l*x*Th/8)   # dlnz/dx
    # dW/dζ = (1/2-κ/ζ)W - W_{κ+1}/ζ ; dζ/dx=-2i
    ze=-2j*x; dU=nrm*((mp.mpf(1)/2-kap/ze)*mp.whitw(kap,mp.mpf(3)/2,ze)-mp.whitw(kap+1,mp.mpf(3)/2,ze)/ze)*(-2j)
    return l*(abs(dU-zl*U)**2-abs(U)**2)/z2
def g(x): return x**2*(br(x,1)+br(x,-1))
t=time.time()
G=mp.mpf(0); prev=mp.mpf('1e-6')
base=None
for X in (4,8):
    G+=mp.quad(g,[prev]+[mp.mpf(prev)+ (mp.mpf(X)-prev)*j/4 for j in range(1,5)],maxdegree=4); prev=mp.mpf(X)
    # <RR~> = (1/a^4) d_eta[ a^3 H^3 G/(2pi^2) * ...]: ratio to kt: leading X^4 fixes the prefactor
    if base is None: pass
    val=G/kt/2
    print(X, mp.nstr(val,12), "val/X^4 =",mp.nstr(val/X**4,8), "%.1fs"%(time.time()-t))
    P=X**4+3*X**2-10*mp.log(2*X)+mp.mpf(39)/2-10*mp.euler
    print("   V3 3.13 poly:",mp.nstr(P,12)," diff val-(X^4+3X^2-10ln2X):",mp.nstr(val-(X**4+3*X**2-10*mp.log(2*X)),10))
print("39/2-10gamma=",mp.nstr(mp.mpf(39)/2-10*mp.euler,8))
import math
M=2.43e18; 
def nBs(Tre,H,Th,w,g=100): return 315/(80896*math.pi**6)*(math.pi**2/90*g**w)**(-1/(1+w))*(Tre/M)**((1-3*w)/(1+w))*(H/M)**((3+5*w)/(1+w))*Th*(19.5-5.772157)
print("Eq4.8/4.9 w=1:",nBs(1e2,1e13,1e-5,1), "alt g exponent:",315/(80896*math.pi**6)*(math.pi**2/90)**(-.5)*100**(-.5)*(1e2/M)**(-1)*(1e13/M)**4*1e-5*13.728)
