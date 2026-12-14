"""scripts/trade_monitor.py — OANDA heartbeat SSOT relay pins (rule:R3, 2026-12-14).

/api/demo/status.oanda.heartbeat (OandaBridge.run_heartbeat, 60 s cadence from the
SLTP-Checker thread) carries status ∈ {ok / error / inactive / unknown}, the time
of the last successful account read (nav_at) and the broker error text. The
monitor never read `status.oanda`. On 2026-12-12 15:26Z the OANDA REST API began
answering HTTP 401 "Insufficient authorization to perform request." on every
endpoint (account / summary / openTrades / pricing / candles); the last OK
heartbeat was 15:38:29Z. Thirty-seven hours later (2026-12-14 04:33Z) the engine
was still ticking, shadow rows kept arriving via the price fallback, and no
detector in this tool could name the dead LIVE transmission port — the only
connection-level checks were main_loop_alive / watchdog_alive / emergency_killed.
KB: wiki/decisions/trade-monitor-oanda-heartbeat-blindness-2026-12-14.md

Pins:
  (1) positive control — the real 2026-12-14 04:33Z `oanda` block alerts with the
      SSOT values (last OK, last_check, 401 text, recent_errors count) and the
      deterministic 401 hint (token re-issue = user-only);
  (2) blindness record — on the same snapshot the pre-existing detectors
      (check_system_health / check_row_freshness with ok families) are silent;
  (3) ok is quiet; unknown / inactive are loud; missing / empty / broken
      status.oanda or heartbeat is loud and names the state (no thresholds);
  (4) SSOT-relay issues (both tags) are excluded from the LLM diagnosis input;
  (5) non-401 errors carry no 401 hint; fetch failure returns [];
  (6) when the relay fires, check_logs stops double-counting the heartbeat log
      lines (12-14 04:58Z run: the raw lines reached the LLM diagnosis and a
      speculative cause was committed to KB); when it does not fire, check_logs
      still counts them as the fallback.
"""
from __future__ import annotations

from datetime import datetime, timezone

import scripts.trade_monitor as tm

# /api/demo/status.oanda, 2026-12-14T04:33:54Z (pid 97, import 61) — trimmed to
# the keys the relay reads plus the ones a reader might confuse it with.
SNAPSHOT_OANDA = {
    "active": True,
    "allowed_modes": ["daytrade", "scalp"],
    "configured": True,
    "enabled": True,
    "execution_audit_count": 21620,
    "heartbeat": {
        "balance": "269739.4019",
        "display": "OANDA: ERROR / {\"errorMessage\":\"Insufficient authorization to perform reque",
        "error": "{\"errorMessage\":\"Insufficient authorization to perform request.\"}",
        "last_check": "2026-12-14T04:33:54.183549+00:00",
        "latency_ms": 204.4,
        "margin_available": "269739.4019",
        "margin_used": "0.0000",
        "nav": "269739.4019",
        "nav_at": "2026-12-12T15:38:29.742963+00:00",
        "open_trade_count": 0,
        "status": "error",
        "unrealized_pl": "0.0000",
    },
    "open_trades": 0,
    "recent_errors": [
        {"msg": "Heartbeat error: {\"errorMessage\":\"Insufficient authorization to perform request.\"}",
         "time": t}
        for t in ("2026-12-14T04:25:14+00:00", "2026-12-14T04:27:33+00:00",
                  "2026-12-14T04:29:51+00:00", "2026-12-14T04:32:11+00:00",
                  "2026-12-14T04:33:54+00:00")
    ],
    "units": 10000,
}
NOW = datetime(2026, 12, 14, 4, 34, tzinfo=timezone.utc)

OK_FAMILIES = [
    {"key": "engine_tick", "label": "エンジン", "level": "ok", "clock": "wall"},
    {"key": "candidate_row", "label": "候補行", "level": "ok", "clock": "market_open"},
    {"key": "trade_row", "label": "トレード行 (shadow込)", "level": "ok", "clock": "market_open"},
    {"key": "live_fill_row", "label": "LIVE 約定", "level": "ok", "clock": "market_open"},
]


def _status(oanda=SNAPSHOT_OANDA, **extra):
    s = {"oanda": oanda, "main_loop_alive": True, "watchdog_alive": True,
         "emergency_killed": False, "main_loop_restarts": 1,
         "freshness_ui": {"families": list(OK_FAMILIES), "worst_level": "ok"}}
    s.update(extra)
    return s


def _hb(**over):
    hb = dict(SNAPSHOT_OANDA["heartbeat"])
    hb.update(over)
    o = dict(SNAPSHOT_OANDA)
    o["heartbeat"] = hb
    return o


# ── (1) positive control ───────────────────────────────────────────────
def test_snapshot_alerts_with_ssot_values_and_401_hint():
    issues = tm.check_oanda_heartbeat(_status(), now=NOW)
    assert len(issues) == 1
    msg = issues[0]
    assert msg.startswith("🔴 **OANDA heartbeat ERROR**")
    assert tm.OANDA_SSOT_TAG in msg
    assert "2026-12-12T15:38:29" in msg          # last OK = nav_at, not last_check
    assert "壁時計 36.9h 前" in msg                # 15:38:29Z → 04:34Z
    assert "2026-12-14T04:33:54" in msg          # last_check
    assert "Insufficient authorization to perform request." in msg
    assert "recent_errors 5 件" in msg
    assert "HTTP 401 型" in msg and "user 専権" in msg


