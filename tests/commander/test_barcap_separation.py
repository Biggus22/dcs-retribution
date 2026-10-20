from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.tasks.primitive.barcap import (
    PlanBarcap,
    _within_barcap_separation,
)
from game.settings.settings import Settings
from game.theater.player import Player
from game.utils import nautical_miles


def _target(distance_to_other_meters: float) -> MagicMock:
    target = MagicMock()
    target.distance_to.return_value = distance_to_other_meters
    return target


def test_separation_disabled_at_zero() -> None:
    target = _target(nautical_miles(0).meters)
    other = _target(0)
    assert not _within_barcap_separation(target, [other], nautical_miles(0))


def test_nearby_barcap_is_within_separation() -> None:
    target = _target(nautical_miles(20).meters)
    other = _target(0)
    assert _within_barcap_separation(target, [other], nautical_miles(30))


def test_distant_barcap_is_outside_separation() -> None:
    target = _target(nautical_miles(40).meters)
    other = _target(0)
    assert not _within_barcap_separation(target, [other], nautical_miles(30))


def test_exact_separation_counts_as_within() -> None:
    target = _target(nautical_miles(30).meters)
    other = _target(0)
    assert _within_barcap_separation(target, [other], nautical_miles(30))


def test_same_target_does_not_block_rounds() -> None:
    target = _target(0)
    assert not _within_barcap_separation(target, [target], nautical_miles(30))


def _state(
    target: MagicMock,
    planned: list[MagicMock],
    ownfor: int,
    opfor: int,
    player: Player,
) -> MagicMock:
    settings = Settings()
    settings.ownfor_barcap_min_separation_nm = ownfor
    settings.opfor_barcap_min_separation_nm = opfor
    state = MagicMock()
    state.barcaps_needed = {target: 1}
    state.planned_barcap_targets = planned
    state.context.settings = settings
    state.context.coalition.player = player
    return state


def test_precondition_rejects_nearby_ownfor_barcap() -> None:
    target = _target(nautical_miles(20).meters)
    other = _target(0)
    state = _state(target, [other], ownfor=30, opfor=0, player=Player.BLUE)

    assert not PlanBarcap(target, 1).preconditions_met(state)


def test_precondition_rejects_nearby_opfor_barcap() -> None:
    target = _target(nautical_miles(20).meters)
    other = _target(0)
    state = _state(target, [other], ownfor=0, opfor=30, player=Player.RED)

    assert not PlanBarcap(target, 1).preconditions_met(state)


def test_precondition_uses_ownfor_setting_for_blue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _target(nautical_miles(20).meters)
    other = _target(0)
    state = _state(target, [other], ownfor=0, opfor=30, player=Player.BLUE)
    monkeypatch.setattr(
        PackagePlanningTask, "preconditions_met", lambda _self, _state: True
    )

    assert PlanBarcap(target, 1).preconditions_met(state)


def test_precondition_allows_distant_barcap(monkeypatch: pytest.MonkeyPatch) -> None:
    target = _target(nautical_miles(40).meters)
    other = _target(0)
    state = _state(target, [other], ownfor=30, opfor=30, player=Player.BLUE)
    monkeypatch.setattr(
        PackagePlanningTask, "preconditions_met", lambda _self, _state: True
    )

    assert PlanBarcap(target, 1).preconditions_met(state)


def test_apply_effects_records_planned_target() -> None:
    target = MagicMock()
    state = MagicMock()
    state.barcaps_needed = {target: 2}
    state.planned_barcap_targets = []

    PlanBarcap(target, 2).apply_effects(state)

    assert state.barcaps_needed[target] == 1
    assert state.planned_barcap_targets == [target]


def test_separation_defaults_to_30_nm() -> None:
    settings = Settings()
    assert settings.ownfor_barcap_min_separation_nm == 30
    assert settings.opfor_barcap_min_separation_nm == 30
