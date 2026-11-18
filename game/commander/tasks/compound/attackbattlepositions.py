from collections.abc import Iterator

from game.commander.tasks.packageplanningtask import corridor_blocked
from game.commander.tasks.primitive.armedrecon import PlanArmedRecon
from game.commander.tasks.primitive.bai import PlanBai
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method
from game.theater import MissionTarget
from game.utils import meters, nautical_miles


class AttackBattlePositions(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for battle_positions in state.enemy_battle_positions.values():
            for battle_position in battle_positions.in_priority_order:
                if not self._within_depth(state, battle_position):
                    continue
                if corridor_blocked(state, battle_position):
                    continue
                yield [PlanBai(battle_position)]
        # Only plan against the 2 most important CPs
        for cp in state.control_point_priority_queue[:2]:
            if cp.is_fleet:
                continue
            if not self._within_depth(state, cp):
                continue
            if corridor_blocked(state, cp):
                continue
            yield [PlanArmedRecon(cp)]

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
