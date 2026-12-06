"""Per-cell Shadow demotion registry for R2 critical cells."""
from __future__ import annotations


# Strategy-level permanent retirement: blocks Shadow emission on ALL
# instruments, including pairs added by future modes (the per-cell entries
# below stopped EUR/GBP/JPY on 2026-05-08, but the daytrade_1h_usdchf
# Phase B-1 slot kept leaking ema_trend_scalp x USD_CHF afterwards).
SHADOW_RETIRED_STRATEGIES = frozenset({
    # 2026-06-12 (rule:R2): edge-factor audit clean N=1,117 — all 8
    # pair x dir cells PF 0.03-0.77, loser MAFE favorable median 0.5p
    # (entry has no predictive power; inverse also fails: gross EV ~ 0),
    # monthly WR 20.8% -> 16.1% -> 6.5%. No salvageable cell, no SIZE
    # lever target. Ref: wiki/learning/edge-factor-audit-2026-06-12-ema-trend-scalp.md
    "ema_trend_scalp",
    # 2026-06-12 (rule:R2): edge-factor audit #2, clean N=780. Thesis is
    # alive but the scalp geometry is arithmetically dead: gross EV
    # +0.5~+0.6p vs friction 1.2-1.5p (24.7% of the 5.2p median TP),
    # BE-WR 40.9% vs actual 35.4%. The same thesis survives at DT
    # geometry as dt_bb_rsi_mr (friction 10.8% of TP, net +1.72, PF
    # 1.61, N=105) which remains the family representative. 12y MASSIVE
    # BT rejected the USD_JPY redesign (PF 0.66, 2026-06-11). Containment
    # kept leaking (E4 -> USD_CHF hourly -> env-bypassable whitelist);
    # this entry closes it structurally.
    # Ref: wiki/learning/edge-factor-audit-2026-06-12-bb-rsi-reversion.md
    "bb_rsi_reversion",
    # 2026-06-12 (rule:R2): edge-factor audit #3, clean N=638. Scalp
    # friction arithmetic again: gross EV +0.59 vs friction 1.49p (29.2%
    # of the 5.1p median TP), BE-WR 41.7% vs actual 29.5%, loser MAFE
    # favorable median 0.2p. ALL 7 pair x dir cells net-negative (LIVE
    # included), monthly net deteriorating, and it was the single
    # biggest active shadow bleeder (30d N=251, -321.7p). Unlike #2
    # there is no surviving sibling to consolidate into — the same
    # thesis at DT geometry (sr_fib_confluence) is gross-NEGATIVE.
    # Ref: wiki/learning/edge-factor-audit-2026-06-12-fib-reversal.md
    "fib_reversal",
    # 2026-06-12 (rule:R2): edge-factor audit #4, clean N=584. Scalp
    # friction arithmetic once more: gross EV +0.58 vs friction 1.71p
    # (23.7% of the 7.2p median TP), BE-WR 35.7% vs actual 25.0%, loser
    # MAFE favorable median 0.2p, SL_HIT 56.2%. ALL 8 pair x dir cells
    # net-negative (USD_CHF BUY +0.35 is N=12 Wilson 0.138 noise). No
    # consolidation target: the SR-weight redesign survivor is the
    # DIFFERENT anti-hunt thesis (sr_anti_hunt_bounce, 30d +0.40), and
    # the DT channel-reversal (dt_sr_channel_reversal) is itself net
    # -1.07 (gross +2.25 friction-killed at 3.32p — a separate
    # pair-restriction hypothesis, not a current survivor). Still
    # leaking GBP_USD/USD_CHF via the per-cell registry gap (only
    # EUR_USD/USD_JPY were listed).
    # Ref: wiki/learning/edge-factor-audit-2026-06-12-sr-channel-reversal.md
    "sr_channel_reversal",
    # 2026-06-12 (rule:R2): edge-factor audit #5, clean N=453. First
    # gross-NEGATIVE aggregate of the series (-0.86p), but decomposition
    # shows it is not uniform: 96% of the -1354p shadow bleed is 4 JPY
    # cells (GBP_JPY/USD_JPY/EUR_JPY SELL+BUY, gross -4~-7.5p with 4-5p
    # cross friction) which the per-cell registry ALREADY stopped on
    # 2026-05-06/08 (confirmed not leaking). Post-JPY-stop the major-pair
    # remainder is near-breakeven but still 30d gross-negative (-0.50);
    # no cell clears Wilson_lo > BE-WR 0.324 (best EUR_USD BUY +0.54
    # Wilson 0.285). Inverse fails (inverse net -1.42). BUY-major shows
    # gross +1.85 (EUR_USD/GBP_USD BUY) friction-compressed to ~breakeven
    # at 15m (friction 8.7% of TP) — logged as a "fib-confluence
    # BUY-major-only" redesign hypothesis, NOT promotable now. Different
    # thesis from the SR survivor sr_anti_hunt_bounce.
    # Ref: wiki/learning/edge-factor-audit-2026-06-12-sr-fib-confluence.md
    "sr_fib_confluence",
})


