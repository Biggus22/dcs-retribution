from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from game.ato.flighttype import FlightType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater import ControlPoint, MissionTarget
from game.utils import Distance, meters, nautical_miles


def _within_barcap_separation(
    target: MissionTarget,
    planned_targets: Sequence[MissionTarget],
    min_separation: Distance,
) -> bool:
    """Returns True if a BARCAP is already planned within the separation radius."""
    if not min_separation:
        return False
    return any(
        planned != target and meters(target.distance_to(planned)) <= min_separation
        for planned in planned_targets
    )


@dataclass
class PlanBarcap(PackagePlanningTask[ControlPoint]):
    max_orders: int

    def _min_separation(self, state: TheaterState) -> Distance:
        settings = state.context.settings
        if state.context.coalition.player.is_blue:
            distance = settings.ownfor_barcap_min_separation_nm
        else:
            distance = settings.opfor_barcap_min_separation_nm
        return nautical_miles(distance)

    def preconditions_met(self, state: TheaterState) -> bool:
        if not state.barcaps_needed[self.target]:
            return False
        separation = self._min_separation(state)
        if _within_barcap_separation(
            self.target,
            state.planned_barcap_targets,
            separation,
        ):
            logging.debug(
                "Skipping BARCAP at %s: another BARCAP is within %s NM",
                self.target.name,
                round(separation.nautical_miles, 1),
            )
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        state.barcaps_needed[self.target] -= 1
        state.planned_barcap_targets.append(self.target)
        super().apply_effects(state)

    def propose_flights(self) -> None:
        size = self.get_flight_size()
        self.propose_flight(FlightType.BARCAP, size)

    @property
    def purchase_multiplier(self) -> int:
        return self.max_orders
