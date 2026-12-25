# -*- coding: utf-8 -*-
"""tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py の性質 pin (全てオフライン、API 非接触)。

pin する性質:
  - verdict 母集団 = shadow ∧ closed ∧ unique (dedup_violation != 1) ∧ 当該セルのみ
  - 凍結 grid は round-1 checkpoint の探索窓 N=19 から round-2 §2(ii) と同形で導出され、
    値は事前宣言 (TP 24/35/52、SL 14/21/28、ratio 1.711) と一致する
  - entry bar = entry_time を含む bar (start ≤ ts)
  - forward MFE/MAE は [pos, pos+h] の h+1 bars、BUY/SELL 対称
  - first_touch は round-2 判定器と同一結果 (SL 優先 / timeout)
  - gate 合成: 全充足で PASS、1 つでも欠ければ FAIL、recon share > 10% は INVALID
  - analyze(): ep が bar 範囲外の行は recon_fail に数えて除外 (fail-loud)
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import pytest

from tools import ws3_t11_anti_hunt_usdjpy_oos_verdict as v

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _row(**kw):
    base = {"entry_type": "sr_anti_hunt_bounce", "instrument": "USD_JPY", "is_shadow": 1,
            "pnl_pips": -1.0, "dedup_violation": 0, "direction": "BUY",
            "entry_price": 150.0, "entry_time": "2026-08-01T10:07:00+00:00"}
    base.update(kw)
    return base


def test_verdict_row_filter_is_shadow_closed_unique_cell_only():
    assert v.is_verdict_row(_row())
    assert not v.is_verdict_row(_row(dedup_violation=1))
    assert not v.is_verdict_row(_row(pnl_pips=None))
    assert not v.is_verdict_row(_row(is_shadow=0))
    assert not v.is_verdict_row(_row(instrument="EUR_JPY"))
    assert not v.is_verdict_row(_row(entry_type="sr_fib_confluence"))
    assert not v.is_verdict_row(_row(direction=None))


def test_frozen_grid_matches_declaration_from_real_checkpoint():
    ck = json.load(open(v.R1_CHECKPOINT))
    g = v.freeze_grid(ck, 24)
    assert g["n_explore"] == 19
    assert g["tp_grid"] == [24, 35, 52]
    assert g["sl_grid"] == [14, 21, 28]
    assert g["explore_ratio_h"] == pytest.approx(1.711, abs=1e-3)


def test_freeze_grid_rounding_and_floor():
    rows = [{"entry_type": "sr_anti_hunt_bounce", "pair": "USD_JPY",
             "mfe_24": m, "mae_24": a} for m, a in [(0.2, 0.3), (0.4, 0.3), (0.6, 0.3)]]
    g = v.freeze_grid(rows, 24)
    assert g["tp_grid"] == [1, 1, 1] and g["sl_grid"] == [1, 1, 1]


def _df(n=200, start="2026-08-01 09:00", base=150.0):
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    close = base + np.cumsum(np.full(n, 0.01))  # 1 pip/bar 単調上昇
    return pd.DataFrame({"Open": close - 0.005, "High": close + 0.02,
                         "Low": close - 0.02, "Close": close, "Volume": 1.0}, index=idx)


def test_entry_bar_is_bar_containing_entry_time():
    df = _df()
    ts = pd.Timestamp("2026-08-01 10:07:00", tz="UTC")  # bar 10:00 の内側
    pos = v.entry_bar_pos(df.index, ts)
    assert df.index[pos] == pd.Timestamp("2026-08-01 10:00:00", tz="UTC")
    ts2 = pd.Timestamp("2026-08-01 10:15:00", tz="UTC")  # 境界ちょうどはその bar
    assert df.index[v.entry_bar_pos(df.index, ts2)] == ts2


def test_forward_mfe_mae_symmetric_and_window_h_plus_1():
    df = _df()
    hi, lo = df["High"].values, df["Low"].values
    pos = 10
    ep = float(df["Close"].values[pos])
    mfe_b, mae_b = v.forward_mfe_mae(hi, lo, pos, "BUY", ep, 24)
    mfe_s, mae_s = v.forward_mfe_mae(hi, lo, pos, "SELL", ep, 24)
    # 単調上昇: BUY の MFE = High[pos+24]-ep、SELL の MAE はその同値
    assert mfe_b == pytest.approx(hi[pos + 24] - ep)
    assert mae_s == pytest.approx(mfe_b)
    assert mae_b == pytest.approx(ep - lo[pos])
    assert mfe_s == pytest.approx(mae_b)
    assert v.forward_mfe_mae(hi, lo, len(hi) + 1, "BUY", ep, 24) == (None, None)


def test_first_touch_identical_to_round2_judge():
    from tools import ws3_round2_oos_verdict as r2
    rng = np.random.default_rng(7)
    for _ in range(50):
        cl = 150 + np.cumsum(rng.normal(0, 0.05, 24))
        hi, lo = cl + rng.uniform(0, 0.05, 24), cl - rng.uniform(0, 0.05, 24)
        for sig in ("BUY", "SELL"):
            a = v.first_touch(hi, lo, cl, 150.0, sig, 0.24, 0.14)
            b = r2.first_touch(hi, lo, cl, 150.0, sig, 0.24, 0.14)
            assert a == b


def _good_s():
    return {"n": 32, "ratio": 1.5, "boot_p": 0.02, "recon_share": 0.0,
            "ev_leg": {"nb3x3_mean_ev": 1.0, "adjacent_positive": "3/4",
                       "lofo_ev": 0.5, "ev_prime_timeout0": 0.1}}


def test_gates_all_pass_then_each_single_failure_fails():
    assert v.evaluate_gates(_good_s())["verdict"] == "PASS"
    for mut in ({"n": 29}, {"ratio": 1.19}, {"boot_p": 0.11}):
        s = _good_s(); s.update(mut)
        assert v.evaluate_gates(s)["verdict"] == "FAIL", mut
    for mut in ({"nb3x3_mean_ev": 0.49}, {"adjacent_positive": "2/4"},
                {"lofo_ev": 0.0}, {"ev_prime_timeout0": -0.01}):
        s = _good_s(); s["ev_leg"].update(mut)
        assert v.evaluate_gates(s)["verdict"] == "FAIL", mut


def test_gates_invalid_when_recon_share_exceeds_10pct():
    s = _good_s(); s["recon_share"] = 0.11
    assert v.evaluate_gates(s)["verdict"] == "INVALID"


def test_analyze_excludes_ep_out_of_bar_as_recon_fail(monkeypatch):
    df = _df(n=400)
    rows = []
    for k in range(40):
        pos = 5 + k * 6
        ts = (df.index[pos] + pd.Timedelta(minutes=7)).isoformat()
        rows.append(_row(entry_time=ts, entry_price=float(df["Close"].values[pos]),
                         direction="BUY" if k % 2 else "SELL"))
    rows[0]["entry_price"] = 999.0  # bar 範囲外 → recon_fail
    frozen = {"rows": rows, "n_verdict": len(rows), "primary_h": 24, "cell": "x",
              "grid": {"tp_grid": [24, 35, 52], "sl_grid": [14, 21, 28], "explore_ratio_h": 1.711},
              "friction_rt_pips": 2.14}
    monkeypatch.setattr(v, "HORIZONS", [6, 24])
    s = v.analyze(frozen, df)
    assert s["recon_fail"] == 1 and s["recon_reasons"] == {"ep_out_of_bar": 1}
    assert s["n"] == 39
    assert set(s["ev_leg"]["configs"]) == {f"tp{t}_sl{l}" for t in (24, 35, 52) for l in (14, 21, 28)}
    assert s["ev_leg"]["n_sim"] == 39 and len(s["ev_leg"]["fold_ev"]) == 3
    assert "realized_shadow" in s and s["realized_shadow"]["n"] == 39


def test_freeze_keeps_cell_keys_so_verdict_rows_survive(monkeypatch, tmp_path):
    """freeze が entry_type / instrument を落とすと verdict 母集団が 0 になる (12-25 初回 freeze で実測)。"""
    rows = [_row(id=i, trade_id=f"t{i}") for i in range(3)] + [_row(id=9, dedup_violation=1)]
    import types
    fake = types.SimpleNamespace(fetch_trades_window=lambda since, base: rows)
    monkeypatch.setitem(__import__("sys").modules, "prereg_trigger_watch", fake)
    monkeypatch.setattr(v, "FROZEN", str(tmp_path / "f.json"))
    out = v.run_freeze("http://x")
    assert out["n_contract_count"] == 4 and out["n_verdict"] == 3 and out["n_dedup_excluded"] == 1
    assert all("entry_type" in r and "instrument" in r for r in out["rows"])


def test_analyze_invalid_sample_returns_before_any_outcome_statistics():
    """recon_fail が 10% 超なら ratio / bootstrap / EV grid を計算も出力もしない (§1.5 の前提)。"""
    df = _df(n=400)
    rows = []
    for k in range(20):
        pos = 5 + k * 6
        ts = (df.index[pos] + pd.Timedelta(minutes=7)).isoformat()
        rows.append(_row(entry_time=ts, entry_price=float(df["Close"].values[pos])))
    for r in rows[:3]:
        r["entry_price"] = 999.0  # 3/20 = 15% > 10%
    frozen = {"rows": rows, "n_verdict": len(rows), "primary_h": 24, "cell": "x",
              "grid": {"tp_grid": [24, 35, 52], "sl_grid": [14, 21, 28], "explore_ratio_h": 1.711},
              "friction_rt_pips": 2.14}
    s = v.analyze(frozen, df)
    assert s["invalid"] is True and s["recon_fail"] == 3
    for k in ("ratio", "boot_p", "ev_leg", "horizon_table", "realized_shadow", "entries"):
        assert k not in s, k
    assert v.evaluate_gates(s)["verdict"] == "INVALID"


def test_analyze_reports_next_bar_sensitivity_for_both_legs(monkeypatch):
    df = _df(n=400)
    rows = []
    for k in range(32):
        pos = 5 + k * 6
        ts = (df.index[pos] + pd.Timedelta(minutes=7)).isoformat()
        rows.append(_row(entry_time=ts, entry_price=float(df["Close"].values[pos])))
    frozen = {"rows": rows, "n_verdict": len(rows), "primary_h": 24, "cell": "x",
              "grid": {"tp_grid": [24, 35, 52], "sl_grid": [14, 21, 28], "explore_ratio_h": 1.711},
              "friction_rt_pips": 2.14}
    monkeypatch.setattr(v, "HORIZONS", [24])
    s = v.analyze(frozen, df)
    assert s["prefill_seconds"]["max"] == 420.0
    assert "sensitivity_next_bar_ratio_h24" in s
    nb = s["sensitivity_next_bar_ev_leg"]
    assert nb["n_sim"] == 32 and len(nb["configs"]) == 9