# ── (2) blindness record ───────────────────────────────────────────────
def test_pre_existing_detectors_are_silent_on_snapshot():
    s = _status()
    assert tm.check_system_health(s) == []
    assert tm.check_row_freshness(s) == []
    assert tm.check_oanda_heartbeat(s, now=NOW)


# ── (3) ok quiet; unknown / inactive loud; missing / broken loud ───────
def test_ok_is_quiet():
    o = _hb(status="ok", error=None, nav_at="2026-12-14T04:33:54+00:00")
    assert tm.check_oanda_heartbeat(_status(o), now=NOW) == []


def test_unknown_is_loud_and_names_first_check():
    o = _hb(status="unknown", error=None, last_check=None)
    issues = tm.check_oanda_heartbeat(_status(o), now=NOW)
    assert len(issues) == 1
    assert "⚠️ **OANDA heartbeat unknown**" in issues[0]
    assert tm.OANDA_SSOT_TAG in issues[0]
    assert "初回 check 前" in issues[0]


def test_inactive_is_loud_with_flags():
    o = _hb(status="inactive", error="OANDA not active (enabled=False, configured=True)")
    o["enabled"] = False
    issues = tm.check_oanda_heartbeat(_status(o), now=NOW)
    assert len(issues) == 1
    assert "INACTIVE" in issues[0] and "enabled=False" in issues[0]
    assert "LIVE 転送なし" in issues[0]


def test_missing_or_broken_oanda_block_is_loud_and_named():
    for oanda, word in ((None, "不在"), ({}, "空"), ("bogus", "壊れている")):
        issues = tm.check_oanda_heartbeat(_status(oanda), now=NOW)
        assert len(issues) == 1, oanda
        assert "OANDA SSOT が読めない" in issues[0] and word in issues[0]
        assert tm.OANDA_SSOT_TAG in issues[0]
    for hb, word in ((None, "不在"), ({}, "空"), ([1], "壊れている")):
        o = dict(SNAPSHOT_OANDA)
        o["heartbeat"] = hb
        issues = tm.check_oanda_heartbeat(_status(o), now=NOW)
        assert len(issues) == 1, hb
        assert "heartbeat SSOT が読めない" in issues[0] and word in issues[0]


# ── (4) LLM diagnosis exclusion covers every SSOT tag ──────────────────
def test_split_llm_issues_drops_all_ssot_tags():
    issues = [
        f"🔴 **LIVE 約定 stale** {tm.FRESHNESS_SSOT_TAG} — x",
        f"🔴 **OANDA heartbeat ERROR** {tm.OANDA_SSOT_TAG} — y",
        "🚨 STATUS API取得失敗: z",
    ]
    assert tm.split_llm_issues(issues) == ["🚨 STATUS API取得失敗: z"]


# ── (5) non-401 errors carry no hint; fetch failure is [] ──────────────
def test_timeout_error_has_no_401_hint():
    # 2026-12-11 22:32Z real transient: ReadTimeoutError on /summary
    o = _hb(error="HTTPSConnectionPool(host='api-fxtrade.oanda.com', port=443): Max retries exceeded",
            nav_at="2026-12-11T22:31:20+00:00")
    issues = tm.check_oanda_heartbeat(_status(o), now=datetime(2026, 12, 11, 22, 33, tzinfo=timezone.utc))
    assert len(issues) == 1
    assert "HTTP 401 型" not in issues[0]
    assert "Max retries exceeded" in issues[0]


def test_fetch_error_returns_empty():
    assert tm.check_oanda_heartbeat({"_fetch_error": "boom"}, now=NOW) == []


def test_hours_since_parses_both_tz_forms():
    assert tm._hours_since("2026-12-14T03:34:00Z", NOW) == 1.0
    assert tm._hours_since("2026-12-14T03:34:00", NOW) == 1.0
    assert tm._hours_since(None, NOW) is None
    assert tm._hours_since("not a date", NOW) is None


# ── (6) check_logs does not double-count SSOT-covered heartbeat lines ──
HEARTBEAT_LOG_LINES = {"logs": [
    "[2026-12-14 04:55:43] 💓 OANDA Heartbeat ERROR: {\"errorMessage\":\"Insufficient authorization to perform request.\"}",
    "[2026-12-14 04:56:10] 📊 shadow row closed",
    "[2026-12-14 04:58:01] 💓 OANDA Heartbeat ERROR: {\"errorMessage\":\"Insufficient authorization to perform request.\"}",
]}


def test_check_logs_skips_heartbeat_lines_when_relay_fired():
    covered = (tm.OANDA_HEARTBEAT_LOG_MARKER,)
    assert tm.check_logs(HEARTBEAT_LOG_LINES, ssot_covered_markers=covered) == []


def test_check_logs_keeps_heartbeat_lines_as_fallback_when_relay_silent():
    issues = tm.check_logs(HEARTBEAT_LOG_LINES)
    assert len(issues) == 1 and "ログにエラー検出** (2件)" in issues[0]


def test_check_logs_still_counts_unrelated_errors_when_relay_fired():
    logs = {"logs": HEARTBEAT_LOG_LINES["logs"] + ["[2026-12-14 04:59:00] Traceback (most recent call last): boom"]}
    issues = tm.check_logs(logs, ssot_covered_markers=(tm.OANDA_HEARTBEAT_LOG_MARKER,))
    assert len(issues) == 1 and "(1件)" in issues[0] and "Traceback" in issues[0]
