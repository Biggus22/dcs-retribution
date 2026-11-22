from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import pytest
from dcs.mapping import Point
from dcs.terrain import Terrain
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry

from game.commander.theaterstate import TheaterState
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.tasks.primitive import barcap as barcap_module
from game.commander.tasks.primitive.barcap import (
    PlanBarcap,
    _zones_overlap_too_much,
    barcap_control_radius,
)
from game.data.doctrine import COLDWAR_DOCTRINE
from game.settings.settings import Settings
from game.theater import MissionTarget
from game.theater.player import Player
from game.utils import nautical_miles


def _position(x: float, y: float) -> Point:
    return Point(x, y, MagicMock(spec=Terrain))


def _circle(x: float, radius: float = 10.0) -> BaseGeometry:
    return ShapelyPoint(x, 0).buffer(radius)


def test_overlap_tolerance_disabled() -> None:
    assert not _zones_overlap_too_much(_circle(0), _circle(0), 100)


def test_zero_tolerance_rejects_any_overlap() -> None:
    assert _zones_overlap_too_much(_circle(0), _circle(15), 0)
    assert not _zones_overlap_too_much(_circle(0), _circle(25), 0)


def test_twenty_five_percent_tolerance() -> None:
    # Two radius-10 circles with centres 10 apart overlap by about 39%.
    assert _zones_overlap_too_much(_circle(0), _circle(10), 25)
    # Centres 19 apart overlap by about 1%.
    assert not _zones_overlap_too_much(_circle(0), _circle(19), 25)
    assert _zones_overlap_too_much(_circle(0), _circle(10), 50) is False


def test_control_radius_uses_doctrine_max_when_threat_is_far() -> None:
    target = SimpleNamespace(position=_position(0, 0))
    state = SimpleNamespace(
        context=SimpleNamespace(coalition=SimpleNamespace(doctrine=COLDWAR_DOCTRINE)),
        threat_zones=SimpleNamespace(all=ShapelyPoint(1000000, 0)),
    )
    radius = barcap_control_radius(
        cast(TheaterState, state), cast(MissionTarget, target)
    )
    expected = (
        COLDWAR_DOCTRINE.cap_max_distance_from_cp
        + COLDWAR_DOCTRINE.cap_engagement_range
    )
    assert radius == expected


def test_control_radius_collapses_to_engagement_range_near_threat() -> None:
    target = SimpleNamespace(position=_position(0, 0))
    state = SimpleNamespace(
        context=SimpleNamespace(coalition=SimpleNamespace(doctrine=COLDWAR_DOCTRINE)),
        threat_zones=SimpleNamespace(all=ShapelyPoint(0, 0)),
    )
    assert barcap_control_radius(
        cast(TheaterState, state), cast(MissionTarget, target)
    ) == (COLDWAR_DOCTRINE.cap_engagement_range)


def test_zone_is_cached_until_threat_zones_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = SimpleNamespace(position=_position(0, 0))
    enemy = SimpleNamespace(
        position=_position(100000, 0), captured=Player.RED, name="Enemy"
    )
    closest = SimpleNamespace(
        operational_airfields=iter([enemy]), closest_airfields=[enemy]
    )
    monkeypatch.setattr(
        barcap_module.ObjectiveDistanceCache,
        "get_closest_airfields",
        lambda _location: closest,
    )
    cache: dict[tuple[object, ...], BaseGeometry] = {}
    state = SimpleNamespace(
        context=SimpleNamespace(
            coalition=SimpleNamespace(doctrine=COLDWAR_DOCTRINE, player=Player.BLUE),
            barcap_zone_cache=cache,
        ),
        threat_zones=SimpleNamespace(all=ShapelyPoint(1000000, 0)),
    )
    zone_state = cast(TheaterState, state)
    zone_target = cast(MissionTarget, target)
    first = barcap_module.barcap_zone(zone_state, zone_target)
    assert barcap_module.barcap_zone(zone_state, zone_target) is first
    state.threat_zones = SimpleNamespace(all=ShapelyPoint(2000000, 0))
    assert barcap_module.barcap_zone(zone_state, zone_target) is not first


def _state(
    target: MagicMock,
    planned: list[MagicMock],
    ownfor: int,
    opfor: int,
    player: Player,
) -> MagicMock:
    settings = Settings()
    settings.ownfor_barcap_zone_overlap_tolerance = ownfor
    settings.opfor_barcap_zone_overlap_tolerance = opfor
    state = MagicMock()
    state.barcaps_needed = {target: 1}
    state.planned_barcap_targets = planned
    state.context.settings = settings
    state.context.coalition.player = player
    return state


def _mock_zones(
    monkeypatch: pytest.MonkeyPatch, zones: dict[MissionTarget, BaseGeometry]
) -> None:
    monkeypatch.setattr(
        barcap_module, "barcap_zone", lambda _state, target: zones[target]
    )


def test_precondition_rejects_overlapping_ownfor_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = MagicMock()
    target.name = "Target"
    other = MagicMock()
    other.name = "Other"
    _mock_zones(monkeypatch, {target: _circle(0), other: _circle(10)})
    monkeypatch.setattr(PackagePlanningTask, "preconditions_met", lambda _s, _st: True)
    state = _state(target, [other], ownfor=25, opfor=0, player=Player.BLUE)

    assert not PlanBarcap(target, 1).preconditions_met(state)


def test_precondition_uses_opfor_tolerance_for_red(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = MagicMock()
    target.name = "Target"
    other = MagicMock()
    other.name = "Other"
    _mock_zones(monkeypatch, {target: _circle(0), other: _circle(10)})
    monkeypatch.setattr(PackagePlanningTask, "preconditions_met", lambda _s, _st: True)
    state = _state(target, [other], ownfor=0, opfor=100, player=Player.RED)

    assert PlanBarcap(target, 1).preconditions_met(state)


def test_precondition_allows_non_overlapping_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = MagicMock()
    target.name = "Target"
    other = MagicMock()
    other.name = "Other"
    _mock_zones(monkeypatch, {target: _circle(0), other: _circle(25)})
    monkeypatch.setattr(PackagePlanningTask, "preconditions_met", lambda _s, _st: True)
    state = _state(target, [other], ownfor=25, opfor=25, player=Player.BLUE)

    assert PlanBarcap(target, 1).preconditions_met(state)


def test_same_target_does_not_block_follow_on_rounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = MagicMock()
    target.name = "Target"
    _mock_zones(monkeypatch, {target: _circle(0)})
    monkeypatch.setattr(PackagePlanningTask, "preconditions_met", lambda _s, _st: True)
    state = _state(target, [target], ownfor=0, opfor=0, player=Player.BLUE)

    assert PlanBarcap(target, 2).preconditions_met(state)


def test_apply_effects_records_target_once_and_decrements_rounds() -> None:
    target = MagicMock()
    state = MagicMock()
    state.barcaps_needed = {target: 2}
    state.planned_barcap_targets = []

    PlanBarcap(target, 2).apply_effects(state)
    PlanBarcap(target, 2).apply_effects(state)

    assert state.barcaps_needed[target] == 0
    assert state.planned_barcap_targets == [target]


def test_tolerance_defaults_to_25_percent() -> None:
    settings = Settings()
    assert settings.ownfor_barcap_zone_overlap_tolerance == 25
    assert settings.opfor_barcap_zone_overlap_tolerance == 25
