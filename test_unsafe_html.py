"""A string the hosted service's HTML sanitizer would change is refused ("unsafe html content").

prepare_rows makes every string safe before a write, on adds and updates, without touching the
definition hash. A refusal that still happens fails closed and names the task.
"""
from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace

import pytest

import taskdash_collect as collect
import taskdash_publish as publish

NOW = dt.datetime(2026, 12, 18, 12, 0, tzinfo=dt.timezone.utc)
STAMP = NOW.isoformat()
# The refused set is only partly known (probed: <script, <iframe, <style, <img onerror), so the fake
# refuses every '<' except the scrubber marker: a value the sanitizer misses fails here.
UNSAFE = re.compile(r"<(?!redacted>)")
LQUOTE = "\u2039"

GU_STYLE = r'cmd /c "C:\Tools\a.bat" & "C:\Tools\b.bat" & "C:\Tools\c.bat"'
TAGS = '<script>alert(1)</script> <iframe src=x> <style>a{}</style> <img src=x onerror=y>'
ENTITY = "a &lt;script&gt; &amp; b"
POWERSHELL = r'powershell -Command "<# one-shot #> & C:\Tools\run.ps1 < input.txt"'


def _raw(actions):
    return {
        "task_name": "Job", "task_path": "\\", "task_full_name": "\\Job", "state": "Ready",
        "enabled": True, "run_as_user": "svc", "logon_type": "Password", "run_level": "Limited",
        "trigger_types": "Daily", "trigger_details": [], "primary_executable": "cmd",
        "primary_arguments": "/c x", "actions": actions, "last_task_result": 0,
        "number_of_missed_runs": 0,
        "last_run_time": (NOW - dt.timedelta(hours=6)).isoformat(),
        "next_run_time": (NOW + dt.timedelta(hours=18)).isoformat(),
    }


def _row(actions):
    raw = _raw(actions)
    row = collect.build_inventory_rows([raw], host_name="H1", descriptions={}, audit_dt=NOW,
                                       exists=lambda p: True)[0]
    row["definition_hash"] = publish.compute_definition_hash(raw)
    return row


class SanitizingTable:
    """TaskInventory fake that refuses unsafe html the way the service does, one result per row."""

    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]
        self.properties = SimpleNamespace(objectIdField="OBJECTID", maxRecordCount=1000)

    def query(self, *, where="1=1", out_fields="*", result_offset=0, **kw):
        names = out_fields.split(",")
        return SimpleNamespace(features=[SimpleNamespace(attributes={k: r.get(k) for k in names})
                                         for r in self.rows[result_offset:]])

    @staticmethod
    def _judge(attributes):
        for field, value in attributes.items():
            if isinstance(value, str) and UNSAFE.search(value):
                return {"success": False, "error": {"description": f"Field '{field}' has unsafe html content."}}
        return {"success": True}

    def edit_features(self, adds=None, updates=None, deletes=None, **kw):
        out = {"addResults": [self._judge(i["attributes"]) for i in adds or []],
               "updateResults": [self._judge(i["attributes"]) for i in updates or []]}
        if all(r["success"] for r in out["addResults"] + out["updateResults"]):
            oid = max((r["OBJECTID"] for r in self.rows), default=0) + 1
            for item in adds or []:
                self.rows.append({**item["attributes"], "OBJECTID": oid})
                oid += 1
            for item in updates or []:
                next(r for r in self.rows if r["OBJECTID"] == item["attributes"]["OBJECTID"]).update(item["attributes"])
        return out


def _sync(table, actions):
    rows = publish.prepare_rows([_row(actions)], publish.TABLE_INVENTORY, STAMP, {"hide_command_lines": False})
    return publish.sync_inventory(table, rows, "H1")


@pytest.mark.parametrize("actions", [GU_STYLE, TAGS, ENTITY, POWERSHELL])
def test_add_then_update_are_accepted(actions):
    table = SanitizingTable()
    assert _sync(table, actions)["added"] == 1
    assert _sync(table, actions + " --again")["updated"] == 1
    assert not UNSAFE.search(table.rows[0]["actions"])


