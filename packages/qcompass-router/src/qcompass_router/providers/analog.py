"""One analog (neutral-atom) program for QuEra and for Pasqal (P2-01).

Both machines run the same kind of program: atoms at given positions, and one
global Rydberg drive whose amplitude and detuning are piecewise linear in time.
:class:`AnalogProgram` holds exactly that, in micrometres, microseconds and
rad/us, and each adapter writes it in its provider's format. Nothing a user
sends is handed to a provider's own parser.

The interaction between the atoms is the machine's (C6 of its Rydberg state),
so one program does not give the same state on both.
"""

from __future__ import annotations

import itertools
import json
import math
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..job_protocol import UnsupportedProgram

MAX_SITES = 256
MAX_POINTS = 1000


class AnalogProgram(BaseModel):
    """Positions, then the drive at ``times_us`` with straight lines in between."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    sites_um: tuple[tuple[float, float], ...] = Field(min_length=1, max_length=MAX_SITES)
    times_us: tuple[float, ...] = Field(min_length=2, max_length=MAX_POINTS)
    rabi_rad_per_us: tuple[float, ...]
    detuning_rad_per_us: tuple[float, ...]
    phase_rad: float = 0.0

    @model_validator(mode="after")
    def _consistent(self) -> AnalogProgram:
        n = len(self.times_us)
        if len(self.rabi_rad_per_us) != n or len(self.detuning_rad_per_us) != n:
            msg = "times_us, rabi_rad_per_us and detuning_rad_per_us must have equal length"
            raise ValueError(msg)
        if self.times_us[0] != 0.0 or any(
            b <= a for a, b in zip(self.times_us, self.times_us[1:], strict=False)
        ):
            msg = "times_us must start at 0 and increase"
            raise ValueError(msg)
        if min(self.rabi_rad_per_us) < 0.0:
            msg = "rabi_rad_per_us cannot be negative"
            raise ValueError(msg)
        if len(set(self.sites_um)) != len(self.sites_um):
            msg = "two atoms share a position"
            raise ValueError(msg)
        return self


def blockade_pair(
    distance_um: float, rabi_rad_per_us: float, *, ramp_us: float = 0.05,
) -> AnalogProgram:
    """Two blockaded atoms driven for a pi pulse of the pair: (|gr> + |rg>)/sqrt(2).

    The analog counterpart of a Bell pair. Within the blockade radius the pair
    couples to that state with sqrt(2) times one atom's Rabi frequency, so the
    pulse's area is pi/sqrt(2); the two linear ramps count half each.
    """
    plateau = math.pi / (math.sqrt(2.0) * rabi_rad_per_us) - ramp_us
    if plateau <= 0.0:
        msg = "The pulse is shorter than its ramps."
        raise UnsupportedProgram(msg)
    return AnalogProgram(
        sites_um=((0.0, 0.0), (0.0, distance_um)),
        times_us=(0.0, ramp_us, ramp_us + plateau, 2 * ramp_us + plateau),
        rabi_rad_per_us=(0.0, rabi_rad_per_us, rabi_rad_per_us, 0.0),
        detuning_rad_per_us=(0.0, 0.0, 0.0, 0.0),
    )


def as_analog(program: Any) -> AnalogProgram:
    """An :class:`AnalogProgram` from itself, a dict, or its JSON text."""
    if isinstance(program, AnalogProgram):
        return program
    try:
        if isinstance(program, str):
            return AnalogProgram.model_validate_json(program)
        if isinstance(program, dict):
            return AnalogProgram.model_validate(program)
    except ValidationError as exc:
        first = exc.errors(include_url=False, include_input=False)[0]
        where = ".".join(str(p) for p in first["loc"]) or "program"
        msg = f"Not an analog program: {where}: {first['msg']}."
        raise UnsupportedProgram(msg) from None
    msg = f"Not an analog program: {type(program).__name__}. Send AnalogProgram or its JSON."
    raise UnsupportedProgram(msg)


def dumps(program: AnalogProgram) -> str:
    """Canonical JSON, for hashing."""
    return json.dumps(program.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def to_braket_ahs(program: AnalogProgram) -> Any:
    """``braket.ahs.AnalogHamiltonianSimulation``, in SI units."""
    from braket.ahs import AnalogHamiltonianSimulation, AtomArrangement, DrivingField
    from braket.timings import TimeSeries

    register = AtomArrangement()
    for x, y in program.sites_um:
        register.add((Decimal(str(x)) * Decimal("1e-6"), Decimal(str(y)) * Decimal("1e-6")))

    def series(values: tuple[float, ...]) -> Any:
        out = TimeSeries()
        for t, v in zip(program.times_us, values, strict=True):
            out.put(t * 1e-6, v * 1e6)
        return out

    phase = TimeSeries()
    for t in (0.0, program.times_us[-1]):
        phase.put(t * 1e-6, program.phase_rad)
    drive = DrivingField(
        amplitude=series(program.rabi_rad_per_us), phase=phase,
        detuning=series(program.detuning_rad_per_us),
    )
    return AnalogHamiltonianSimulation(register=register, hamiltonian=drive)


def to_pulser(program: AnalogProgram, device: Any) -> Any:
    """A measured ``pulser.Sequence`` on ``device``'s global Rydberg channel.

    Pulser counts in whole nanoseconds and in steps of the channel's clock, so
    each segment is rounded to that grid; a segment shorter than one step is
    refused rather than dropped.
    """
    from pulser import Pulse, Register, Sequence
    from pulser.waveforms import CompositeWaveform, RampWaveform

    names = {f"q{i}": site for i, site in enumerate(program.sites_um)}
    sequence = Sequence(Register(names), device)
    sequence.declare_channel("rydberg", "rydberg_global")
    clock = int(sequence.declared_channels["rydberg"].clock_period)
    edges = [clock * round(t * 1000.0 / clock) for t in program.times_us]
    lengths = [b - a for a, b in itertools.pairwise(edges)]
    if min(lengths) < clock:
        msg = f"A segment is shorter than the device's clock step of {clock} ns."
        raise UnsupportedProgram(msg)

    def wave(values: tuple[float, ...]) -> Any:
        ramps = [
            RampWaveform(n, a, b)
            for n, a, b in zip(lengths, values, values[1:], strict=False)
        ]
        return ramps[0] if len(ramps) == 1 else CompositeWaveform(*ramps)

    pulse = Pulse(
        wave(program.rabi_rad_per_us), wave(program.detuning_rad_per_us), program.phase_rad,
    )
    try:
        sequence.add(pulse, "rydberg")
        sequence.measure("ground-rydberg")
    except ValueError as exc:
        msg = f"The device {device.name} cannot run the program: {exc}"
        raise UnsupportedProgram(msg) from None
    return sequence


__all__ = ["AnalogProgram", "as_analog", "blockade_pair", "dumps", "to_braket_ahs", "to_pulser"]
