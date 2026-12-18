"""Round 9 gaps: placeholder log stamps, over-long metric keys, non-object mail settings."""
import json
from pathlib import Path

import pytest

import taskdash_common as common
import taskdash_metrics as metrics


@pytest.mark.parametrize("stamp", ["0001-01-01 00:00:00", "1969-12-31 23:59:59", "9999-12-31 23:59:59"])
def test_placeholder_stamp_is_not_a_time(stamp):
    assert metrics._leading_line_time(f"{stamp} -- ERROR: x") is None


def test_normal_stamp_still_parses():
    assert metrics._leading_line_time("2026-12-18 07:00:51 -- ok") is not None


def test_scan_survives_placeholder_stamp(tmp_path):
    log = tmp_path / "a.log"
    log.write_text("0001-01-01 00:00:00 ERROR: x\n2026-12-18 07:00:00 ok\n", encoding="utf-8")
    since = metrics.datetime(2026, 12, 1, tzinfo=metrics.timezone.utc)
    assert metrics.scan_log_file(log, 100, since=since)["lines_scanned"] >= 1


def test_one_failing_task_is_skipped_with_its_name(monkeypatch, capsys):
    calls = []

    def boom(plan, *a, **k):
        calls.append(plan["task"]["task_full_name"])
        raise OSError(22, "Invalid argument")

    monkeypatch.setattr(metrics, "_scan_task_logs", boom)
    monkeypatch.setattr(metrics, "_plan_task_directories", lambda *a: (
        [{"task": {"task_full_name": "task1"}}], {}))
    rows, summary = metrics.build_metric_rows([], host_name="H")
    assert rows == [] and summary == {} and calls == ["task1"]
    assert "'task1'" in capsys.readouterr().out


def test_long_section_key_fits_and_stays_distinct():
    sec_a, sec_b, key = "a" * 80, "a" * 79 + "b", "k" * 80
    occ = {key: [(sec_a, 1, 1.0, "x"), (sec_b, 1, 2.0, "y")]}
    out = metrics._resolve_metrics(occ)
    assert len(out) == 2 and all(len(k) <= 150 for k in out)


def test_short_section_key_unchanged():
    occ = {"count": [("s1", 1, 1.0, "x"), ("s2", 1, 2.0, "y")]}
    assert set(metrics._resolve_metrics(occ)) == {"s1_count", "s2_count"}


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_non_object_email_settings_warns(tmp_path, capsys, body):
    path = tmp_path / "mail.json"
    path.write_text(json.dumps({"email settings": body}), encoding="utf-8")
    cfg = {"alerting": {"mail_config_path": str(path)}}
    assert common.load_mail_settings(cfg) is None
    assert "could not read mail config" in capsys.readouterr().out
