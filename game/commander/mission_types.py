from __future__ import annotations

import logging
from typing import Optional

from game.ato.flighttype import FlightType
from game.commander.missionproposals import EscortType, ProposedFlight

SEAD_FLIGHT_TYPES = (FlightType.SEAD_ESCORT, FlightType.SEAD, FlightType.SEAD_SWEEP)


def _keep_priority(
    task: FlightType,
    escort_type: Optional[EscortType],
    preferred_sead: Optional[FlightType],
) -> int:
    if task is FlightType.ESCORT:
        return 0
    if task is preferred_sead:
        return 1
    if escort_type is None and task is not FlightType.REFUELING:
        return 2
    if task is FlightType.REFUELING:
        return 3
    return 4


def limit_mission_types(
    flights: list[ProposedFlight], limit: int
) -> list[ProposedFlight]:
    """Trim a proposal so its package contains at most ``limit`` flight types.

    The primary flight is always retained. Remaining types are kept in order of
    importance: air-to-air escort, one SEAD flight, secondary target flights,
    then refueling. Supplementary SEAD types are dropped before those.
    """
    if limit <= 0 or len(flights) < 2:
        return list(flights)

    first_index: dict[FlightType, int] = {}
    escort_types: dict[FlightType, Optional[EscortType]] = {}
    for index, flight in enumerate(flights):
        first_index.setdefault(flight.task, index)
        escort_types.setdefault(flight.task, flight.escort_type)

    tasks = list(first_index)
    if len(tasks) <= limit:
        return list(flights)

    primary = flights[0].task
    preferred_sead = next((t for t in SEAD_FLIGHT_TYPES if t in first_index), None)
    candidates = [task for task in tasks if task is not primary]
    candidates.sort(
        key=lambda task: (
            _keep_priority(task, escort_types[task], preferred_sead),
            first_index[task],
        )
    )
    kept_tasks = {primary, *candidates[: limit - 1]}
    kept = [flight for flight in flights if flight.task in kept_tasks]

    dropped = [task.name for task in tasks if task not in kept_tasks]
    if dropped:
        logging.debug(
            "Auto-planner capped package to %d mission types; dropped: %s",
            limit,
            ", ".join(dropped),
        )
    return kept
