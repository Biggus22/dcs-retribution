from __future__ import annotations

from types import SimpleNamespace
from typing import Callable, ClassVar, cast
from unittest.mock import MagicMock

import pytest

from game.ato.flighttype import FlightType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.tasks.primitive.aewc import PlanAewc
from game.commander.tasks.primitive.barcap import PlanBarcap
from game.commander.tasks.primitive.recovery import PlanRecovery
from game.commander.tasks.primitive.refueling import PlanRefueling
from game.settings import AutoAtoBehavior
from game.settings.settings import Settings
from game.squadrons.squadron import Squadron
from game.theater import MissionTarget
from game.theater.player import Player


class _OffensiveTask(PackagePlanningTask[MissionTarget]):
    def propose_flights(self) -> None:
        self.propose_flight(FlightType.STRIKE, 1)


class _DefensiveTask(PackagePlanningTask[MissionTarget]):
    allowed_in_defensive_only: ClassVar[bool] = True

    def propose_flights(self) -> None:
        self.propose_flight(FlightType.BARCAP, 1)


@pytest.fixture(autouse=True)
def _fulfill_mission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(PackagePlanningTask, "fulfill_mission", lambda _s, _st: True)


def _state(behavior: AutoAtoBehavior, player: Player = Player.BLUE) -> MagicMock:
    settings = Settings()
    settings.auto_ato_behavior = behavior
    state = MagicMock()
    state.context.settings = settings
    state.context.coalition.player = player
    return state


def test_defensive_only_blocks_offensive_tasks() -> None:
    state = _state(AutoAtoBehavior.DefensiveOnly)
    assert not _OffensiveTask(MagicMock()).preconditions_met(state)


def test_defensive_only_allows_flagged_tasks() -> None:
    state = _state(AutoAtoBehavior.DefensiveOnly)
    assert _DefensiveTask(MagicMock()).preconditions_met(state)


def test_disabled_still_blocks_flagged_tasks() -> None:
    state = _state(AutoAtoBehavior.Disabled)
    assert not _DefensiveTask(MagicMock()).preconditions_met(state)


@pytest.mark.parametrize(
    "behavior", [AutoAtoBehavior.Never, AutoAtoBehavior.Default, AutoAtoBehavior.Prefer]
)
def test_pilot_preferences_still_plan_all_tasks(behavior: AutoAtoBehavior) -> None:
    state = _state(behavior)
    assert _OffensiveTask(MagicMock()).preconditions_met(state)


def test_defensive_only_does_not_apply_to_red() -> None:
    state = _state(AutoAtoBehavior.DefensiveOnly, Player.RED)
    assert _OffensiveTask(MagicMock()).preconditions_met(state)


@pytest.mark.parametrize(
    "task_factory",
    [
        lambda target: PlanBarcap(target, 1),
        PlanAewc,
        PlanRefueling,
        PlanRecovery,
    ],
)
def test_support_tasks_are_allowed_in_defensive_only(
    task_factory: Callable[[MissionTarget], PackagePlanningTask[MissionTarget]],
) -> None:
    assert task_factory(MagicMock()).allowed_in_defensive_only is True


def test_awacs_toggle_is_still_respected() -> None:
    state = _state(AutoAtoBehavior.DefensiveOnly)
    target = MagicMock()
    state.aewc_targets = [target]
    state.context.settings.auto_ato_behavior_awacs = False
    assert not PlanAewc(target).preconditions_met(state)
    state.context.settings.auto_ato_behavior_awacs = True
    assert PlanAewc(target).preconditions_met(state)


def test_tanker_toggle_is_still_respected() -> None:
    state = _state(AutoAtoBehavior.DefensiveOnly)
    target = MagicMock()
    state.refueling_targets = [target]
    state.recovery_targets = {target: 100}
    state.context.settings.auto_ato_behavior_tankers = False
    assert not PlanRefueling(target).preconditions_met(state)
    assert not PlanRecovery(target).preconditions_met(state)
    state.context.settings.auto_ato_behavior_tankers = True
    assert PlanRefueling(target).preconditions_met(state)
    assert PlanRecovery(target).preconditions_met(state)


def test_defensive_only_has_no_pilot_preference() -> None:
    settings = Settings()
    settings.auto_ato_behavior = AutoAtoBehavior.DefensiveOnly
    last = object()
    squadron = cast(
        Squadron,
        SimpleNamespace(
            player=Player.BLUE,
            settings=settings,
            available_pilots=[object(), last],
            claim_new_pilot_if_allowed=lambda: None,
        ),
    )
    assert Squadron.claim_available_pilot(squadron) is last
