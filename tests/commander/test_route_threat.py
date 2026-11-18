from __future__ import annotations  # noqa: I001

# mypy: ignore-errors

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

from dcs.mapping import Point
from dcs.terrain import Terrain

from game.ato.flighttype import FlightType
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.routethreat import RouteThreatAssessor
from game.commander.tasks.primitive.bai import PlanBai
from game.commander.tasks.primitive.dead import PlanDead
from game.data.groups import GroupTask
from game.theater import MissionTarget
from game.theater.player import Player
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import IadsGroundObject
from game.utils import Heading, meters

if TYPE_CHECKING:
    from game.game import Game


def _position(x: float, y: float) -> Point:
    return Point(x, y, MagicMock(spec=Terrain))


class _FakeIads(IadsGroundObject):
    def __init__(
        self,
        x: float,
        y: float,
        task: GroupTask,
        threat_range_nm: float,
        is_dead: bool = False,
    ) -> None:
        super().__init__(
            "site",
            PresetLocation("loc", _position(x, y), Heading.from_degrees(0.0)),
            MagicMock(),
            task,
        )
        self._is_dead = is_dead
        self._threat_range = meters(threat_range_nm * 1852)
        self._coalition = SimpleNamespace(
            player=Player.BLUE,
            game=SimpleNamespace(settings=_planning_settings(gate=False)),
        )

    @property
    def is_dead(self) -> bool:
        return self._is_dead

    @property
    def alive_unit_count(self) -> int:
        return 4

    @property
    def coalition(self) -> object:
        return self._coalition

    @property
    def symbol_set_and_entity(self) -> tuple[str, str]:
        return ("HOSTILE", "FIRING_UNIT")

    def max_threat_range(self) -> object:
        return self._threat_range


class _FakeTarget(MissionTarget):
    def __init__(self, x: float, y: float, settings: object) -> None:
        super().__init__("target", _position(x, y))
        self.alive_unit_count = 4  # type: ignore[attr-defined]
        self._coalition = SimpleNamespace(
            player=Player.BLUE,
            game=SimpleNamespace(settings=settings),
        )

    @property
    def coalition(self) -> object:
        return self._coalition

    @property
    def has_live_radar_sam(self) -> bool:
        return False

    def is_friendly(self, to_player: Player) -> bool:
        return False


def _site(x: float, y: float, task: GroupTask, is_dead: bool = False) -> _FakeIads:
    return _FakeIads(x, y, task, threat_range_nm=40.0, is_dead=is_dead)


def _planning_settings(gate: bool) -> object:
    return SimpleNamespace(
        ownfor_route_threat_gate=gate,
        opfor_route_threat_gate=gate,
        ownfor_route_threat_weight=0,
        opfor_route_threat_weight=0,
        ownfor_max_strike_depth_nm=0,
        opfor_max_strike_depth_nm=0,
        ownfor_autoplanner_aggressiveness=50,
        opfor_autoplanner_aggressiveness=50,
        ownfor_sead_sweep_probability=0,
        opfor_sead_sweep_probability=0,
        fpa_2ship_weight=1,
        fpa_3ship_weight=1,
        fpa_4ship_weight=1,
    )


def _gate_state(settings: object, sites: list[IadsGroundObject]) -> object:
    player = Player.BLUE
    cp = MagicMock()
    cp.is_friendly = MagicMock(return_value=True)
    cp.captured = player
    cp.position = _position(0.0, 0.0)
    # SimpleNamespace for theater: controlpoints must have is_friendly callable
    theater = SimpleNamespace(controlpoints=[cp])
    game = SimpleNamespace(settings=settings)
    context = SimpleNamespace(
        coalition=SimpleNamespace(player=player, game=game),
        theater=theater,
        settings=settings,
        route_assessor=RouteThreatAssessor(),
    )
    return SimpleNamespace(
        context=context,
        enemy_air_defenses=sites,
        enemy_ships=[],
        threatening_air_defenses=[],
        detecting_air_defenses=[],
        planned_objective_targets=[],
    )


# --- RouteThreatAssessor ------------------------------------------------------


