"""scripts/trade_monitor.py — block_counts detector re-definition pins (rule:R3, 2026-12-08).

The legacy detector (`status.block_counts[k] > 200`) was vacuous: the counter is
a per-tick accumulator since the last restart (app.py /api/demo/block-counts
docstring), so every designed, per-tick re-evaluated gate (R2 demote registry,
same-bar dedup, rnb WAIT ticks, ...) crosses 200 within hours. 453 of 693
alerts ever sent (61 of 65 in Nov-Dec 2026) carried nothing else, each one
paid for an LLM "diagnosis" that confabulated a cause, and the text was
committed into knowledge-base/raw/trade-logs/*-monitor.md.
KB: wiki/decisions/trade-monitor-block-counts-vacuous-2026-12-08.md

Pins:
  (1) positive control — a real 2026-12-08 production snapshot (the 17 keys
      > 200 and tick_counts) no longer alerts, and the designed gates are
      reported (not silently dropped);
  (2) counterfactual — with the structural declaration emptied the same
      snapshot alerts, so the declaration is load-bearing;
  (3) a non-designed gate that blocks ~every tick of a mode alerts with the
      ratio in the message; the same gate at a count the legacy rule would
      have flagged (300 > 200) but a low tick share does not;
  (4) source precedence — the full endpoint beats the truncated status view,
      and the fallback is named in notes; missing tick_counts skips the
      judgement loudly instead of inventing a threshold.
"""
from __future__ import annotations

import scripts.trade_monitor as tm

# /api/demo/status + /api/demo/block-counts, 2026-12-08T02:35Z (pid 96, since
# the 12-07 01:27Z deploy). Only the keys the legacy rule would have alerted on.
SNAPSHOT_COUNTS = {
    "rnb_usdjpy:no_signal": 2723,
    "scalp:r2_shadow_demoted_cell": 1310,
    "scalp_eur:r2_shadow_demoted_cell": 1008,
    "daytrade:order_bar_dedup": 639,
    "scalp_5m_eur:r2_shadow_demoted_cell": 595,
    "scalp_5m_gbp:r2_shadow_demoted_cell": 595,
    "scalp_5m:r2_shadow_demoted_cell": 584,
    "daytrade_eur:order_bar_dedup": 470,
    "daytrade_eurgbp:order_bar_dedup": 365,
    "daytrade_1h_usdchf:r2_shadow_demoted_cell": 331,
    "daytrade_gbpusd:order_bar_dedup": 309,
    "daytrade_gbpjpy:order_bar_dedup": 236,
    "daytrade:score_gate": 235,
    "daytrade_eurjpy:r2_shadow_demoted_cell": 230,
    "daytrade_eurgbp:conf<30": 209,
    "daytrade_eurjpy:order_bar_dedup": 209,
    "daytrade_audjpy:order_bar_dedup": 205,
    # a few sub-threshold, non-structural keys as they appear in production
    "daytrade_eurjpy:unknown_type:ihs_neckbreak": 24,
    "scalp:spread_guard(3.1>3.0)": 16,
}
SNAPSHOT_TICKS = {
    "daytrade": 2692, "daytrade_1h_usdchf": 1404, "daytrade_audjpy": 2702,
    "daytrade_eur": 2723, "daytrade_eurgbp": 2680, "daytrade_eurjpy": 2725,
    "daytrade_gbpjpy": 2696, "daytrade_gbpusd": 2728, "rnb_usdjpy": 2726,
    "scalp": 6596, "scalp_5m": 2685, "scalp_5m_eur": 2699,
    "scalp_5m_gbp": 2775, "scalp_eur": 6513,
}


def _status(counts=None, ticks=SNAPSHOT_TICKS):
    st = {"tick_counts": dict(ticks)}
    if counts is not None:
        st["block_counts"] = dict(counts)
    return st


def _payload(counts):
    return {"counts": dict(counts), "total": sum(counts.values())}


def test_legacy_rule_would_have_alerted_on_the_snapshot():
    # Documents the defect being fixed: 17 keys > 200, all designed gates.
    over = {k: v for k, v in SNAPSHOT_COUNTS.items() if v > tm.BLOCK_ANOMALY_THRESHOLD}
    assert len(over) == 17
    assert all(tm._block_key_parts(k)[1] in tm.STRUCTURAL_BLOCK_REASONS for k in over)


def test_positive_control_real_snapshot_no_alert_but_reported():
    res = tm.analyze_block_counts(_status(), _payload(SNAPSHOT_COUNTS))
    assert res["issues"] == []
    assert res["source"] == "block-counts"
    # designed gates are kept visible, not folded away
    assert len(res["structural"]) == 17
    assert res["structural"]["rnb_usdjpy:no_signal"] == 2723
    line = tm.format_block_summary(res)
    assert "stuck=0" in line and "structural(>200, not alerted)=17" in line
    assert "rnb_usdjpy:no_signal=2723" in line
    assert res["notes"] == []


def test_counterfactual_structural_declaration_is_load_bearing(monkeypatch):
    monkeypatch.setattr(tm, "STRUCTURAL_BLOCK_REASONS", frozenset())
    res = tm.analyze_block_counts(_status(), _payload(SNAPSHOT_COUNTS))
    # rnb_usdjpy:no_signal 2723 / 2726 ticks and the ~100% dedup/demote keys alert
    assert any("rnb_usdjpy:no_signal" in i for i in res["issues"])
    assert len(res["issues"]) >= 1


