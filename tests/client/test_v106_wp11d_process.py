"""V1.0.6 WP-11d (Prüfung B3): the game's process is found under both names, whatever the case; what is not known is
never said as "LMU is not running"."""

import pytest

from client.gui.status import LMU_HINTS, LMU_STATES, LMU_WAITING
from client.lmu.process import PROCESS_NAMES, lmu_is_running


@pytest.mark.parametrize("name", ["Le Mans Ultimate.exe", "LMU.exe", "lmu.exe", "LE MANS ULTIMATE.EXE", "le mans ultimate.exe"])
def test_both_names_are_found_in_any_case(name):
    assert lmu_is_running(lister=lambda: ["System", "explorer.exe", name]) is True


def test_a_list_without_the_game_says_no_and_a_list_that_cannot_be_read_says_nothing():
    assert lmu_is_running(lister=lambda: ["System", "explorer.exe", "LMU_Updater.exe"]) is False
    assert lmu_is_running(lister=lambda: None) is None

    def broken():
        raise OSError("no snapshot")
    assert lmu_is_running(lister=broken) is None


def test_off_windows_nothing_is_known(monkeypatch):
    monkeypatch.setattr("client.lmu.process.sys.platform", "linux")
    assert lmu_is_running() is None
    assert set(PROCESS_NAMES) == {"le mans ultimate.exe", "lmu.exe"}


def test_while_not_found_the_window_never_claims_that_lmu_is_not_running():
    lamp, text, tooltip = LMU_STATES[LMU_WAITING]
    assert "not running" not in tooltip and "not been found yet" in tooltip
    assert "not running" not in LMU_HINTS[LMU_WAITING].replace("if it is not running", "")
