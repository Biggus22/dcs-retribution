from collections.abc import Iterator

from game.commander.tasks.packageplanningtask import corridor_blocked
from game.commander.tasks.primitive.strike import PlanStrike
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method
from game.theater import MissionTarget
from game.utils import meters, nautical_miles


class AttackBuildings(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for building in state.strike_targets:
            # Ammo depots are targeted based on the needs of the front line by
            # ReduceEnemyFrontLineCapacity. No reason to target them before that front
            # line is active.
            if building.is_ammo_depot:
                continue
            if not self._within_depth(state, building):
                continue
            if corridor_blocked(state, building):
                continue
            yield [PlanStrike(building)]

    @staticmethod
    def _within_depth(state: TheaterState, target: MissionTarget) -> bool:
        settings = state.context.settings
        depth = (
            settings.ownfor_max_strike_depth_nm
            if state.context.coalition.player.is_blue
            else settings.opfor_max_strike_depth_nm
        )
        if not depth:
            return True
        friendly = [
            cp
            for cp in state.context.theater.controlpoints
            if cp.captured == state.context.coalition.player
        ]
        if not friendly:
            return True
        min_dist = min(meters(target.distance_to(cp)).meters for cp in friendly)
        return min_dist <= nautical_miles(depth).meters
