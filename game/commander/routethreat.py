from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional, Union

from shapely.geometry import LineString, Point as ShapelyPoint

from game.data.groups import GroupTask
from game.theater import ControlPoint, MissionTarget, OffMapSpawn
from game.utils import Distance, meters

if TYPE_CHECKING:
    from game.commander.theaterstate import TheaterState
    from game.theater.theatergroundobject import IadsGroundObject, NavalGroundObject

EnemyAirThreat = Union["IadsGroundObject", "NavalGroundObject"]

# Air defenses capable of killing a package along its ingress corridor. Threats
# in this class trigger the hard route gate when enabled. Those not in this
# class only contribute a soft ordering penalty.
HEAVY_AD_TASKS = (GroupTask.LORAD, GroupTask.MERAD)


@dataclass
class RouteThreats:
    """Air defenses intersecting the ingress route from origin to target."""

    heavy: list[EnemyAirThreat] = field(default_factory=list)
    light: list[EnemyAirThreat] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return bool(self.heavy)

    @property
    def light_count(self) -> int:
        return len(self.light)

    def merge(self, other: "RouteThreats") -> None:
        for site in other.heavy:
            if site not in self.heavy:
                self.heavy.append(site)
        for site in other.light:
            if site not in self.light:
                self.light.append(site)


class RouteThreatAssessor:
    """Evaluates enemy air defenses along the ingress route to an objective.

    Threat ranges mirror the aggressiveness scaling of
    PackagePlanningTask._get_weighted_threat_range so the gate relaxes as
    aggressiveness increases and vanishes entirely at 100%.
    """

    def __init__(self) -> None:
        self._paths: dict[tuple[int, int], tuple[LineString, float]] = {}
        self._results: dict[tuple[object, ...], RouteThreats] = {}

    def route_threats(
        self,
        state: TheaterState,
        target: MissionTarget,
        origin: Optional[ControlPoint] = None,
    ) -> RouteThreats:
        """Threats along the ingress route to the target.

        When ``origin`` is not supplied the route is evaluated from the
        nearest friendly departure-capable control point. Results are cached
        for the shared assessor (per planning pass).
        """
        margin = self._threat_margin(state)
        if origin is not None:
            sites: list[EnemyAirThreat] = list(
                itertools.chain(state.enemy_air_defenses, state.enemy_ships)
            )
            return self.route_threats_for_sites(target, origin, sites, margin)

        cache_key = (
            id(target),
            round(margin, 6),
            id(state.enemy_air_defenses),
            len(state.enemy_air_defenses),
            id(state.enemy_ships),
            len(state.enemy_ships),
        )
        cached = self._results.get(cache_key)
        if cached is not None:
            return cached

        sites = list(itertools.chain(state.enemy_air_defenses, state.enemy_ships))
        origin_cp = self.closest_friendly_cp(state, target)
        result = self.route_threats_for_sites(target, origin_cp, sites, margin)
        self._results[cache_key] = result
        return result

    def route_threats_for_sites(
        self,
        target: MissionTarget,
        origin: MissionTarget,
        sites: Iterable[EnemyAirThreat],
        margin: float,
    ) -> RouteThreats:
        line, length = self._route_geometry(origin, target)
        threats = RouteThreats()
        for site in sites:
            if site.is_dead:
                continue
            threat_range = self.scaled_threat_range(site, margin)
            if not threat_range:
                continue
            threat_meters = threat_range.meters
            # Cheap bounding rejection: a site cannot intersect the route if it
            # is farther from both endpoints than the route length plus its own
            # threat range. Avoids shapely calls for the vast majority of sites.
            if (
                site.distance_to(target) > length + threat_meters
                and site.distance_to(origin) > length + threat_meters
            ):
                continue
            distance = line.distance(ShapelyPoint(site.position.x, site.position.y))
            if distance > threat_meters:
                continue
            if site.task in HEAVY_AD_TASKS:
                threats.heavy.append(site)
            else:
                threats.light.append(site)
        return threats

    @staticmethod
    def friendly_departure_cps(state: TheaterState) -> list[ControlPoint]:
        player = state.context.coalition.player
        candidates = [
            cp
            for cp in state.context.theater.controlpoints
            if cp.captured == player and not isinstance(cp, OffMapSpawn)
        ]
        if not candidates:
            candidates = [
                cp
                for cp in state.context.theater.controlpoints
                if not isinstance(cp, OffMapSpawn)
            ]
        return candidates

    @staticmethod
    def sampled_departure_cps(
        state: TheaterState, target: MissionTarget, max_cps: int = 4
    ) -> list[ControlPoint]:
        """A spread set of friendly departure CPs for corridor checks."""
        candidates = RouteThreatAssessor.friendly_departure_cps(state)
        if len(candidates) <= max_cps:
            return candidates
        candidates.sort(key=lambda cp: meters(target.distance_to(cp)).meters)
        sampled: list[ControlPoint] = []
        indices = {0, len(candidates) - 1}
        for i in range(1, max_cps - 1):
            indices.add(round(i * (len(candidates) - 1) / (max_cps - 1)))
        for idx in sorted(indices):
            cp = candidates[idx]
            if cp not in sampled:
                sampled.append(cp)
        return sampled[:max_cps]

    @staticmethod
    def closest_friendly_cp(state: TheaterState, target: MissionTarget) -> ControlPoint:
        candidates = RouteThreatAssessor.friendly_departure_cps(state)
        return min(
            candidates,
            key=lambda cp: meters(target.distance_to(cp)).meters,
        )

    @staticmethod
    def _threat_margin(state: TheaterState) -> float:
        settings = state.context.coalition.game.settings
        aggressiveness = (
            settings.ownfor_autoplanner_aggressiveness
            if state.context.coalition.player.is_blue
            else settings.opfor_autoplanner_aggressiveness
        )
        return (100 - aggressiveness) / 100

    @staticmethod
    def corrective_factor_for(site: EnemyAirThreat) -> float:
        return (
            1.0
            if site.task in (GroupTask.LORAD, GroupTask.MERAD)
            else 0.5 if site.task == GroupTask.AAA else 0.9
        )

    @staticmethod
    def scaled_threat_range(site: EnemyAirThreat, margin: float) -> Distance:
        threat_range = site.max_threat_range() * margin
        threat_range *= RouteThreatAssessor.corrective_factor_for(site)
        return threat_range

    def _route_geometry(
        self, origin: MissionTarget, target: MissionTarget
    ) -> tuple[LineString, float]:
        key = (id(origin), id(target))
        cached = self._paths.get(key)
        if cached is not None:
            return cached
        line = LineString(
            [
                (origin.position.x, origin.position.y),
                (target.position.x, target.position.y),
            ]
        )
        length = line.length
        self._paths[key] = (line, length)
        return line, length
