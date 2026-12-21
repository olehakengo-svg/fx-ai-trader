"""Pins for the GitHub Actions cron dead-man's switch (rule:R3, 2026-12-21).

``trade-monitor.yml`` is the Discord relay for OANDA 401 / LIVE stale /
engine SSOT alerts, but it runs on GitHub's ``schedule`` event which GitHub
documents as "delayed during periods of high load … some queued jobs may be
dropped" (high load = the start of every hour). Measured 2026-12-01..12-18:
26 of 154 planned weekday ticks ran (16.9%); the longest run of consecutive
missed ticks was 11 (Thu 12-03 05:44Z run → Fri 12-04 06:27Z run = a full
business day) and nothing noticed, because a cron that does not run writes
nothing.

These tests pin: (1) planned ticks come from the workflow file's own cron
line (no copy in the detector), (2) the detector is quiet at the real
baseline-max gap (11 missed ticks) and fires one tick later (12), (3)
weekends do not accumulate ticks, (4) an unreadable API / cron is
*reported*, not folded into "quiet", (5) the workflow's cron minute is no
longer the documented high-load slot 0.
"""
from __future__ import annotations

import importlib.util
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "anomaly_watcher", ROOT / "scripts" / "anomaly_watcher.py"
)
aw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aw)

TM = "trade-monitor.yml"
TM_CRON = "23 0,2,4,6,8,10,12,14,16,18,20 * * 1-5"


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _fetch_with(created_at: str):
    def fetch(_wf: str) -> dict:
        return {"total_count": 1, "workflow_runs": [{"event": "schedule", "created_at": created_at}]}

    return fetch


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / TM).write_text(
        "name: Trade Monitor\non:\n  schedule:\n"
        f"    - cron: '{TM_CRON}'\n  workflow_dispatch:\n",
        encoding="utf-8",
    )
    return tmp_path


# ── cron parsing ──────────────────────────────────────────────────────────

def test_parse_cron_trade_monitor_shape():
    c = aw.parse_cron(TM_CRON)
    assert c["minute"] == {23}
    assert c["hour"] == {0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20}
    assert c["dow"] == {1, 2, 3, 4, 5}


def test_parse_cron_step_and_star():
    c = aw.parse_cron("0 */6 * * *")
    assert c["hour"] == {0, 6, 12, 18}
    assert c["dow"] == set(range(7))
    assert c["minute"] == {0}


def test_parse_cron_rejects_non_star_dom_month():
    with pytest.raises(ValueError):
        aw.parse_cron("0 0 1 * *")
    with pytest.raises(ValueError):
        aw.parse_cron("0 0 * 3 *")


def test_parse_cron_rejects_out_of_range():
    with pytest.raises(ValueError):
        aw.parse_cron("0 25 * * *")
    with pytest.raises(ValueError):
        aw.parse_cron("0 0 * * 1-9")


def test_read_workflow_crons_reads_the_real_file():
    crons = aw.read_workflow_crons(TM)
    assert len(crons) == 1
    assert aw.parse_cron(crons[0])["dow"] == {1, 2, 3, 4, 5}


def test_real_workflow_cron_minute_is_not_the_high_load_slot():
    """GitHub docs: high load times include the start of every hour; pick a
    different minute. 12-01..12-18 at minute 0 = 16.9% of planned ticks ran."""
    for expr in aw.read_workflow_crons(TM):
        assert aw.parse_cron(expr)["minute"] != {0}


# ── planned ticks ─────────────────────────────────────────────────────────

def test_planned_ticks_one_weekday_has_eleven():
    c = [aw.parse_cron(TM_CRON)]
    # Thu 2026-12-17 00:00 .. Thu 23:59 → 11 ticks at :23
    ticks = aw.planned_ticks(c, _utc(2026, 12, 16, 23, 59), _utc(2026, 12, 17, 23, 59))
    assert len(ticks) == 11
    assert ticks[0] == _utc(2026, 12, 17, 0, 23)
    assert ticks[-1] == _utc(2026, 12, 17, 20, 23)


def test_planned_ticks_skip_weekend():
    c = [aw.parse_cron(TM_CRON)]
    # Fri 12-18 21:00 → Mon 12-21 00:00: no ticks (Sat/Sun absent from cron)
    assert aw.planned_ticks(c, _utc(2026, 12, 18, 21, 0), _utc(2026, 12, 21, 0, 0)) == []


