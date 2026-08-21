from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

from shapely.geometry import Polygon

from game.commander.objectivefinder import ObjectiveFinder
from game.theater.controlpoint import ControlPoint
from game.theater.exclusionzone import ExclusionZone
from game.theater.player import Player
from game.theater.theatergroundobject import (
    IadsGroundObject,
    NavalGroundObject,
)
from game.utils import nautical_miles

if TYPE_CHECKING:
    from game.game import Game


def _friendly_cp() -> ControlPoint:
    cp = MagicMock(spec=ControlPoint)
    cp.is_friendly = MagicMock(return_value=True)
    cp.captured = Player.BLUE
    return cp


def _game(
    max_range: int = 0,
    exclusion_zones: list[ExclusionZone] | None = None,
    side: Player = Player.BLUE,
) -> object:
    return SimpleNamespace(
        settings=SimpleNamespace(max_attack_range_nm=max_range),
        exclusion_zones={side: exclusion_zones or []},
        theater=SimpleNamespace(controlpoints=[_friendly_cp()]),
    )


def _target(x: float, y: float, distance: float) -> MagicMock:
    t = MagicMock()
    t.position = SimpleNamespace(x=x, y=y)
    t.distance_to = MagicMock(return_value=distance)
    return t


ZONE = ExclusionZone(
    name="Zone",
    polygon=Polygon([(100, 100), (100, 200), (200, 200), (200, 100)]),
)


# --- Range limit --------------------------------------------------------------


def test_range_limit_zero_means_unlimited() -> None:
    finder = ObjectiveFinder(cast("Game", _game(max_range=0)), Player.BLUE)
    assert (
        finder._is_within_attack_range(_target(0, 0, nautical_miles(999).meters))
        is True
    )


def test_range_limit_excludes_distant_target() -> None:
    finder = ObjectiveFinder(cast("Game", _game(max_range=50)), Player.BLUE)
    assert (
        finder._is_within_attack_range(_target(0, 0, nautical_miles(80).meters))
        is False
    )


def test_range_limit_includes_close_target() -> None:
    finder = ObjectiveFinder(cast("Game", _game(max_range=50)), Player.BLUE)
    assert (
        finder._is_within_attack_range(_target(0, 0, nautical_miles(30).meters)) is True
    )


# --- Exclusion zones ----------------------------------------------------------


def test_exclusion_zone_excludes_contained_target() -> None:
    finder = ObjectiveFinder(cast("Game", _game(exclusion_zones=[ZONE])), Player.BLUE)
    assert finder._is_in_exclusion_zone(_target(150, 150, 0.0)) is True


def test_exclusion_zone_allows_outside_target() -> None:
    finder = ObjectiveFinder(cast("Game", _game(exclusion_zones=[ZONE])), Player.BLUE)
    assert finder._is_in_exclusion_zone(_target(0, 0, 0.0)) is False


# Armed recon and BAI target control points directly (not via the filtered
# objective iterators), so the exclusion check must also apply to CPs.
def _cp(x: float, y: float, distance: float) -> MagicMock:
    cp = MagicMock(spec=ControlPoint)
    cp.position = SimpleNamespace(x=x, y=y)
    cp.distance_to = MagicMock(return_value=distance)
    return cp


def test_exclusion_zone_excludes_control_point() -> None:
    finder = ObjectiveFinder(cast("Game", _game(exclusion_zones=[ZONE])), Player.BLUE)
    assert finder._is_valid_attack_target(_cp(150, 150, 0.0)) is False
    assert finder._is_valid_attack_target(_cp(0, 0, 0.0)) is True


def test_combined_constraints() -> None:
    finder = ObjectiveFinder(
        cast("Game", _game(max_range=50, exclusion_zones=[ZONE])), Player.BLUE
    )
    # Inside the zone but within range: rejected (zone wins).
    inside_zone = _target(150, 150, nautical_miles(10).meters)
    assert finder._is_valid_attack_target(inside_zone) is False
    # Outside the zone but beyond range: rejected (range wins).
    outside_far = _target(0, 0, nautical_miles(100).meters)
    assert finder._is_valid_attack_target(outside_far) is False
    # Outside the zone and within range: accepted.
    outside_near = _target(0, 0, nautical_miles(10).meters)
    assert finder._is_valid_attack_target(outside_near) is True


# --- Integration: iterators apply the filters --------------------------------


def _enemy_cp_with(ground_objects: list[MagicMock]) -> ControlPoint:
    cp = MagicMock(spec=ControlPoint)
    cp.is_friendly = MagicMock(return_value=False)
    cp.captured = Player.RED
    cp.ground_objects = ground_objects
    return cp


def _ship(x: float, y: float) -> MagicMock:
    ship = MagicMock(spec=NavalGroundObject)
    ship.is_dead = False
    ship.position = SimpleNamespace(x=x, y=y)
    ship.distance_to = MagicMock(return_value=nautical_miles(10).meters)
    return ship


def test_enemy_ships_excludes_zone_targets() -> None:
    game = _game(exclusion_zones=[ZONE])
    enemy_cp = _enemy_cp_with([_ship(150, 150)])
    game.theater.controlpoints.append(enemy_cp)  # type: ignore[attr-defined]
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)
    assert list(finder.enemy_ships()) == []


def test_enemy_ships_yields_targets_outside_zone() -> None:
    game = _game(exclusion_zones=[ZONE])
    ship = _ship(0, 0)
    enemy_cp = _enemy_cp_with([ship])
    game.theater.controlpoints.append(enemy_cp)  # type: ignore[attr-defined]
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)
    assert list(finder.enemy_ships()) == [ship]


def test_enemy_ships_excludes_targets_beyond_range() -> None:
    game = _game(max_range=50)
    ship = _ship(0, 0)
    ship.distance_to = MagicMock(return_value=nautical_miles(100).meters)
    enemy_cp = _enemy_cp_with([ship])
    game.theater.controlpoints.append(enemy_cp)  # type: ignore[attr-defined]
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)
    assert list(finder.enemy_ships()) == []


def _iads(x: float, y: float) -> MagicMock:
    tgo = MagicMock(spec=IadsGroundObject)
    tgo.is_dead = False
    tgo.position = SimpleNamespace(x=x, y=y)
    tgo.distance_to = MagicMock(return_value=nautical_miles(10).meters)
    return tgo


def test_enemy_air_defenses_excludes_zone_targets() -> None:
    game = _game(exclusion_zones=[ZONE])
    enemy_cp = _enemy_cp_with([_iads(150, 150)])
    game.theater.controlpoints.append(enemy_cp)  # type: ignore[attr-defined]
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)
    assert list(finder.enemy_air_defenses()) == []
