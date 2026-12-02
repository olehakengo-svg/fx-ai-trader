"""alpha_scan 静的ブロック再構成の境界値 pin.

pre-reg: knowledge-base/wiki/decisions/alpha-scan-static-block-recalibration-prereg-2026-09-02.md

**なぜ境界値を pin するのか**: 本ツールは本番 `modules/demo_trader.py` の
ブロック条件を行データ側から再構成する。再構成がズレると再較正の結論ごと無効になるが、
ズレは静かに起きる。lesson-validity-check-pins-proxy-2026-09-02 のとおり、
検証すべきは「条件の**意味**が一致していること」であって、
ファイル中に特定の構文が在ることではない。よって境界 (hour 6/7, 16/17, 20/21,
conf 64/65, 69/70) の**振る舞い**を pin する。
"""
import importlib
import json

import pytest

M = importlib.import_module("tools.alpha_scan_block_recalibration")

BLOCK_BY_ID = {bid: fn for bid, _name, fn, _cn, _ce in M.BLOCKS}


def row(instrument="USD_JPY", hour=12, direction="BUY", regime="RANGE",
        confidence=50, entry_type="some_strategy"):
    return {
        "instrument": instrument,
        "entry_time": f"2026-06-15T{hour:02d}:30:00+00:00",
        "direction": direction,
        "regime": json.dumps({"regime": regime, "range_sub": None}),
        "confidence": confidence,
        "entry_type": entry_type,
    }


# ── 時刻境界 ──────────────────────────────────────────────
@pytest.mark.parametrize("hour,expected", [(0, True), (6, True), (7, False), (12, False)])
def test_b1_eurusd_tokyo_hour_boundary(hour, expected):
    assert BLOCK_BY_ID["B1"](row(instrument="EUR_USD", hour=hour)) is expected


@pytest.mark.parametrize("hour,expected", [(16, False), (17, True), (23, True)])
def test_b2_eurusd_late_ny_hour_boundary(hour, expected):
    assert BLOCK_BY_ID["B2"](row(instrument="EUR_USD", hour=hour)) is expected


def test_b2_exempts_weekend_gap_fade():
    """pre-reg §1: weekend_gap_fade は日曜 open が定義上 Late-NY 窓内のため免除."""
    assert BLOCK_BY_ID["B2"](row(instrument="EUR_USD", hour=21)) is True
    assert BLOCK_BY_ID["B2"](
        row(instrument="EUR_USD", hour=21,
            entry_type=M.WEEKEND_GAP_FADE_ENTRY_TYPE)) is False


@pytest.mark.parametrize("hour,expected", [(10, False), (11, True), (12, False)])
def test_b6_h11_eurusd(hour, expected):
    assert BLOCK_BY_ID["B6"](row(instrument="EUR_USD", hour=hour)) is expected


@pytest.mark.parametrize("hour,expected", [(12, False), (13, True), (14, False)])
def test_b7_h13_usdjpy(hour, expected):
    assert BLOCK_BY_ID["B7"](row(instrument="USD_JPY", hour=hour)) is expected


@pytest.mark.parametrize("hour,expected",
                         [(15, False), (16, True), (20, True), (21, False)])
def test_b8_h16_20_usdjpy(hour, expected):
    assert BLOCK_BY_ID["B8"](row(instrument="USD_JPY", hour=hour)) is expected


@pytest.mark.parametrize("hour,expected",
                         [(6, False), (7, True), (8, True), (9, False)])
def test_b10_h7_8_eurusd(hour, expected):
    assert BLOCK_BY_ID["B10"](row(instrument="EUR_USD", hour=hour)) is expected


def test_hour_blocks_are_instrument_scoped():
    """H13 は USD_JPY 限定 — 他ペアに漏れない."""
    assert BLOCK_BY_ID["B7"](row(instrument="EUR_USD", hour=13)) is False
    assert BLOCK_BY_ID["B8"](row(instrument="EUR_JPY", hour=18)) is False
    assert BLOCK_BY_ID["B6"](row(instrument="USD_JPY", hour=11)) is False


