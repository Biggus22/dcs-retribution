from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from dcs.mapping import LatLng, Point
from fastapi import HTTPException
from shapely.geometry import Polygon

from game.server.exclusionzones.models import NewExclusionZoneJs
from game.server.exclusionzones.routes import (
    create_exclusion_zone,
    delete_exclusion_zone,
    list_exclusion_zones,
    replan_after_exclusion_zone_change,
)
from game.sim.gameupdateevents import GameUpdateEvents
from game.server.leaflet import LeafletPoint
from game.theater.player import Player


def _patch_latlng(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "dcs.mapping.Point.latlng",
        lambda self: LatLng(self.x, self.y),
    )


def _patch_from_latlng(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "dcs.mapping.Point.from_latlng",
        staticmethod(
            lambda latlng, terrain: Point(latlng.lat, latlng.lng, None)  # type: ignore[arg-type]
        ),
    )


def _game() -> object:
    return SimpleNamespace(
        exclusion_zones={Player.BLUE: [], Player.RED: [], Player.NEUTRAL: []},
        theater=SimpleNamespace(terrain=None),
    )


def _triangle() -> list[LeafletPoint]:
    return [
        LeafletPoint(lat=1, lng=2),
        LeafletPoint(lat=3, lng=2),
        LeafletPoint(lat=2, lng=4),
    ]


def test_create_exclusion_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    body = NewExclusionZoneJs(name="Zone", side="Blue", coordinates=_triangle())
    game = _game()
    result = create_exclusion_zone(body, game)  # type: ignore[arg-type]
    assert result.name == "Zone"
    assert len(game.exclusion_zones[Player.BLUE]) == 1  # type: ignore[attr-defined]
    assert isinstance(game.exclusion_zones[Player.BLUE][0].polygon, Polygon)  # type: ignore[attr-defined]
    assert result.polygon  # serialized ring is non-empty


def test_create_rejects_too_few_points(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    body = NewExclusionZoneJs(
        name="Zone", side="Blue", coordinates=[LeafletPoint(lat=1, lng=2)]
    )
    with pytest.raises(HTTPException) as exc:
        create_exclusion_zone(body, _game())  # type: ignore[arg-type]
    assert exc.value.status_code == 400


def test_create_allows_zone_over_front_line(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    # Front line segment from (0, 0) to (100, 0) in DCS space (x=lat, y=lng).
    friendly = SimpleNamespace(position=SimpleNamespace(x=0, y=0))
    hostile = SimpleNamespace(position=SimpleNamespace(x=100, y=0))
    front = MagicMock()
    front.control_point_friendly_to = MagicMock(return_value=friendly)
    front.control_point_hostile_to = MagicMock(return_value=hostile)
    game = _game()
    game.theater = SimpleNamespace(conflicts=MagicMock(return_value=[front]), terrain=None)  # type: ignore[attr-defined]
    # Zone square covering (50, 0), which lies on the front line. Creation is
    # intentionally permissive; invalid zones are pruned at turn start instead.
    body = NewExclusionZoneJs(
        name="Zone",
        side="Blue",
        coordinates=[
            LeafletPoint(lat=49, lng=-1),
            LeafletPoint(lat=51, lng=-1),
            LeafletPoint(lat=51, lng=1),
            LeafletPoint(lat=49, lng=1),
        ],
    )
    result = create_exclusion_zone(body, game)  # type: ignore[arg-type]
    assert result.name == "Zone"
    assert len(game.exclusion_zones[Player.BLUE]) == 1  # type: ignore[attr-defined]


def test_create_allows_zone_away_from_front_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import MagicMock

    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    friendly = SimpleNamespace(position=SimpleNamespace(x=0, y=0))
    hostile = SimpleNamespace(position=SimpleNamespace(x=100, y=0))
    front = MagicMock()
    front.control_point_friendly_to = MagicMock(return_value=friendly)
    front.control_point_hostile_to = MagicMock(return_value=hostile)
    game = _game()
    game.theater = SimpleNamespace(conflicts=MagicMock(return_value=[front]), terrain=None)  # type: ignore[attr-defined]
    # Zone far from the front line (around (50, 50)).
    body = NewExclusionZoneJs(
        name="Zone",
        side="Blue",
        coordinates=[
            LeafletPoint(lat=49, lng=49),
            LeafletPoint(lat=51, lng=49),
            LeafletPoint(lat=51, lng=51),
            LeafletPoint(lat=49, lng=51),
        ],
    )
    result = create_exclusion_zone(body, game)  # type: ignore[arg-type]
    assert result.name == "Zone"
    assert len(game.exclusion_zones[Player.BLUE]) == 1  # type: ignore[attr-defined]


def test_list_exclusion_zones(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    game = _game()
    create_exclusion_zone(
        NewExclusionZoneJs(name="Zone", side="Blue", coordinates=_triangle()), game  # type: ignore[arg-type]
    )
    listed = list_exclusion_zones(game)  # type: ignore[arg-type]
    assert len(listed) == 1
    assert listed[0].name == "Zone"


def test_delete_exclusion_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    game = _game()
    created = create_exclusion_zone(
        NewExclusionZoneJs(name="Zone", side="Blue", coordinates=_triangle()), game  # type: ignore[arg-type]
    )
    delete_exclusion_zone(created.id, game)  # type: ignore[arg-type]
    assert list_exclusion_zones(game) == []  # type: ignore[arg-type]


def test_delete_missing_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        delete_exclusion_zone(uuid4(), _game())  # type: ignore[arg-type]
    assert exc.value.status_code == 404


def test_replan_clears_and_replans_both_coalitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    _patch_from_latlng(monkeypatch)

    from unittest.mock import MagicMock

    from qt_ui.windows.GameUpdateSignal import GameUpdateSignal

    blue = MagicMock()
    blue.ato.clear = MagicMock()
    blue.plan_missions = MagicMock()
    red = MagicMock()
    red.ato.clear = MagicMock()
    red.plan_missions = MagicMock()

    game = SimpleNamespace(
        exclusion_zones={Player.BLUE: [], Player.RED: [], Player.NEUTRAL: []},
        theater=SimpleNamespace(terrain=None),
        conditions=SimpleNamespace(start_time="2020-01-01T00:00:00"),
        coalitions=[blue, red],
    )

    signal = MagicMock()
    monkeypatch.setattr(GameUpdateSignal, "get_instance", lambda: signal)

    from game.server import EventStream

    captured: list[GameUpdateEvents] = []
    monkeypatch.setattr(EventStream, "put_nowait", lambda e: captured.append(e))

    replan_after_exclusion_zone_change(game)  # type: ignore[arg-type]

    blue.ato.clear.assert_called_once()
    red.ato.clear.assert_called_once()
    blue.plan_missions.assert_called_once_with("2020-01-01T00:00:00")
    red.plan_missions.assert_called_once_with("2020-01-01T00:00:00")
    signal.atoChanged.assert_called_once()

    # The React client must be told to refetch the (now replanned) game state so
    # the map shows the new flight plans.
    assert any(e.planning_updated for e in captured)
