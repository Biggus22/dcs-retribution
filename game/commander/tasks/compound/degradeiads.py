from collections.abc import Iterator
from typing import Union

from game.commander.tasks.packageplanningtask import (
    corridor_blocked,
    route_threat_gate_enabled,
)
from game.commander.tasks.primitive.antiship import PlanAntiShip
from game.commander.tasks.primitive.dead import PlanDead
from game.commander.theaterstate import TheaterState
from game.data.groups import GroupTask
from game.htn import CompoundTask, Method
from game.theater.theatergroundobject import IadsGroundObject, NavalGroundObject


class DegradeIads(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for air_defense in state.threatening_air_defenses:
            yield [self.plan_against(air_defense)]

        gate_on = route_threat_gate_enabled(state)
        lorad_merad = [
            tgo
            for tgo in state.enemy_air_defenses
            if tgo.task in [GroupTask.LORAD, GroupTask.MERAD]
        ]

        if gate_on:
            # Prefer reachable targets (unblocked corridor) sorted by proximity
            # to the priority CP, then fall back to blocked targets. This rolls
            # back the IADS from the front rather than jumping to deep sites.
            scored = [(t, corridor_blocked(state, t)) for t in lorad_merad]
            reachable = [t for t, blocked in scored if not blocked]
            blocked = [t for t, blocked in scored if blocked]
            for group in (reachable, blocked):
                group.sort(
                    key=lambda x: (
                        state.priority_cp.distance_to(x) if state.priority_cp else 0
                    )
                    - x.max_threat_range().meters
                )
                for air_defense in group:
                    yield [self.plan_against(air_defense)]
        else:
            prioritized = sorted(
                lorad_merad,
                key=lambda x: (
                    state.priority_cp.distance_to(x) if state.priority_cp else 0
                )
                - x.max_threat_range().meters,
            )
            for air_defense in prioritized:
                yield [self.plan_against(air_defense)]

        for detector in state.detecting_air_defenses:
            yield [self.plan_against(detector)]

    @staticmethod
    def plan_against(
        target: Union[IadsGroundObject, NavalGroundObject],
    ) -> Union[PlanDead, PlanAntiShip]:
        if isinstance(target, IadsGroundObject):
            return PlanDead(target)
        return PlanAntiShip(target)
