from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from shapely.geometry import Polygon as ShapelyPolygon

from game.game import Game
from game.theater.exclusionzone import ExclusionZone
from game.theater.player import Player


def _front_line(x0: float, y0: float, x1: float, y1: float) -> MagicMock:
    segment = SimpleNamespace(
        point_a=SimpleNamespace(x=x0, y=y0),
        point_b=SimpleNamespace(x=x1, y=y1),
    )
    front = MagicMock()
    front.segments = [segment]
    front.position = SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2)
    return front


def test_prune_removes_zone_over_front_line() -> None:
    theater = SimpleNamespace(
        conflicts=MagicMock(return_value=[_front_line(0, 0, 100, 0)])
    )
    # Zone square covering (50, 0) -> on the front line. Zone around (50, 50) -> clear.
    bad = ExclusionZone(
        name="Bad",
        polygon=ShapelyPolygon([(49, -1), (51, -1), (51, 1), (49, 1)]),
    )
    good = ExclusionZone(
        name="Good",
        polygon=ShapelyPolygon([(49, 49), (51, 49), (51, 51), (49, 51)]),
    )
    informations: list[tuple[str, str]] = []
    fake = SimpleNamespace(
        exclusion_zones={
            Player.BLUE: [bad, good],
            Player.RED: [],
            Player.NEUTRAL: [],
        },
        theater=theater,
        message=lambda title, text="": informations.append((title, text)),
    )
    Game.prune_exclusion_zones_on_front_lines.__get__(fake)()

    assert len(fake.exclusion_zones[Player.BLUE]) == 1
    assert fake.exclusion_zones[Player.BLUE][0].name == "Good"
    assert informations and "Exclusion zone removed" in informations[0][0]


def test_prune_keeps_zones_clear_of_front_line() -> None:
    theater = SimpleNamespace(
        conflicts=MagicMock(return_value=[_front_line(0, 0, 100, 0)])
    )
    good = ExclusionZone(
        name="Good",
        polygon=ShapelyPolygon([(49, 49), (51, 49), (51, 51), (49, 51)]),
    )
    informations: list[tuple[str, str]] = []
    fake = SimpleNamespace(
        exclusion_zones={
            Player.BLUE: [good],
            Player.RED: [],
            Player.NEUTRAL: [],
        },
        theater=theater,
        message=lambda title, text="": informations.append((title, text)),
    )
    Game.prune_exclusion_zones_on_front_lines.__get__(fake)()

    assert len(fake.exclusion_zones[Player.BLUE]) == 1
    assert not informations
