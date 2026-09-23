"""Helpers for manual mission planning and standing tasking.

Provides:
- Standing flight generation (AEWC, tanker, recovery) at turn start.
- BARCAP rotation generator for follow-on rounds.
- Offensive target queue generator with per-side configurable pacing.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from game.ato.flighttype import FlightType
from game.ato.flightplans.invalidobjectivelocation import InvalidObjectiveLocation
from game.ato.package import Package
from game.commander.missionproposals import ProposedFlight, ProposedMission
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.packagefulfiller import PackageFulfiller
from game.profiling import MultiEventTracer

if TYPE_CHECKING:
    from game import Game
    from game.coalition import Coalition
    from game.ato import Flight
    from game.db import Database
    from game.settings import Settings
    from game.squadrons.squadron import Squadron
    from game.theater import ControlPoint, MissionTarget
    from game.theater.offensivequeue import OffensiveQueueEntry
    from game.theater.player import Player

logger = logging.getLogger(__name__)

#: Drogue/basket tanker preference order for carrier support. Variant IDs must
#: match the ``variants`` keys in resources/units/aircraft/*.yaml. Entries that
#: do not resolve (airframe absent) are skipped.
PREFERRED_CARRIER_TANKER_VARIANT_IDS = (
    "KC-135 Stratotanker MPRS",
    "KC-130J",
    "KC-130",
)

#: Boom-only tanker variant IDs. These are never used for carrier tanker
#: support: carrier aircraft refuel by probe-and-drogue, so a boom tanker on
#: station is a waste of resources. Everything else that is REFUELING-capable
#: (S-3B Tanker, A-6E buddy store, F/A-18E/F buddy tankers, KC-10 Drogue,
#: IL-78M, ...) remains eligible as fallback.
BOOM_ONLY_TANKER_VARIANT_IDS = frozenset(
    {
        "KC-135 Stratotanker",
        "KC-10 Extender (Boom)",
    }
)

#: Package tasks that occupy strike-timing slots. One-click attack packages
#: take the next free slot after these.
OFFENSIVE_PACKAGE_TASKS = frozenset(
    {
        FlightType.STRIKE,
        FlightType.DEAD,
        FlightType.ANTISHIP,
        FlightType.ARMED_RECON,
        FlightType.BAI,
        FlightType.OCA_AIRCRAFT,
        FlightType.OCA_RUNWAY,
    }
)


def _log_standing_skip(squadron: Squadron, task: FlightType) -> None:
    """Log the gate breakdown when a flagged squadron yields no package."""
    logger.warning(
        "Standing %s skipped for %s: auto_assignable=%s pilots=%d%s "
        "untasked=%d effective=%d reserve=%d gate=%s",
        task.value,
        squadron.name,
        squadron.can_auto_assign(task),
        squadron.number_of_available_pilots,
        "" if squadron.pilot_limits_enabled else " (limits off)",
        squadron.untasked_aircraft,
        squadron.effective_untasked_aircraft,
        squadron.player_reserve,
        squadron.can_auto_assign_mission(squadron.location, task, 1, False, True),
    )


def _plan_carrier_tanker_package(
    fulfiller: PackageFulfiller, carrier: MissionTarget, now: datetime
) -> Package | None:
    """Plan a single drogue tanker package anchored near the carrier.

    Tries the preferred drogue types in order (KC135MPRS, KC130J, KC130),
    then falls back to any other REFUELING-capable airframe except boom-only
    tankers (KC-135, KC-10 Boom), which cannot service carrier aircraft and
    are never selected here. Returns None when no drogue/buddy tanker is
    available.
    """
    from game.dcs.aircrafttype import AircraftType

    tried_variant_ids: set[str] = set()
    for variant_id in PREFERRED_CARRIER_TANKER_VARIANT_IDS:
        try:
            aircraft = AircraftType.named(variant_id)
        except KeyError:
            continue
        tried_variant_ids.add(aircraft.variant_id)
        package = fulfiller.plan_mission(
            ProposedMission(
                carrier,
                [ProposedFlight(FlightType.REFUELING, 1, preferred_type=aircraft)],
                asap=True,
            ),
            1,
            now,
            MultiEventTracer(),
        )
        if package is not None:
            return package

    candidates = fulfiller.coalition.air_wing.best_squadrons_for(
        carrier, FlightType.REFUELING, 1, False, True
    )
    for squadron in candidates:
        variant_id = squadron.aircraft.variant_id
        if variant_id in BOOM_ONLY_TANKER_VARIANT_IDS:
            continue
        if variant_id in tried_variant_ids:
            continue
        tried_variant_ids.add(variant_id)
        package = fulfiller.plan_mission(
            ProposedMission(
                carrier,
                [
                    ProposedFlight(
                        FlightType.REFUELING, 1, preferred_type=squadron.aircraft
                    )
                ],
                asap=True,
            ),
            1,
            now,
            MultiEventTracer(),
        )
        if package is not None:
            return package
    return None


def generate_standing_flights(coalition: Coalition, now: datetime) -> None:
    """Generate standing tasking packages for squadrons with always-provide flags.

    Called before the HTN planner so that standing packages appear in the ATO
    and consume aircraft before autoplanning begins. Packages are created with
    ``on_station_at_spawn=True`` so the scheduler sets their TOT to ASAP.

    Each flagged squadron generates exactly one package. The fulfiller picks
    the providing squadron itself; each planned package consumes aircraft, so
    consecutive packages naturally tend toward different squadrons. Escorts
    are omitted. Recovery is only generated for carrier‑based squadrons.
    Carrier tankers generate one drogue package per friendly carrier per
    flagged squadron.
    """
    fulfiller = PackageFulfiller(
        coalition,
        coalition.game.theater,
        coalition.game.db.flights,
        coalition.game.settings,
    )

    for squadron in coalition.air_wing.iter_squadrons():
        # --- AEWC ---
        if squadron.always_provide_aewc:
            proposed = ProposedMission(
                squadron.location,
                [ProposedFlight(FlightType.AEWC, 1)],
                asap=True,
            )
            package = fulfiller.plan_mission(
                proposed,
                1,
                now,
                MultiEventTracer(),
            )
            if package is not None:
                package.on_station_at_spawn = True
                coalition.ato.add_package(package)
                logger.info(
                    "Standing AEWC package planned (flag: %s, provider: %s)",
                    squadron.name,
                    package.flights[0].squadron.name if package.flights else "?",
                )
            else:
                _log_standing_skip(squadron, FlightType.AEWC)

        # --- Refueling ---
        if squadron.always_provide_tanker:
            proposed = ProposedMission(
                squadron.location,
                [ProposedFlight(FlightType.REFUELING, 1)],
                asap=True,
            )
            package = fulfiller.plan_mission(
                proposed,
                1,
                now,
                MultiEventTracer(),
            )
            if package is not None:
                package.on_station_at_spawn = True
                coalition.ato.add_package(package)
                logger.info(
                    "Standing tanker package planned (flag: %s, provider: %s)",
                    squadron.name,
                    package.flights[0].squadron.name if package.flights else "?",
                )
            else:
                _log_standing_skip(squadron, FlightType.REFUELING)

        # --- Recovery ---
        if squadron.always_provide_recovery:
            if squadron.location.is_carrier:
                proposed = ProposedMission(
                    squadron.location,
                    [ProposedFlight(FlightType.RECOVERY, 1)],
                    asap=True,
                )
                package = fulfiller.plan_mission(
                    proposed,
                    1,
                    now,
                    MultiEventTracer(),
                )
                if package is not None:
                    package.on_station_at_spawn = True
                    coalition.ato.add_package(package)
                    logger.info(
                        "Standing recovery package planned for %s (squadron %s)",
                        package.target.name,
                        squadron.name,
                    )
                else:
                    _log_standing_skip(squadron, FlightType.RECOVERY)
            else:
                logger.warning(
                    "Standing recovery skipped for %s: not a carrier base",
                    squadron.name,
                )

        # --- Carrier tanker (drogue/basket, anchored near each carrier) ---
        if squadron.always_provide_carrier_tanker:
            from game.commander.objectivefinder import ObjectiveFinder

            finder = ObjectiveFinder(coalition.game, coalition.player)
            carriers = list(finder.friendly_naval_control_points())
            if not carriers:
                logger.warning(
                    "Standing carrier tanker skipped for %s: no friendly carriers",
                    squadron.name,
                )
            for carrier in carriers:
                package = _plan_carrier_tanker_package(fulfiller, carrier, now)
                if package is not None:
                    package.on_station_at_spawn = True
                    coalition.ato.add_package(package)
                    logger.info(
                        "Standing carrier tanker planned for %s "
                        "(flag: %s, provider: %s)",
                        carrier.name,
                        squadron.name,
                        package.flights[0].squadron.name if package.flights else "?",
                    )
                else:
                    _log_standing_skip(squadron, FlightType.REFUELING)


def plan_barcap_package(
    coalition: Coalition,
    target: MissionTarget,
    now: datetime,
    flight_db: Database[Flight],
    settings: Settings,
) -> Package | None:
    """Plan a single 2-ship BARCAP package over the target.

    Fulfilled with ``ignore_range=True`` so the site is covered regardless
    of distance. The TOT is the earliest reachable TOT (the scheduler's
    first-CAP behavior); the scheduler re-chains same-target BARCAPs at the
    next schedule. Normal spawn types. Returns None (with a warning) when
    no fighters are available. The package is returned un-added to the ATO.
    """
    from game.ato.traveltime import TotEstimator

    fulfiller = PackageFulfiller(
        coalition,
        coalition.game.theater,
        flight_db,
        settings,
    )
    try:
        package = fulfiller.plan_mission(
            ProposedMission(target, [ProposedFlight(FlightType.BARCAP, 2)]),
            1,
            now,
            MultiEventTracer(),
            ignore_range=True,
        )
    except InvalidObjectiveLocation:
        logger.warning("BARCAP skipped: %s not valid for BARCAP", target.name)
        return None
    if package is None:
        logger.warning("BARCAP skipped: no fighters available for %s", target.name)
        return None
    package.time_over_target = TotEstimator(package).earliest_tot(now)
    return package


def generate_barcap_chain(
    coalition: Coalition,
    source_package: Package,
    now: datetime,
) -> list[Package]:
    """Clone a BARCAP/TARCAP package into a chain covering the mission window.

    Each clone takes over from the previous: clone #1's TOT = source's
    ``mission_departure_time``, clone #2's TOT = clone #1's departure, etc.
    Clones are generated while their *takeoff time* falls within the mission
    window — the window governs when flights may start, and packages may fly
    on past its end, so the last BARCAP comes off station after the window.

    All clones use ``on_station_at_spawn=False`` (normal spawn types).
    Returns the list of packages that were successfully created but *not*
    added to the ATO — the caller is responsible for adding them.
    The source package is left untouched.
    """
    from game.ato.traveltime import TotEstimator

    # Startup window, not a mission duration: flights may take off within it
    # and remain on station past its end.
    window_end = now + coalition.game.settings.desired_player_mission_duration
    packages: list[Package] = []
    current_tot = source_package.mission_departure_time
    if current_tot is None:
        # Fallback: estimate a TOT from now so the chain can start even when
        # the source has no flight plan yet. earliest_tot always returns a
        # datetime, so current_tot is non-None after this.
        current_tot = TotEstimator(source_package).earliest_tot(now)

    for _ in range(100):  # hard cap to prevent runaway
        try:
            clone = Package.clone_package(source_package)
        except ValueError:
            logger.warning(
                "BARCAP chain ended: no aircraft left for %s",
                source_package.target.name,
            )
            break
        clone.on_station_at_spawn = False
        clone.time_over_target = current_tot
        # Clones inherit the source's start types via Flight.clone_flight, so
        # an on-station source would leave follow-ons spawning in flight.
        # Reset to what PackageBuilder assigned at creation: the airfield's
        # required start type, else the configured default.
        default_start = coalition.game.settings.default_start_type
        for flight in clone.flights:
            required = flight.squadron.location.required_aircraft_start_type
            flight.start_type = required if required is not None else default_start

        # Gate on takeoff (start), not on departure (end). A clone whose
        # takeoff falls after the window end is discarded and ends the chain.
        # Takeoff is unavailable when the clone has no flight plan yet; fall
        # back to gating on TOT in that case.
        try:
            takeoffs = [f.flight_plan.takeoff_time() for f in clone.flights]
        except (ArithmeticError, AttributeError, TypeError, ValueError):
            takeoffs = []
        gate = min(takeoffs) if takeoffs else current_tot
        if gate > window_end:
            for flight in list(clone.flights):
                clone.remove_flight(flight)
            break
        packages.append(clone)

        # Advance to the next clone's departure time.
        departure = clone.mission_departure_time
        if departure is None:
            # No flight plan yet — stop; the scheduler will re-chain at next turn.
            break
        current_tot = departure

    return packages


def rotate_standing_flights(coalition: Coalition, now: datetime) -> None:
    """Replace expired standing flights with fresh ones from the same squadron.

    A standing flight is considered expired when its flight plan indicates it
    is returning to base or has landed. The replacement is a clone with a new
    TOT set to ASAP.
    """
    expired: list[Package] = []
    for package in coalition.ato.packages:
        if not package.on_station_at_spawn:
            continue
        for flight in package.flights:
            if not flight.state.alive:
                expired.append(package)
                break

    for package in expired:
        coalition.ato.remove_package(package)
        # Re-plan from the same squadron if it still has aircraft.
        if package.flights:
            squadron = package.flights[0].squadron
            task = package.primary_task
            if task is not None and squadron.effective_untasked_aircraft > 0:
                fulfiller = PackageFulfiller(
                    coalition,
                    coalition.game.theater,
                    coalition.game.db.flights,
                    coalition.game.settings,
                )
                proposed = ProposedMission(
                    package.target,
                    [ProposedFlight(task, 1)],
                    asap=True,
                )
                new_package = fulfiller.plan_mission(
                    proposed,
                    1,
                    now,
                    MultiEventTracer(),
                )
                if new_package is not None:
                    new_package.on_station_at_spawn = True
                    coalition.ato.add_package(new_package)


def generate_barcap_rotations(
    coalition: Coalition,
    now: datetime,
    mission_duration: timedelta,
) -> None:
    """Generate follow-on BARCAP packages as clones of existing BARCAPs.

    The first-round BARCAPs are planned by the HTN planner. This function
    creates additional rounds spaced across the mission window. Follow-on
    BARCAPs use their original ``start_type`` (typically COLD), not on-station.
    """
    from game.ato.traveltime import TotEstimator

    dca_types = {FlightType.BARCAP, FlightType.TARCAP}
    barcap_packages = [
        p
        for p in coalition.ato.packages
        if p.primary_task in dca_types and not p.on_station_at_spawn
    ]
    if not barcap_packages:
        return

    # Determine how many rounds based on mission duration and BARCAP duration.
    barcap_duration = coalition.game.settings.desired_barcap_mission_duration
    rounds = max(1, int(mission_duration / barcap_duration) - 1)

    for _ in range(rounds):
        for package in list(barcap_packages):
            clone = Package.clone_package(package)
            # Follow-on BARCAPs use normal spawn types, not on-station.
            clone.on_station_at_spawn = False
            # TOT will be set by the scheduler based on previous_cap_end_time.
            # Set it to the end of the previous round as a starting point.
            est = TotEstimator(clone).earliest_tot(now)
            clone.time_over_target = package.time_over_target + barcap_duration
            if clone.time_over_target < est:
                clone.time_over_target = est
            coalition.ato.add_package(clone)


def offensive_pacing_times(
    count: int,
    interval_min: int,
    jitter_min: int,
) -> list[timedelta]:
    """Compute TOT offsets for offensive packages using fixed interval + jitter.

    Returns a list of timedeltas suitable for use as ``package.time_over_target``
    offsets from mission start.  Package *i* (0-based) gets TOT
    ``(i+1) * interval ± jitter``.  First strike launches at T+interval.
    Jitter is capped at the interval length so swaps are possible but unlikely
    at conservative settings.
    """
    if count <= 0:
        return []
    interval_s = interval_min * 60
    jitter_s = min(jitter_min * 60, interval_s)
    times: list[timedelta] = []
    for i in range(count):
        t = (i + 1) * interval_s + random.randint(-jitter_s, jitter_s)
        times.append(timedelta(seconds=max(0, t)))
    return times


def next_offensive_slot(
    coalition: Coalition, now: datetime, settings: Settings
) -> datetime:
    """Next free strike-timing slot after the ATO's offensive packages.

    Counts packages in the coalition's ATO with an offensive primary task
    and returns ``now`` plus the last offset of that many slots plus one,
    using the side's interval/jitter pacing.
    """
    if coalition.player.is_blue:
        interval = settings.ownfor_offensive_interval_min
        jitter = settings.ownfor_offensive_jitter_min
    else:
        interval = settings.opfor_offensive_interval_min
        jitter = settings.opfor_offensive_jitter_min
    planned = sum(
        1
        for package in coalition.ato.packages
        if package.primary_task in OFFENSIVE_PACKAGE_TASKS
    )
    return now + offensive_pacing_times(planned + 1, interval, jitter)[-1]


def plan_offensive_package(
    coalition: Coalition,
    target: MissionTarget,
    task: FlightType,
    now: datetime,
    flight_db: Database[Flight],
    settings: Settings,
    tot: datetime | None = None,
    tarcap: bool = False,
) -> Package | None:
    """Plan a single offensive package against a resolved target.

    The package is a 2-ship primary plus the common escort set (SEAD escort
    + escort + SEAD sweep, pruned by threat), fulfilled with
    ``ignore_range=True``. When ``tot`` is None the next free interval slot
    after the offensive packages already in the ATO is used, so successive
    one-click packages stagger instead of stacking. Exclusion-zone
    violations and invalid objective locations log a warning and return
    None. The package is returned un-added to the ATO.
    """
    from shapely.geometry import Point as ShapelyPoint

    from game.commander.missionproposals import EscortType

    zones = coalition.game.exclusion_zones.get(coalition.player, [])
    position = getattr(target, "position", None)
    if position is not None and zones:
        point = ShapelyPoint(position.x, position.y)
        if any(zone.polygon.contains(point) for zone in zones):
            logger.warning(
                "Offensive package skipped: %s is in an exclusion zone",
                target.name,
            )
            return None

    if tot is None:
        tot = next_offensive_slot(coalition, now, settings)

    flights = [
        ProposedFlight(task, 2),
        ProposedFlight(FlightType.SEAD_ESCORT, 2, EscortType.Sead),
        ProposedFlight(FlightType.ESCORT, 2, EscortType.AirToAir),
        ProposedFlight(FlightType.SEAD_SWEEP, 2, EscortType.Sead),
    ]
    if tarcap:
        flights.append(ProposedFlight(FlightType.TARCAP, 2))
    fulfiller = PackageFulfiller(
        coalition,
        coalition.game.theater,
        flight_db,
        settings,
    )
    try:
        package = fulfiller.plan_mission(
            ProposedMission(target, flights, asap=False),
            1,
            now,
            MultiEventTracer(),
            ignore_range=True,
        )
    except InvalidObjectiveLocation:
        logger.warning(
            "Offensive package skipped: %s not valid for %s",
            target.name,
            task.value,
        )
        return None
    if package is None:
        logger.warning(
            "Offensive package skipped: no aircraft for %s (%s)",
            target.name,
            task.value,
        )
        return None
    package.time_over_target = tot
    return package


def generate_offensive_queue(
    coalition: Coalition,
    entries: list[OffensiveQueueEntry],
    now: datetime,
    flight_db: Database[Flight],
    settings: Settings,
) -> list[Package]:
    """Generate offensive strike packages from a chronological target queue.

    Each entry becomes one package: the primary flight (explicit type or AUTO
    inference), the common escort set (SEAD escort + escort + SEAD sweep,
    pruned by threat), and an optional TARCAP. Fulfillment uses
    ``ignore_range=True`` so distant queue targets still plan.

    Entries whose control point no longer exists, or which fall inside one of
    the side's exclusion zones, are skipped with a warning.

    The number of packages created is ``min(len(entries), capacity)`` where
    ``capacity`` is derived from the mission window and the per-side strike
    interval. TOTs are set directly at creation so mid-turn generation works
    without a scheduler run.

    Returns the list of created packages but *not* added to the ATO — the
    caller is responsible for adding them.
    """
    from shapely.geometry import Point as ShapelyPoint

    window = settings.desired_player_mission_duration

    if coalition.player.is_blue:
        interval = settings.ownfor_offensive_interval_min
        jitter = settings.ownfor_offensive_jitter_min
    else:
        interval = settings.opfor_offensive_interval_min
        jitter = settings.opfor_offensive_jitter_min

    # Resolve entries to live control points, dropping stale control points
    # and exclusion-zone violations.
    zones = coalition.game.exclusion_zones.get(coalition.player, [])
    resolved: list[tuple[ControlPoint, OffensiveQueueEntry]] = []
    for entry in entries:
        try:
            cp = coalition.game.theater.find_control_point_by_id(entry.control_point_id)
        except KeyError:
            logger.warning(
                "Offensive queue entry skipped: unknown control point %s",
                entry.control_point_id,
            )
            continue
        position = getattr(cp, "position", None)
        if position is not None and zones:
            point = ShapelyPoint(position.x, position.y)
            if any(zone.polygon.contains(point) for zone in zones):
                logger.warning(
                    "Offensive queue entry skipped: %s is in an exclusion zone",
                    cp.name,
                )
                continue
        resolved.append((cp, entry))

    capacity = max(0, int(window / timedelta(minutes=interval)))
    count = min(len(resolved), capacity)
    if count < len(resolved):
        logger.warning(
            "Offensive queue truncated: %d targets but only %d slots in %s window "
            "(interval=%d min)",
            len(resolved),
            capacity,
            window,
            interval,
        )

    offsets = offensive_pacing_times(count, interval, jitter)

    finder = ObjectiveFinder(coalition.game, coalition.player)

    packages: list[Package] = []
    for (cp, entry), offset in zip(resolved[:count], offsets):
        task = entry.task
        if task is None:
            task = _auto_task_for_cp(finder, cp)
        if task is None:
            logger.warning(
                "Offensive queue entry skipped: no strikable objectives at %s",
                cp.name,
            )
            continue
        target = _resolve_queue_target(finder, cp, task)
        if target is None:
            logger.warning(
                "Offensive queue entry skipped: no %s objective at %s",
                task.value,
                cp.name,
            )
            continue
        package = plan_offensive_package(
            coalition,
            target,
            task,
            now,
            flight_db,
            settings,
            tot=now + offset,
            tarcap=entry.tarcap,
        )
        if package is not None:
            packages.append(package)

    return packages


def infer_attack_task(target: MissionTarget) -> FlightType:
    """Infer the strike task for a directly targeted objective.

    SAMs and radars want DEAD, ships want ANTISHIP, vehicle groups want
    BAI, everything else (buildings, etc.) wants STRIKE.
    """
    from game.theater.theatergroundobject import (
        EwrGroundObject,
        NavalGroundObject,
        SamGroundObject,
        VehicleGroupGroundObject,
    )

    if isinstance(target, (EwrGroundObject, SamGroundObject)):
        return FlightType.DEAD
    if isinstance(target, NavalGroundObject):
        return FlightType.ANTISHIP
    if isinstance(target, VehicleGroupGroundObject):
        return FlightType.BAI
    return FlightType.STRIKE


def resolve_auto_target(
    game: Game, side: Player, cp: ControlPoint
) -> tuple[MissionTarget | None, FlightType | None]:
    """Resolve a control point to its best AUTO objective and task."""
    finder = ObjectiveFinder(game, side)
    task = _auto_task_for_cp(finder, cp)
    if task is None:
        return None, None
    return _resolve_queue_target(finder, cp, task), task


def _auto_task_for_cp(finder: ObjectiveFinder, cp: ControlPoint) -> FlightType | None:
    """Infer the AUTO task for a control point from its live objectives.

    Prefers DEAD when radars/SAMs are present, then ANTISHIP for naval
    presence, then STRIKE for buildings. Returns None when the control
    point has nothing worth striking.
    """
    from game.theater.controlpoint import NavalControlPoint

    if _dead_candidate(finder, cp) is not None:
        return FlightType.DEAD
    if isinstance(cp, NavalControlPoint) or _antiship_candidate(finder, cp) is not None:
        return FlightType.ANTISHIP
    if _strike_candidate(finder, cp) is not None:
        return FlightType.STRIKE
    return None


def _dead_candidate(finder: ObjectiveFinder, cp: ControlPoint) -> MissionTarget | None:
    """First live EWR/SAM at the control point, if any."""
    from game.theater.theatergroundobject import EwrGroundObject, SamGroundObject

    return next(
        (
            t
            for t in finder.enemy_air_defenses()
            if t.control_point is cp
            and isinstance(t, (EwrGroundObject, SamGroundObject))
        ),
        None,
    )


def _antiship_candidate(
    finder: ObjectiveFinder, cp: ControlPoint
) -> MissionTarget | None:
    """Random live naval ground object at the control point, if any.

    Randomized (rather than nearest-first) so repeated queue generation
    spreads traffic across objectives instead of hammering the same one.
    """
    candidates = [t for t in finder.enemy_ships() if t.control_point is cp]
    return random.choice(candidates) if candidates else None


def _strike_candidate(
    finder: ObjectiveFinder, cp: ControlPoint
) -> MissionTarget | None:
    """Random live building target at the control point, if any.

    Randomized (rather than nearest-first) so repeated queue generation
    spreads traffic across objectives instead of hammering the same one.
    """
    candidates = [t for t in finder.strike_targets() if t.control_point is cp]
    return random.choice(candidates) if candidates else None


def _resolve_queue_target(
    finder: ObjectiveFinder, cp: ControlPoint, task: FlightType
) -> MissionTarget | None:
    """Resolve a queued control point to a valid objective for the task.

    Strike-type flight plans reject bare control points, so each task maps
    to the objective kind its flight plan accepts. OCA and armed recon
    accept the control point itself.
    """
    from game.theater.controlpoint import Airfield, Fob, NavalControlPoint
    from game.theater.theatergroundobject import VehicleGroupGroundObject

    if task is FlightType.ANTISHIP:
        if isinstance(cp, NavalControlPoint):
            return cp
        return _antiship_candidate(finder, cp)
    if task is FlightType.DEAD:
        return _dead_candidate(finder, cp)
    if task is FlightType.STRIKE:
        return _strike_candidate(finder, cp)
    if task is FlightType.BAI:
        return next(
            (
                t
                for t in cp.ground_objects
                if isinstance(t, VehicleGroupGroundObject) and not t.is_dead
            ),
            None,
        )
    if task is FlightType.ARMED_RECON:
        return cp
    if task is FlightType.OCA_AIRCRAFT:
        return cp if isinstance(cp, (Airfield, Fob)) else None
    if task is FlightType.OCA_RUNWAY:
        return cp if isinstance(cp, Airfield) else None
    return None
