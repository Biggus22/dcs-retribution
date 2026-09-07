"""Offensive target queue entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from game.ato.flighttype import FlightType


@dataclass
class OffensiveQueueEntry:
    """One ordered offensive target for manual queue planning.

    ``control_point_id`` identifies the target control point. It is resolved
    to a live object at generation time so stale entries (captured or removed
    control points) can be skipped with a warning.

    ``task`` is the package type to plan, or None for AUTO (infer from the
    target: DEAD for IADS, ANTISHIP for naval, STRIKE otherwise).

    ``tarcap`` adds a TARCAP flight to the package when True.
    """

    control_point_id: UUID
    task: Optional[FlightType] = None
    tarcap: bool = False
