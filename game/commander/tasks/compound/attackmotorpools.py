from collections.abc import Iterator

from game.ato.flighttype import FlightType
from game.commander.tasks.packageplanningtask import corridor_blocked
from game.commander.tasks.primitive.motorpool import PlanMotorpoolAttack
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method
from game.theater import MissionTarget
from game.utils import meters, nautical_miles


class AttackMotorpools(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for motorpool in state.motorpool_targets:
            if not self._within_depth(state, motorpool):
                continue
            if corridor_blocked(state, motorpool):
                continue
            # BAI is preferred (parked ground forces); STRIKE is the fallback so a
            # package can still form when no BAI-capable aircraft are available.
            # Applying either effect removes the target from motorpool_targets, so at
            # most one package is planned against a given motorpool per turn.
            yield [PlanMotorpoolAttack(motorpool, FlightType.BAI)]
            yield [PlanMotorpoolAttack(motorpool, FlightType.STRIKE)]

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