def test_planned_ticks_union_of_multiple_crons():
    c = [aw.parse_cron("0 0 * * 1-5"), aw.parse_cron("0 6 * * 1-5")]
    ticks = aw.planned_ticks(c, _utc(2026, 12, 16, 23, 59), _utc(2026, 12, 17, 23, 59))
    assert ticks == [_utc(2026, 12, 17, 0, 0), _utc(2026, 12, 17, 6, 0)]


# ── detector ──────────────────────────────────────────────────────────────

class TestActionsCronLiveness:
    WATCHED = {TM: "relay"}

    def test_quiet_at_real_baseline_max_gap(self, repo):
        """Real worst baseline gap: run Thu 2026-12-03T05:44:33Z (the 04Z
        tick) → next run Fri 2026-12-04T06:27:01Z (the 06Z tick). Observed
        just before the 06:23 tick on 12-04: missed = Thu 06..20 (8) + Fri
        00/02/04 (3) = 11 = baseline max → quiet by calibration."""
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 4, 6, 20),
            fetch=_fetch_with("2026-12-03T05:44:33Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert ev == []

    def test_fires_one_tick_past_baseline_max(self, repo):
        """Same gap, but the Fri 06:23 tick also silent → 12 ≥ threshold."""
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 4, 6, 30),
            fetch=_fetch_with("2026-12-03T05:44:33Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert [e["type"] for e in ev] == ["actions_cron_silent"]
        e = ev[0]
        assert e["workflow"] == TM
        assert e["missed_ticks"] == 12
        assert e["threshold_ticks"] == aw.ACTIONS_CRON_MISSED_TICKS_THRESHOLD == 12
        assert e["first_missed_tick"] == _utc(2026, 12, 3, 6, 23).isoformat()
        assert e["hours_since_last_run"] == pytest.approx(24.8, abs=0.1)
        assert e["cron"] == [TM_CRON]
        assert e["planned_ticks_per_day_7d"] == pytest.approx(55 / 7, abs=0.01)

    def test_weekday_silence_across_a_weekend_counts_only_weekdays(self, repo):
        """Last run Fri 12-18 21:21Z (20Z tick); observed Tue 12-22 02:30Z →
        missed = Mon 11 + Tue 00/02 = 13 (Sat/Sun contribute nothing)."""
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 22, 2, 30),
            fetch=_fetch_with("2026-12-18T21:21:14Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert [e["type"] for e in ev] == ["actions_cron_silent"]
        assert ev[0]["missed_ticks"] == 13
        assert ev[0]["first_missed_tick"] == _utc(2026, 12, 21, 0, 23).isoformat()

    def test_monday_morning_two_missed_ticks_is_quiet(self, repo):
        """Real state at Mon 2026-12-21 02:30Z: last run Fri 21:21Z, Mon
        00Z/02Z ticks not yet run (GitHub delay median 74 min) → 2 < 12."""
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30),
            fetch=_fetch_with("2026-12-18T21:21:14Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert ev == []

    def test_healthy_cadence_is_quiet(self, repo):
        # run 74 min after the 10:23 tick (median GitHub delay), now 12:00
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 17, 12, 0),
            fetch=_fetch_with("2026-12-17T11:37:00Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert ev == []

    def test_weekend_silence_is_not_counted(self, repo):
        # Fri 20:23 tick ran at 21:21; Sunday evening → 0 missed ticks
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 20, 21, 0),
            fetch=_fetch_with("2026-12-18T21:21:14Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert ev == []

    def test_long_silence_is_capped_by_lookback(self, repo):
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30),
            fetch=_fetch_with("2026-10-01T00:30:00Z"),
            root=repo,
            watched=self.WATCHED,
        )
        assert ev[0]["type"] == "actions_cron_silent"
        assert ev[0]["missed_ticks"] <= 11 * aw.ACTIONS_CRON_LOOKBACK_DAYS

    def test_api_failure_is_reported_not_quiet(self, repo):
        def boom(_wf: str) -> dict:
            raise RuntimeError("HTTP 403 rate limited")

        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30), fetch=boom, root=repo, watched=self.WATCHED
        )
        assert [e["type"] for e in ev] == ["actions_cron_liveness_unreadable"]
        assert "RuntimeError" in ev[0]["detail"]
        assert ev[0]["workflow"] == TM

    def test_empty_runs_is_reported(self, repo):
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30),
            fetch=lambda _wf: {"total_count": 0, "workflow_runs": []},
            root=repo,
            watched=self.WATCHED,
        )
        assert [e["type"] for e in ev] == ["actions_cron_liveness_unreadable"]

    def test_unparseable_created_at_is_reported(self, repo):
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30),
            fetch=_fetch_with("yesterday"),
            root=repo,
            watched=self.WATCHED,
        )
        assert [e["type"] for e in ev] == ["actions_cron_liveness_unreadable"]

    def test_missing_workflow_file_is_reported(self, tmp_path):
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 21, 2, 30),
            fetch=_fetch_with("2026-12-18T21:21:14Z"),
            root=tmp_path,
            watched=self.WATCHED,
        )
        assert [e["type"] for e in ev] == ["actions_cron_liveness_unreadable"]
        assert "cron 式が読めない" in ev[0]["detail"]

    def test_detector_follows_the_workflow_file_not_a_copy(self, tmp_path):
        """Change the yml to hourly and the same silence counts 2× the ticks."""
        wf = tmp_path / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / TM).write_text("on:\n  schedule:\n    - cron: '23 * * * 1-5'\n", encoding="utf-8")
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 18, 23, 0),
            fetch=_fetch_with("2026-12-17T21:21:14Z"),
            root=tmp_path,
            watched=self.WATCHED,
        )
        assert ev[0]["type"] == "actions_cron_silent"
        # run 21:21 belongs to the 20:23 tick → Thu 21:23, 22:23, 23:23 (3)
        # + Fri 12-18 00:23..22:23 (23 ticks) = 26
        assert ev[0]["missed_ticks"] == 26

    def test_real_repo_file_with_injected_fetch(self):
        """Uses the real trade-monitor.yml (no network): Wed 21:21Z run,
        observed Fri 02:30Z → Thu 11 + Fri 2 = 13 → fires."""
        ev = aw.check_actions_cron_liveness(
            now=_utc(2026, 12, 18, 2, 30),
            fetch=_fetch_with("2026-12-16T21:21:14Z"),
            watched={TM: "relay"},
        )
        assert [e["type"] for e in ev] == ["actions_cron_silent"]
        assert ev[0]["missed_ticks"] == 13


