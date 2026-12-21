"""Tool arguments more than one tool module takes."""

from __future__ import annotations

from pydantic import BaseModel


class NoInput(BaseModel):
    """A tool without arguments."""


class RunIdInput(BaseModel):
    run_id: str


__all__ = ["NoInput", "RunIdInput"]