SHADOW_DEMOTED_CELLS = frozenset({
    # 2026-08-05 (rule:R2): R2 shadow-promote alert batch. 10 cells CRITICAL
    # (N>=30, EV<0, 30d) persistently across the 2026-08-03..08-05 alert
    # series (sr_break_retest x GBP_JPY entered CRITICAL 08-04 on N-crossing
    # with EV -6.3..-7.4 throughout). Cell-level stop chosen over strategy
    # env-var removal: the same strategies keep emitting on their
    # non-CRITICAL pairs, and env KV toggles are not durable pins.
    # xs_momentum x GBP_USD / x USD_JPY were CRITICAL only in the last two
    # alerts (~7h apart, sign flipped from positive within 5h, PF 0.89/0.98)
    # — deferred under the 24h-persistence rule; demote next cycle if still
    # CRITICAL. Ref: wiki/decisions/r2-shadow-demote-2026-08-05.md
    ("dt_sr_channel_reversal", "AUD_JPY"),
    ("engulfing_bb", "EUR_USD"),
    ("london_breakout", "GBP_USD"),
    ("ma_regime_switch", "USD_JPY"),
    ("sr_break_retest", "EUR_JPY"),
    ("sr_break_retest", "GBP_JPY"),
    ("sr_break_retest", "GBP_USD"),
    ("vol_momentum_scalp", "GBP_USD"),
    ("vol_momentum_scalp", "USD_JPY"),
    ("xs_momentum", "EUR_USD"),
    # 2026-08-10 (rule:R2): batch 2 of the same alert series. The two cells
    # deferred above are now CRITICAL in every alert from 08-06 02:23 UTC
    # through 08-10 01:38 UTC (17 consecutive, ~96h >> the 24h rule; the
    # value freeze from 08-08 01:22 is the weekend, 08-08 Sat / 08-09 Sun).
    # Neither recovered to EV>0 at any point, so the frozen "next cycle"
    # rule of the 08-05 doc resolves to demote, not to release.
    #   xs_momentum x GBP_USD  N=57 EV -0.847 WR 64.9% Wilson_lo 51.9% PF 0.74
    #   xs_momentum x USD_JPY  N=70 EV -1.060 WR 60.0% Wilson_lo 48.3% PF 0.82
    # engulfing_bb x GBP_USD is the N-crossing type (WARN with EV -0.79..-1.37
    # across 08-03..08-05, CRITICAL from 08-05 14:03 onward = 5 days):
    #   engulfing_bb x GBP_USD N=32 EV -0.891 WR 31.2% Wilson_lo 18.0% PF 0.69
    #   (Wilson_lo 18.0% << GBP_USD BEV_WR 37.9% — no plausible recovery.)
    # Both xs_momentum cells are high-WR/negative-EV = the payoff-asymmetry
    # signature, not a win-rate problem. Ref:
    # wiki/decisions/r2-shadow-demote-2026-08-10.md
    ("engulfing_bb", "GBP_USD"),
    ("xs_momentum", "GBP_USD"),
    ("xs_momentum", "USD_JPY"),
    # 2026-12-05 (rule:R2): batch 3 of the same alert series, same frozen
    # mechanical rule as 08-05 §1 (CRITICAL = 30d N>=30 & EV<0, sustained
    # across alerts >=24h apart; N-crossing type counts when EV <= -1.0 in
    # every alert). Evidence = raw/audits/shadow-promote-r2-alert-2026-11-18
    # .. 2026-12-05-0601 (37 alerts, ~3/day). No cell below ever printed a
    # positive EV in that window; the WARN gaps are N dipping under 30 as
    # the 30d window rolls, with EV unchanged or worse.
    #   bb_squeeze_breakout x EUR_USD   N-crossing: WARN EV -1.33..-1.93
    #     (11-18..11-25), CRITICAL in all 19 alerts 11-25 16:47 -> 12-05
    #     06:01 (9.6 d), EV -1.03..-1.76, WR 33.3%, Wilson_lo 19.8% <<
    #     EUR_USD BEV_WR 39.7%, PF 0.50
    #   dt_sr_channel_reversal x EUR_JPY  CRITICAL 11-19 15:16 -> 11-22
    #     05:05 (8 alerts) and 11-24 16:57 -> 11-28 15:01 (10 alerts) and
    #     12-04 07:31 -> 12-05 06:01; EV -0.60 -> -2.89 monotone, last
    #     non-negative print 11-18 (+0.000 at 15/15). WR 36.7%, Wilson_lo
    #     21.9% < EUR_JPY BEV_WR 33.7%, PF 0.58
    #   dt_sr_channel_reversal x GBP_JPY  CRITICAL 11-18 00:31 -> 11-20
    #     23:40 (8 alerts) and 12-02 01:12 -> 12-05 06:01 (5 alerts, 77h);
    #     WARN gap EV -6.9..-9.0. N=35 EV -9.04 WR 20.0% Wilson_hi 35.9%
    #     PF 0.19 — the deepest cell in the series
    #   wick_imbalance_reversion x AUD_JPY  CRITICAL in all 17 alerts
    #     11-27 16:08 -> 12-05 06:01 (7.6 d) after two earlier CRITICAL
    #     stretches (11-18..11-20, 11-24..11-26); EV -2.39..-6.11 throughout.
    #     N=34 EV -3.03 WR 41.2% Wilson_lo 26.4% PF 0.58
    # Deferred (08-05 §3 sign-flip rule): london_breakout x EUR_USD — OK with
    # EV +0.010..+0.434 for 13 alerts 11-26 16:23 -> 12-04 07:31, CRITICAL
    # only in the last two alerts (12-04 20:18 / 12-05 06:01, ~10h apart,
    # N=50 EV -0.198 PF 0.91). Next cycle: demote if still CRITICAL in alerts
    # >=24h after 12-04 20:18 UTC, release if EV returns positive (registry
    # r2-shadow-demote-batch3-deferred-london-eurusd).
    # None of the four sends live: bb_squeeze_breakout x EUR_USD is still in
    # DemoTrader._PAIR_PROMOTED (2026-05-07) but SQUEEZE_V2_LIVE_HOLD forces
    # its winner to shadow, so the pre-block gate's live-tier exemption is
    # scoped to live-bound rows (_r2_demote_exempt, PR #401 Codex P2);
    # dt_sr_channel_reversal was live-demoted 07-02; none is an ECG #22
    # primary. Ref: wiki/decisions/r2-shadow-demote-2026-12-05.md
    ("bb_squeeze_breakout", "EUR_USD"),
    ("dt_sr_channel_reversal", "EUR_JPY"),
    ("dt_sr_channel_reversal", "GBP_JPY"),
    ("wick_imbalance_reversion", "AUD_JPY"),
    # 2026-12-06 (rule:R2): batch 4 = the cell deferred on 12-05 under the
    # 08-05 §3 sign-flip rule. Frozen next-cycle rule: demote if still
    # CRITICAL in an alert >=24h after 12-04 20:18 UTC. First post-cutoff
    # cron alert 2026-12-06 05:50 UTC (33.5h later): CRITICAL, N=50 EV -0.198
    # WR 44.0% Wilson_lo 31.2% PF 0.91 — identical to 12-04 20:18 / 12-05
    # 06:01 / 12-05 19:52 (weekend, no new closes; the persistence is in
    # time, not in new outcomes — disclosed, rule applied as frozen).
    # Not in _PAIR_PROMOTED / _ELITE_LIVE; no live-hold path (scalp
    # split_shadow_always only). Registry entry
    # r2-shadow-demote-batch3-deferred-london-eurusd resolved (a).
    # Ref: wiki/decisions/r2-shadow-demote-2026-12-05.md §3 (12-06 追記)
    ("london_breakout", "EUR_USD"),
    ("bb_rsi_reversion", "EUR_USD"),
    ("bb_rsi_reversion", "GBP_USD"),
    ("bb_rsi_reversion", "USD_JPY"),
    ("ema_trend_scalp", "EUR_USD"),
    ("ema_trend_scalp", "GBP_USD"),
    ("ema_trend_scalp", "USD_JPY"),
    ("engulfing_bb", "USD_JPY"),
    ("sr_channel_reversal", "EUR_USD"),
    ("sr_channel_reversal", "USD_JPY"),
    ("sr_fib_confluence", "EUR_JPY"),
    ("sr_fib_confluence", "GBP_JPY"),
    ("sr_fib_confluence", "USD_JPY"),
    # 2026-07-02 (rule:R2): daytrade_1h_usdchf mode audit. The Phase B-1
    # USD_CHF hourly surface bled -416.3p clean all-time (N=169, WR 16.6%,
    # production API re-verified 2026-07-02). 110/169 rows were the
    # 2026-06-12 retired strategies (already blocked above); these four
    # cells are the still-emitting remainder: N=59, WR 23.7%,
    # Wilson_lo 14.7%, -153.2p — below every BEV_WR in the friction table,
    # both directions negative for all four. Per-cell stats:
    #   london_breakout    N=37 WR 29.7% Wilson_lo 17.5% -88.6p (emitting daily)
    #   vol_surge_detector N=12 WR 25.0% Wilson_lo  8.9% -36.0p
    #   three_bar_reversal N=4  WR  0.0%                 -16.6p
    #   engulfing_bb       N=6  WR  0.0%                 -12.0p
    # The mode slot itself stays alive (auto_start unchanged) as the
    # price_shock_reversion Phase B surface — this is a per-cell stop,
    # not a mode stop, so Shadow accumulation for other strategies on
    # USD_CHF continues (principle 3). Re-promotion is R1-only.
    # Ref: wiki/decisions/usdchf-1h-cell-demotions-2026-07-02.md
    ("engulfing_bb", "USD_CHF"),
    ("london_breakout", "USD_CHF"),
    ("three_bar_reversal", "USD_CHF"),
    ("vol_surge_detector", "USD_CHF"),
})


def is_shadow_demoted(strategy: str, instrument: str) -> bool:
    """Return True when a strategy x instrument cell must not emit Shadow rows."""
    strategy_key = str(strategy or "")
    if strategy_key in SHADOW_RETIRED_STRATEGIES:
        return True
    return (strategy_key, str(instrument or "").upper()) in SHADOW_DEMOTED_CELLS
