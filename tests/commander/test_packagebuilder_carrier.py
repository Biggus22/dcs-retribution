from __future__ import annotations

from unittest.mock import MagicMock, patch

from game.ato.flighttype import FlightType
from game.commander.packagebuilder import PackageBuilder
from game.commander.missionproposals import ProposedFlight


def _builder(primary_flight: MagicMock | None) -> tuple[PackageBuilder, MagicMock]:
    builder = PackageBuilder.__new__(PackageBuilder)
    builder.package = MagicMock()
    builder.package.target = MagicMock()
    builder.package.primary_flight = primary_flight
    builder.closest_airfields = MagicMock()
    builder.closest_airfields.operational_airfields_within.return_value = []
    builder.air_wing = MagicMock()
    builder.is_player = True
    builder.start_type = MagicMock()
    builder.air_wing.best_squadron_for.return_value.location.required_aircraft_start_type = (
        None
    )
    return builder, builder.air_wing


def _plan(builder: PackageBuilder) -> bool:
    flight = MagicMock()
    flight.iter_members.return_value = []
    flight.roster = None
    with patch("game.commander.packagebuilder.Flight", return_value=flight):
        return builder.plan_flight(ProposedFlight(FlightType.ESCORT, 2), False)


def test_carrier_primary_restricts_follow_on_flights_to_carrier() -> None:
    carrier = MagicMock()
    carrier.is_carrier = True
    primary = MagicMock()
    primary.departure = carrier
    primary.is_helo = False
    primary.flight_type = FlightType.BARCAP
    builder, air_wing = _builder(primary)

    assert _plan(builder)
    assert air_wing.best_squadron_for.call_args.kwargs["must_depart_from"] is carrier


def test_land_primary_does_not_restrict_follow_on_flights() -> None:
    primary = MagicMock()
    primary.departure = MagicMock()
    primary.departure.is_carrier = False
    primary.is_helo = False
    primary.flight_type = FlightType.STRIKE
    builder, air_wing = _builder(primary)

    assert _plan(builder)
    assert air_wing.best_squadron_for.call_args.kwargs["must_depart_from"] is None


def test_primary_flight_itself_is_not_restricted() -> None:
    builder, air_wing = _builder(None)

    assert _plan(builder)
    assert air_wing.best_squadron_for.call_args.kwargs["must_depart_from"] is None
