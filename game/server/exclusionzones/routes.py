from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from uuid import UUID

from dcs import Point
from dcs.mapping import LatLng
from shapely.geometry import Polygon as ShapelyPolygon

from game import Game
from game.server import EventStream, GameContext
from game.server.leaflet import LeafletPoint
from game.theater.exclusionzone import ExclusionZone
from game.theater.player import Player
from .models import ExclusionZoneJs, NewExclusionZoneJs

router: APIRouter = APIRouter(prefix="/exclusion-zones")


@router.get(
    "/",
    operation_id="list_exclusion_zones",
    response_model=list[ExclusionZoneJs],
)
def list_exclusion_zones(
    game: Game = Depends(GameContext.require),
    side: Player = Player.BLUE,
) -> list[ExclusionZoneJs]:
    return ExclusionZoneJs.all_in_game(game, side)


@router.post(
    "/",
    operation_id="create_exclusion_zone",
    response_model=ExclusionZoneJs,
)
def create_exclusion_zone(
    body: NewExclusionZoneJs,
    game: Game = Depends(GameContext.require),
) -> ExclusionZoneJs:
    if len(body.coordinates) < 3:
        raise HTTPException(
            status_code=400, detail="At least 3 points are required to define a zone."
        )
    dcs_points = [
        Point.from_latlng(LatLng(c.lat, c.lng), game.theater.terrain)
        for c in body.coordinates
    ]
    polygon = ShapelyPolygon([(p.x, p.y) for p in dcs_points])
    if not polygon.is_valid:
        raise HTTPException(
            status_code=400,
            detail="The supplied coordinates do not form a valid polygon.",
        )
    # Note: zones are intentionally allowed to overlap a front line at creation
    # time. Front lines are dynamic and shift during the ground war, so a zone
    # drawn over empty terrain may later cover a front. Invalid zones are removed
    # automatically at turn start (see Game.prune_exclusion_zones_on_front_lines)
    # with a notice to the player, rather than being rejected up front (which
    # would also block legitimate zones drawn over nearby supply routes).
    zone = ExclusionZone(name=body.name, polygon=polygon)
    game.exclusion_zones.setdefault(body.side, []).append(zone)
    return ExclusionZoneJs.for_zone(zone, game, body.side)


@router.delete(
    "/{zone_id}",
    operation_id="delete_exclusion_zone",
    status_code=204,
)
def delete_exclusion_zone(
    zone_id: UUID,
    game: Game = Depends(GameContext.require),
) -> None:
    for side in game.exclusion_zones:
        zones = game.exclusion_zones[side]
        for index, zone in enumerate(zones):
            if zone.id == zone_id:
                zones.pop(index)
                return
    raise HTTPException(status_code=404, detail="Exclusion zone not found.")


@router.post(
    "/replan",
    operation_id="replan_after_exclusion_zone_change",
    status_code=204,
)
def replan_after_exclusion_zone_change(
    game: Game = Depends(GameContext.require),
) -> None:
    """Clears all planned missions and re-runs the autoplanner.

    Used after the player edits exclusion zones so the new constraints take
    effect immediately. Runs for both coalitions since changing the OWNFOR
    restrictions also affects what OPFOR will plan against.
    """
    now = game.conditions.start_time
    with EventStream.event_context() as events:
        for coalition in game.coalitions:
            coalition.ato.clear()
            coalition.plan_missions(now)
        # Refresh the Qt ATO view. Lazy import avoids a module-level game -> qt_ui
        # dependency; the endpoint runs in the same process as the UI.
        from qt_ui.windows.GameUpdateSignal import GameUpdateSignal

        GameUpdateSignal.get_instance().atoChanged()
        events.planning_updated_event()
