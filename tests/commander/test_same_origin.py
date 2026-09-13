from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from game.ato.flighttype import FlightType
from game.commander.packagebuilder import PackageBuilder
from game.dcs.aircrafttype import AircraftType
from game.squadrons.airwing import AirWing
from game.theater.controlpoint import ControlPoint
from game.theater.player import Player


def _squadron(
    name: str,
    *,
    naval: bool,
    distance_m: float,
    capable: bool = True,
    primary_task: FlightType = FlightType.ESCORT,
) -> MagicMock:
    location = MagicMock(spec=ControlPoint)
    location.is_fleet = naval
    location.distance_to = MagicMock(return_value=distance_m)
    aircraft = MagicMock()
    squadron = MagicMock()
    squadron.location = location
    squadron.aircraft = aircraft
    squadron.primary_task = primary_task
    squadron.can_auto_assign_mission = MagicMock(return_value=capable)
    squadron.configure_mock(name=name)
    return squadron


def _make_wing() -> AirWing:
    wing = AirWing.__new__(AirWing)
    wing.player = Player.BLUE
    wing.settings = SimpleNamespace(primary_task_distance_factor=75)
    return wing


def _ranked(
    wing: AirWing,
    carrier_squadrons: list[MagicMock],
    land_squadrons: list[MagicMock],
    prefer_naval: bool | None,
) -> list[MagicMock]:
    carrier_cp = MagicMock(spec=ControlPoint)
    carrier_cp.captured = Player.BLUE
    carrier_cp.squadrons = carrier_squadrons
    land_cp = MagicMock(spec=ControlPoint)
    land_cp.captured = Player.BLUE
    land_cp.squadrons = land_squadrons
    cache = SimpleNamespace(operational_airfields=[carrier_cp, land_cp])
    target = MagicMock()
    aircraft_list: list[MagicMock] = [s.aircraft for s in carrier_squadrons]
    aircraft_list += [s.aircraft for s in land_squadrons]
    with (
        patch(
            "game.squadrons.airwing.ObjectiveDistanceCache.get_closest_airfields",
            return_value=cache,
        ),
        patch.object(
            AircraftType, "priority_list_for_task", return_value=list(aircraft_list)
        ),
    ):
        return wing.best_squadrons_for(
            target, FlightType.ESCORT, 2, False, True, prefer_naval=prefer_naval
        )


def test_no_preference_returns_all_squadrons() -> None:
    carrier = [_squadron("carrier", naval=True, distance_m=1000)]
    land = [_squadron("land", naval=False, distance_m=1000)]
    wing = _make_wing()
    ranked = _ranked(wing, carrier, land, None)
    assert len(ranked) == 2


def test_carrier_primary_prefers_carrier_despite_distance() -> None:
    # Land squadron is much closer to the target, but the carrier squadron must
    # still win when the primary departed from the carrier.
    carrier = [_squadron("carrier", naval=True, distance_m=200_000)]
    land = [_squadron("land", naval=False, distance_m=1_000)]
    wing = _make_wing()
    ranked = _ranked(wing, carrier, land, True)
    assert len(ranked) == 1
    assert ranked[0].location.is_fleet is True


def test_carrier_primary_falls_back_to_land_when_nothing_naval() -> None:
    carrier = [_squadron("carrier", naval=True, distance_m=1000, capable=False)]
    land = [_squadron("land", naval=False, distance_m=1000)]
    wing = _make_wing()
    ranked = _ranked(wing, carrier, land, True)
    assert len(ranked) == 1
    assert ranked[0].location.is_fleet is False


def test_land_primary_prefers_land_despite_distance() -> None:
    carrier = [_squadron("carrier", naval=True, distance_m=1_000)]
    land = [_squadron("land", naval=False, distance_m=200_000)]
    wing = _make_wing()
    ranked = _ranked(wing, carrier, land, False)
    assert len(ranked) == 1
    assert ranked[0].location.is_fleet is False


def test_land_primary_falls_back_to_carrier_when_nothing_shore() -> None:
    carrier = [_squadron("carrier", naval=True, distance_m=1000)]
    land = [_squadron("land", naval=False, distance_m=1000, capable=False)]
    wing = _make_wing()
    ranked = _ranked(wing, carrier, land, False)
    assert len(ranked) == 1
    assert ranked[0].location.is_fleet is True


def test_packagebuilder_forwards_primary_departure_category() -> None:
    from game.commander.missionproposals import ProposedFlight

    for naval, expected in [(True, True), (False, False)]:
        builder = PackageBuilder.__new__(PackageBuilder)
        departure = MagicMock()
        departure.is_fleet = naval
        primary = MagicMock()
        primary.departure = departure
        primary.flight_type = FlightType.STRIKE
        primary.is_helo = False
        package = MagicMock()
        package.primary_flight = primary
        package.target = MagicMock()
        builder.package = package
        air_wing = MagicMock()
        squadron = MagicMock()
        squadron.location.required_aircraft_start_type = "whatever"
        air_wing.best_squadron_for = MagicMock(return_value=squadron)
        builder.air_wing = air_wing
        builder.start_type = MagicMock()
        builder.find_divert_field = MagicMock(return_value=None)
        builder.laser_code_registry = MagicMock()
        with (
            patch("game.commander.packagebuilder.Flight"),
            patch("game.commander.packagebuilder.apply_default_player_laser_code"),
        ):
            assert (
                builder.plan_flight(
                    ProposedFlight(task=FlightType.ESCORT, num_aircraft=2),
                    False,
                )
                is True
            )
        _, kwargs = air_wing.best_squadron_for.call_args
        assert kwargs["prefer_naval"] is expected


def test_packagebuilder_first_flight_has_no_preference() -> None:
    from game.commander.missionproposals import ProposedFlight

    builder = PackageBuilder.__new__(PackageBuilder)
    package = MagicMock()
    package.primary_flight = None
    package.target = MagicMock()
    builder.package = package
    air_wing = MagicMock()
    squadron = MagicMock()
    squadron.location.required_aircraft_start_type = "whatever"
    air_wing.best_squadron_for = MagicMock(return_value=squadron)
    builder.air_wing = air_wing
    builder.start_type = MagicMock()
    builder.find_divert_field = MagicMock(return_value=None)
    builder.laser_code_registry = MagicMock()
    with (
        patch("game.commander.packagebuilder.Flight"),
        patch("game.commander.packagebuilder.apply_default_player_laser_code"),
    ):
        assert (
            builder.plan_flight(
                ProposedFlight(task=FlightType.STRIKE, num_aircraft=2), False
            )
            is True
        )
    _, kwargs = air_wing.best_squadron_for.call_args
    assert kwargs["prefer_naval"] is None
