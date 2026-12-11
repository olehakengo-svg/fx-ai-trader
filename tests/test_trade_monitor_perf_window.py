"""scripts/trade_monitor.py — check_strategy_performance 母集団 pins (rule:R3, 2026-12-11).

The v8.9 perf notifier read /api/demo/factors with its default date_from
(Fidelity Cutoff 2026-04-08): an 8-month cumulative population that cannot
move day to day, so the same 16 lines were sent on every quiet run
(lesson-all-time-vs-post-cutoff-confusion, re-enacted by the monitor).
Three structural defects rode on top: Pattern 5 read `include_shadow=1`
(live+shadow pooled) as "shadow revival" and on 2026-12-11 nominated the
LIVE cell carry_dip×USD_JPY (clean live N=36) for PROMOTE; Pattern 1/4
scanned /api/demo/trades?limit=100, which since the single-engine deploy
(2026-10-04, ~58 shadow rows/day) holds ~2 days of shadow and ~0 live LOSS
rows; and `except: pass` folded fetch failures into "0 notifications".
KB: wiki/decisions/trade-monitor-perf-window-2026-12-11.md

Pins:
  (1) every fetch carries date_from = now − PERF_WINDOW_DAYS (UTC date);
  (2) no include_shadow fetch and no "Shadow復帰候補" line — a pooled cell
      that would have fired under the old code is silent;
  (3) the LIVE cell rule itself is unchanged (positive control: N≥10, EV>1,
      Kelly>20 inside the window fires 好調);
  (4) Pattern 1/4 count only is_shadow=0 ∧ oanda_trade_id non-empty rows:
      shadow LOSS rows with MFE=0 never produce 即死率; the trades fetch is
      status=closed with the window and a limit that does not truncate 30d;
  (5) a fetch failure (fetch_json's {"_fetch_error": …} payload, on the
      first or a later fetch) prints a marker and returns [] (not silently empty);
  (6) the 2026-12-11 production shape (30d live = 3 carry_dip rows, factors
      cells empty) yields 0 notifications and prints the window population.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

import scripts.trade_monitor as tm

NOW = datetime(2026, 12, 11, 7, 0, tzinfo=timezone.utc)
WINDOW_FROM = "2026-11-11"


def _fake_fetch(responses, calls):
    def fetch(url, timeout=15):
        calls.append(url)
        for key, payload in responses.items():
            if key in url:
                return payload
        return {}
    return fetch


def _cell(strat, inst, n, wr, ev, kelly, pnl):
    return {"strategy": strat, "instrument": inst, "n": n, "wr": wr,
            "ev": ev, "kelly": kelly, "pnl": pnl}


# (1) window on every fetch
def test_every_fetch_carries_the_rolling_window(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(tm, "fetch_json", _fake_fetch({}, calls))
    assert tm.perf_window_from(NOW) == WINDOW_FROM
    tm.check_strategy_performance(now=NOW)
    assert calls, "no fetch issued"
    for url in calls:
        assert f"date_from={WINDOW_FROM}" in url, url
    assert len(calls) == 3  # strategy×instrument / strategy×hour / closed trades


# (2) Pattern 5 is gone: pooled cell does not become a shadow revival prompt
def test_pooled_cell_is_not_reported_as_shadow_revival(monkeypatch):
    calls: list[str] = []
    pooled = {"cells": [_cell("usdjpy_carry_dip_accumulator", "USD_JPY",
                              36, 55.6, 5.247, 25.8, 188.9)], "total_n": 36}
    # old code would have fetched include_shadow=1 and emitted 🔄 ... PROMOTE検討
    monkeypatch.setattr(tm, "fetch_json",
                        _fake_fetch({"include_shadow=1": pooled}, calls))
    notes = tm.check_strategy_performance(now=NOW)
    assert not any("include_shadow" in u for u in calls)
    assert not any("Shadow復帰候補" in n or "PROMOTE" in n for n in notes)


# (3) positive control: the LIVE cell rule is unchanged inside the window
def test_live_cell_rule_fires_inside_window(monkeypatch):
    calls: list[str] = []
    live = {"cells": [_cell("usdjpy_carry_dip_accumulator", "USD_JPY",
                            12, 58.3, 3.1, 24.0, 37.2)], "total_n": 12}
    monkeypatch.setattr(tm, "fetch_json",
                        _fake_fetch({"factors=strategy,instrument": live}, calls))
    notes = tm.check_strategy_performance(now=NOW)
    assert len(notes) == 1 and notes[0].startswith("🟢 **usdjpy_carry_dip_accumulator×USD_JPY 好調**")
    assert "N=12" in notes[0]


# (4) Pattern 1/4 population = LIVE closed rows inside the window
def test_mfe_patterns_ignore_shadow_and_unsent_rows(monkeypatch):
    calls: list[str] = []
    shadow_loss = [{"entry_type": "wick_reversal", "is_shadow": 1, "oanda_trade_id": "",
                    "outcome": "LOSS", "mafe_favorable_pips": 0.0} for _ in range(8)]
    unsent_loss = [{"entry_type": "wick_reversal", "is_shadow": 0, "oanda_trade_id": "",
                    "outcome": "LOSS", "mafe_favorable_pips": 0.0} for _ in range(8)]
    monkeypatch.setattr(tm, "fetch_json",
                        _fake_fetch({"status=closed": {"trades": shadow_loss + unsent_loss}}, calls))
    notes = tm.check_strategy_performance(now=NOW)
    assert notes == []
    trades_url = [u for u in calls if "status=closed" in u]
    assert len(trades_url) == 1
    assert f"limit={tm.PERF_TRADES_LIMIT}" in trades_url[0]
    assert tm.PERF_TRADES_LIMIT >= 58 * tm.PERF_WINDOW_DAYS  # 30d of shadow rows fit


def test_mfe_pattern4_fires_on_live_rows_only(monkeypatch):
    calls: list[str] = []
    live_loss = [{"entry_type": "wick_reversal", "is_shadow": 0, "oanda_trade_id": f"t{i}",
                  "outcome": "LOSS", "mafe_favorable_pips": 0.0} for i in range(5)]
    monkeypatch.setattr(tm, "fetch_json",
                        _fake_fetch({"status=closed": {"trades": live_loss}}, calls))
    notes = tm.check_strategy_performance(now=NOW)
    assert len(notes) == 1 and "wick_reversal 即死率100%" in notes[0]


# (5) fetch failure is loud, not an empty list in disguise.
# fetch_json never raises: it folds errors into {"_fetch_error": …} (PR #414
# Codex P2), so the pin feeds the real helper's error payload, not an exception.
def test_fetch_failure_payload_prints_marker_and_returns_empty(monkeypatch, capsys):
    monkeypatch.setattr(tm, "fetch_json",
                        lambda url, timeout=15: {"_fetch_error": "HTTP Error 502: Bad Gateway"})
    assert tm.check_strategy_performance(now=NOW) == []
    out = capsys.readouterr().out
    assert "perf: 取得失敗" in out and "HTTP Error 502" in out
    assert "perf: window_from=" not in out  # a failed window is never printed as a quiet one


def test_fetch_failure_on_later_fetch_is_also_loud(monkeypatch, capsys):
    calls: list[str] = []
    ok = {"cells": [], "total_n": 3}
    def fetch(url, timeout=15):
        calls.append(url)
        if "status=closed" in url:
            return {"_fetch_error": "timed out"}
        return ok
    monkeypatch.setattr(tm, "fetch_json", fetch)
    assert tm.check_strategy_performance(now=NOW) == []
    out = capsys.readouterr().out
    assert "perf: 取得失敗" in out and "timed out" in out


# (6) production shape 2026-12-11: 30d live = 3 carry_dip rows → 0 notes, population printed
def test_production_shape_2026_12_11_is_quiet_and_prints_population(monkeypatch, capsys):
    calls: list[str] = []
    rows = [{"entry_type": "usdjpy_carry_dip_accumulator", "is_shadow": 0,
             "oanda_trade_id": "1347096", "outcome": o, "mafe_favorable_pips": m}
            for o, m in (("WIN", 12.0), ("WIN", 9.5), ("LOSS", 4.1))]
    responses = {
        "factors=strategy,instrument": {"cells": [], "total_n": 3},
        "factors=strategy,hour": {"cells": [], "total_n": 3},
        "status=closed": {"trades": rows},
    }
    monkeypatch.setattr(tm, "fetch_json", _fake_fetch(responses, calls))
    assert tm.check_strategy_performance(now=NOW) == []
    out = capsys.readouterr().out
    assert f"perf: window_from={WINDOW_FROM} live_n=3 cells(min_n=5)=0" in out
