from __future__ import annotations

from game.settings.boundedintoption import BoundedIntOption
from game.settings.optiondescription import SETTING_DESCRIPTION_KEY
from game.settings.settings import Settings


def test_max_attack_range_defaults_to_zero() -> None:
    assert Settings().max_attack_range_nm == 0


def test_max_attack_range_spinner_is_bounded() -> None:
    field_info = Settings.__dataclass_fields__["max_attack_range_nm"]
    option = field_info.metadata[SETTING_DESCRIPTION_KEY]
    assert isinstance(option, BoundedIntOption)
    assert option.min == 0
    assert option.max == 2000


def test_max_attack_range_setting_is_user_visible() -> None:
    names = {
        name
        for page in Settings.pages()
        for section in Settings.sections(page)
        for name, _description in Settings.fields(page, section)
    }
    assert "max_attack_range_nm" in names