# ── confidence 境界 ────────────────────────────────────────
@pytest.mark.parametrize("conf,expected", [(64, True), (65, False)])
def test_b4_range_sell_conf_boundary(conf, expected):
    assert BLOCK_BY_ID["B4"](
        row(regime="RANGE", direction="SELL", confidence=conf)) is expected


@pytest.mark.parametrize("conf,expected", [(64, True), (65, False)])
def test_b5_trend_bull_buy_conf_boundary(conf, expected):
    assert BLOCK_BY_ID["B5"](
        row(regime="TREND_BULL", direction="BUY", confidence=conf)) is expected


@pytest.mark.parametrize("conf,expected", [(69, True), (70, False)])
def test_b9_buy_trend_bear_conf_boundary(conf, expected):
    """B9 だけ閾値が 70 — 65 と取り違えると静かにズレる."""
    assert BLOCK_BY_ID["B9"](
        row(regime="TREND_BEAR", direction="BUY", confidence=conf)) is expected


def test_b5_mr_exempt_strategies_pass():
    """MR 戦略 (押し目買い) は TREND_BULL BUY ブロックの免除対象."""
    assert BLOCK_BY_ID["B5"](
        row(regime="TREND_BULL", direction="BUY", confidence=50,
            entry_type="dt_momentum")) is True
    for et in M.TREND_BULL_MR_EXEMPT:
        assert BLOCK_BY_ID["B5"](
            row(regime="TREND_BULL", direction="BUY", confidence=50,
                entry_type=et)) is False, et


# ── regime の読み出し経路 ────────────────────────────────────
def test_regime_read_path_matches_demo_db():
    """`json.loads(row['regime']).get('regime')` — demo_db.py:2135-2136 と同一経路.

    engine 側は `sig['regime']['regime']` (demo_trader.py:5139)。
    dict でも JSON 文字列でも同じ値を返すことを pin する。
    """
    as_str = row(regime="TREND_BEAR")
    as_dict = dict(as_str, regime={"regime": "TREND_BEAR"})
    assert M._regime_type(as_str) == "TREND_BEAR"
    assert M._regime_type(as_dict) == "TREND_BEAR"
    assert M._regime_type(dict(as_str, regime=None)) is None
    assert M._regime_type(dict(as_str, regime="not json")) is None


# ── データ衛生 (pre-reg §2) ─────────────────────────────────
def test_clean_rows_applies_prereg_exclusions():
    base = dict(row(), outcome="WIN", pnl_pips=1.0, dedup_violation=0)
    assert len(M.clean_rows([base])) == 1
    assert M.clean_rows([dict(base, dedup_violation=1)]) == []
    assert M.clean_rows([dict(base, instrument="XAU_USD")]) == []
    assert M.clean_rows([dict(base, outcome="OPEN")]) == []
    assert M.clean_rows([dict(base, pnl_pips=None)]) == []


def test_is_live_uses_oanda_trade_id_not_is_shadow():
    """MEMORY feedback_live_vs_shadow_strict_separation: is_shadow==0 単独では判定しない."""
    assert M.is_live({"oanda_trade_id": "12345", "is_shadow": 1}) is True
    assert M.is_live({"oanda_trade_id": "", "is_shadow": 0}) is False
    assert M.is_live({"is_shadow": 0}) is False


def test_bonferroni_alpha_matches_block_count():
    """m は実際のブロック数と一致していなければならない (片方だけ増やす事故の pin)."""
    assert len(M.BLOCKS) == M.BONFERRONI_M
    assert M.ALPHA == pytest.approx(0.05 / len(M.BLOCKS))


def test_module_import_has_no_side_effects():
    """tools/*.py はスクリプトかつライブラリ — トップレベル副作用禁止.

    MEMORY: モジュールトップの os.environ / os.chdir / parse_args / Thread.start は禁止。
    再 import しても例外なく通ることで pin する。
    """
    importlib.reload(M)
    assert M.WINDOW_FROM == "2026-04-15"
    assert M.WINDOW_TO == "2026-09-01"


