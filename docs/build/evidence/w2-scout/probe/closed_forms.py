# UNREVIEWED PROBE RESULT (Decision 23): not independently re-derived. It records what our computation
# gives; it is not a finding about the papers it cites. See README.md here.
# Written when the probes were committed: the numbers scout.json quotes that no original script prints.
"""Closed forms behind scout.json's P1-05, P1-08 and P1-10 notes (M_Pl = 1 unless GeV is named)."""
import math

pi = math.pi
S_COEF = 2.3 * 100**0.25  # V2's entropy density s = 2.3 g*^(1/4) H^(3/2), g* = 100
print("V2 Eq. 22 / s: prefactor 3/(64 pi^4)/(2.3 g*^1/4)  = %.2e (Eq. 23 prints 1e-4)" % (3 / (64 * pi**4) / S_COEF))
print("V2 Eq. 19 / s: prefactor 3/(128 pi^4)/(2.3 g*^1/4) = %.2e (Eq. 20 prints 1e-4)" % (3 / (128 * pi**4) / S_COEF))
print("anomaly coefficient, V2 Eq. 1 / V3 Eq. 2.24: %.1f" % ((3 / (16 * pi**2)) / (3 / (24 * (4 * pi) ** 2))))

FINITE = 39 / 2 - 10 * 0.5772156649015329
print("V3 finite part 39/2 - 10 gamma = %.4f; a factor 2 in the infrared scale moves it by 10 ln 2 = %.2f" % (FINITE, 10 * math.log(2)))


def v3_eq_4_8(T_reh, H, Theta, w, g=100.0, M=2.43e18):
    """n_B/s as V3 Eq. 4.8 prints it (epsilon_w.o = 1); T_reh and H in GeV."""
    return (315 / (80896 * pi**6) * (pi**2 / 90) ** (1 / (1 + w)) * g ** (-w / (1 + w))
            * (T_reh / M) ** ((1 - 3 * w) / (1 + w)) * (H / M) ** ((3 + 5 * w) / (1 + w)) * Theta * FINITE)


print("V3 Eq. 4.8 at Eq. 4.9's reference values: n_B/s = %.2e (Eq. 4.9 prints 1.3e-16)" % v3_eq_4_8(1e2, 1e13, 1e-5, 1))

# V3 Eq. 4.7 at V2's delta = -1 end of inflation (run3.py), Gauss-Bonnet growth ignored.
# V3: Theta = -8 H f'/a; V2's theta is 2 f, so |Theta| = 4 H thetadot.
H, thd = 3.104e-6, 5.901e-6
n_L = 1 / (2048 * pi**4) * H**5 * (4 * H * thd) * FINITE
print("V3 Eq. 4.7 at H = %.3e, thetadot = %.3e: |n_L|/s = %.1e" % (H, thd, n_L / (S_COEF * H**1.5)))

obs = 2.4e-10  # observed |n_L|/s as V2 uses it
print("n_L/s = 2.4e-10 -> eta_B = 28/79 x 7.04 x n_L/s = %.2e; ulysses_bridge.py's /7.04 gives %.2e (ratio %.1f)"
      % (28 / 79 * 7.04 * obs, 28 / 79 * obs / 7.04, 7.04**2))
