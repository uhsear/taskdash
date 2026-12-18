"""Pins the heartbeat Arcade data source shape. Arcade cannot run here, so the tests read the source.

Count(Keys(silent)) made the data source fail on a service with two computers, so the script
keeps a numeric counter while it fills the dictionary.
"""

from __future__ import annotations

from test_phase0_dashboard import _build


def _script():
    definition = _build()
    return next(a for a in definition["arcadeDataSourceItems"] if "heartbeat" in a["name"])["script"]


def test_heartbeat_script_counts_silent_computers_with_a_counter_not_keys():
    script = _script()
    assert "Keys(" not in script
    assert "var silentCount = 0;" in script
    assert "silentCount += 1;" in script
    assert "silent_count: silentCount" in script


def test_heartbeat_script_counts_each_silent_computer_once():
    script = _script()
    assert "!HasKey(silent, key)" in script


def test_heartbeat_script_avoids_known_arcade_traps():
    assert "Median(" not in _script()
