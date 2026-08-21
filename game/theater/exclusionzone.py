from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from shapely.geometry import Point as ShapelyPoint, Polygon as ShapelyPolygon

if TYPE_CHECKING:
    from game.theater.conflicttheater import ConflictTheater


@dataclass
class ExclusionZone:
    """A user-defined polygon in which the autoplanner will not plan attacks.

    The polygon is stored in DCS coordinate space (x, y) as a Shapely geometry so
    it can be tested for containment against target positions directly.
    """

    id: UUID = field(default_factory=uuid4)
    name: str = ""
    polygon: ShapelyPolygon = field(default_factory=ShapelyPolygon)


def front_line_samples(theater: ConflictTheater) -> list[ShapelyPoint]:
    """Sample points along every active front line.

    A front line follows a (possibly curved) convoy route between its two control
    points; that route is where ground combat occurs. We sample along every
    segment of that route (plus the current conflict point) so a zone overlapping
    any part of the front is detected. CAS/BAI must be able to fight along fronts,
    so such zones are invalid.
    """
    from game.theater.player import Player

    samples: list[ShapelyPoint] = []
    conflicts: Any = getattr(theater, "conflicts", lambda: [])
    for front_line in conflicts():
        for segment in front_line.segments:
            a = segment.point_a
            b = segment.point_b
            samples.extend(
                ShapelyPoint(
                    a.x + (b.x - a.x) * t,
                    a.y + (b.y - a.y) * t,
                )
                for t in (i / 20 for i in range(21))
            )
        if front_line.position is not None:
            samples.append(ShapelyPoint(front_line.position.x, front_line.position.y))
    return samples
