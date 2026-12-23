# UNREVIEWED PROBE RESULT (Decision 23): not independently re-derived. It records what our computation
# gives; it is not a finding about the papers it cites. See README.md here.
# Written when the probes were committed: why run4.py (a) and run6.py print different coefficients.
"""Leading sub-horizon Delta_k, first order in the Chern-Simons coupling, against the solved modes.

With z^2 = a^2 - lambda a k thetadot/2 and h = 2v/z, the k -> infinity limit of
Delta = |h_+'|^2 - |h_-'|^2 - k^2 (|h_+|^2 - |h_-|^2) is, in our expansion,

    Delta = -(1/a) [2 H^2 (1 - eps) thetadot - (thetadot'' - Hdot thetadot - H thetadot')]   (' = d/dt)

which is -(2 - 3 eps) H^2 thetadot/a for constant thetadot: -2 in de Sitter (run6.py), +1 at eps_H = 1.
"""
from run3 import *

src = open("run3.py").read().replace("d=-1.0; L=2.09114e-9; p0=12.1800", "d=0.0; L=2.65585e-9; p0=12.9050")
ns = {}
exec(src.split("if __name__")[0], ns)  # the delta = 0 (no Gauss-Bonnet) background, as in run4.py
m, Hs, th = ns["m"], CubicSpline(ns["t"], ns["H"]), CubicSpline(ns["t"], ns["thd"])
for x in (80, 300):
    T, v, D, av, h0, dx = ns["solve"](x * m, tend=3e4, tev=np.linspace(2.0e3, 3e4, 3000))
    h, hd, td, t1, t2 = Hs(T), Hs(T, 1), th(T), th(T, 1), th(T, 2)
    lead = -(2 * h**2 * (1 + hd / h**2) * td - (t2 - hd * td - h * t1)) / av
    unit = h**2 * td / av
    print("k = %dm, eps_H %.2f..%.2f: mean Delta/(H^2 thetadot/a) = %.3f solved, %.3f expansion"
          % (x, -hd[0] / h[0] ** 2, -hd[-1] / h[-1] ** 2, (D / unit).mean(), (lead / unit).mean()))
