from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from game.ato.flighttype import FlightType
from game.ato.traveltime import TotEstimator
from game.commander.missionplans import offensive_pacing_times
from game.theater import MissionTarget, NavalControlPoint

if TYPE_CHECKING:
    from game.coalition import Coalition
    from game.ato import Package


class MissionScheduler:
    def __init__(self, coalition: Coalition, desired_mission_length: timedelta) -> None:
        self.coalition = coalition
        self.desired_mission_length = desired_mission_length

    def schedule_missions(self, now: datetime) -> None:
        """Identifies and plans mission for the turn."""
        settings = self.coalition.game.settings
        if self.coalition.player.is_blue:
            interval = settings.ownfor_offensive_interval_min
            jitter = settings.ownfor_offensive_jitter_min
        else:
            interval = settings.opfor_offensive_interval_min
            jitter = settings.opfor_offensive_jitter_min

        dca_types = {
            FlightType.BARCAP,
            FlightType.TARCAP,
        }

        previous_cap_end_time: dict[MissionTarget, datetime] = defaultdict(now.replace)
        stagger_packages = [
            p
            for p in self.coalition.ato.packages
            if p.primary_task not in dca_types
            and p.primary_task is not FlightType.AEWC
            and p.primary_task is not FlightType.RECOVERY
            and not p.auto_asap
            and not p.on_station_at_spawn
        ]

        previous_aewc_end_time: dict[MissionTarget, datetime] = defaultdict(now.replace)

        max_simultaneous_recovery_tankers = 2  # TODO: make configurable
        carrier_etas: dict[MissionTarget, list[datetime]] = defaultdict(list)
        max_carrier_simultaneous_barcaps = 2  # TODO: make configurable
        carrier_barcaps: dict[MissionTarget, int] = defaultdict(int)

        max_offset = self.desired_mission_length.total_seconds()
        # Generate pacing offsets: first package at mission start (offset 0),
        # subsequent packages spaced by interval + jitter.
        # Stop once the offset would exceed the desired mission duration
        # window, since later packages cannot take off within the allowed time.
        raw_times = offensive_pacing_times(len(stagger_packages), interval, jitter)
        # Shift so first package has offset 0 (mission start), preserving
        # interval spacing between subsequent packages.
        if raw_times:
            first_offset = raw_times[0].total_seconds()
            adjusted = [
                timedelta(seconds=t.total_seconds() - first_offset) for t in raw_times
            ]
            # Clip negatives to 0 (can happen with jitter)
            adjusted = [timedelta(seconds=max(0, t.total_seconds())) for t in adjusted]
        else:
            adjusted = []
        # Apply window gating: trim trailing offsets that exceed the window,
        # then pad front with zeros so remaining packages start at offset 0.
        while adjusted and adjusted[-1].total_seconds() > max_offset:
            adjusted.pop()
        while len(adjusted) < len(stagger_packages):
            adjusted.insert(0, timedelta(0))
        start_times = iter(adjusted)
        for package in self.coalition.ato.packages:
            if package.primary_task is FlightType.RECOVERY:
                continue
            tot = TotEstimator(package).earliest_tot(now)
            if package.primary_task in dca_types:
                previous_end_time = previous_cap_end_time[package.target]
                if tot > previous_end_time:
                    # Can't get there exactly on time, so get there ASAP. This
                    # will typically only happen for the first CAP at each
                    # target.
                    package.time_over_target = tot
                else:
                    package.time_over_target = previous_end_time

                departure_time = self._get_departure_time(package)
                if departure_time is None:
                    continue
                is_naval_cp = isinstance(package.target, NavalControlPoint)
                count = carrier_barcaps[package.target]
                if count >= max_carrier_simultaneous_barcaps - 1 and is_naval_cp:
                    previous_cap_end_time[package.target] = departure_time
                    carrier_barcaps[package.target] = 0
                elif is_naval_cp:
                    carrier_barcaps[package.target] += 1
                elif not is_naval_cp:
                    previous_cap_end_time[package.target] = departure_time
            elif package.auto_asap or package.on_station_at_spawn:
                package.set_tot_asap(now)
                if package.on_station_at_spawn:
                    # Backstop: ensure flights spawn airborne even if the
                    # package was built without the dialog (standing
                    # generator, clones, old saves).
                    package.set_on_station_at_spawn(True)
            elif package.primary_task is FlightType.AEWC:
                last = previous_aewc_end_time[package.target]
                package.time_over_target = tot if tot > last else last
                departure_time = self._get_departure_time(package)
                if departure_time is None:
                    continue
                previous_aewc_end_time[package.target] = departure_time
            else:
                # But other packages should be spread out a bit. Note that take
                # times are delayed, but all aircraft will become active at
                # mission start. This makes it more worthwhile to attack enemy
                # airfields to hit grounded aircraft, since they're more likely
                # to be present. Runway and air started aircraft will be
                # delayed until their takeoff time by AirConflictGenerator.
                package.time_over_target = next(start_times) + tot
            for f in package.flights:
                if f.departure.is_fleet and not f.is_helo:
                    carrier_etas[f.departure].append(
                        f.flight_plan.landing_time - timedelta(minutes=10)
                    )

        # division by 2 is meant to provide some leeway to avoid filtering out too many ETAs
        duration = self.coalition.game.settings.desired_tanker_on_station_time / 2

        for cp in carrier_etas:
            filtered: list[datetime] = []
            for eta in sorted(carrier_etas[cp]):
                count = len([t for t in filtered if eta < t + duration])
                if count < max_simultaneous_recovery_tankers:
                    filtered.append(eta)
            carrier_etas[cp] = filtered
        for package in [
            p
            for p in self.coalition.ato.packages
            if p.primary_task is FlightType.RECOVERY
        ]:
            if package.on_station_at_spawn:
                # On-station recovery must actually be on station at spawn:
                # ASAP the TOT like the main loop above does for other
                # on-station packages (RECOVERY skips that loop). Otherwise
                # the TOT stays at the plan-time value and the tanker shows
                # up half an hour late despite the checked boxes.
                # See issue #5.
                package.set_tot_asap(now)
                package.set_on_station_at_spawn(True)
            elif carrier_etas[package.target]:
                package.time_over_target = carrier_etas[package.target].pop(0)

    @staticmethod
    def _get_departure_time(package: Package) -> datetime | None:
        departure_time = package.mission_departure_time
        # Should be impossible for CAP/AEWC
        if departure_time is None:
            logging.error(f"Could not determine mission end time for {package}")
        return departure_time