def test_non_structural_stuck_gate_alerts_with_ratio():
    counts = dict(SNAPSHOT_COUNTS)
    counts["scalp:spread_gate(4.2>3.0)"] = 6000  # 6000 / 6596 = 91% of scalp ticks
    res = tm.analyze_block_counts(_status(), _payload(counts))
    assert len(res["issues"]) == 1
    msg = res["issues"][0]
    assert "scalp:spread_gate = 6000" in msg and "`scalp:spread_gate(4.2>3.0)`=6000" in msg
    assert "0.91 events/tick" in msg and "6596" in msg
    assert "gate stuck" in msg
    # the numerator is block events, not distinct ticks: say so in the alert
    assert "上限値" in msg


def test_same_reason_split_across_suffixed_keys_is_aggregated():
    # PR #408 Codex P2: `_record_entry_block` keeps suffixes (`unknown_type:<type>`),
    # so one stuck reason can be spread over several keys. 500 + 500 of 1000
    # ticks must read as 100% of the reason, not 50% + 50%.
    counts = dict(SNAPSHOT_COUNTS)
    counts["daytrade_1h:unknown_type:foo"] = 500
    counts["daytrade_1h:unknown_type:bar"] = 500
    ticks = dict(SNAPSHOT_TICKS, daytrade_1h=1000)
    res = tm.analyze_block_counts(_status(ticks=ticks), _payload(counts))
    assert len(res["issues"]) == 1
    msg = res["issues"][0]
    assert "daytrade_1h:unknown_type = 1000" in msg and "1.00 events/tick" in msg
    assert "key 2" in msg and "`daytrade_1h:unknown_type:foo`=500" in msg
    # each key alone (50%) would not have alerted
    single = dict(SNAPSHOT_COUNTS, **{"daytrade_1h:unknown_type:foo": 500})
    assert tm.analyze_block_counts(_status(ticks=ticks), _payload(single))["issues"] == []


def test_events_per_tick_is_labelled_as_upper_bound():
    # PR #408 Codex P2 (2nd round): one tick can evaluate the primary signal
    # and each live_promote_emit item, so a reason can be counted several
    # times per tick while tick_counts increments once. The detector cannot
    # see distinct ticks (no such field in status), so it must not claim a
    # "share of ticks": it reports events/tick and labels it an upper bound.
    counts = dict(SNAPSHOT_COUNTS)
    counts["scalp:drawdown"] = 5300  # e.g. 2 blocks on 40% of 6596 ticks → 0.80 events/tick
    res = tm.analyze_block_counts(_status(), _payload(counts))
    assert len(res["issues"]) == 1
    msg = res["issues"][0]
    assert "events/tick" in msg and "%" not in msg.split("events/tick")[0].split("=")[-1]
    assert "上限値" in msg and "複数回加算" in msg


def test_legacy_threshold_alone_no_longer_alerts():
    counts = dict(SNAPSHOT_COUNTS)
    counts["scalp:spread_gate(4.2>3.0)"] = 300  # legacy: 300 > 200 → alert; now 4.5% of ticks
    res = tm.analyze_block_counts(_status(), _payload(counts))
    assert res["issues"] == []
    assert "scalp:spread_gate(4.2>3.0)" not in res["structural"]


def test_unknown_type_dead_emitter_is_not_an_anomaly():
    # daytrade_eurjpy:unknown_type:ihs_neckbreak = 24 of 2725 ticks: a retired
    # pattern still emitted by app.py and blocked by design, not a stuck gate.
    res = tm.analyze_block_counts(_status(), _payload(SNAPSHOT_COUNTS))
    assert tm._block_key_parts("daytrade_eurjpy:unknown_type:ihs_neckbreak") == (
        "daytrade_eurjpy", "unknown_type")
    assert res["issues"] == []


def test_source_precedence_and_fallback_is_named():
    truncated = {"scalp:spread_gate(4.2>3.0)": 6000}
    # endpoint readable → status.block_counts ignored
    res = tm.analyze_block_counts(_status(counts=truncated), _payload(SNAPSHOT_COUNTS))
    assert res["source"] == "block-counts" and res["issues"] == []
    # endpoint fetch failed → fallback to status view, and say so
    res = tm.analyze_block_counts(_status(counts=truncated), {"_fetch_error": "timeout"})
    assert res["source"] == "status"
    assert any("top-30" in n for n in res["notes"])
    assert len(res["issues"]) == 1
    # neither available → nothing judged, source says so
    res = tm.analyze_block_counts(_status(), {"_fetch_error": "timeout"})
    assert res["source"] == "none" and res["issues"] == [] and res["structural"] == {}


def test_missing_tick_counts_skips_loudly():
    counts = dict(SNAPSHOT_COUNTS)
    counts["scalp:spread_gate(4.2>3.0)"] = 6000
    res = tm.analyze_block_counts({"tick_counts": {}}, _payload(counts))
    assert res["issues"] == []  # no denominator → no invented threshold
    assert any("tick_counts" in n for n in res["notes"])
    assert "tick_counts" in tm.format_block_summary(res)
    # structural reporting does not need the denominator
    assert len(res["structural"]) == 17


def test_check_block_counts_prints_summary(capsys):
    issues = tm.check_block_counts(_status(), _payload(SNAPSHOT_COUNTS))
    assert issues == []
    out = capsys.readouterr().out
    assert "block_counts: source=block-counts stuck=0" in out