def test_ampersands_entities_and_the_marker_are_stored_unchanged():
    assert publish.sanitize_html_text(GU_STYLE) == GU_STYLE
    assert publish.sanitize_html_text(ENTITY) == ENTITY
    assert publish.sanitize_html_text("pwd=<redacted>") == "pwd=<redacted>"


def test_every_angle_bracket_is_swapped_and_length_kept():
    out = publish.sanitize_html_text(TAGS)
    assert "<" not in out and len(out) == len(TAGS) and out.startswith(LQUOTE + "script>")
    assert publish.sanitize_html_text("a > b < 5 2>&1") == "a > b " + LQUOTE + " 5 2>&1"
    assert publish.sanitize_html_text("<# x #>") == LQUOTE + "# x #>"
    assert publish.sanitize_html_text(7) == 7


@pytest.mark.parametrize("table_name, row", [
    (publish.TABLE_INVENTORY, {"task_full_name": "\\<script>x", "description": "<style>", "config_warnings": "<iframe>"}),
    (publish.TABLE_RUNS, {"task_name": "<b>", "result_text": "<script>"}),
    (publish.TABLE_METRICS, {"task_name": "<b>", "sample_line": "<style>"}),
])
def test_every_string_field_is_sanitized(table_name, row):
    (out,) = publish.prepare_rows([row], table_name, STAMP, {})
    assert out and not any(UNSAFE.search(v) for v in out.values() if isinstance(v, str))


def test_hash_and_change_detection_ignore_the_substitution():
    raw = _raw(TAGS)
    assert publish.compute_definition_hash(raw) != publish.compute_definition_hash(_raw(TAGS.replace("<", LQUOTE)))
    fresh = _row(TAGS)
    assert "<script" in fresh["actions"], "precondition: the collected row is raw"
    assert fresh["definition_hash"] == publish.compute_definition_hash(raw), "the hash is taken from raw values"
    table = SanitizingTable()
    _sync(table, TAGS)
    stored = {"\\Job": table.rows[0]}
    again = publish.prepare_rows([_row(TAGS)], publish.TABLE_INVENTORY, STAMP, {"hide_command_lines": False})
    assert publish.detect_task_changes(stored, again, "H1", STAMP) == []


def test_a_stored_raw_note_with_a_tag_is_not_a_change():
    # A row stored before the fix still holds a raw '<b'; the new row holds the swapped form.
    fresh = _row("ok")
    fresh["config_warnings"] = "Runs <b>early</b>"
    new = publish.prepare_rows([fresh], publish.TABLE_INVENTORY, STAMP, {"hide_command_lines": False})
    stored = {"\\Job": {**new[0], "config_warnings": "Runs <b>early</b>"}}
    assert publish.detect_task_changes(stored, new, "H1", STAMP) == []


def test_scrub_history_plans_the_same_value_prepare_rows_writes():
    stored = [{"OBJECTID": 1, "config_warnings": "Runs <b>early</b>"}]
    plan = publish.plan_scrub_history(stored, publish.TABLE_INVENTORY, {}, "OBJECTID")
    assert plan == [{"OBJECTID": 1, "config_warnings": "Runs " + LQUOTE + "b>early" + LQUOTE + "/b>"}]


def test_a_refusal_that_still_happens_fails_closed_and_names_field_and_task():
    table = SanitizingTable()
    unsafe = publish.prepare_rows([_row("ok")], publish.TABLE_INVENTORY, STAMP, {"hide_command_lines": False})
    unsafe[0]["actions"] = "<script>"  # bypasses prepare_rows on purpose
    with pytest.raises(SystemExit) as exc:
        publish.sync_inventory(table, unsafe, "H1")
    text = str(exc.value)
    assert "Field 'actions'" in text and "(task \\Job)" in text
