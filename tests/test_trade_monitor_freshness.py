"""scripts/trade_monitor.py — freshness SSOT relay pins (rule:R3, 2026-12-09).

/api/demo/status carries `freshness_ui` (modules/freshness_policy.classify_freshness):
four families — engine_tick / candidate_row / trade_row (shadow included) /
live_fill_row — already judged on the market-open clock with the SSOT thresholds
(15 min / 6 h / 24 h / 120 h). The monitor never read it. Its only activity
detector (`check_trade_activity`) looks at /api/demo/trades, which is shadow
inclusive, so on 2026-12-09 08:09Z — last LIVE fill 2026-11-30 20:02Z, 156.1
market-open hours > 120 h, SSOT level `stale` — three consecutive runs printed
"✅ 異常なし" because shadow rows kept arriving every ~30 min. The freshness
module's own docstring warns that folding the series makes a 133-hour LIVE
drought look normal; this tool was doing exactly that.
KB: wiki/decisions/trade-monitor-live-fill-blindness-2026-12-09.md

Pins:
  (1) positive control — the real 2026-12-09 08:09Z families alert on exactly
      the LIVE 約定 family, with the SSOT numbers in the text;
  (2) blindness record — on the same snapshot the legacy detector is silent
      (a shadow row inside the 4 h window), so the two estimands differ;
  (3) ok / idle are quiet; unknown is loud; missing / empty / broken
      freshness_ui is loud and names the state instead of inventing thresholds;
  (4) SSOT-relay issues are tagged and excluded from the LLM diagnosis input;
  (5) perf notes are capped to one send per UTC day and the send is recorded.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import scripts.trade_monitor as tm

# /api/demo/status freshness_ui.families, 2026-12-09T08:09:00Z (pid 97).
SNAPSHOT_FAMILIES = [
    {"age_sec": 2.2, "age_text": "2秒", "clock": "wall",
     "detail": "24 モード稼働 / 最遅 daytrade_1h_eur 49秒", "key": "engine_tick",
     "label": "エンジン", "level": "ok", "threshold_text": "15分"},
    {"age_sec": 5.7, "age_text": "6秒", "clock": "market_open",
     "detail": "市場オープン換算 0.0h", "key": "candidate_row", "label": "候補行",
     "last_at": "2026-12-09 08:08:55", "level": "ok", "market_open_hours": 0.0,
     "threshold_text": "6時間"},
    {"age_sec": 2236.7, "age_text": "37分", "clock": "market_open",
     "detail": "市場オープン換算 0.6h", "key": "trade_row",
     "label": "トレード行 (shadow込)", "last_at": "2026-12-09 07:31:44",
     "level": "ok", "market_open_hours": 0.6, "threshold_text": "24時間"},
    {"age_sec": 734779.7, "age_text": "8.5日", "clock": "market_open",
     "detail": "市場オープン換算 156.1h", "key": "live_fill_row",
     "label": "LIVE 約定", "last_at": "2026-11-30 20:02:41", "level": "stale",
     "market_open_hours": 156.1, "threshold_text": "120時間"},
]


def _status(families=SNAPSHOT_FAMILIES, **extra):
    s = {"freshness_ui": {"families": list(families), "worst_level": "stale"},
         "main_loop_alive": True, "watchdog_alive": True}
    s.update(extra)
    return s


# ── (1) positive control ───────────────────────────────────────────────
def test_snapshot_alerts_on_live_fill_only_with_ssot_numbers():
    issues = tm.check_row_freshness(_status())
    assert len(issues) == 1, issues
    msg = issues[0]
    assert "LIVE 約定" in msg and "stale" in msg
    assert "2026-11-30 20:02:41" in msg
    assert "156.1h" in msg and "120時間" in msg
    assert tm.FRESHNESS_SSOT_TAG in msg
    # the three ok families are not mentioned
    assert "候補行" not in msg and "エンジン" not in msg and "トレード行" not in msg


# ── (2) blindness record: legacy detector silent on the same state ──────
def test_legacy_trade_activity_is_silent_when_shadow_rows_flow(monkeypatch):
    monkeypatch.setattr(tm, "is_market_open", lambda: True)
    recent_shadow = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    trades = {"trades": [{"entry_time": recent_shadow, "is_shadow": 1,
                          "oanda_trade_id": ""}]}
    status = _status(modes={"daytrade": {"running": True,
                                          "last_signal": {"signal": "WAIT"}}})
    assert tm.check_trade_activity(status, trades) == []
    # ... while the SSOT relay on the same status is loud
    assert len(tm.check_row_freshness(status)) == 1


def test_legacy_trade_activity_message_names_shadow_inclusion(monkeypatch):
    monkeypatch.setattr(tm, "is_market_open", lambda: True)
    status = _status(modes={"daytrade": {"running": True, "last_signal": "WAIT"}})
    issues = tm.check_trade_activity(status, {"trades": []})
    assert len(issues) == 1
    assert "shadow込" in issues[0]
    assert "live 無発火の検出器ではない" in issues[0]


# ── (3) level vocabulary ───────────────────────────────────────────────
def test_all_ok_and_idle_are_quiet():
    fams = [dict(f, level="ok") for f in SNAPSHOT_FAMILIES]
    assert tm.check_row_freshness(_status(fams)) == []
    fams[3] = dict(fams[3], level="idle", detail="行なし (no_rows)")
    assert tm.check_row_freshness(_status(fams)) == []


def test_unknown_level_is_loud_with_detail():
    fams = [dict(f, level="ok") for f in SNAPSHOT_FAMILIES]
    fams[1] = dict(fams[1], level="unknown",
                   detail="status に last_candidate_row_* 無し (版ずれ?)")
    issues = tm.check_row_freshness(_status(fams))
    assert len(issues) == 1
    assert "候補行" in issues[0] and "unknown" in issues[0] and "版ずれ" in issues[0]
    assert tm.FRESHNESS_SSOT_TAG in issues[0]


def test_missing_empty_or_broken_freshness_ui_is_loud_and_named():
    absent = tm.check_row_freshness({"main_loop_alive": True})
    assert len(absent) == 1 and "不在" in absent[0]
    empty = tm.check_row_freshness({"freshness_ui": {"families": [],
                                                     "worst_level": "unknown",
                                                     "error": "boom"}})
    assert len(empty) == 1 and "空" in empty[0] and "boom" in empty[0]
    broken = tm.check_row_freshness({"freshness_ui": "nope"})
    assert len(broken) == 1 and "壊れている" in broken[0]
    for msg in (absent[0], empty[0], broken[0]):
        assert "発明しない" in msg and tm.FRESHNESS_SSOT_TAG in msg


def test_fetch_error_status_is_left_to_system_health():
    assert tm.check_row_freshness({"_fetch_error": "timeout"}) == []


def test_stale_without_market_hours_falls_back_to_age_text():
    fam = {"key": "engine_tick", "label": "エンジン", "level": "stale",
           "clock": "wall", "age_text": "22分", "threshold_text": "15分",
           "detail": "最遅 daytrade 22分"}
    issues = tm.check_row_freshness(_status([fam]))
    assert len(issues) == 1 and "経過 22分" in issues[0] and "15分" in issues[0]


# ── (4) LLM input split ────────────────────────────────────────────────
def test_ssot_relay_issues_are_excluded_from_llm_input():
    ssot = tm.check_row_freshness(_status())
    other = ["🚨 **main_loop_alive = False** — メインループ停止"]
    assert tm.split_llm_issues(ssot) == []
    assert tm.split_llm_issues(other + ssot) == other


# ── (5) perf notes daily cap ───────────────────────────────────────────
def test_perf_notes_once_per_utc_day(tmp_path: Path):
    d1 = datetime(2026, 12, 9, 2, 57, tzinfo=timezone.utc)
    d1_later = datetime(2026, 12, 9, 17, 17, tzinfo=timezone.utc)
    d2 = datetime(2026, 12, 10, 2, 57, tzinfo=timezone.utc)
    assert not tm.perf_notes_sent_today(tmp_path, d1)
    path = tm.record_perf_notes(["🟢 a", "🔴 b"], tmp_path, d1)
    assert path.name == "2026-12-09-perf.md"
    text = path.read_text(encoding="utf-8")
    assert "- 🟢 a" in text and "- 🔴 b" in text and "2 件" in text
    assert tm.perf_notes_sent_today(tmp_path, d1_later)
    assert not tm.perf_notes_sent_today(tmp_path, d2)


def test_send_discord_reports_delivery_and_marker_waits_for_success(monkeypatch, tmp_path: Path):
    """PR #410 Codex P2: a timed-out webhook must not be recorded as sent."""
    import urllib.request

    def boom(*a, **k):
        raise TimeoutError("simulated timeout")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert tm.send_discord("https://example.invalid/hook", "x") is False

    class _Resp:
        def read(self): return b""
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _Resp())
    assert tm.send_discord("https://example.invalid/hook", "x") is True

    # the marker is only written on the success branch of main()
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    if tm.send_discord("https://example.invalid/hook", "x"):
        tm.record_perf_notes(["a"], tmp_path, now)
    assert tm.perf_notes_sent_today(tmp_path, now)


def test_perf_notes_default_dir_is_kb_trade_logs():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    p = tm.perf_notes_path(None, now)
    assert p == tm.ROOT / "knowledge-base" / "raw" / "trade-logs" / "2026-12-09-perf.md"
