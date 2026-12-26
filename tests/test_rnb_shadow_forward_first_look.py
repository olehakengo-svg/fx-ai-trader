# -*- coding: utf-8 -*-
"""tools/rnb_shadow_forward_first_look.py の性質 pin (全てオフライン、API 非接触)。

pin する性質:
  - 母集団関数は棄却側監視 rnb_shadow_demote_gate.filter_gate_population と同一 (厳格 shadow)
  - Wilson hi は demote gate の wilson_hi と同式 / lo は対称
  - decide(): LOCK §9.1 の 3 分岐を境界の厳密性込みで写像 (棄却 → 採用 → CONTINUE)、
    N<41 は INSUFFICIENT_N、両境界は排他
  - net EV = gross − 2.14 (pnl_pips は mid-to-mid gross)
  - 宣言 N 標本 = entry_time 昇順の先頭 41 行
  - 層別: marker `[SHADOW_RELAX] <gate>` 一次 / デプロイ build 開始〜live の境界帯は別層
  - freeze は outcome 統計 (wr / ev / wins) を一切書かない (件数と行だけ)
  - verdict は sha256 不一致で判定しない
"""
from __future__ import annotations

import json

import pytest

from tools import rnb_shadow_demote_gate as gate
from tools import rnb_shadow_forward_first_look as fl


@pytest.fixture(autouse=True)
def _never_touch_real_frozen_files(tmp_path, monkeypatch):
    """全テストで出力先を tmp に逃がす — 実凍結ファイル (raw/audits/*_entries.json) を
    テストが上書きした事故 (2026-12-26、73 行 → 3 行) の再発防止。"""
    monkeypatch.setattr(fl, "FROZEN", str(tmp_path / "frozen.json"))
    monkeypatch.setattr(fl, "OUT_JSON", str(tmp_path / "out.json"))
    monkeypatch.setattr(fl, "OUT_MD", str(tmp_path / "out.md"))
    monkeypatch.setattr(fl, "AUDIT_DIR", str(tmp_path))


def _row(pnl=1.0, t="2026-10-01T10:00:00+00:00", reasons=None, **kw):
    base = {"id": None, "trade_id": "x", "entry_type": "rnb_support_bounce",
            "instrument": "USD_JPY", "direction": "BUY", "mode": "rnb_usdjpy",
            "status": "CLOSED", "is_shadow": 1, "oanda_trade_id": "",
            "dedup_violation": 0, "entry_time": t, "exit_time": t,
            "entry_price": 150.0, "exit_price": 150.0 + pnl / 100, "pnl_pips": pnl,
            "close_reason": "TP" if pnl > 0 else "SL", "reasons": reasons or []}
    base.update(kw)
    return base


def test_population_function_is_the_demote_gate_one():
    assert fl.run_freeze.__code__.co_names  # import happens inside run_freeze
    rows = [_row(), _row(dedup_violation=1), _row(oanda_trade_id="1"), _row(is_shadow=0),
            _row(status="OPEN"), _row(direction="SELL")]
    kept, exc = gate.filter_gate_population(rows)
    out = fl.run_freeze("http://unused", trades=rows)
    assert out["n_strict"] == len(kept) == 1
    assert out["excluded"] == exc
    assert out["excluded"]["dedup_violation"] == 1
    assert out["excluded"]["ambiguous_shadow_with_fill"] == 1


def test_wilson_hi_matches_demote_gate_and_lo_is_symmetric():
    for wins, n in [(40, 73), (6, 30), (12, 30), (0, 10), (10, 10)]:
        lo, hi = fl.wilson(wins, n)
        assert hi == pytest.approx(gate.wilson_hi(wins, n))
        lo2, hi2 = fl.wilson(n - wins, n)
        assert lo == pytest.approx(1 - hi2) and hi == pytest.approx(1 - lo2)


