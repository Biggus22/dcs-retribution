from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar, TYPE_CHECKING, Optional

from shapely.geometry import LineString, Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry

from game.ato.closestairfields import ObjectiveDistanceCache
from game.ato.flighttype import FlightType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater import ControlPoint, MissionTarget
from game.utils import Distance, Heading, meters, nautical_miles

if TYPE_CHECKING:
    from game.dcs.aircrafttype import AircraftType


def barcap_control_radius(
    state: TheaterState,
    target: MissionTarget,
    aircraft: Optional[AircraftType] = None,
) -> Distance:
    doctrine = state.context.coalition.doctrine
    position = ShapelyPoint(target.position.x, target.position.y)
    distance_to_threat = meters(position.distance(state.threat_zones.all))
    distance_to_no_fly = (
        distance_to_threat - doctrine.cap_engagement_range - nautical_miles(5)
    )
    max_offset = min(
        doctrine.cap_max_distance_from_cp, max(meters(0), distance_to_no_fly)
    )
    return max_offset + doctrine.cap_engagement_range


def _enemy_airfield_for_barcap(
    state: TheaterState, target: MissionTarget
) -> MissionTarget | None:
    cache = ObjectiveDistanceCache.get_closest_airfields(target)
    player = state.context.coalition.player
    for airfield in cache.operational_airfields:
        if airfield == target:
            continue
        if airfield.captured != player:
            return airfield
    for airfield in cache.closest_airfields:
        if airfield.captured != player:
            return airfield
    return None


def barcap_zone(state: TheaterState, target: MissionTarget) -> BaseGeometry:
    doctrine = state.context.coalition.doctrine
    position = target.position
    airfield = _enemy_airfield_for_barcap(state, target)
    key: tuple[object, ...]
    if airfield is None:
        radius = barcap_control_radius(state, target)
        key = ("circle", id(target), round(radius.meters, 3), id(state.threat_zones))
        zone = state.context.barcap_zone_cache.get(key)
        if zone is None:
            zone = ShapelyPoint(position.x, position.y).buffer(radius.meters)
            state.context.barcap_zone_cache[key] = zone
        return zone

    heading = Heading.from_degrees(position.heading_between_point(airfield.position))
    distance_to_threat = meters(
        ShapelyPoint(position.x, position.y).distance(state.threat_zones.all)
    )
    distance_to_no_fly = (
        distance_to_threat - doctrine.cap_engagement_range - nautical_miles(5)
    )
    max_offset = min(
        doctrine.cap_max_distance_from_cp, max(meters(0), distance_to_no_fly)
    )
    end = position.point_from_heading(heading.degrees, max_offset.meters)
    start = end.point_from_heading(
        heading.opposite.degrees, doctrine.cap_max_track_length.meters
    )
    key = (
        "capsule",
        id(target),
        id(airfield),
        round(max_offset.meters, 3),
        round(doctrine.cap_max_track_length.meters, 3),
        round(doctrine.cap_engagement_range.meters, 3),
        id(state.threat_zones),
    )
    zone = state.context.barcap_zone_cache.get(key)
    if zone is None:
        zone = LineString([(start.x, start.y), (end.x, end.y)]).buffer(
            doctrine.cap_engagement_range.meters
        )
        state.context.barcap_zone_cache[key] = zone
    return zone


def _zone_overlap_ratio(a: BaseGeometry, b: BaseGeometry) -> float:
    area_a = a.area
    area_b = b.area
    if not area_a or not area_b:
        return 0.0
    return a.intersection(b).area / min(area_a, area_b)


def _zones_overlap_too_much(
    a: BaseGeometry, b: BaseGeometry, tolerance_percent: int
) -> bool:
    if tolerance_percent >= 100:
        return False
    if tolerance_percent <= 0:
        return a.intersection(b).area > 0
    return _zone_overlap_ratio(a, b) > tolerance_percent / 100


@dataclass
class PlanBarcap(PackagePlanningTask[ControlPoint]):
    allowed_in_defensive_only: ClassVar[bool] = True

    max_orders: int

    def _overlap_tolerance(self, state: TheaterState) -> int:
        settings = state.context.settings
        if state.context.coalition.player.is_blue:
            return settings.ownfor_barcap_zone_overlap_tolerance
        return settings.opfor_barcap_zone_overlap_tolerance

    def preconditions_met(self, state: TheaterState) -> bool:
        if not state.barcaps_needed[self.target]:
            return False

        tolerance = self._overlap_tolerance(state)
        if tolerance < 100:
            zone = barcap_zone(state, self.target)
            for planned in state.planned_barcap_targets:
                if planned == self.target:
                    continue
                if _zones_overlap_too_much(
                    zone, barcap_zone(state, planned), tolerance
                ):
                    logging.debug(
                        "Skipping BARCAP at %s: coverage zone overlaps planned "
                        "BARCAP at %s by more than %s%%",
                        self.target.name,
                        planned.name,
                        tolerance,
                    )
                    return False

        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        state.barcaps_needed[self.target] -= 1
        if self.target not in state.planned_barcap_targets:
            state.planned_barcap_targets.append(self.target)
        super().apply_effects(state)

    def propose_flights(self) -> None:
        size = self.get_flight_size()
        self.propose_flight(FlightType.BARCAP, size)

    @property
    def purchase_multiplier(self) -> int:
        return self.max_orders
