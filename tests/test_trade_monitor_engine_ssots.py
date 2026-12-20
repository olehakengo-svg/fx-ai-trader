"""scripts/trade_monitor.py — engine SSOT 4 本 relay pins (rule:R3, 2026-12-20).

The 2026-12-14 inventory (wiki/decisions/trade-monitor-oanda-heartbeat-blindness-
2026-12-14.md §4) listed the /api/demo/status top-level keys the monitor never
read. Four of them had no alert reader anywhere: `sltp_checker_active` (the
thread that runs the OANDA heartbeat, broker SL/TP sync and trailing),
`status_volume_keeper` (SVK telemetry — the OANDA Gold $500k/month survival
round-trips), `price_shock_rev_auto_demotions` (the in-process DEMOTE latch with
its fail-closed / persist-pending flags) and `strategy_status` (runtime
entry-type blacklist). `oanda.storm_guard` was already read by
anomaly_watcher.check_storm_guard + daily_report since 2026-10-19, so it is
deliberately NOT duplicated here (the §4 "未読" for that key was a misstatement).
KB: wiki/decisions/trade-monitor-engine-ssot-readers-2026-12-20.md

Pins:
  (1) positive control — the real 2026-12-20 02:08Z snapshot (sltp true, SVK
      healthy weekend skip, latch clean, 100 strategies / 0 blacklisted) is quiet
      on all four readers, and the pre-existing detectors are also quiet;
  (2) each engine-judged flag is relayed with the SSOT values in the text
      (sltp false / SVK running false / last_error / behind_pace / month not
      rolled / latch fail_closed / persist_pending / last_error / blacklist);
  (3) missing / broken / empty / {"error": …} SSOTs are loud and name the state;
  (4) static config is NOT an alert (strategy enabled=False, SVK enabled=False);
  (5) every relay line carries a `[SSOT:` tag and is excluded from the LLM
      diagnosis input; fetch failure returns [].
"""
from __future__ import annotations

from datetime import datetime, timezone

import scripts.trade_monitor as tm

# /api/demo/status, 2026-12-20T02:08:24Z (Sunday, market closed, OANDA 401 day 8).
# strategy_status trimmed from 100 rows to a representative handful.
SNAPSHOT = {
    "sltp_checker_active": True,
    "status_volume_keeper": {
        "behind_pace": False, "enabled": True, "last_error": "",
        "last_rt_at": "2026-12-11T01:02:58.170258+00:00",
        "last_skip_at": "2026-12-20T02:04:21.739504+00:00",
        "last_skip_reason": "weekend", "month": "2026-12", "open_trade_ids": [],
        "rt_count": 26, "running": True, "target_usd": 520000.0,
        "volume_usd": 520000.0,
    },
    "price_shock_rev_auto_demotions": {
        "effective": [], "fail_closed": False, "in_process": [], "last_error": None,
        "latch_loaded": True, "persist_pending": False, "persisted": [],
        "refreshed_at": "2026-12-19T04:44:16.897683+00:00", "ttl_sec": 600,
    },
    "strategy_status": [
        {"blacklisted": False, "category": "daytrade", "enabled": True, "name": "ema_cross",
         "promo_ev": 0, "promo_n": 0, "promo_wr": 0, "promotion": "pending", "smc_protected": False},
        {"blacklisted": False, "category": "daytrade", "enabled": False, "name": "sr_weighted_bounce",
         "promo_ev": 0, "promo_n": 0, "promo_wr": 0, "promotion": "pending", "smc_protected": False},
        {"blacklisted": False, "category": "scalp", "enabled": True, "name": "turtle_soup",
         "promo_ev": 0, "promo_n": 0, "promo_wr": 0, "promotion": "demoted", "smc_protected": True},
        {"blacklisted": False, "category": "1h", "enabled": True, "name": "usdjpy_carry_dip_accumulator",
         "promo_ev": 0, "promo_n": 0, "promo_wr": 0, "promotion": "promoted", "smc_protected": False},
    ],
    # pre-existing detectors' inputs (all healthy)
    "main_loop_alive": True, "watchdog_alive": True, "emergency_killed": False,
    "main_loop_restarts": 1,
    "freshness_ui": {"families": [
        {"key": "engine_tick", "label": "エンジン", "level": "ok", "clock": "wall"},
        {"key": "candidate_row", "label": "候補行", "level": "ok", "clock": "market_open"},
        {"key": "trade_row", "label": "トレード行 (shadow込)", "level": "ok", "clock": "market_open"},
        {"key": "live_fill_row", "label": "LIVE 約定", "level": "ok", "clock": "market_open"},
    ], "worst_level": "ok"},
}
NOW = datetime(2026, 12, 20, 2, 9, tzinfo=timezone.utc)