def test_decide_three_branches_and_strict_boundaries():
    # 棄却: 30 行 6 勝 → Wilson_hi 0.373 < 0.429 (N≥41 に揃えるため 41 行 8 勝)
    r = fl.decide(41, 8, -5.0)
    assert r["state"] == "REJECT_BOUNDARY" and r["wilson_hi"] < 0.429
    # 採用: 100 行 60 勝 → Wilson_lo 0.502 > 0.49 ∧ net EV > 0
    r = fl.decide(100, 60, 0.5)
    assert r["state"] == "ADOPT_BOUNDARY" and r["wilson_lo"] > 0.49
    # 採用境界は net EV > 0 も必要 (WR だけでは不可)
    assert fl.decide(100, 60, 0.0)["state"] == "CONTINUE_TO_82"
    assert fl.decide(100, 60, -0.1)["state"] == "CONTINUE_TO_82"
    # CONTINUE: 実測 73/40 相当
    r = fl.decide(73, 40, 1.0)
    assert r["state"] == "CONTINUE_TO_82"
    assert r["wilson_lo"] < 0.49 < r["wilson_hi"]
    # N<41 は資格なし
    assert fl.decide(40, 30, 5.0)["state"] == "INSUFFICIENT_N"
    # 境界の厳密性: Wilson_lo がちょうど閾値なら不採用 (> が必要)
    assert fl.decide(100, 60, 1.0, lo_adopt=fl.wilson(60, 100)[0])["state"] == "CONTINUE_TO_82"
    assert fl.decide(41, 8, -5.0, hi_reject=fl.wilson(8, 41)[1])["state"] == "CONTINUE_TO_82"


def test_reject_and_adopt_are_mutually_exclusive_over_grid():
    for n in (41, 60, 82, 120):
        for w in range(n + 1):
            lo, hi = fl.wilson(w, n)
            assert not (hi < fl.WILSON_HI_REJECT and lo > fl.WILSON_LO_ADOPT)


def test_net_ev_is_gross_minus_friction():
    rows = [_row(5.0), _row(-3.0), _row(2.0), _row(-1.0), _row(0.5)]
    s = fl.stats(rows, boot=False)
    assert s["gross_ev"] == pytest.approx(0.7)
    assert s["net_ev"] == pytest.approx(0.7 - 2.14)
    assert s["wins"] == 3 and s["losses"] == 2 and s["n"] == 5
    assert s["sum_net"] == pytest.approx(3.5 - 2.14 * 5)


def test_declared_subset_is_first_41_by_entry_time():
    rows = [_row(1.0, t=f"2026-10-{(i % 28) + 1:02d}T{i // 28:02d}:00:00+00:00", id=i)
            for i in range(73)]
    import random
    random.Random(1).shuffle(rows)
    sub = fl.declared_subset(rows)
    assert len(sub) == 41
    times = [r["entry_time"] for r in sub]
    assert times == sorted(times)
    assert max(times) <= min(r["entry_time"] for r in rows if r not in sub)


def test_relax_marker_and_deploy_strata():
    assert fl.relax_gates(["✅ RNB support", "[SHADOW_RELAX] mtf_strong_bias"]) == ["mtf_strong_bias"]
    assert fl.relax_gates(json.dumps(["[SHADOW_RELAX] velocity_down", "[SHADOW_RELAX] 1h_rr_low"])) == \
        ["velocity_down", "1h_rr_low"]
    assert fl.relax_gates(None) == [] and fl.relax_gates("plain") == []
    assert fl.deploy_stratum("2026-09-11T10:42:00+00:00") == "pre_deploy"
    assert fl.deploy_stratum("2026-09-22T20:05:50+00:00") == "boundary_band"
    assert fl.deploy_stratum("2026-09-22T20:06:42+00:00") == "post_deploy"
    assert fl.deploy_stratum("2026-12-22T15:40:31.956261+00:00") == "post_deploy"
    rows = [_row(1.0, t="2026-09-11T10:42:00+00:00"),
            _row(-1.0, t="2026-10-01T10:00:00+00:00", reasons=["[SHADOW_RELAX] mtf_strong_bias"]),
            _row(2.0, t="2026-10-02T10:00:00+00:00")]
    out = fl.run_freeze("http://unused", trades=rows)
    sc = out["strata_counts"]
    assert sc["marker_yes"] == 1 and sc["marker_no"] == 2
    assert sc["pre_deploy"] == 1 and sc["post_deploy"] == 2
    assert sc["marker_no__pre_deploy"] == 1 and sc["marker_yes__post_deploy"] == 1
    assert out["relax_gate_counts"] == {"mtf_strong_bias": 1}


