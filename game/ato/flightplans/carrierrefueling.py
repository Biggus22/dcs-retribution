from __future__ import annotations

from typing import Type

from game.utils import Heading, meters, nautical_miles
from .ibuilder import IBuilder
from .patrolling import PatrollingLayout
from .refuelingflightplan import RefuelingFlightPlan
from .waypointbuilder import WaypointBuilder


class CarrierRefuelingFlightPlan(RefuelingFlightPlan):
    """Drogue/basket tanker racetrack anchored near a friendly carrier.

    A normal theater-style refueling plan (DCS ``Tanker`` task + TACAN) whose
    racetrack stays close to the carrier instead of using the threat-buffer
    geometry of :class:`TheaterRefuelingFlightPlan`. The package target must
    be the carrier (a friendly fleet control point).
    """

    @staticmethod
    def builder_type() -> Type[Builder]:
        return Builder


#: Standoff of the racetrack center from the carrier position.
CARRIER_TANKER_STANDOFF = nautical_miles(25)

#: Half-length of the racetrack.
CARRIER_RACETRACK_HALF_DISTANCE = nautical_miles(20)


class Builder(IBuilder[CarrierRefuelingFlightPlan, PatrollingLayout]):
    def layout(self) -> PatrollingLayout:
        carrier = self.package.target

        heading_to_threat = Heading.from_degrees(
            carrier.position.heading_between_point(
                self.threat_zones.closest_boundary(carrier.position)
            )
        )
        # Offset away from the threat so the tanker stays on the safe side of
        # the carrier while remaining close to it. Fall back to the carrier
        # position itself when the threat geometry is unavailable.
        try:
            distance_to_threat = meters(
                carrier.position.distance_to_point(
                    self.threat_zones.closest_boundary(carrier.position)
                )
            )
            if self.threat_zones.threatened(carrier.position):
                # Carrier inside a threat ring: push the racetrack outside it.
                standoff = distance_to_threat + nautical_miles(10)
                heading = heading_to_threat
            else:
                standoff = min(CARRIER_TANKER_STANDOFF, distance_to_threat)
                heading = heading_to_threat.opposite
        except Exception:
            standoff = CARRIER_TANKER_STANDOFF
            heading = heading_to_threat.opposite

        racetrack_center = carrier.position.point_from_heading(
            heading.degrees, standoff.meters
        )

        racetrack_start = racetrack_center.point_from_heading(
            heading.right.degrees, CARRIER_RACETRACK_HALF_DISTANCE.meters
        )
        racetrack_end = racetrack_center.point_from_heading(
            heading.left.degrees, CARRIER_RACETRACK_HALF_DISTANCE.meters
        )

        builder = WaypointBuilder(self.flight)
        altitude = builder.get_patrol_altitude
        racetrack = builder.race_track(racetrack_start, racetrack_end, altitude)

        return PatrollingLayout(
            departure=builder.takeoff(self.flight.departure),
            nav_to=builder.nav_path(
                self.flight.departure.position, racetrack_start, altitude
            ),
            nav_from=builder.nav_path(
                racetrack_end, self.flight.arrival.position, altitude
            ),
            patrol_start=racetrack[0],
            patrol_end=racetrack[1],
            arrival=builder.land(self.flight.arrival),
            divert=builder.divert(self.flight.divert),
            bullseye=builder.bullseye(),
            custom_waypoints=list(),
        )

    def build(self, dump_debug_info: bool = False) -> CarrierRefuelingFlightPlan:
        return CarrierRefuelingFlightPlan(self.flight, self.layout())
