from __future__ import annotations

from unittest.mock import MagicMock

from game.ato.flighttype import FlightType
from game.commander.packagefulfiller import PackageFulfiller


def _fulfiller() -> tuple[PackageFulfiller, MagicMock]:
    fulfiller = PackageFulfiller.__new__(PackageFulfiller)
    coalition = MagicMock()
    fulfiller.coalition = coalition
    return fulfiller, coalition


def _setup() -> tuple[MagicMock, MagicMock, MagicMock, set[FlightType]]:
    mission = MagicMock()
    mission.location.name = "Test objective"
    flight = MagicMock()
    flight.task = FlightType.ESCORT
    flight.num_aircraft = 2
    builder = MagicMock()
    builder.plan_flight.return_value = False
    missing_types: set[FlightType] = set()
    return mission, flight, builder, missing_types


def test_unavailable_carrier_escort_is_skipped_without_scrub() -> None:
    fulfiller, coalition = _fulfiller()
    mission, flight, builder, missing_types = _setup()

    fulfiller.plan_flight(
        mission, flight, builder, missing_types, 1, skip_on_failure=True
    )

    builder.plan_flight.assert_called_once()
    assert missing_types == set()
    coalition.add_procurement_request.assert_not_called()


def test_unavailable_land_escort_still_requests_procurement() -> None:
    fulfiller, coalition = _fulfiller()
    mission, flight, builder, missing_types = _setup()

    fulfiller.plan_flight(mission, flight, builder, missing_types, 1)

    builder.plan_flight.assert_called_once()
    assert missing_types == {FlightType.ESCORT}
    coalition.add_procurement_request.assert_called_once()