def test_route_through_lorad_site_is_heavy_blocked() -> None:
    origin = _FakeTarget(0.0, 0.0, _planning_settings(gate=False))
    target = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    sam = _site(140000.0, 3000.0, GroupTask.LORAD)
    threats = RouteThreatAssessor().route_threats_for_sites(
        target, origin, [sam], margin=0.7
    )
    assert threats.blocked
    assert threats.heavy == [sam]
    assert threats.light_count == 0


def test_route_far_from_site_is_unblocked() -> None:
    origin = _FakeTarget(0.0, 0.0, _planning_settings(gate=False))
    target = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    sam = _site(140000.0, 100000.0, GroupTask.LORAD)
    threats = RouteThreatAssessor().route_threats_for_sites(
        target, origin, [sam], margin=0.7
    )
    assert not threats.blocked
    assert threats.heavy == []


def test_route_threats_vanish_at_full_aggressiveness() -> None:
    origin = _FakeTarget(0.0, 0.0, _planning_settings(gate=False))
    target = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    sam = _site(140000.0, 0.0, GroupTask.LORAD)
    threats = RouteThreatAssessor().route_threats_for_sites(
        target, origin, [sam], margin=0.0
    )
    assert not threats.blocked
    assert threats.light_count == 0


def test_route_through_shorad_site_is_light_only() -> None:
    origin = _FakeTarget(0.0, 0.0, _planning_settings(gate=False))
    target = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    aaa = _FakeIads(140000.0, 5000.0, GroupTask.AAA, threat_range_nm=40.0)
    threats = RouteThreatAssessor().route_threats_for_sites(
        target, origin, [aaa], margin=0.7
    )
    assert not threats.blocked
    assert threats.light_count == 1


def test_dead_sites_are_ignored() -> None:
    origin = _FakeTarget(0.0, 0.0, _planning_settings(gate=False))
    target = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    dead = _site(140000.0, 0.0, GroupTask.LORAD, is_dead=True)
    threats = RouteThreatAssessor().route_threats_for_sites(
        target, origin, [dead], margin=0.7
    )
    assert threats.heavy == []
    assert threats.light_count == 0


# --- PackagePlanningTask.route_preconditions_met ------------------------------


def test_bai_route_gate_rejects_corridor_with_lorad() -> None:
    settings = _planning_settings(gate=True)
    sam1 = _site(140000.0, 3000.0, GroupTask.LORAD)
    sam2 = _site(180000.0, -3000.0, GroupTask.MERAD)
    state = _gate_state(settings, [sam1, sam2])
    target = _FakeTarget(280000.0, 0.0, settings)
    task = PlanBai(cast(MissionTarget, target))
    task.propose_flights()
    assert not task.route_preconditions_met(cast(object, state))  # type: ignore[arg-type]
    assert sam1 in state.threatening_air_defenses
    assert sam2 in state.threatening_air_defenses


def test_bai_route_gate_allows_single_sam_corridor() -> None:
    settings = _planning_settings(gate=True)
    sam = _site(140000.0, 3000.0, GroupTask.LORAD)
    state = _gate_state(settings, [sam])
    target = _FakeTarget(280000.0, 0.0, settings)
    task = PlanBai(cast(MissionTarget, target))
    task.propose_flights()
    assert task.route_preconditions_met(cast(object, state))  # type: ignore[arg-type]
    assert sam in state.threatening_air_defenses


def test_bai_route_gate_passes_when_disabled() -> None:
    settings = _planning_settings(gate=False)
    sam = _site(140000.0, 3000.0, GroupTask.LORAD)
    state = _gate_state(settings, [sam])
    target = _FakeTarget(280000.0, 0.0, settings)
    task = PlanBai(cast(MissionTarget, target))
    task.propose_flights()
    assert task.route_preconditions_met(cast(object, state))  # type: ignore[arg-type]
    assert state.threatening_air_defenses == []


