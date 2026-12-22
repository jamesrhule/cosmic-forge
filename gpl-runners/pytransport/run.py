"""PyTransport 3.0 (GPL-3.0-or-later source files) in its own process (``gpl-runners/README.md``).

PyTransport writes a C++ file for one potential, compiles it and imports the result. Its
own ``compileName`` does that inside its installed package with pip, so the runner works
on a copy in its temporary directory and calls g++ itself.

The potentials are the ones in ``POTENTIALS``, built here from sympy symbols; parameters
are numbers. PyTransport turns an expression into C++ and compiles it, so no expression
is ever taken from the caller.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import sysconfig
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import sympy as sym

sys.path.append(str(Path(__file__).resolve().parents[1]))
from runner_io import serve

# V(fields, parameters) in reduced Planck units, with the number of each.
POTENTIALS: dict[str, tuple[int, int, Any]] = {
    "starobinsky": (1, 1, lambda f, p: 3 * p[0] ** 2 / 4 * (1 - sym.exp(-sym.sqrt(sym.Rational(2, 3)) * f[0])) ** 2),
    "natural": (1, 2, lambda f, p: p[0] ** 4 * (1 - sym.cos(f[0] / p[1]))),
    "hilltop": (1, 3, lambda f, p: p[0] * (1 - (f[0] / p[1]) ** p[2])),
    "double_quadratic": (2, 2, lambda f, p: p[0] ** 2 * f[0] ** 2 / 2 + p[1] ** 2 * f[1] ** 2 / 2),
}


def _compile(name: str) -> Any:
    fields, parameters, V = POTENTIALS[name]
    here = Path.cwd()
    found = find_spec("PyTransport")
    assert found is not None and found.submodule_search_locations
    package = here / "PyTransport"
    shutil.copytree(found.submodule_search_locations[0], package)
    sys.path.insert(0, str(here))
    from PyTransport.PyTransPy import PyTransSetup as setup

    assert Path(setup.__file__).is_relative_to(package)
    # Its pip and build commands; the compiler is called below instead.
    setup.subprocess = SimpleNamespace(run=lambda *_, **__: SimpleNamespace(stdout="", stderr=""))
    setup.potential(V(sym.symarray("f", fields), sym.symarray("p", parameters)), fields, parameters)
    setup.compileName("Model")
    source = package / "PyTransCpp"
    target = here / f"PyTransModel{sysconfig.get_config_var('EXT_SUFFIX')}"
    includes = [sysconfig.get_paths()["include"], np.get_include(), str(source), str(source / "cppsrc" / "stepper")]
    subprocess.run(
        ["g++", "-O2", "-shared", "-fPIC", "-w", *(f"-I{path}" for path in includes), str(source / "PyTrans.cpp"),
         str(source / "cppsrc" / "stepper" / "rkf45.cpp"), "-o", str(target)],
        check=True)
    import PyTransModel

    return PyTransModel


def background(potential: str, parameters: list[float], fields: list[float], velocities: list[float],
               N: list[float], rtol: float) -> dict[str, Any]:
    """Fields, dφ/dt and H at the e-folds N, from the values at N[0]."""
    model, p = _compile(potential), np.array(parameters, dtype=float)
    start = np.array([*fields, *velocities], dtype=float)
    path = model.backEvolve(np.array(N, dtype=float), start, p, np.array([1e-25, rtol]), False)
    n = len(fields)
    return {"N": path[:, 0].tolist(), "fields": path[:, 1:1 + n].tolist(), "velocities": path[:, 1 + n:].tolist(),
            "H": [model.H(row[1:].copy(), p) for row in path]}


serve({"background": background}, packages=["pytransport"])
