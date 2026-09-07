from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock
from uuid import uuid4

from game.ato.flighttype import FlightType
from game.commander.missionplans import (
    _auto_task_for_cp,
    _resolve_queue_target,
    infer_attack_task,
    next_offensive_slot,
)
from game.commander.objectivefinder import ObjectiveFinder
from game.theater.controlpoint import ControlPoint
from game.theater.player import Player
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    EwrGroundObject,
    NavalGroundObject,
    SamGroundObject,
    VehicleGroupGroundObject,
)

if TYPE_CHECKING:
    from game.coalition import Coalition
    from game.game import Game
    from game.settings import Settings


def _friendly_cp() -> MagicMock:
    cp = MagicMock(spec=ControlPoint)
    cp.is_friendly = MagicMock(return_value=True)
    cp.captured = Player.BLUE
    return cp


def _enemy_cp(*ground_objects: MagicMock) -> MagicMock:
    cp = MagicMock(spec=ControlPoint)
    cp.is_friendly = MagicMock(return_value=False)
    cp.captured = Player.RED
    cp.id = uuid4()
    cp.name = "Melez"
    cp.ground_objects = list(ground_objects)
    for obj in ground_objects:
        obj.control_point = cp
    return cp


def _building(name: str = "Factory") -> MagicMock:
    obj = MagicMock(spec=BuildingGroundObject)
    obj.is_dead = False
    obj.is_control_point = False
    obj.name = name
    obj.position = SimpleNamespace(x=0, y=0)
    obj.distance_to = MagicMock(return_value=0)
    return obj


def _sam(name: str = "SAM") -> MagicMock:
    obj = MagicMock(spec=SamGroundObject)
    obj.is_dead = False
    obj.name = name
    obj.position = SimpleNamespace(x=0, y=0)
    obj.distance_to = MagicMock(return_value=0)
    return obj


def _game(enemy_cp: MagicMock) -> object:
    return SimpleNamespace(
        settings=SimpleNamespace(
            max_attack_range_nm=0,
            plugin_option=MagicMock(return_value=False),
        ),
        exclusion_zones={Player.BLUE: [], Player.RED: [], Player.NEUTRAL: []},
        theater=SimpleNamespace(controlpoints=[_friendly_cp(), enemy_cp]),
    )


def _finder(enemy_cp: MagicMock) -> ObjectiveFinder:
    return ObjectiveFinder(cast("Game", _game(enemy_cp)), Player.BLUE)


def test_strike_resolves_to_building() -> None:
    building = _building()
    cp = _enemy_cp(building)
    assert _resolve_queue_target(_finder(cp), cp, FlightType.STRIKE) is building


def test_strike_with_no_buildings_resolves_to_none() -> None:
    cp = _enemy_cp()
    assert _resolve_queue_target(_finder(cp), cp, FlightType.STRIKE) is None


def test_dead_resolves_to_sam() -> None:
    sam = _sam()
    cp = _enemy_cp(sam, _building())
    assert _resolve_queue_target(_finder(cp), cp, FlightType.DEAD) is sam


def test_dead_with_no_sams_resolves_to_none() -> None:
    cp = _enemy_cp(_building())
    assert _resolve_queue_target(_finder(cp), cp, FlightType.DEAD) is None


def test_auto_prefers_dead_when_sams_present() -> None:
    cp = _enemy_cp(_sam(), _building())
    assert _auto_task_for_cp(_finder(cp), cp) is FlightType.DEAD


def test_auto_falls_back_to_strike() -> None:
    cp = _enemy_cp(_building())
    assert _auto_task_for_cp(_finder(cp), cp) is FlightType.STRIKE


def test_auto_with_nothing_strikable_returns_none() -> None:
    cp = _enemy_cp()
    assert _auto_task_for_cp(_finder(cp), cp) is None


def test_dead_building_is_not_strikeable() -> None:
    building = _building()
    building.is_dead = True
    cp = _enemy_cp(building)
    assert _resolve_queue_target(_finder(cp), cp, FlightType.STRIKE) is None


def test_armed_recon_accepts_bare_control_point() -> None:
    cp = _enemy_cp()
    assert _resolve_queue_target(_finder(cp), cp, FlightType.ARMED_RECON) is cp


def test_infer_attack_task_maps_objective_kinds() -> None:
    assert infer_attack_task(MagicMock(spec=SamGroundObject)) is FlightType.DEAD
    assert infer_attack_task(MagicMock(spec=EwrGroundObject)) is FlightType.DEAD
    assert infer_attack_task(MagicMock(spec=NavalGroundObject)) is FlightType.ANTISHIP
    assert infer_attack_task(MagicMock(spec=VehicleGroupGroundObject)) is FlightType.BAI
    assert infer_attack_task(MagicMock(spec=BuildingGroundObject)) is FlightType.STRIKE


def test_strike_spreads_across_objectives() -> None:
    near = _building("Near")
    far = _building("Far")
    cp = _enemy_cp(near, far)
    finder = _finder(cp)
    seen = {_resolve_queue_target(finder, cp, FlightType.STRIKE) for _ in range(50)}
    assert seen == {near, far}


def _slot_coalition(tasks: list[FlightType | None]) -> SimpleNamespace:
    return SimpleNamespace(
        player=Player.BLUE,
        ato=SimpleNamespace(packages=[SimpleNamespace(primary_task=t) for t in tasks]),
    )


def _slot_settings() -> SimpleNamespace:
    return SimpleNamespace(
        ownfor_offensive_interval_min=15,
        ownfor_offensive_jitter_min=0,
        opfor_offensive_interval_min=15,
        opfor_offensive_jitter_min=0,
    )


def test_first_click_takes_first_slot() -> None:
    now = datetime(2026, 9, 7, 12, 0, 0)
    slot = next_offensive_slot(
        cast("Coalition", _slot_coalition([])), now, cast("Settings", _slot_settings())
    )
    assert slot == now + timedelta(minutes=15)


def test_later_clicks_take_later_slots() -> None:
    now = datetime(2026, 9, 7, 12, 0, 0)
    settings = _slot_settings()
    first = next_offensive_slot(
        cast("Coalition", _slot_coalition([])), now, cast("Settings", settings)
    )
    second = next_offensive_slot(
        cast("Coalition", _slot_coalition([FlightType.STRIKE])),
        now,
        cast("Settings", settings),
    )
    third = next_offensive_slot(
        cast("Coalition", _slot_coalition([FlightType.STRIKE, FlightType.DEAD])),
        now,
        cast("Settings", settings),
    )
    assert first == now + timedelta(minutes=15)
    assert second == now + timedelta(minutes=30)
    assert third == now + timedelta(minutes=45)


def test_non_offensive_packages_do_not_consume_slots() -> None:
    now = datetime(2026, 9, 7, 12, 0, 0)
    slot = next_offensive_slot(
        cast(
            "Coalition",
            _slot_coalition([FlightType.BARCAP, FlightType.AEWC, None]),
        ),
        now,
        cast("Settings", _slot_settings()),
    )
    assert slot == now + timedelta(minutes=15)