def _status(**over):
    s = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
         for k, v in SNAPSHOT.items()}
    s.update(over)
    return s


def _svk(**over):
    d = dict(SNAPSHOT["status_volume_keeper"]); d.update(over); return d


def _ps(**over):
    d = dict(SNAPSHOT["price_shock_rev_auto_demotions"]); d.update(over); return d


def _only(issues, tag):
    return [i for i in issues if tag in i]


# ── (1) positive control: today's snapshot is quiet ───────────────────
def test_snapshot_is_quiet_on_all_four_readers():
    assert tm.check_engine_ssots(_status(), now=NOW) == []


def test_pre_existing_detectors_also_quiet_on_snapshot():
    s = _status()
    assert tm.check_system_health(s) == []
    assert tm.check_row_freshness(s) == []


# ── (2) engine-judged flags are relayed with SSOT values ──────────────
def test_sltp_false_is_red_and_names_what_stops():
    issues = tm.check_engine_ssots(_status(sltp_checker_active=False), now=NOW)
    assert len(issues) == 1
    assert issues[0].startswith("🔴 **SLTP-Checker thread 停止**")
    assert tm.SLTP_SSOT_TAG in issues[0]
    assert "heartbeat" in issues[0] and "SL-TP 同期" in issues[0]


def test_svk_enabled_but_not_running_is_red_with_context():
    issues = tm.check_engine_ssots(_status(status_volume_keeper=_svk(running=False)), now=NOW)
    assert len(issues) == 1
    m = issues[0]
    assert m.startswith("🔴 **SVK thread 停止**") and tm.SVK_SSOT_TAG in m
    assert "month=2026-12" in m and "rt_count=26" in m and "last_skip=weekend@2026-12-20T02:04:21" in m


def test_svk_last_error_relayed_verbatim_with_401_note():
    err = 'open_failed: {"errorMessage":"Insufficient authorization to perform request."}'
    issues = tm.check_engine_ssots(_status(status_volume_keeper=_svk(last_error=err)), now=NOW)
    assert len(issues) == 1
    assert issues[0].startswith("⚠️ **SVK last_error**")
    assert "Insufficient authorization" in issues[0]
    assert "OANDA 401 中は open_failed が恒常化" in issues[0]


def test_svk_behind_pace_is_engine_judgement_relay():
    issues = tm.check_engine_ssots(
        _status(status_volume_keeper=_svk(behind_pace=True, volume_usd=100000.0)), now=NOW)
    assert len(issues) == 1
    assert "behind_pace" in issues[0] and "volume_usd=100000.0" in issues[0]


def test_svk_month_not_rolled_is_loud_and_rolled_is_quiet():
    jan = datetime(2027, 1, 4, 1, 0, tzinfo=timezone.utc)
    stale = tm.check_engine_ssots(_status(), now=jan)      # state.month still 2026-12
    assert len(stale) == 1 and "month 未繰越" in stale[0] and "2026-12" in stale[0] and "2027-01" in stale[0]
    rolled = tm.check_engine_ssots(
        _status(status_volume_keeper=_svk(month="2027-01", rt_count=0, volume_usd=0.0)), now=jan)
    assert rolled == []


def test_svk_multiple_flags_each_get_a_line():
    issues = tm.check_engine_ssots(
        _status(status_volume_keeper=_svk(running=False, last_error="cycle error: X", behind_pace=True)),
        now=NOW)
    assert len(issues) == 3
    assert all(tm.SVK_SSOT_TAG in i for i in issues)


def test_ps_rev_fail_closed_is_red_with_last_error_and_context():
    issues = tm.check_engine_ssots(
        _status(price_shock_rev_auto_demotions=_ps(
            fail_closed=True, latch_loaded=False, last_error="OperationalError: database is locked")),
        now=NOW)
    assert len(issues) == 1
    m = issues[0]
    assert m.startswith("🔴 **price_shock_rev latch fail-closed**") and tm.PS_REV_SSOT_TAG in m
    assert "database is locked" in m and "latch_loaded=False" in m


def test_ps_rev_last_error_without_fail_closed_is_warning_not_red():
    issues = tm.check_engine_ssots(
        _status(price_shock_rev_auto_demotions=_ps(last_error="OperationalError: database is locked")),
        now=NOW)
    assert len(issues) == 1
    assert issues[0].startswith("⚠️ **price_shock_rev latch last_error**")
    assert "最終既知値で継続" in issues[0]


def test_ps_rev_persist_pending_is_loud_and_names_restart_loss():
    issues = tm.check_engine_ssots(
        _status(price_shock_rev_auto_demotions=_ps(
            persist_pending=True, effective=[["price_shock_rev", "USD_JPY"]],
            in_process=[["price_shock_rev", "USD_JPY"]])),
        now=NOW)
    assert len(issues) == 1
    assert "永続化未完" in issues[0] and "再起動で消える" in issues[0]
    assert "effective=[['price_shock_rev', 'USD_JPY']]" in issues[0]


