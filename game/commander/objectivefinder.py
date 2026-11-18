from __future__ import annotations

import itertools
import math
import operator
from collections.abc import Iterable, Iterator
from random import randint
from typing import TYPE_CHECKING, Optional, TypeVar, Union

from game.ato.closestairfields import ClosestAirfields, ObjectiveDistanceCache
from game.theater import (
    Airfield,
    ControlPoint,
    Fob,
    FrontLine,
    MissionTarget,
    OffMapSpawn,
    ParkingType,
    NavalControlPoint,
    Player,
)
from game.ground_forces.ai_ground_planner import reserve_armor_for
from game.commander.routethreat import RouteThreatAssessor
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    IadsGroundObject,
    MotorpoolGroundObject,
    NavalGroundObject,
    IadsBuildingGroundObject,
)
from game.utils import meters, nautical_miles

if TYPE_CHECKING:
    from game import Game
    from game.transfers import CargoShip, Convoy

MissionTargetType = TypeVar("MissionTargetType", bound=MissionTarget)


class ObjectiveFinder:
    """Identifies potential objectives for the mission planner."""

    def __init__(self, game: Game, is_player: Player) -> None:
        self.game = game
        self.is_player = is_player
        self.assessor = RouteThreatAssessor()
        self._enemy_air_threats: Optional[
            list[Union[IadsGroundObject, NavalGroundObject]]
        ] = None
        self._friendly_cps: Optional[list[ControlPoint]] = None

    @property
    def route_threat_weight(self) -> int:
        if self.is_player.is_blue:
            return self.game.settings.ownfor_route_threat_weight
        return self.game.settings.opfor_route_threat_weight

    @property
    def max_strike_depth_nm(self) -> int:
        if self.is_player.is_blue:
            return self.game.settings.ownfor_max_strike_depth_nm
        return self.game.settings.opfor_max_strike_depth_nm

    def friendly_cps(self) -> list[ControlPoint]:
        if self._friendly_cps is None:
            self._friendly_cps = list(self.friendly_control_points())
        return self._friendly_cps

    def within_strike_depth(self, target: MissionTarget) -> bool:
        depth_nm = self.max_strike_depth_nm
        if not depth_nm:
            return True
        friendly = self.friendly_cps()
        if not friendly:
            return True
        min_dist = min(meters(target.distance_to(cp)).meters for cp in friendly)
        return min_dist <= nautical_miles(depth_nm).meters

    def enemy_air_threats(self) -> list[Union[IadsGroundObject, NavalGroundObject]]:
        """All live enemy air defenses and ships, for route threat analysis."""
        if self._enemy_air_threats is None:
            threats: list[Union[IadsGroundObject, NavalGroundObject]] = []
            for cp in self.enemy_control_points():
                for ground_object in cp.ground_objects:
                    if ground_object.is_dead:
                        continue
                    if isinstance(ground_object, (IadsGroundObject, NavalGroundObject)):
                        threats.append(ground_object)
            self._enemy_air_threats = threats
        return self._enemy_air_threats

    def route_threat_penalty(
        self, target: MissionTarget, origin: ControlPoint
    ) -> float:
        """Ordering penalty for SAMs crossed by the ingress route to a target.

        Heavy sites count double since they are more likely to kill a package
        even if they only graze the corridor. Returns 0 when the route-threat
        weight is disabled.
        """
        weight = self.route_threat_weight
        if not weight:
            return 0.0
        margin = (
            (100 - self.game.settings.ownfor_autoplanner_aggressiveness) / 100
            if self.is_player.is_blue
            else (100 - self.game.settings.opfor_autoplanner_aggressiveness) / 100
        )
        threats = self.assessor.route_threats_for_sites(
            target, origin, self.enemy_air_threats(), margin
        )
        return nautical_miles(
            weight * (2 * len(threats.heavy) + len(threats.light))
        ).meters

    def enemy_air_defenses(self) -> Iterator[IadsGroundObject]:
        """Iterates over all enemy SAM sites."""
        for cp in self.enemy_control_points():
            for ground_object in cp.ground_objects:
                if ground_object.is_dead:
                    continue

                if isinstance(ground_object, IadsGroundObject):
                    yield ground_object

    def enemy_ships(self) -> Iterator[NavalGroundObject]:
        for cp in self.enemy_control_points():
            for ground_object in cp.ground_objects:
                if not isinstance(ground_object, NavalGroundObject):
                    continue

                if ground_object.is_dead:
                    continue

                yield ground_object

    def threatening_ships(self) -> Iterator[NavalGroundObject]:
        """Iterates over enemy ships near friendly control points.

        Groups are sorted by their closest proximity to any friendly control
        point (airfield or fleet).
        """
        return self._targets_by_range(self.enemy_ships())

    def _targets_by_range(
        self, targets: Iterable[MissionTargetType]
    ) -> Iterator[MissionTargetType]:
        target_ranges: list[tuple[MissionTargetType, float]] = []
        friendly: list[ControlPoint] = self.friendly_cps()
        if not friendly:
            friendly = list(self.friendly_control_points())
        for target in targets:
            if not self.within_strike_depth(target):
                continue
            origin = min(friendly, key=lambda cp: target.distance_to(cp))
            min_range = target.distance_to(origin)
            cost = min_range + self.route_threat_penalty(target, origin)
            target_ranges.append((target, cost))

        target_ranges = sorted(target_ranges, key=operator.itemgetter(1))
        for target, _range in target_ranges:
            yield target

    def strike_targets(self) -> Iterator[BuildingGroundObject]:
        """Iterates over enemy strike targets.

        Targets are sorted by their closest proximity to any friendly control
        point (airfield or fleet).
        """
        targets: list[tuple[BuildingGroundObject, float]] = []
        # Building objectives are made of several individual TGOs (one per
        # building).
        found_targets: set[str] = set()
        friendly = self.friendly_cps() or list(self.friendly_control_points())
        for enemy_cp in self.enemy_control_points():
            for ground_object in enemy_cp.ground_objects:
                # TODO: Reuse ground_object.mission_types.
                # The mission types for ground objects are currently not
                # accurate because we include things like strike and BAI for all
                # targets since they have different planning behavior (waypoint
                # generation is better for players with strike when the targets
                # are stationary, AI behavior against weaker air defenses is
                # better with BAI), so that's not a useful filter. Once we have
                # better control over planning profiles and target dependent
                # loadouts we can clean this up.
                if not isinstance(ground_object, BuildingGroundObject):
                    # Other group types (like ships, SAMs, battle positions, etc) have better
                    # suited mission types like anti-ship, DEAD, and BAI.
                    continue

                if isinstance(enemy_cp, Fob) and ground_object.is_control_point:
                    # This is the FOB structure itself. Can't be repaired or
                    # targeted by the player, so shouldn't be targetable by the
                    # AI.
                    continue

                if isinstance(
                    ground_object, IadsBuildingGroundObject
                ) and not self.game.settings.plugin_option("skynetiads"):
                    # Prevent strike targets on IADS Buildings when skynet features
                    # are disabled as they do not serve any purpose
                    continue

                if ground_object.is_dead:
                    continue
                if ground_object.name in found_targets:
                    continue
                if not self.within_strike_depth(ground_object):
                    continue
                strike_origin = min(
                    friendly, key=lambda cp: ground_object.distance_to(cp)
                )
                targets.append(
                    (
                        ground_object,
                        ground_object.distance_to(strike_origin)
                        + self.route_threat_penalty(ground_object, strike_origin),
                    )
                )
                found_targets.add(ground_object.name)
        targets = sorted(targets, key=operator.itemgetter(1))
        for target, _range in targets:
            yield target

    def motorpool_targets(self) -> Iterator[MotorpoolGroundObject]:
        """Iterates over enemy motorpool depots worth striking this turn.

        A motorpool is a target only when it will actually render reserve armor,
        so membership is gated on the live reserve pool (``reserve_armor_for``)
        plus the motorpool being enabled with a positive spawn cap. Unlike
        :meth:`strike_targets`, ``is_dead`` is intentionally *not* used: the
        motorpool's groups are repopulated each mission *after* planning runs, so
        ``is_dead`` (which reads ``alive_unit_count``) reflects a stale render
        while the reserve pool is the current source of truth.

        Targets are sorted by proximity to friendly control points, matching the
        behavior of :meth:`strike_targets`.
        """
        settings = self.game.settings
        if not settings.motorpool_enabled or settings.motorpool_spawn_cap <= 0:
            return
        candidates: list[MotorpoolGroundObject] = []
        for enemy_cp in self.enemy_control_points():
            if not reserve_armor_for(enemy_cp):
                continue
            for ground_object in enemy_cp.ground_objects:
                if isinstance(ground_object, MotorpoolGroundObject):
                    candidates.append(ground_object)
        yield from self._targets_by_range(candidates)

    def front_lines(self) -> Iterator[FrontLine]:
        """Iterates over all active front lines in the theater."""
        yield from self.game.theater.conflicts()

    def vulnerable_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over friendly CPs that are vulnerable to enemy CPs.

        Vulnerability is defined as any enemy CP within threat range of the
        CP.
        """
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                # Off-map spawn locations don't need protection.
                continue
            if isinstance(cp, NavalControlPoint):
                yield cp  # always consider CVN/LHA as vulnerable
                continue
            airfields_in_proximity = self.closest_airfields_to(cp)
            airbase_threat_range = self.game.settings.airbase_threat_range
            if (
                self.is_player.is_red
                and randint(1, 100)
                < self.game.settings.opfor_autoplanner_aggressiveness
            ):
                # Chance that the airfield threat range will be evaluated as zero,
                # causing the OPFOR autoplanner to plan offensively
                airbase_threat_range = 0
            airfields_in_threat_range = (
                airfields_in_proximity.operational_airfields_within(
                    nautical_miles(airbase_threat_range)
                )
            )
            for airfield in airfields_in_threat_range:
                if not airfield.is_friendly(self.is_player):
                    yield cp
                    break

    def oca_targets(self, min_aircraft: int) -> Iterator[ControlPoint]:
        parking_type = ParkingType()
        parking_type.include_rotary_wing = True
        parking_type.include_fixed_wing = True
        parking_type.include_fixed_wing_stol = True

        airfields = []
        for control_point in self.enemy_control_points():
            if not isinstance(control_point, Airfield) and not isinstance(
                control_point, Fob
            ):
                continue
            if (
                control_point.allocated_aircraft(parking_type).total_present
                >= min_aircraft
            ):
                airfields.append(control_point)
        return self._targets_by_range(airfields)

    def convoys(self) -> Iterator[Convoy]:
        if self.game.settings.perf_disable_convoys:
            return
        for front_line in self.front_lines():
            yield from self.game.coalition_for(
                self.is_player
            ).transfers.convoys.travelling_to(
                front_line.control_point_hostile_to(self.is_player)
            )

    def cargo_ships(self) -> Iterator[CargoShip]:
        for front_line in self.front_lines():
            yield from self.game.coalition_for(
                self.is_player
            ).transfers.cargo_ships.travelling_to(
                front_line.control_point_hostile_to(self.is_player)
            )

    def friendly_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over all friendly control points."""
        return (
            c for c in self.game.theater.controlpoints if c.is_friendly(self.is_player)
        )

    def farthest_friendly_control_point(self) -> ControlPoint:
        """Finds the friendly control point that is farthest from any threats."""
        threat_zones = self.game.threat_zone_for(self.is_player.opponent)

        farthest = None
        max_distance = meters(0)
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                continue
            distance = threat_zones.distance_to_threat(cp.position)
            if distance > max_distance:
                farthest = cp
                max_distance = distance

        if farthest is None:
            raise RuntimeError("Found no friendly control points. You probably lost.")
        return farthest

    def closest_friendly_control_point(self) -> ControlPoint:
        """Finds the friendly control point that is closest to any threats."""
        threat_zones = self.game.threat_zone_for(self.is_player.opponent)

        closest = None
        min_distance = meters(math.inf)
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                continue
            distance = threat_zones.distance_to_threat(cp.position)
            if distance < min_distance:
                closest = cp
                min_distance = distance

        if closest is None:
            raise RuntimeError("Found no friendly control points. You probably lost.")
        return closest

    def friendly_naval_control_points(self) -> Iterator[ControlPoint]:
        return (cp for cp in self.friendly_control_points() if cp.is_fleet)

    def enemy_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over all enemy control points."""
        return (
            c
            for c in self.game.theater.controlpoints
            if not c.is_friendly(self.is_player) and c.captured != Player.NEUTRAL
        )

    def prioritized_points(self) -> list[ControlPoint]:
        prioritized = []
        capturable_later = []
        isolated = []
        for cp in self.game.theater.control_points_for(self.is_player.opponent):
            if cp.is_isolated:
                isolated.append(cp)
                continue
            if cp.has_active_frontline:
                prioritized.append(cp)
            else:
                capturable_later.append(cp)
        prioritized.extend(self._targets_by_range(capturable_later))
        prioritized.extend(self._targets_by_range(isolated))
        return prioritized

    def air_assault_targets(self) -> list[ControlPoint]:
        """Returns control points suitable for air assault missions, including neutral bases."""
        prioritized = []
        capturable_later = []
        isolated = []

        combined_control_points = itertools.chain(
            self.game.theater.control_points_for(self.is_player.opponent),
            self.game.theater.control_points_for(Player.NEUTRAL),
        )

        for cp in combined_control_points:
            if cp.is_isolated:
                isolated.append(cp)
                continue
            if cp.has_active_frontline:
                prioritized.append(cp)
            else:
                capturable_later.append(cp)
        prioritized.extend(self._targets_by_range(capturable_later))
        prioritized.extend(self._targets_by_range(isolated))
        return prioritized

    @staticmethod
    def closest_airfields_to(location: MissionTarget) -> ClosestAirfields:
        """Returns the closest airfields to the given location."""
        return ObjectiveDistanceCache.get_closest_airfields(location)
