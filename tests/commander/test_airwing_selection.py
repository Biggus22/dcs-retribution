from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator
from unittest.mock import MagicMock, patch

from game.ato.flighttype import FlightType
from game.settings.settings import Settings
from game.squadrons.airwing import AirWing
from game.theater.player import Player
from game.utils import nautical_miles


def _aircraft(name: str, priority: int, range_nm: int) -> MagicMock:
    aircraft = MagicMock()
    aircraft.variant_id = name
    aircraft.max_mission_range = nautical_miles(range_nm)
    aircraft.task_priority.return_value = priority
    return aircraft


def _base_with_squadron(
    aircraft: MagicMock, distance_nm: int, primary_task: FlightType
) -> tuple[MagicMock, MagicMock]:
    base = MagicMock()
    base.captured = Player.BLUE
    base.distance_to.return_value = nautical_miles(distance_nm).meters
    squadron = MagicMock()
    squadron.location = base
    squadron.aircraft = aircraft
    squadron.primary_task = primary_task
    squadron.can_auto_assign_mission.return_value = True
    base.squadrons = [squadron]
    return base, squadron


def _air_wing() -> AirWing:
    wing = AirWing.__new__(AirWing)
    wing.player = Player.BLUE
    wing.settings = Settings()
    return wing


@contextmanager
def _patched_selection(
    aircraft: list[MagicMock], priority_range: tuple[int, int], bases: list[MagicMock]
) -> Iterator[None]:
    cache = MagicMock()
    cache.operational_airfields = bases
    with (
        patch(
            "game.squadrons.airwing.ObjectiveDistanceCache.get_closest_airfields",
            return_value=cache,
        ),
        patch(
            "game.squadrons.airwing.AircraftType.priority_list_for_task",
            return_value=aircraft,
        ),
        patch(
            "game.squadrons.airwing.AircraftType.task_priority_range",
            return_value=priority_range,
        ),
    ):
        yield


def test_prefers_near_capable_squadron_over_distant_primary_match() -> None:
    distant_aircraft = _aircraft("distant", 100, 400)
    near_aircraft = _aircraft("near", 500, 400)
    distant_base, _ = _base_with_squadron(distant_aircraft, 100, FlightType.BARCAP)
    near_base, near_squadron = _base_with_squadron(near_aircraft, 20, FlightType.STRIKE)
    wing = _air_wing()

    with _patched_selection(
        [near_aircraft, distant_aircraft], (100, 500), [distant_base, near_base]
    ):
        result = wing.best_squadrons_for(MagicMock(), FlightType.BARCAP, 2, False, True)

    assert result[0] is near_squadron


def test_penalizes_short_ranged_aircraft_operating_far_from_base() -> None:
    short_aircraft = _aircraft("short", 300, 100)
    long_aircraft = _aircraft("long", 300, 400)
    short_base, _ = _base_with_squadron(short_aircraft, 80, FlightType.BARCAP)
    long_base, long_squadron = _base_with_squadron(
        long_aircraft, 100, FlightType.BARCAP
    )
    wing = _air_wing()

    with _patched_selection(
        [short_aircraft, long_aircraft], (100, 500), [short_base, long_base]
    ):
        result = wing.best_squadrons_for(MagicMock(), FlightType.BARCAP, 2, False, True)

    assert result[0] is long_squadron


def test_must_depart_from_restricts_selection_to_that_base() -> None:
    carrier_aircraft = _aircraft("carrier", 300, 300)
    shore_aircraft = _aircraft("shore", 500, 400)
    carrier, carrier_squadron = _base_with_squadron(
        carrier_aircraft, 200, FlightType.STRIKE
    )
    shore, _ = _base_with_squadron(shore_aircraft, 30, FlightType.STRIKE)
    wing = _air_wing()

    with _patched_selection(
        [shore_aircraft, carrier_aircraft], (100, 500), [shore, carrier]
    ):
        result = wing.best_squadrons_for(
            MagicMock(),
            FlightType.STRIKE,
            2,
            False,
            True,
            must_depart_from=carrier,
        )

    assert result == [carrier_squadron]


def test_default_weights_are_configured() -> None:
    settings = Settings()
    assert settings.autoplanner_capability_weight == 1
    assert settings.autoplanner_range_stretch_weight == 2