def test_ps_rev_effective_demotion_alone_is_quiet():
    # an effective DEMOTE is a steady state (R2 alert cron is its reader); the
    # monitor only relays the latch *health* flags
    issues = tm.check_engine_ssots(
        _status(price_shock_rev_auto_demotions=_ps(
            effective=[["price_shock_rev", "USD_JPY"]], persisted=[["price_shock_rev", "USD_JPY"]])),
        now=NOW)
    assert issues == []


def test_blacklist_relayed_with_names():
    ss = [dict(r) for r in SNAPSHOT["strategy_status"]]
    ss[0]["blacklisted"] = True
    ss[2]["blacklisted"] = True
    issues = tm.check_engine_ssots(_status(strategy_status=ss), now=NOW)
    assert len(issues) == 1
    assert issues[0].startswith("⚠️ **entry_type blacklist 有効**") and tm.STRATEGY_STATUS_SSOT_TAG in issues[0]
    assert "2 件: ema_cross, turtle_soup" in issues[0]


# ── (3) unreadable SSOTs are loud and name the state ──────────────────
def test_missing_keys_are_loud_with_state_names():
    s = _status()
    for k in ("sltp_checker_active", "status_volume_keeper",
              "price_shock_rev_auto_demotions", "strategy_status"):
        s.pop(k)
    issues = tm.check_engine_ssots(s, now=NOW)
    assert len(issues) == 4
    assert all("不在" in i and "読めない" in i for i in issues)
    tags = {tm.SLTP_SSOT_TAG, tm.SVK_SSOT_TAG, tm.PS_REV_SSOT_TAG, tm.STRATEGY_STATUS_SSOT_TAG}
    assert all(any(t in i for t in tags) for i in issues)


def test_broken_and_empty_shapes_name_the_state():
    issues = tm.check_engine_ssots(
        _status(sltp_checker_active="yes", status_volume_keeper={},
                price_shock_rev_auto_demotions="nope", strategy_status=[]),
        now=NOW)
    assert len(issues) == 4
    assert "sltp_checker_active が壊れている" in _only(issues, tm.SLTP_SSOT_TAG)[0]
    assert "status_volume_keeper が空" in _only(issues, tm.SVK_SSOT_TAG)[0]
    assert "price_shock_rev_auto_demotions が壊れている" in _only(issues, tm.PS_REV_SSOT_TAG)[0]
    assert "strategy_status が空" in _only(issues, tm.STRATEGY_STATUS_SSOT_TAG)[0]


def test_svk_error_payload_from_app_wrapper_is_loud():
    # app.py wraps get_worker_status failures as {"error": str(exc)}
    issues = tm.check_engine_ssots(
        _status(status_volume_keeper={"error": "ImportError: cannot import name get_worker_status"}),
        now=NOW)
    assert len(issues) == 1
    assert issues[0].startswith("⚠️ **SVK telemetry error**") and "ImportError" in issues[0]


def test_strategy_status_broken_rows_are_counted():
    ss = [dict(r) for r in SNAPSHOT["strategy_status"]] + ["garbage", None]
    issues = tm.check_engine_ssots(_status(strategy_status=ss), now=NOW)
    assert len(issues) == 1 and "2 / 6 行が dict でない" in issues[0]


# ── (4) static config is not an alert ─────────────────────────────────
def test_static_config_is_quiet():
    ss = [dict(r) for r in SNAPSHOT["strategy_status"]]
    for r in ss:
        r["enabled"] = False                      # all disabled by config
    issues = tm.check_engine_ssots(
        _status(strategy_status=ss, status_volume_keeper=_svk(enabled=False, running=False)),
        now=NOW)
    assert issues == []


# ── (5) tags / LLM exclusion / fetch failure ──────────────────────────
def test_all_relay_lines_are_ssot_tagged_and_dropped_from_llm_input():
    s = _status(sltp_checker_active=False,
                status_volume_keeper=_svk(running=False, last_error="x", behind_pace=True),
                price_shock_rev_auto_demotions=_ps(fail_closed=True, persist_pending=True),
                strategy_status=[dict(SNAPSHOT["strategy_status"][0], blacklisted=True)])
    issues = tm.check_engine_ssots(s, now=NOW)
    assert len(issues) == 7
    assert all(tm.SSOT_TAG_PREFIX in i for i in issues)
    assert tm.split_llm_issues(issues + ["🚨 ログにエラー検出 (1件)"]) == ["🚨 ログにエラー検出 (1件)"]


def test_fetch_failure_returns_empty():
    assert tm.check_engine_ssots({"_fetch_error": "timeout"}, now=NOW) == []
