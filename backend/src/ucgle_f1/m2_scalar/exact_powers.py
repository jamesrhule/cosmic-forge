"""A limit on the integers sympy computes for a power of an exact number (W1 R5-CAPS, round 4).

``n**e`` with an exact n is the one step in which sympy computes a number far
larger than its operands in a single C call, which no CPU limit can interrupt
(D8, E1, E4). It reaches that step by many routes: a power as written,
``exp(k*log(n))``, a product that merges the powers of a common factor
(``12**(1/89)*18**(1/97)``: the denominators multiply), a derivative's chain
rule. All of them end in ``Rational._eval_power`` or ``Integer._eval_power``.
Round 3 bounded the integers route by route, before each operation, and missed
two routes; the limit here is applied in those two methods, where the size of
the integer about to be computed is known.

* An integer power whose result exceeds ``MAX_POWER_BITS`` is refused
  (:class:`TooManyDigits`).
* A fractional power of an integer longer than ``MAX_ROOT_BASE_BITS`` is
  refused the same way. Surds with one exponent merge into one root, so their
  bases multiply (``2**(1/3)*3**(1/3)`` is ``6**(1/3)``), and before it takes
  roots out sympy tests what is left of that integer for primality: one modular
  power, a single C call, tens of seconds long at 40,000 bits.
* Any other fractional power is computed or kept. Sympy pulls ``n**(p/q)``
  apart into the primes of n and collects them again under one root,
  ``2**v * 3**w`` with v and w up to q - 1. Where that integer would exceed
  float64's range the power is left as it is written, which has the same value
  and is what sympy itself does when it finds nothing to pull out.

* The primality test itself refuses an integer that long, too. Sympy also asks
  it about the base of a power with a symbolic exponent (``n**a``, whose equal
  exponents merge the bases just as well), through assumption queries.
* Sympy makes those queries in a random order, so whether one of them reached
  the primality test, and how long they all took, was a matter of chance: a
  potential could pass at submit and be refused in the worker (W2
  caps-random-verdict). Within the block their order is fixed, alphabetical with
  the two about primes last, so both do the same work.

All of it applies only within :func:`limited_powers`, on the thread that entered
it: the functions are sympy's own everywhere else.
"""

from __future__ import annotations

import functools
import importlib
import math
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import sympy as sp
from sympy.core.cache import clear_cache
from sympy.ntheory import factor_, primetest

# 30,000 digits: far beyond any constant the caps accept (1000), and computed
# in well under a millisecond.
MAX_POWER_BITS = 100_000
MAX_ROOT_BITS = sys.float_info.max_exp
# Longer than any constant the caps accept (1000 digits, 3322 bits).
MAX_ROOT_BASE_BITS = 4096


class TooManyDigits(ValueError):
    """An exact power sympy was about to compute, or take the root of, is longer
    than ``bits``."""

    def __init__(self, bits: int = MAX_POWER_BITS) -> None:
        super().__init__(f"more than {bits} bits")
        self.bits = bits


class _Thread(threading.local):
    limited = False


_THREAD = _Thread()


@contextmanager
def limited_powers() -> Iterator[None]:
    """Limit sympy's exact powers in this block, on this thread."""
    if _THREAD.limited:
        yield
        return
    _THREAD.limited = True
    try:
        yield
    except TooManyDigits:
        clear_cache()  # a query stopped half-way is remembered as undecided
        raise
    finally:
        _THREAD.limited = False


def _root_bits(n: int, e: sp.Rational) -> int:
    """Bits of the integer sympy would collect under the root of ``n**e``, at most
    (``Integer._eval_power``: the primes whose reduced exponent is prime to e's
    denominator, with the gcd of those exponents taken out)."""
    if n.bit_length() * e.q <= MAX_ROOT_BITS:
        return 0
    left = {prime: k * e.p % e.q for prime, k in sp.Integer(n).factors(limit=2**15).items()}
    left = {prime: v for prime, v in left.items() if v and math.gcd(v, e.q) == 1}
    common = math.gcd(*left.values())
    return sum(v // common * prime.bit_length() for prime, v in left.items())


def _limit(cls: type[sp.Rational]) -> None:
    original: Callable[[sp.Rational, sp.Expr], sp.Expr | None] = cls._eval_power

    @functools.wraps(original)
    def _eval_power(self: sp.Rational, expt: sp.Expr) -> sp.Expr | None:
        if _THREAD.limited and isinstance(expt, sp.Rational):
            size = max(abs(self.p), self.q).bit_length() - 1  # a power of 2 is one bit longer
            if size * (abs(expt.p) // expt.q) > MAX_POWER_BITS:
                raise TooManyDigits
            if (cls is sp.Integer and expt.q > 1
                    and abs(self.p).bit_length() > MAX_ROOT_BASE_BITS):
                raise TooManyDigits(MAX_ROOT_BASE_BITS)
            # (A negative power is turned round first and comes back here.)
            if (cls is sp.Integer and expt.q > 1 and expt.p > 0
                    and _root_bits(abs(self.p), expt) > MAX_ROOT_BITS):
                return None
        return original(self, expt)

    cls._eval_power = _eval_power


_limit(sp.Rational)
_limit(sp.Integer)


def _limit_primality_test() -> None:
    original: Callable[[int], bool] = primetest.isprime

    @functools.wraps(original)
    def isprime(n: int) -> bool:
        # (Raised, not answered "unknown": is_prime and is_composite would then
        # ask each other without end.)
        if _THREAD.limited and int(n).bit_length() > MAX_ROOT_BASE_BITS:
            raise TooManyDigits(MAX_ROOT_BASE_BITS)
        return original(n)

    primetest.isprime = isprime  # Integer._eval_is_prime imports it at each call
    factor_.isprime = isprime


_limit_primality_test()


def _order_the_queries() -> None:
    # (The package has a function of the module's name, so an import statement
    # finds that.)
    assumptions = importlib.import_module("sympy.core.assumptions")
    original: Callable[[list[str]], None] = assumptions.shuffle

    @functools.wraps(original)
    def shuffle(facts: list[str]) -> None:
        if _THREAD.limited:
            facts.sort(key=lambda fact: (fact in ("composite", "prime"), fact))
        else:
            original(facts)

    assumptions.shuffle = shuffle  # type: ignore[attr-defined]


_order_the_queries()
