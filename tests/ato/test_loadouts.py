"""Loadout name fallback coverage (issue #5 follow-up: A-6E recovery).

Recovery tankers fly buddy-store configurations (e.g. the A-6E's D-704).
Aircraft with no dedicated recovery loadout must fall back to their
refueling loadout instead of launching empty.
"""

from unittest.mock import MagicMock

from game.ato.flighttype import FlightType
from game.ato.loadouts import Loadout


def test_recovery_prefers_dedicated_loadouts() -> None:
    names = list(Loadout.default_loadout_names_for(FlightType.RECOVERY))
    assert names[0] == "Retribution Recovery"
    assert names[1] == "Liberation Recovery"


def test_recovery_falls_back_to_refueling_loadouts() -> None:
    names = list(Loadout.default_loadout_names_for(FlightType.RECOVERY))
    refueling = list(Loadout.default_loadout_names_for(FlightType.REFUELING))
    assert names[2:] == refueling
    assert "Retribution Refueling" in names


# Pylons of the A-6E's "Retribution Refueling" loadout (A6E.lua): four
# AERO-1D tanks and the centerline D-704 buddy store.
A6E_REFUELING_PAYLOAD = [
    (1, {"clsid": "{HB_A6E_AERO1D}"}),
    (2, {"clsid": "{HB_A6E_AERO1D}"}),
    (3, {"clsid": "{HB_A6E_D704}"}),
    (4, {"clsid": "{HB_A6E_AERO1D}"}),
    (5, {"clsid": "{HB_A6E_AERO1D}"}),
]


def test_recovery_resolves_buddy_store_loadout() -> None:
    """End-to-end through default_for_task_and_aircraft with a stubbed unit
    type exposing only the refueling loadout: recovery must pick it up,
    tanks and buddy store included."""
    unit_type = MagicMock()
    unit_type.loadout_by_name.side_effect = lambda name: (
        A6E_REFUELING_PAYLOAD if name == "Retribution Refueling" else None
    )
    loadout = Loadout.default_for_task_and_aircraft(FlightType.RECOVERY, unit_type)
    assert loadout.name == "Retribution Refueling"
    clsids = {w.clsid for w in loadout.pylons.values() if w is not None}
    assert "{HB_A6E_D704}" in clsids
