from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

from game.ato.flighttype import FlightType
from game.theater import ControlPoint
from game.squadrons.squadron import Squadron


def _squadron(player_reserved: bool) -> Squadron:
    squadron = object.__new__(Squadron)
    squadron.player_reserved = player_reserved
    squadron.auto_assignable_mission_types = {FlightType.STRIKE}
    return squadron


def test_reserved_squadron_cannot_auto_assign() -> None:
    assert not Squadron.can_auto_assign(_squadron(True), FlightType.STRIKE)


def test_unreserved_squadron_can_auto_assign() -> None:
    assert Squadron.can_auto_assign(_squadron(False), FlightType.STRIKE)


def test_reserved_squadron_cannot_auto_assign_mission() -> None:
    squadron = _squadron(True)
    location = MagicMock()
    location.cptype.name = "Airfield"
    squadron.location = cast(ControlPoint, location)
    assert not Squadron.can_auto_assign_mission(
        squadron, MagicMock(), FlightType.STRIKE, 2, False, True
    )


def test_legacy_save_defaults_to_unreserved() -> None:
    state: dict[str, Any] = {"name": "test"}
    _squadron(False).__setstate__(state)
    assert state["player_reserved"] is False


def test_existing_reserved_value_is_preserved() -> None:
    state: dict[str, Any] = {"player_reserved": True}
    _squadron(True).__setstate__(state)
    assert state["player_reserved"] is True
