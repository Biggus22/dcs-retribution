from __future__ import annotations

from typing import Any

from game.campaignloader.campaignairwingconfig import SquadronConfig


def _data(**overrides: Any) -> dict[str, Any]:
    return {
        "primary": "Strike",
        "secondary": [],
        "aircraft": [],
        "size": 12,
        **overrides,
    }


def test_player_reserved_defaults_to_false() -> None:
    assert SquadronConfig.from_data(_data()).player_reserved is False


def test_player_reserved_is_read_from_config() -> None:
    assert SquadronConfig.from_data(_data(player_reserved=True)).player_reserved is True
