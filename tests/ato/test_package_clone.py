from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

import game.ato.package as package_module
from game.ato.flighttype import FlightType
from game.ato.package import Package


def _source_package(
    task: FlightType,
    tot: datetime,
    departure: datetime | None,
    auto_asap: bool = False,
) -> Package:
    package = Package(MagicMock(), MagicMock(), auto_asap)
    flight = MagicMock()
    flight.id = uuid4()
    flight.flight_type = task
    flight.flight_plan.mission_departure_time = departure
    flight.flight_plan.layout = object()
    package.add_flight(flight)
    package.time_over_target = tot
    return package


def test_follow_on_tot_uses_cap_departure() -> None:
    departure = datetime(2026, 10, 19, 12, 0)
    package = SimpleNamespace(
        primary_task=FlightType.BARCAP,
        mission_departure_time=departure,
    )
    assert Package._follow_on_tot(package) == departure  # type: ignore[arg-type]


def test_follow_on_tot_uses_tarcap_departure() -> None:
    departure = datetime(2026, 10, 19, 12, 0)
    package = SimpleNamespace(
        primary_task=FlightType.TARCAP,
        mission_departure_time=departure,
    )
    assert Package._follow_on_tot(package) == departure  # type: ignore[arg-type]


def test_follow_on_tot_ignores_other_mission_types() -> None:
    package = SimpleNamespace(
        primary_task=FlightType.STRIKE,
        mission_departure_time=datetime(2026, 10, 19, 12, 0),
    )
    assert Package._follow_on_tot(package) is None  # type: ignore[arg-type]


def test_follow_on_tot_returns_none_without_departure() -> None:
    package = SimpleNamespace(
        primary_task=FlightType.BARCAP,
        mission_departure_time=None,
    )
    assert Package._follow_on_tot(package) is None  # type: ignore[arg-type]


def test_barcap_clone_arrives_when_source_leaves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_tot = datetime(2026, 10, 19, 11, 0)
    source_departure = datetime(2026, 10, 19, 12, 0)
    source = _source_package(
        FlightType.BARCAP, source_tot, source_departure, auto_asap=True
    )
    clone_flight = MagicMock()
    clone_flight.id = uuid4()
    monkeypatch.setattr(
        package_module.Flight,
        "clone_flight",
        staticmethod(lambda _flight: clone_flight),
    )

    clone = Package.clone_package(source)

    assert clone.time_over_target == source_departure
    assert clone.auto_asap is False
    assert clone.flights == [clone_flight]


def test_tarcap_clone_arrives_when_source_leaves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_tot = datetime(2026, 10, 19, 11, 0)
    source_departure = datetime(2026, 10, 19, 12, 0)
    source = _source_package(FlightType.TARCAP, source_tot, source_departure)
    clone_flight = MagicMock()
    clone_flight.id = uuid4()
    monkeypatch.setattr(
        package_module.Flight,
        "clone_flight",
        staticmethod(lambda _flight: clone_flight),
    )

    clone = Package.clone_package(source)

    assert clone.time_over_target == source_departure


def test_non_cap_clone_keeps_source_tot(monkeypatch: pytest.MonkeyPatch) -> None:
    source_tot = datetime(2026, 10, 19, 11, 0)
    source = _source_package(
        FlightType.STRIKE,
        source_tot,
        datetime(2026, 10, 19, 12, 0),
        auto_asap=True,
    )
    clone_flight = MagicMock()
    clone_flight.id = uuid4()
    monkeypatch.setattr(
        package_module.Flight,
        "clone_flight",
        staticmethod(lambda _flight: clone_flight),
    )

    clone = Package.clone_package(source)

    assert clone.time_over_target == source_tot
    assert clone.auto_asap is True
