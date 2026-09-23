"""Repro baseline for issue #5: recovery tankers spawn past their station.

Desired behavior (currently failing):
* A flight navigating toward a RECOVERY_TANKER waypoint must enter the
  RaceTrack state on arrival, so fast-forward holds it on station instead of
  blowing through the (zero-length) station leg and RTBing with no mission.
* Late activation must never use a 0-second TimeAfter trigger: DCS never
  spawns groups gated on TimeAfter(0). Minimum is 1 second.

The zero-length-leg test documents the blow-through mechanism; it passes
before and after the fix.
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from dcs import Point
from dcs.terrain import Caucasus

import pytest
from game.ato.flightplans.shiprecoverytanker import (
    RecoveryTankerFlightPlan,
    recovery_task_altitude,
)
from game.missiongenerator.aircraft.flightgroupspawner import FlightGroupSpawner
from game.weather.clouds import Clouds

from game.ato.flightstate.navigating import Navigating
from game.ato.flightstate.racetrack import RaceTrack
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.missiongenerator.aircraft.waypoints.waypointgenerator import (
    WaypointGenerator,
)
from game.utils import feet, kias, knots, meters

TERRAIN = Caucasus()


def _waypoint(
    name: str, waypoint_type: FlightWaypointType, x: float, y: float
) -> FlightWaypoint:
    return FlightWaypoint(name, waypoint_type, Point(x, y, TERRAIN))


def _navigating_to(station_type: FlightWaypointType, leg_time: timedelta) -> Navigating:
    plan = MagicMock()
    plan.travel_time_between_waypoints.return_value = leg_time
    plan.engagement_distance.meters = 0
    plan.waypoints = [
        _waypoint("TAKEOFF", FlightWaypointType.TAKEOFF, 0, 0),
        _waypoint("STATION", station_type, 10000, 0),
        _waypoint("NEXT", FlightWaypointType.NAV, 20000, 0),
    ]
    flight = MagicMock()
    flight.flight_plan = plan
    return Navigating(flight, MagicMock(), waypoint_index=0)


def test_patrol_track_enters_racetrack_state() -> None:
    """Control: CAP-style racetracks already enter the RaceTrack state."""
    state = _navigating_to(FlightWaypointType.PATROL_TRACK, timedelta(minutes=5))
    assert isinstance(state.next_waypoint_state(), RaceTrack)


def test_recovery_station_enters_racetrack_state() -> None:
    """Recovery stations must hold like racetracks, not navigate through."""
    state = _navigating_to(FlightWaypointType.RECOVERY_TANKER, timedelta(minutes=5))
    assert isinstance(state.next_waypoint_state(), RaceTrack)


def test_zero_length_station_leg_advances_immediately() -> None:
    """Mechanism doc: the recovery plan co-locates patrol start/end, so a
    plain Navigating state crosses the station leg in a single tick and the
    flight leaves the station behind before mission start."""
    state = _navigating_to(FlightWaypointType.RECOVERY_TANKER, timedelta(seconds=0))
    assert state.progress() == 1.0


def _activation_generator() -> WaypointGenerator:
    # Bypass __init__ (it needs a full flight/mission).
    gen: WaypointGenerator = object.__new__(WaypointGenerator)
    gen.group = MagicMock()  # type: ignore[attr-defined]
    gen.group.id = 1
    gen.mission = MagicMock()  # type: ignore[attr-defined]
    gen.mission.triggerrules.triggers = []
    gen.flight = MagicMock()  # type: ignore[attr-defined]
    gen.flight.departure.dcs_airport = None
    return gen


def _activation_delay_seconds(gen: WaypointGenerator) -> int:
    trigger = gen.mission.triggerrules.triggers[0]
    return int(trigger.rules[0].seconds)


def test_late_activation_has_minimum_one_second_delay() -> None:
    """A package whose TOT lands exactly on mission start (e.g. via the ASAP
    checkbox) yields a zero delay; DCS never spawns TimeAfter(0) groups."""
    gen = _activation_generator()
    gen.set_activation_time(timedelta(seconds=0))
    assert _activation_delay_seconds(gen) >= 1


def test_late_activation_preserves_nonzero_delay() -> None:
    gen = _activation_generator()
    gen.set_activation_time(timedelta(seconds=30))
    assert _activation_delay_seconds(gen) == 30


def test_250_ktas_is_228_kias_at_6000_ft() -> None:
    """The old recovery task speed flew 250 KTAS, which is only ~228 KIAS on
    station. DCS task speeds are TAS, so the pattern must be planned faster."""
    assert knots(250).ias(feet(6000)) == pytest.approx(228.6, abs=0.1)


def test_ias_is_identity_at_sea_level() -> None:
    assert knots(250).ias(feet(0)) == pytest.approx(250.0, abs=0.01)


def test_from_kias_round_trips() -> None:
    tas = kias(250, feet(6000))
    assert tas.knots == pytest.approx(273.4, abs=0.1)
    assert tas.ias(feet(6000)) == pytest.approx(250.0, abs=0.01)


def _clouds(base: int) -> Clouds:
    from dcs.weather import Weather as PydcsWeather

    return Clouds(
        base=base,
        density=0,
        thickness=500,
        precipitation=PydcsWeather.Preceptions.None_,
    )


def test_recovery_altitude_defaults_to_6000_ft() -> None:
    assert recovery_task_altitude(None).feet == pytest.approx(6000)


def test_recovery_altitude_avoids_cloud_layer() -> None:
    altitude = recovery_task_altitude(_clouds(int(feet(6000).meters)))
    assert altitude.feet == pytest.approx(5000, abs=5)


def test_recovery_altitude_ignores_distant_clouds() -> None:
    # Layers far from station altitude leave it alone (behavior moved
    # unchanged from the task configuration).
    altitude = recovery_task_altitude(_clouds(int(feet(2500).meters)))
    assert altitude.feet == pytest.approx(6000, abs=5)


def _recovery_spawner(clouds: Clouds | None) -> FlightGroupSpawner:
    from game.ato.flightstate import InFlight

    flight = MagicMock()
    flight.flight_plan = MagicMock(spec=RecoveryTankerFlightPlan)
    flight.coalition.game.conditions.weather.clouds = clouds
    flight.callsign = None
    flight.count = 1
    flight.is_helo = False
    flight.unit_type.helicopter = False
    flight.unit_type.max_speed = knots(800)
    flight.unit_type.dcs_unit_type = MagicMock()
    flight.squadron.location.id = "cvn-59"
    state = MagicMock(spec=InFlight)
    state.estimate_speed.return_value = knots(400)
    state.estimate_position.return_value = Point(0, 0, TERRAIN)
    state.estimate_altitude.return_value = (meters(200), "RADIO")
    flight.state = state
    mission_data = MagicMock()
    mission_data.cp_stack = {}
    spawner: FlightGroupSpawner = object.__new__(FlightGroupSpawner)
    spawner.flight = flight
    spawner.country = MagicMock()
    spawner.mission = MagicMock()
    spawner.mission_data = mission_data
    spawner.helipads = {}
    spawner.ground_spawns_roadbase = {}
    spawner.ground_spawns_large = {}
    spawner.ground_spawns = {}
    return spawner


def test_mid_mission_recovery_spawns_at_task_altitude() -> None:
    spawner = _recovery_spawner(clouds=None)
    waypoint = MagicMock()
    spawner.mission.flight_group.return_value.points = [waypoint]
    with patch("game.missiongenerator.aircraft.flightgroupspawner.namegen") as namegen:
        namegen.next_aircraft_name.return_value = "recovery"
        spawner.generate_mid_mission()
    _, kwargs = spawner.mission.flight_group.call_args
    assert kwargs["altitude"] == pytest.approx(feet(6000).meters)
    assert waypoint.alt_type == "BARO"


def test_departure_recovery_spawns_at_task_altitude() -> None:
    spawner = _recovery_spawner(clouds=None)
    waypoint = MagicMock()
    spawner.mission.flight_group.return_value.points = [waypoint]
    origin = MagicMock()
    origin.position = Point(0, 0, TERRAIN)
    origin.id = "cvn-59"
    with patch("game.missiongenerator.aircraft.flightgroupspawner.namegen") as namegen:
        namegen.next_aircraft_name.return_value = "recovery"
        spawner._generate_over_departure("recovery", origin)
    _, kwargs = spawner.mission.flight_group.call_args
    assert kwargs["altitude"] == pytest.approx(feet(6000).meters)
    assert waypoint.alt_type == "BARO"
