from __future__ import annotations

from typing import Optional

from game.ato.flighttype import FlightType
from game.commander.mission_types import limit_mission_types
from game.commander.missionproposals import EscortType, ProposedFlight
from game.settings import Settings


def proposed(
    task: FlightType, escort_type: Optional[EscortType] = None
) -> ProposedFlight:
    return ProposedFlight(task, 2, escort_type)


def tasks(flights: list[ProposedFlight]) -> list[FlightType]:
    return [flight.task for flight in flights]


def test_under_cap_is_unchanged() -> None:
    flights = [
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
    ]
    assert tasks(limit_mission_types(flights, 3)) == tasks(flights)


def test_empty_and_single_flight_are_unchanged() -> None:
    assert limit_mission_types([], 3) == []
    single = [proposed(FlightType.BARCAP)]
    assert limit_mission_types(single, 3) == single


def test_oca_package_is_capped_to_primary_and_escorts() -> None:
    flights = [
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.OCA_AIRCRAFT),
        proposed(FlightType.SEAD_ESCORT, EscortType.Sead),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.SEAD_SWEEP, EscortType.Sead),
        proposed(FlightType.REFUELING, EscortType.Refuel),
    ]
    assert tasks(limit_mission_types(flights, 3)) == [
        FlightType.OCA_RUNWAY,
        FlightType.SEAD_ESCORT,
        FlightType.ESCORT,
    ]


def test_dead_package_drops_secondary_sead_and_tanker() -> None:
    flights = [
        proposed(FlightType.DEAD),
        proposed(FlightType.SEAD_ESCORT, EscortType.Sead),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.SEAD_SWEEP, EscortType.Sead),
        proposed(FlightType.SEAD, EscortType.Sead),
        proposed(FlightType.REFUELING, EscortType.Refuel),
    ]
    assert tasks(limit_mission_types(flights, 3)) == [
        FlightType.DEAD,
        FlightType.SEAD_ESCORT,
        FlightType.ESCORT,
    ]


def test_cap_of_two_keeps_primary_and_air_to_air_escort() -> None:
    flights = [
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.SEAD_ESCORT, EscortType.Sead),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.REFUELING, EscortType.Refuel),
    ]
    assert tasks(limit_mission_types(flights, 2)) == [
        FlightType.OCA_RUNWAY,
        FlightType.ESCORT,
    ]


def test_primary_is_never_dropped_even_if_low_priority() -> None:
    flights = [
        proposed(FlightType.REFUELING, EscortType.Refuel),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.SEAD_ESCORT, EscortType.Sead),
    ]
    assert tasks(limit_mission_types(flights, 2)) == [
        FlightType.REFUELING,
        FlightType.ESCORT,
    ]


def test_multiple_flights_of_kept_type_survive() -> None:
    flights = [
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.REFUELING, EscortType.Refuel),
    ]
    kept = limit_mission_types(flights, 2)
    assert tasks(kept) == [
        FlightType.OCA_RUNWAY,
        FlightType.OCA_RUNWAY,
        FlightType.ESCORT,
    ]


def test_unlimited_limit_leaves_all_types() -> None:
    flights = [
        proposed(FlightType.OCA_RUNWAY),
        proposed(FlightType.ESCORT, EscortType.AirToAir),
        proposed(FlightType.REFUELING, EscortType.Refuel),
    ]
    assert tasks(limit_mission_types(flights, 0)) == tasks(flights)


def test_default_setting_is_three() -> None:
    assert Settings().autoplanner_max_package_mission_types == 3
