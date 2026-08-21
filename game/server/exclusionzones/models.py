from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.server.leaflet import LeafletPoint, LeafletPoly, ShapelyUtil
from game.theater.exclusionzone import ExclusionZone
from game.theater.player import Player

if TYPE_CHECKING:
    from game import Game


class ExclusionZoneJs(BaseModel):
    """Wire format for an exclusion zone returned to the React client.

    The polygon is converted from DCS coordinate space to Leaflet lat/lng
    via :meth:`ShapelyUtil.poly_to_leaflet` so the map can render it directly.
    """

    id: UUID
    name: str
    side: Player
    polygon: LeafletPoly

    class Config:
        title = "ExclusionZone"

    @staticmethod
    def for_zone(zone: ExclusionZone, game: Game, side: Player) -> ExclusionZoneJs:
        """Convert a backend ExclusionZone to the JSON-serializable wire format."""
        return ExclusionZoneJs(
            id=zone.id,
            name=zone.name,
            side=side,
            polygon=ShapelyUtil.poly_to_leaflet(zone.polygon, game.theater),
        )

    @staticmethod
    def all_in_game(game: Game, side: Player) -> list[ExclusionZoneJs]:
        """Return all exclusion zones for the given side in wire format."""
        return [
            ExclusionZoneJs.for_zone(z, game, side)
            for z in game.exclusion_zones.get(side, [])
        ]


class NewExclusionZoneJs(BaseModel):
    """Request body for creating a new exclusion zone via POST /exclusion-zones/."""

    name: str
    side: Player
    coordinates: list[LeafletPoint]
