"""Scheduler handling of on-station recovery packages (issue #5).

An autoplanned recovery package shows ASAP + on-station checked, but its TOT
stayed at the plan-time value (often 30+ minutes out) because the scheduler's
main loop skips RECOVERY and the recovery loop only assigned carrier-ETA
TOTs. Unchecking/rechecking ASAP in the dialog masked it by re-ASAPing.
The scheduler must ASAP on-station recovery TOTs itself.
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

from game.ato.flighttype import FlightType
from game.ato.package import Package
from game.commander.missionscheduler import MissionScheduler


def _scheduler_with(packages: list[Package]) -> MissionScheduler:
    coalition = MagicMock()
    coalition.player.is_blue = True
    coalition.ato.packages = packages
    settings = coalition.game.settings
    settings.ownfor_offensive_interval_min = 15
    settings.ownfor_offensive_jitter_min = 5
    settings.desired_tanker_on_station_time = timedelta(minutes=30)
    scheduler: MissionScheduler = object.__new__(MissionScheduler)
    scheduler.coalition = coalition
    scheduler.desired_mission_length = timedelta(hours=1)
    return scheduler


def _recovery_package(now: datetime, on_station: bool) -> Package:
    package = Package(MagicMock(), MagicMock())
    flight = MagicMock()
    flight.flight_type = FlightType.RECOVERY
    flight.is_helo = False
    flight.flight_plan.minimum_duration_from_start_to_tot.return_value = timedelta(
        seconds=30
    )
    package.flights.append(flight)
    assert package.primary_task is FlightType.RECOVERY
    # Stale plan-time TOT, as seen in the ATO after turn generation.
    package.time_over_target = now + timedelta(minutes=38)
    if on_station:
        package.set_on_station_at_spawn(True)
    return package


def test_on_station_recovery_gets_asap_tot() -> None:
    now = datetime(2026, 9, 13, 12, 0, 0)
    package = _recovery_package(now, on_station=True)
    _scheduler_with([package]).schedule_missions(now)
    assert package.time_over_target == now + timedelta(seconds=30)


def test_unflagged_recovery_keeps_planned_tot_without_etas() -> None:
    """Strike-support recovery without the flag must not be re-ASAPed: with
    no carrier ETAs there is nothing to schedule it against, so the TOT is
    left for the carrier-ETA assignment (or a later turn)."""
    now = datetime(2026, 9, 13, 12, 0, 0)
    package = _recovery_package(now, on_station=False)
    _scheduler_with([package]).schedule_missions(now)
    assert package.time_over_target == now + timedelta(minutes=38)
