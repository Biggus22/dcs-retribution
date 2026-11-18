from collections.abc import Iterator
from dataclasses import dataclass

from game.commander.tasks.compound.capturebase import CaptureBase
from game.commander.tasks.packageplanningtask import corridor_blocked
from game.commander.tasks.primitive.airassault import PlanAirAssault
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method
from game.theater import MissionTarget
from game.utils import meters, nautical_miles


@dataclass(frozen=True)
class CaptureBases(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for front in state.active_front_lines:
            if not self._within_depth(state, front):
                continue
            if corridor_blocked(state, front):
                continue
            yield [CaptureBase(front)]
        for cp in state.vulnerable_control_points:
            if cp.is_fleet:
                continue
            if not self._within_depth(state, cp):
                continue
            if corridor_blocked(state, cp):
                continue
            yield [PlanAirAssault(cp)]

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