# ── notify / render ───────────────────────────────────────────────────────

def test_silence_notifies_every_six_hours_not_never():
    assert aw.NOTIFY_EVERY_HOURS["actions_cron_silent"] == 6
    assert aw.NOTIFY_EVERY_HOURS["actions_cron_liveness_unreadable"] == 6
    assert "actions_cron_silent" not in aw.NOTIFY_NEVER
    assert "actions_cron_liveness_unreadable" not in aw.NOTIFY_NEVER
    head = _utc(2026, 12, 21, 6, 5)
    assert aw._should_notify({"type": "actions_cron_silent"}, head)
    assert not aw._should_notify({"type": "actions_cron_silent"}, _utc(2026, 12, 21, 7, 5))


def test_event_lines_render_with_the_facts():
    line = aw._event_line(
        {
            "type": "actions_cron_silent",
            "workflow": TM,
            "role": "relay",
            "hours_since_last_run": 53.1,
            "missed_ticks": 13,
            "threshold_ticks": 12,
            "first_missed_tick": "2026-12-19T00:23:00+00:00",
            "planned_ticks_per_day_7d": 7.86,
        }
    )
    assert "trade-monitor.yml" in line and "13" in line and "53.1h" in line
    assert "relay は出ない" in line
    u = aw._event_line({"type": "actions_cron_liveness_unreadable", "workflow": TM, "detail": "x"})
    assert "盲目" in u


def test_default_fetch_targets_the_public_runs_endpoint(monkeypatch):
    seen = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"workflow_runs": []}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        seen["headers"] = headers
        return _Resp()

    monkeypatch.setattr(aw.requests, "get", fake_get)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    aw._fetch_latest_schedule_run(TM)
    assert seen["url"].endswith(f"/actions/workflows/{TM}/runs?event=schedule&per_page=1")
    assert re.match(r"^https://api\.github\.com/repos/[^/]+/[^/]+/", seen["url"])
    assert "User-Agent" in seen["headers"]
    assert "Authorization" not in seen["headers"]