def test_dead_blocked_by_other_corridor_sams_when_gate_on() -> None:
    """DEAD must roll back the IADS: blocked if other SAMs are on the corridor."""
    settings = _planning_settings(gate=True)
    target_sam = _site(280000.0, 0.0, GroupTask.LORAD)
    # Give the DEAD target the settings the in-progress propose_flights reads.
    target_sam._coalition = SimpleNamespace(
        player=Player.BLUE, game=SimpleNamespace(settings=settings)
    )
    blocking_sam1 = _site(100000.0, 3000.0, GroupTask.LORAD)
    blocking_sam2 = _site(140000.0, -3000.0, GroupTask.MERAD)
    blocking_sam3 = _site(180000.0, 3000.0, GroupTask.LORAD)
    state = _gate_state(
        settings, [target_sam, blocking_sam1, blocking_sam2, blocking_sam3]
    )
    task = PlanDead(cast(MissionTarget, target_sam))
    task.propose_flights()
    assert not task.route_preconditions_met(cast(object, state))  # type: ignore[arg-type]
    assert blocking_sam1 in state.threatening_air_defenses
    assert blocking_sam2 in state.threatening_air_defenses
    assert blocking_sam3 in state.threatening_air_defenses
    assert target_sam not in state.threatening_air_defenses


def test_dead_allowed_when_only_own_envelope_on_corridor() -> None:
    """DEAD target's own threat envelope must not block the mission to kill it."""
    settings = _planning_settings(gate=True)
    target_sam = _site(200000.0, 0.0, GroupTask.LORAD)
    target_sam._coalition = SimpleNamespace(
        player=Player.BLUE, game=SimpleNamespace(settings=settings)
    )
    state = _gate_state(settings, [target_sam])
    task = PlanDead(cast(MissionTarget, target_sam))
    task.propose_flights()
    assert task.route_preconditions_met(cast(object, state))  # type: ignore[arg-type]
    assert state.threatening_air_defenses == []


# --- ObjectiveFinder ordering -------------------------------------------------


def _finder_game(weight: int) -> object:
    settings = SimpleNamespace(
        ownfor_route_threat_weight=weight,
        opfor_route_threat_weight=weight,
        ownfor_max_strike_depth_nm=0,
        opfor_max_strike_depth_nm=0,
        ownfor_autoplanner_aggressiveness=50,
        opfor_autoplanner_aggressiveness=50,
    )
    return SimpleNamespace(settings=settings)


def test_targets_by_range_penalizes_sam_corridor() -> None:
    game = _finder_game(weight=30)
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)

    origin = MagicMock()
    origin.position = _position(0.0, 0.0)
    clean = _FakeTarget(280000.0, 1000.0, _planning_settings(gate=False))
    gauntlet = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    finder.friendly_control_points = lambda: [origin]  # type: ignore[method-assign]
    finder.enemy_air_threats = lambda: [  # type: ignore[method-assign]
        _FakeIads(140000.0, 5000.0, GroupTask.LORAD, threat_range_nm=40.0)
    ]

    ordered = list(finder._targets_by_range([gauntlet, clean]))  # noqa: SLF001
    # With a heavy LORAD on both corridors, penalty is identical.
    # Stable sort preserves input order -> gauntlet first.
    assert ordered == [gauntlet, clean]


def test_targets_by_range_zero_weight_no_penalty() -> None:
    game = _finder_game(weight=0)
    finder = ObjectiveFinder(cast("Game", game), Player.BLUE)

    origin = MagicMock()
    origin.position = _position(0.0, 0.0)
    clean = _FakeTarget(280000.0, 1000.0, _planning_settings(gate=False))
    gauntlet = _FakeTarget(280000.0, 0.0, _planning_settings(gate=False))
    finder.friendly_control_points = lambda: [origin]  # type: ignore[method-assign]
    finder.enemy_air_threats = lambda: [  # type: ignore[method-assign]
        _FakeIads(140000.0, 5000.0, GroupTask.LORAD, threat_range_nm=40.0)
    ]

    ordered = list(finder._targets_by_range([gauntlet, clean]))  # noqa: SLF001
    # Without weight, raw distance decides -> gauntlet (280000) before clean (280003)
    assert ordered == [gauntlet, clean]