def test_freeze_writes_counts_only_no_outcome_statistics(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, "FROZEN", str(tmp_path / "frozen.json"))
    rows = [_row(1.0, t=f"2026-10-{i + 1:02d}T10:00:00+00:00") for i in range(5)]
    out = fl.run_freeze("http://unused", trades=rows)
    top = {k for k in out if k != "rows"}
    for banned in ("wins", "wr", "wilson_lo", "wilson_hi", "gross_ev", "net_ev", "decision", "state"):
        assert banned not in top
    assert out["n_strict"] == 5 and out["declared_n_reached_at"] is None
    saved = json.load(open(fl.FROZEN))
    assert saved["rows_sha256"] == out["rows_sha256"]


def test_declared_n_reached_at_is_41st_entry_time(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, "FROZEN", str(tmp_path / "frozen.json"))
    rows = [_row(1.0, t=f"2026-{10 + i // 28:02d}-{(i % 28) + 1:02d}T10:00:00+00:00") for i in range(50)]
    out = fl.run_freeze("http://unused", trades=rows)
    assert out["declared_n_reached_at"] == sorted(r["entry_time"] for r in rows)[40]


def test_verdict_refuses_tampered_frozen_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, "FROZEN", str(tmp_path / "frozen.json"))
    rows = [_row(1.0 if i % 2 else -1.0, t=f"2026-{10 + i // 28:02d}-{(i % 28) + 1:02d}T10:00:00+00:00")
            for i in range(45)]
    frozen = fl.run_freeze("http://unused", trades=rows)
    frozen["rows"][0]["pnl_pips"] = 99.0
    with pytest.raises(SystemExit):
        fl.analyze(frozen)


def test_analyze_end_to_end_continue_case(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, "FROZEN", str(tmp_path / "frozen.json"))
    monkeypatch.setattr(fl, "BOOT_B", 200)
    rows = [_row(3.0 if i % 2 else -2.0, t=f"2026-{10 + i // 28:02d}-{(i % 28) + 1:02d}T10:00:00+00:00",
                 reasons=(["[SHADOW_RELAX] mtf_strong_bias"] if i % 3 == 0 else []))
            for i in range(73)]
    frozen = fl.run_freeze("http://unused", trades=rows)
    res = fl.analyze(frozen)
    assert res["primary"]["n"] == 73
    assert res["decision"]["state"] in ("CONTINUE_TO_82", "ADOPT_BOUNDARY", "REJECT_BOUNDARY")
    assert res["declared_subset"]["stats"]["n"] == 41
    assert set(res["strata"]) >= {"marker_yes", "marker_no", "post_deploy"}
    md = fl.render_md(res)
    assert "first look" in md and "marker 無し" in md and "2026-10" in md


def test_analyze_invalid_population_returns_before_any_statistics(monkeypatch):
    """§1.4 (Codex P2, PR #441): 凍結時の除外計数に ambiguous_shadow_with_fill / pnl_missing が
    1 件でもあれば統計を計算せず INVALID で早期 return する。"""
    calls = []
    monkeypatch.setattr(fl, "stats", lambda *a, **k: calls.append(1) or {"n": 0})
    rows = [_row(1.0 if i % 2 else -1.0, t=f"2026-{10 + i // 28:02d}-{(i % 28) + 1:02d}T10:00:00+00:00")
            for i in range(45)]
    good = fl.run_freeze("http://unused", trades=rows)
    for key in ("ambiguous_shadow_with_fill", "pnl_missing"):
        bad = dict(good)
        bad["excluded"] = dict(good["excluded"], **{key: 1})
        res = fl.analyze(bad)
        assert res["decision"]["state"] == "INVALID" and key in res["decision"]["detail"]
        assert "primary" not in res and calls == []
        assert "INVALID" in fl.render_md(res)
    # 実データ経路: fill id 付き shadow 行が混ざると freeze の計数に乗り、verdict は INVALID
    tainted = rows + [_row(5.0, t="2026-12-01T10:00:00+00:00", oanda_trade_id="OANDA-9")]
    frozen = fl.run_freeze("http://unused", trades=tainted)
    assert frozen["excluded"]["ambiguous_shadow_with_fill"] == 1
    assert fl.analyze(frozen)["decision"]["state"] == "INVALID" and calls == []
    # 対照: 除外 0 なら統計へ進む
    monkeypatch.undo()
    assert fl.analyze(good)["decision"]["state"] != "INVALID"
