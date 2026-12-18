"""TD-149: a task is flagged for missed runs only when its count rises above the saved count."""
import time
from datetime import datetime, timedelta, timezone

import taskdash_collect as collect

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
KEY = "\\Job"


def _raw(missed):
    return {"task_full_name": KEY, "number_of_missed_runs": missed}


def _step(missed, state, now=NOW):
    rises, new_state = collect.update_missed_state([_raw(missed)], state, now)
    return rises, new_state


def _row(rises, missed=3):
    raw = {
        "task_name": "Job", "task_full_name": KEY, "task_path": "\\", "state": "Ready", "enabled": True,
        "primary_executable": "x.exe", "primary_arguments": "", "trigger_types": "Daily",
        "last_run_time": (NOW - timedelta(hours=6)).isoformat(),
        "next_run_time": (NOW + timedelta(hours=18)).isoformat(),
        "last_task_result": 0, "number_of_missed_runs": missed,
    }
    return collect.build_inventory_rows([raw], host_name="H", descriptions={}, audit_dt=NOW,
                                        missed_rises=rises)[0]


def test_first_sighting_is_baseline_not_flagged():
    rises, state = _step(5, None)
    assert rises == {}
    assert state[KEY]["count"] == 5
    assert _row(rises, 5)["health_status"] == "Success"


def test_unchanged_count_stays_clear():
    _, state = _step(5, None)
    rises, state = _step(5, state, NOW + timedelta(hours=1))
    assert rises == {}
    assert _row(rises, 5)["needs_attention"] == 0


def test_increase_warns_with_rise_in_reason():
    _, state = _step(2, None)
    rises, _ = _step(3, state, NOW + timedelta(hours=1))
    row = _row(rises, 3)
    assert rises == {KEY: 1}
    assert row["health_status"] == "Warning"
    assert "1 new missed run" in row["attention_reason"]
    assert row["number_of_missed_runs"] == 3  # lifetime column unchanged


def test_flag_holds_inside_window_then_clears():
    _, state = _step(2, None)
    t = NOW + timedelta(hours=1)
    _, state = _step(3, state, t)
    rises, state = _step(3, state, t + timedelta(hours=23))
    assert rises == {KEY: 1}
    rises, _ = _step(3, state, t + timedelta(hours=25))
    assert rises == {}


def test_count_drop_clears_and_resets_baseline():
    _, state = _step(4, None)
    _, state = _step(5, state, NOW + timedelta(hours=1))
    rises, state = _step(0, state, NOW + timedelta(hours=2))
    assert rises == {} and state[KEY]["count"] == 0
    rises, _ = _step(1, state, NOW + timedelta(hours=3))
    assert rises == {KEY: 1}


def test_corrupt_state_reads_as_no_baseline():
    for bad in ("junk", [], {KEY: "x"}, {KEY: {"count": "n/a"}}):
        rises, state = _step(7, bad)
        assert rises == {} and state[KEY]["count"] == 7


def test_none_keeps_old_lifetime_rule():
    row = _row(None, 2)
    assert row["health_status"] == "Warning"
    assert "2 missed runs" in row["attention_reason"]


def test_second_rise_restarts_window_and_adds_up():
    _, state = _step(2, None)
    t = NOW + timedelta(hours=1)
    _, state = _step(3, state, t)
    rises, state = _step(4, state, t + timedelta(hours=20))
    assert rises == {KEY: 2}
    rises, state = _step(4, state, t + timedelta(hours=30))
    assert rises == {KEY: 2}
    rises, _ = _step(4, state, t + timedelta(hours=44))  # exactly 24 h after the last rise
    assert rises == {}


def test_reset_then_new_misses_counts_as_rise():
    _, state = _step(5, None)
    rises, _ = _step(2, state, NOW + timedelta(hours=1))
    assert rises == {KEY: 2}


def test_missing_task_keeps_its_baseline():
    _, state = _step(5, None)
    _, state = collect.update_missed_state([], state, NOW + timedelta(hours=1))
    rises, _ = _step(6, state, NOW + timedelta(hours=2))
    assert rises == {KEY: 1}


def test_future_flag_reads_as_no_flag():
    state = {KEY: {"count": 3, "rise": 1, "flagged_utc": (NOW + timedelta(hours=5)).isoformat()}}
    rises, _ = _step(3, state)
    assert rises == {}


def test_path_check_that_hangs_is_unknown(monkeypatch):
    import threading
    monkeypatch.setattr(collect, "PATH_CHECK_TIMEOUT_SECONDS", 0.2)
    gate = threading.Event()
    started = time.monotonic()
    assert collect._exists_within_timeout(lambda p: gate.wait(5) and False, "x.py") is True
    assert time.monotonic() - started < 3
    gate.set()
    assert collect._exists_within_timeout(lambda p: False, "x") is False


def test_script_read_is_capped(tmp_path):
    script = tmp_path / "big.py"
    script.write_text("#" * 70000 + "\nimport arcpy\n")
    assert collect.script_imports_arcpy(str(script)) is None
    small = tmp_path / "small.py"
    small.write_text("import os\n")
    assert collect.script_imports_arcpy(str(small)) is False


def test_corrupt_state_is_renamed_aside_only_when_quarantine_is_on(tmp_path):
    import taskdash_publish as publish
    state_file = tmp_path / "missed_state.json"
    state_file.write_text("{not json", encoding="utf-8")
    assert publish._read_missed_state(state_file, quarantine=False) is None
    assert state_file.exists()
    assert publish._read_missed_state(state_file, quarantine=True) is None
    assert not state_file.exists()
    assert len(list(tmp_path.glob("missed_state.json.corrupt-*"))) == 1


def test_failed_rename_of_a_corrupt_state_file_is_logged(tmp_path, monkeypatch, caplog):
    import taskdash_publish as publish
    state_file = tmp_path / "missed_state.json"
    state_file.write_text("[1]", encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr(publish.os, "replace", refuse)
    assert publish._read_missed_state(state_file, quarantine=True) is None
    assert "could not be renamed aside" in caplog.text


def test_good_state_file_is_read_back(tmp_path):
    import taskdash_publish as publish
    state_file = tmp_path / "missed_state.json"
    state_file.write_text('{"a": {"count": 1}}', encoding="utf-8")
    assert publish._read_missed_state(state_file, quarantine=True) == {"a": {"count": 1}}


def test_a_share_that_timed_out_is_not_checked_again(monkeypatch):
    import threading
    monkeypatch.setattr(collect, "PATH_CHECK_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(collect, "_HUNG_ROOTS", set())
    gate = threading.Event()
    calls = []

    def slow(path):
        calls.append(path)
        gate.wait(5)
        return False

    assert collect._exists_within_timeout(slow, r"\\dead\share\a.py") is True
    started = time.monotonic()
    assert collect._exists_within_timeout(slow, r"\\DEAD\share\b.py") is True
    assert time.monotonic() - started < 0.1 and len(calls) == 1
    assert collect._exists_within_timeout(lambda p: False, r"C:\gone.py") is False
    gate.set()