# ── 層別 count-only 読み手 (2026-12-02、registry alpha-scan-b7-b8-livecell-recheck 先行条件 (i)) ──
def _closed(**kw):
    base = dict(row(), outcome="WIN", pnl_pips=1.0, dedup_violation=0, oanda_trade_id="")
    base.update(kw)
    return base


def test_in_window_is_inclusive_on_both_ends_like_api_date_to():
    """API は date_to+T23:59:59 で包含 (demo_db.get_trade_log) — cache 側も同じ意味."""
    rows = [_closed(entry_time=f"2026-09-0{d}T23:59:00+00:00") for d in (1, 2, 3)]
    got = {r["entry_time"][:10] for r in M.in_window(rows, "2026-09-01", "2026-09-02")}
    assert got == {"2026-09-01", "2026-09-02"}
    # entry_time が読めない行は窓に入らない
    assert M.in_window([_closed(entry_time=None)], "2026-01-01", "2026-12-31") == []


def test_in_window_normalizes_to_utc_date():
    """JST 09:00 = UTC 00:00 — 日付境界は UTC で切る (hour と同じ正規化)."""
    r = _closed(entry_time="2026-09-02T08:30:00+09:00")  # = 2026-09-01T23:30Z
    assert M.in_window([r], "2026-09-01", "2026-09-01") == [r]
    assert M.in_window([r], "2026-09-02", "2026-09-02") == []


def test_livecell_2026_09_02_stratum_is_entry_type_match_not_cell():
    """09-02 §7 の層は entry_type 一致 (instrument 非限定) — 陽性対照 462 行はこの定義でのみ再現."""
    spec = M.STRATA["livecell-2026-09-02"]
    assert len(spec["entry_types"]) == 15  # min-lot bypass 9 + kalman 3 + PAIR_PROMOTED 3
    assert spec["cells"] == frozenset()
    # instrument を変えても層に入る
    assert M.stratum_member(_closed(entry_type="donchian_momentum_breakout", instrument="EUR_USD"), spec)
    assert M.stratum_member(_closed(entry_type="kalman_d7_po_dn_flip", instrument="USD_JPY"), spec)
    assert not M.stratum_member(_closed(entry_type="some_strategy"), spec)


def test_stratum_json_cells_match_by_pair(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"name": "frozen-x", "entry_types": ["a"],
                             "cells": [["b", "USD_JPY"]]}))
    name, spec = M.load_stratum_json(str(p))
    assert name == "frozen-x"
    assert M.stratum_member(_closed(entry_type="a", instrument="EUR_USD"), spec)
    assert M.stratum_member(_closed(entry_type="b", instrument="USD_JPY"), spec)
    assert not M.stratum_member(_closed(entry_type="b", instrument="EUR_USD"), spec)
    empty = tmp_path / "e.json"
    empty.write_text(json.dumps({"name": "empty"}))
    with pytest.raises(ValueError):
        M.load_stratum_json(str(empty))


def test_build_counts_counts_block_by_stratum_and_never_reads_outcome(monkeypatch):
    """N のみ。summarize / verdict_for は呼ばれず、出力に outcome 由来のキーが無い."""
    def _boom(*a, **k):
        raise AssertionError("outcome 統計が count-only で呼ばれた")
    monkeypatch.setattr(M, "summarize", _boom)
    monkeypatch.setattr(M, "verdict_for", _boom)
    rows = [
        _closed(instrument="USD_JPY", hour=13, entry_type="donchian_momentum_breakout",
                entry_time="2026-10-01T13:00:00+00:00", outcome="LOSS", pnl_pips=-9.0),
        _closed(instrument="USD_JPY", hour=13, entry_type="some_strategy",
                entry_time="2026-10-02T13:00:00+00:00"),
        _closed(instrument="USD_JPY", hour=18, entry_type="vix_carry_unwind",
                entry_time="2026-11-02T18:00:00+00:00"),
        # live 行は shadow 母集団から除外 (厳格分離)
        _closed(instrument="USD_JPY", hour=13, entry_type="donchian_momentum_breakout",
                entry_time="2026-10-03T13:00:00+00:00", oanda_trade_id="99"),
    ]
    rep = M.build_counts(rows, {"livecell-2026-09-02": M.STRATA["livecell-2026-09-02"]})
    assert rep["count_only"] is True
    assert (rep["n_window"], rep["n_shadow"], rep["n_live"]) == (4, 3, 1)
    by = {b["block"]: b for b in rep["blocks"]}
    assert by["B7"]["n_shadow"] == 2 and by["B7"]["strata"]["livecell-2026-09-02"] == 1
    assert by["B8"]["n_shadow"] == 1 and by["B8"]["strata"]["livecell-2026-09-02"] == 1
    st = rep["strata"]["livecell-2026-09-02"]
    assert st["n_shadow"] == 2
    assert st["by_month"] == {"2026-10": 1, "2026-11": 1}
    forbidden = {"wr", "ev_gross", "ev_net", "p_neg_net", "ci_net_lo", "verdict"}
    assert not (forbidden & set(json.dumps(rep)
                                .replace('"', " ").replace(":", " ").split()))


def test_main_refuses_outcome_stats_outside_frozen_window(tmp_path, capsys):
    """凍結窓の外で outcome 統計を出す経路は fail-closed (現データでの再測定は禁止)."""
    cache = tmp_path / "c.json"
    cache.write_text(json.dumps({"window": [_closed(entry_time="2026-10-01T13:00:00+00:00")],
                                 "calib": [], "window_from": "2026-04-15",
                                 "window_to": "2026-12-02"}))
    rc = M.main(["--cache", str(cache), "--window-to", "2026-12-02"])
    assert rc == 2
    assert "refused" in capsys.readouterr().err
    # count-only は通り、stdout に outcome 由来の語が出ない
    rc = M.main(["--cache", str(cache), "--window-to", "2026-12-02",
                 "--count-only", "--stratum", "livecell-2026-09-02"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "COUNT-ONLY" in out
    for word in ("WR", "EVnet", "EVgr", "verdict", "PREMISE"):
        assert word not in out


def test_main_default_window_is_frozen_prereg_window(tmp_path, capsys):
    """既定の窓は pre-reg §2 凍結値 — 既存の呼び出しは挙動不変 (outcome 表が出る)."""
    cache = tmp_path / "c.json"
    cache.write_text(json.dumps({"window": [_closed(entry_time="2026-06-15T13:00:00+00:00")],
                                 "calib": [_closed(entry_time="2026-04-10T13:00:00+00:00")]}))
    assert M.main(["--cache", str(cache)]) == 0
    assert "## P1/P2" in capsys.readouterr().out


def test_main_refuses_window_outside_cache_coverage(tmp_path, capsys):
    """PR #395 Codex P2: 凍結窓で fetch した cache に広い窓を渡すと欠けた日付が 0 行に見える.

    metadata の無い旧 cache は凍結窓扱い、metadata ありは記録された被覆で判定する。
    """
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"window": [_closed(entry_time="2026-06-15T13:00:00+00:00")],
                                  "calib": []}))
    rc = M.main(["--cache", str(legacy), "--window-to", "2026-12-02",
                 "--count-only", "--stratum", "livecell-2026-09-02"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "refused" in err and "2026-09-01" in err and "--fetch" in err
    # 凍結窓そのものは旧 cache でも通る
    assert M.main(["--cache", str(legacy), "--count-only",
                   "--stratum", "livecell-2026-09-02"]) == 0
    capsys.readouterr()
    # metadata ありで被覆が狭い cache も拒否
    narrow = tmp_path / "narrow.json"
    narrow.write_text(json.dumps({"window": [], "calib": [], "window_from": "2026-09-02",
                                  "window_to": "2026-10-31"}))
    rc = M.main(["--cache", str(narrow), "--window-from", "2026-09-02",
                 "--window-to", "2026-12-02", "--count-only",
                 "--stratum", "livecell-2026-09-02"])
    assert rc == 2
    assert "2026-10-31" in capsys.readouterr().err
    # 被覆内の部分窓は通る
    assert M.main(["--cache", str(narrow), "--window-from", "2026-09-02",
                   "--window-to", "2026-10-15", "--count-only",
                   "--stratum", "livecell-2026-09-02"]) == 0
