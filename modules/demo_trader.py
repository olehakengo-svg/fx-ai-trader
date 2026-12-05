from __future__ import annotations

"""
Auto Demo Trader — Background threads that monitor daytrade/scalp signals
and execute virtual trades with full IN/OUT recording.
Supports simultaneous daytrade + scalp mode operation.

v2: SL/TP判定をリアルタイム価格で高頻度チェック（2秒間隔）
    シグナル計算とは分離し、判定遅延を解消
"""

import threading
import time
import json
import os as _os
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

# ── プロセス帰属 (rule:R3, 2026-09-24) ──────────────────────────────────
# gunicorn は app.py (→ 本モジュール) を master で import した直後に worker を
# fork する。import 時 autostart のエンジンは master に残り、worker では
# StatusHeal が 2 本目のエンジンを起こす = 取引エンジンが 2 プロセスで二重に
# 走る (analyses/dual-engine-dup-rate-readout-2026-09-24.md §1)。row と
# stdout ログを「どのプロセスが emit したか」で事後に層別できるよう、import
# 時の PID を凍結して role を 2 値で返す。PID そのものは boot ごとに変わる
# ので row には role だけを置き、PID は stdout ログ側に出す (Render ログで突合)。
_MODULE_IMPORT_PID = _os.getpid()
EMIT_PROC_REASON_TAG = "[EMIT_PROC]"


def engine_process_role() -> str:
    """'import' = 本モジュールを import したプロセス (gunicorn では master)、
    'forked' = その後 fork された子 (worker)。fork しないランタイム (BT / test /
    ローカル) では常に 'import'。"""
    return "import" if _os.getpid() == _MODULE_IMPORT_PID else "forked"


ENGINE_START_ORIGIN_UNKNOWN = "unknown"


def emit_proc_marker(origin: str = ENGINE_START_ORIGIN_UNKNOWN) -> str:
    """demo_trades.reasons に永続する marker `[EMIT_PROC] <role>:<origin>`。

    role   = import / forked (PID 比較、gunicorn の import 順序に依存)
    origin = autostart (app.py import 時 thread) / statusheal (get_status の self-heal)
             / unknown — **実際にこのプロセスのエンジンを起こした経路**。
    role が import 順序の前提 (master が import → worker へ fork) に依存するのに対し、
    origin は起動経路の事実そのものなので、前提が崩れても (worker 自身が import する
    トポロジでも) 帰属が黙って壊れない (PR #296 review P1)。
    record-only — 選択条件・gate・dedup には使わない。"""
    return f"{EMIT_PROC_REASON_TAG} {engine_process_role()}:{origin}"

from modules.demo_db import DemoDB
from modules.learning_engine import LearningEngine
from modules.daily_review import DailyReviewEngine
from modules.oanda_bridge import OandaBridge
from modules.exposure_manager import ExposureManager
from modules.alert_manager import AlertManager
from modules.risk_analytics import get_dd_lot_multiplier, DD_LOT_TIERS
from modules.hmm_regime import HMMRegime
from modules.prime_gate import classify_prime, prime_fingerprint
from modules.confidence_q4_gate import should_shadow as _q4_should_shadow, gate_reason as _q4_gate_reason
from modules.shadow_demote_registry import is_shadow_demoted
from modules import edge_cell_promote
import numpy as np

SHADOW_TRACKING_BLOCK_REASON = "shadow_tracking"
SHADOW_AUDIT_REASONS = {
    "slot_bypass": "slot_full_shadow_overflow",
    "max_open_bypass": "max_open_global_cap_shadow",
    "active_hours_bypass": "out_of_active_hours_shadow_eligible",
    "alpha_scan": "alpha_scan_toxic_segment_shadow",
    "mtf_downgrade": "mtf_conflict_downgrade_non_elite",
    "regime_guardrail": "regime_guardrail_directional_shadow",
    "emergency_trip": "emergency_kill_switch_shadow",
    "q4_gate": "q4_paradox_non_elite_shadow",
    "not_promoted_safety_net": "not_promoted_safety_net_shadow",
    "phase0_tier_gate": "phase0_three_tier_routing_shadow",
    "post_gate_late_oanda_shield": "post_gate_late_oanda_shield_shadow",
}

AUD_NZD_SURFACE_PAIRS = (
    "AUD_JPY",
    "NZD_JPY",
    "AUD_USD",
    "NZD_USD",
    "EUR_AUD",
)

USD_CAD_USD_CHF_SURFACE_PAIRS = (
    "USD_CAD",
    "USD_CHF",
)

PRICE_SHOCK_REV_TIER1_TYPES = frozenset({
    "price_shock_rev_eur_gbp_h1_long",
    "price_shock_rev_eur_aud_h1_long",
    "price_shock_rev_usd_cad_h1_long",
    "price_shock_rev_nzd_jpy_h1_long",
    "price_shock_rev_aud_jpy_h1_long",
})

PRICE_SHOCK_REV_TIER1_PAIRS = frozenset({
    ("price_shock_rev_eur_gbp_h1_long", "EUR_GBP"),
    ("price_shock_rev_eur_aud_h1_long", "EUR_AUD"),
    ("price_shock_rev_usd_cad_h1_long", "USD_CAD"),
    ("price_shock_rev_nzd_jpy_h1_long", "NZD_JPY"),
    ("price_shock_rev_aud_jpy_h1_long", "AUD_JPY"),
})

PRICE_SHOCK_REV_MIN_UNITS = 1000

# ══════════════════════════════════════════════════════════════════════════════
# weekend_gap_fade — 週末ギャップ・フェード (pre-reg LOCKED 2026-07-24, rule:R1)
# ──────────────────────────────────────────────────────────────────────────────
# user 承認 option (b) 直接 live MIN lot。全凍結値の出典:
#   knowledge-base/wiki/decisions/weekend-gap-stage2-execution-prereg-2026-07-24.md
# OOS arm B PASS (N=177 / 112 週末, gross +15.60p, weekend-block p<1e-4,
# stressed-net +9.04p, 実測 RT 置換後 +7.90p mean / +3.26p p90)。
# 執行契約: 成行 1 回 (retry なし) / spread cap 10.0p 超過 = live skip + shadow
# row (分母保存) / exit = +4h horizon のみ / disaster SL 150p / 固定 1000u。
# G1/G2 は R2 自動停止 (code gate + system_kv 永続 flag、再武装なし —
# MEMORY project_watchdog_decrement_rearm_bug)。
# ══════════════════════════════════════════════════════════════════════════════
WEEKEND_GAP_FADE_ENTRY_TYPE = "weekend_gap_fade"
WEEKEND_GAP_FADE_UNITS = 1000            # 固定 sentinel (pre-reg §3.1) — lot chain 非適用
KALMAN_D7_MIN_UNITS = 1000               # carve-out 2026-09-01 LOCK — lot chain / FLAT 非適用
WEEKEND_GAP_MAX_HOLD_SEC = 4 * 3600      # +4h time-exit (pre-reg §2.3, close_reason="horizon")
WEEKEND_GAP_LIVE_STOP_KV_KEY = "WEEKEND_GAP_LIVE_STOPPED"  # 恒久 R2 stop flag (自動解除なし)
WEEKEND_GAP_G1_MIN_N = 6                 # G1: live N>=6 rolling
WEEKEND_GAP_G1_SLIPPAGE_PIPS = 2.0       # G1: rolling mean live slippage > +2.0p → stop
WEEKEND_GAP_G2_MIN_N = 12                # G2: live N>=12 first look
WEEKEND_GAP_G2_CUM_NET_PIPS = -60.0      # G2: cumulative net < -60p → stop

# ══════════════════════════════════════════════════════════════════════════════
# preserve-type live 再武装 pin (2026-07-28, rule:R3)
# _is_xau_inst スコープバグ (2026-04-10〜2026-07-28) の修正により、同バグで live
# 送信がクラッシュし続けていた _1H_PRESERVE_SLTP 型のうち live-tier 該当分
# (price_shock_rev ×5 [_PAIR_PROMOTED 2026-05-18] / donchian×NZD ×2 [同 05-27])
# が自動的に実弾送信へ復活してしまう。user が本セッションで live 承認したのは
# weekend_gap_fade のみのため、下記 entry_type は user 再武装決裁まで live 送信を
# pin し shadow 固定する (shadow 蓄積は継続 = 4原則#3)。
# 解除は user 決裁 + 本 frozenset からの削除 PR のみ (KV では解除不能 —
# MEMORY project_watchdog_decrement_rearm_bug)。
# 詳細: knowledge-base/wiki/lessons/lesson-preserve-sltp-unboundlocal-2026-07-28.md
# 2026-07-28 user 決裁: 「7 席全部再武装」(price_shock_rev ×5 + donchian×NZD ×2) —
# 元の R1 承認 (2026-05-18 / 05-27) に基づく live 復活を明示承認。pin 全解除。
# 防衛線 = price_shock auto-demotion watchdog (4h cron) + prereg_trigger_watch +
# 1000u 固定 sentinel。機構 (_PRESERVE_REARM_LIVE_PIN + _tick_entry gate) は
# 将来の同型事象用に残置 — 追加は user 決裁必須。
_PRESERVE_REARM_LIVE_PIN = frozenset()

LDN_MORNING_SIZE_LEVER_REASON = "ldn_morning_size_lever_0.5x"
LDN_MORNING_SIZE_LEVER_CELLS = frozenset({"E5", "E7", "E10"})
LDN_MORNING_SIZE_LEVER_HOURS_UTC = frozenset({7, 8, 9})

# 2026-07-06 T5 pre-reg 執行 (rule:R2, 裁量禁止条項):
# トリガー「USD_JPY D1 close > 160.80」が 2026-06-18 に成立 (MASSIVE D1 close=161.295、
# 以降 07-03 まで 14 営業日連続 160.80 超、max 162.631)。発動アクションは pre-reg 規定の
# 機械執行 = JPY 系 4 戦略の LIVE lot 0.5x SIZE lever (Shadow は原則3で無変更)。
# 根拠: knowledge-base/wiki/decisions/jpy-cap-exit-prereg-2026-06-12.md
# 解除 = 復帰条件 (D1 close<159.50 回帰+介入再確認 / BOJ 後は clean N>=10 EV>0) を KB に
# 記録した上で本定数を False にする PR のみ。env/KV 経路は意図的に作らない
# (lesson: KV disable は pin にならない、不可逆化は code で)。
JPY_CAP_EXIT_SIZE_LEVER_ACTIVE = True
JPY_CAP_EXIT_SIZE_LEVER_REASON = "jpy_cap_exit_size_lever_0.5x"
JPY_CAP_EXIT_SIZE_LEVER_STRATEGIES = frozenset({
    "vsg_jpy_reversal",
    "dt_sr_channel_reversal",
    "vix_carry_unwind",
    "ema200_trend_reversal",
})


# ══════════════════════════════════════════════════════════════════════════════
# MFE-pip-based Break-Even Lock (含み益ロック)
# ──────────────────────────────────────────────────────────────────────────────
# 2026-06-03 giveback audit: 7,311 closed shadow trades, avg MFE peak +4.90p,
# avg final -1.49p → avg giveback **6.39 pips/trade**. 47.5% reached MFE≥+2p,
# 50.9% of those still closed at LOSS. Existing ATR-based BE (ATR*0.8 = typical
# 8-15 pip) fires too late for the +2-3 pip MFE class that dominates losers.
#
# Counterfactual simulation (max(real_pnl, lock_floor) where MFE ≥ trigger):
#   trigger +2 / floor +1 → mean PnL -1.49 → +0.06 / sumP -10,896 → +468 /
#                            WR 23.7% → 48.0% / PF 0.675 → 1.020
#   trigger +2 / floor +2 → sumP +2,285 / PF 1.095
#
# Per-strategy ΔEV (top cells): vix_carry_unwind/USD_JPY/SELL +9.26p,
# mqe_gbpusd_fix/GBP_USD/SELL +3.11p, sr_anti_hunt_bounce/EUR_JPY/BUY +2.32p.
# donchian_momentum_breakout: ΔEV=0 (already exits well → keep trigger high).
#
# A/B framework: SHADOW_BE_LOCK_AB_FRACTION (default 0.5) splits trades 50/50
# via deterministic hash(trade_id). Group 'A' = baseline (no MFE BE-lock),
# 'B' = MFE BE-lock active. Group is tagged into trade.reasons as
# __BE_LOCK_GROUP__:{A|B} when the SL loop first touches the trade.
#
# Rule classification: R3 (算数破綻). Existing closes give back 6.4 pips/trade
# on average — this is structural, not statistical, so 365d BT skipped per
# CLAUDE.md Rule 3. Validation = 30-day live A/B in shadow stream.
# Audit: knowledge-base/wiki/analyses/mfe-be-lock-design-2026-06-03.md
# ══════════════════════════════════════════════════════════════════════════════

MFE_BE_LOCK_DEFAULT_TRIGGER_PIPS = 2.0
MFE_BE_LOCK_DEFAULT_FLOOR_PIPS = 1.0

# ── R2 code pin (2026-07-28): Risk-Free Pyramiding 恒久停止 ──
# Track C D-e 調査で確定: PYR child は demo 台帳に行を作らない構造的 orphan
# (生涯 N=33 fill / WR 9.5% / net −5,212 JPY / 同一親 6 連 fill = in-memory dedup
# 不全)。equity ガード母集団外で 10000u が無監視だった。env の kill switch は
# pin にならない (watchdog DECREMENT 教訓) ため code で不可逆化。
# 再武装は R1 + 「PYR child の demo 台帳行実装 + dedup の永続化」が pre-reg 必須。
_PYRAMIDING_CODE_PIN_DISABLED = True

# Per-strategy trigger override.
# 0.0 disables BE-lock for this strategy (e.g. donchian — already exits well).
# Larger value = wait for bigger MFE before locking (preserves trend runs).
MFE_BE_LOCK_STRATEGY_TRIGGERS = {
    # Tight (+2): default — applies to all unless overridden below
    # Wider (+3): high-EV trends/contrarians where +2 lock would clip winners
    "vix_carry_unwind": 3.0,
    "mqe_gbpusd_fix": 3.0,
    "dt_bb_rsi_mr": 3.0,
    "sr_anti_hunt_bounce": 3.0,
    "orb_trap": 3.0,
    "wick_imbalance_reversion": 3.0,
    # OFF: strategies whose simulation showed ΔEV≈0 (already optimal exits)
    "donchian_momentum_breakout": 0.0,
    # OFF: weekend_gap_fade — pre-reg §2.3 で BE/Trail/TP 一切禁止 (exit-free
    # 4h horizon が検証済み estimand。BE/Trail は BT WR を ~20pp 水増しする —
    # MEMORY project_be_trail_inflates_python_bt_wr)。
    "weekend_gap_fade": 0.0,
    # OFF: price_shock_rev ×5 — LOCK 済み estimand は horizon-exit or 2×ATR
    # catastrophic SL のみ。Track C D-c-1 と preserve-exit-overlay-2026-07-28
    # §5(a)+§6 決裁執行が同内容で同時着地 (2026-07-28 user 承認)。BE_LOCK live
    # 適用は設計自身が R1 必須と規定 (未通過)。案(b) = ATR-BE/trail/
    # SIGNAL_REVERSE 免除は §6 counterfactual 完了後に同 doc §7 で執行済み。
    "price_shock_rev_eur_gbp_h1_long": 0.0,
    "price_shock_rev_eur_aud_h1_long": 0.0,
    "price_shock_rev_usd_cad_h1_long": 0.0,
    "price_shock_rev_nzd_jpy_h1_long": 0.0,
    "price_shock_rev_aud_jpy_h1_long": 0.0,
}


def _mfe_be_lock_trigger_for(entry_type: str, default_trigger: float) -> float:
    """Return MFE BE-lock trigger (in pips) for the given entry_type.

    Returns 0.0 to disable. Returns default_trigger when no override exists.
    """
    if not entry_type:
        return default_trigger
    if entry_type in MFE_BE_LOCK_STRATEGY_TRIGGERS:
        return MFE_BE_LOCK_STRATEGY_TRIGGERS[entry_type]
    return default_trigger


def pip_value_jpy(instrument: str, units, rate_lookup) -> float:
    """1 トレードの pip 価値 (JPY 建て)。Track C D-b (2026-07-28 user 承認)。

    rate_lookup(pair) -> mid price or None。quote 通貨 → JPY の換算は
    直接ペア → USD クロス合成の順でフォールバック。lot-blind pip 台帳が
    DD を最大 1/16 に圧縮していた欠陥 (D-a 実測) の是正。
    """
    try:
        _, quote = instrument.split("_")
    except ValueError:
        return 0.0
    pip = 0.01 if quote == "JPY" else 0.0001
    u = abs(float(units or 0)) or 1000.0
    if quote == "JPY":
        return u * pip
    rate = rate_lookup(f"{quote}_JPY")
    if not rate:
        usdjpy = rate_lookup("USD_JPY")
        if quote == "USD":
            rate = usdjpy
        elif usdjpy:
            q_usd = rate_lookup(f"{quote}_USD")
            usd_q = rate_lookup(f"USD_{quote}")
            if q_usd:
                rate = q_usd * usdjpy
            elif usd_q:
                rate = usdjpy / usd_q
            else:
                rate = usdjpy  # quote≈USD オーダー近似 (保守的フォールバック)
    if not rate:
        rate = 150.0  # 最終フォールバック定数 (rate 全滅時のみ)
    return u * pip * rate


def _mfe_be_lock_group(trade_id: str, ab_fraction: float) -> str:
    """Deterministic A/B group assignment based on trade_id.

    ab_fraction = fraction of trades assigned to group 'B' (BE-lock active).
    0.0 → all 'A' (baseline), 1.0 → all 'B', 0.5 → 50/50 split.

    Uses stable hash of trade_id so the same trade is always in the same group
    across restarts. Hash is locale-independent (uses zlib.crc32).
    """
    if ab_fraction <= 0:
        return "A"
    if ab_fraction >= 1:
        return "B"
    import zlib as _zlib
    h = _zlib.crc32((trade_id or "").encode("utf-8")) & 0xFFFFFFFF
    return "B" if (h % 1000) < int(ab_fraction * 1000) else "A"


def _compute_mfe_be_lock_sl(
    direction: str,
    entry_price: float,
    current_sl: float,
    mfe_favorable_price: float,
    instrument: str,
    spread_amt: float,
    trigger_pips: float,
    floor_pips: float,
) -> tuple[float | None, bool]:
    """Compute the new SL if MFE-pip BE-lock should fire.

    Returns (new_sl, fired):
      - new_sl: the proposed SL (rounded), or None if no change
      - fired: True iff MFE has crossed trigger AND new SL is tighter than current

    The function is pure (no DB/OANDA side effects), so it can be unit-tested.

    Args:
        direction: 'BUY' or 'SELL'
        entry_price: entry fill price (raw price units)
        current_sl: current stop-loss price
        mfe_favorable_price: the peak favorable price (max_high for BUY,
            min_low for SELL) tracked by the MAFE tracker
        instrument: e.g. 'EUR_USD', 'USD_JPY' (determines pip size + decimals)
        spread_amt: ask-bid amount in raw price units (added to lock floor to
            ensure the locked exit clears the round-trip spread)
        trigger_pips: MFE threshold in pips to fire the lock
        floor_pips: distance from entry where SL is locked (positive = profit)

    Returns:
        (new_sl, fired) tuple. new_sl is None when no change needed.
    """
    if trigger_pips <= 0:
        return (None, False)
    is_jpy_or_xau = ("JPY" in instrument) or ("XAU" in instrument)
    pip_size = 0.01 if is_jpy_or_xau else 0.0001
    pip_decimals = 3 if is_jpy_or_xau else 5

    # Convert MFE (peak favorable price) to pips. Round to 1 decimal to match
    # the precision used elsewhere in the codebase (mafe_favorable_pips column)
    # and to avoid FP epsilon misses at exact trigger threshold.
    if direction == "BUY":
        mfe_pips = round((mfe_favorable_price - entry_price) / pip_size, 1)
    elif direction == "SELL":
        mfe_pips = round((entry_price - mfe_favorable_price) / pip_size, 1)
    else:
        return (None, False)

    if mfe_pips < trigger_pips:
        return (None, False)

    # Lock SL at entry ± (spread + floor pips). Spread cushion ensures the
    # round-trip cost is covered before profit is "locked in".
    lock_offset = spread_amt + (floor_pips * pip_size)
    if direction == "BUY":
        new_sl = round(entry_price + lock_offset, pip_decimals)
        fired = new_sl > current_sl
    else:
        new_sl = round(entry_price - lock_offset, pip_decimals)
        fired = new_sl < current_sl

    return (new_sl, fired)


def _resolve_shadow_audit_block_reason(is_shadow: bool, reason: str) -> str:
    if not is_shadow:
        return ""
    return reason or SHADOW_TRACKING_BLOCK_REASON


def _shadow_audit_log_fragment(is_shadow: bool, block_reason: str, tier_state: str) -> str:
    return (
        f"is_shadow={str(bool(is_shadow)).lower()} | "
        f"block_reason={block_reason} | tier_state={tier_state}"
    )

# モード別設定
# プロセス起動時刻 (rule:R3, 2026-08-28)。``never_ticked`` の経過秒の基準。
# ``_main_loop_start_ts`` は _main_loop の先頭で設定されるため、**main loop
# スレッドが一度も起動しなかった場合には存在しない** — その状態こそが検知
# したい最悪ケース (モードは running のまま tick ゼロ) なので、常に存在する
# フォールバックが要る。これが無いと age=None → watcher が「version skew」と
# 誤分類して **沈黙**する (実測で確認済み)。
_PROCESS_START_TS = time.time()

MODE_CONFIG = {
    "daytrade": {
        "interval_sec": 30,       # 30秒ごとにシグナルチェック
        "tf": "15m",
        "period": "5d",
        "signal_fn": "compute_daytrade_signal",
        "label": "デイトレード",
        "icon": "📊",
        "symbol": "USDJPY=X",
        "instrument": "USD_JPY",
        "base_sl_pips": 15,
    },
    "scalp": {
        "interval_sec": 10,       # 10秒ごとにシグナルチェック
        "tf": "1m",
        "period": "1d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルピング",
        "icon": "⚡",
        "symbol": "USDJPY=X",
        "instrument": "USD_JPY",
        "base_sl_pips": 3.5,
    },
    # "swing": DISABLED — BT WR=36.7% EV=+0.154 WF=2/3, 本番0トレード
    # 他3モード(scalp/DT/1H)の平均WR=59.4%に対し足を引っ張るため無効化
    # "swing": {
    #     "interval_sec": 300,
    #     "tf": "4h",
    #     "period": "60d",
    #     "signal_fn": "compute_swing_signal",
    #     "label": "スイング",
    #     "icon": "🌊",
    #     "symbol": "USDJPY=X",
    #     "instrument": "USD_JPY",
    # },
    "daytrade_1h": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1Hブレイクアウト(KSB+DMB)",
        "icon": "🕐",
        "symbol": "USDJPY=X",
        "instrument": "USD_JPY",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    # ── EUR/USD modes ──
    "scalp_eur": {
        "interval_sec": 10,
        "tf": "1m",
        "period": "1d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプEUR",
        "icon": "⚡🇪🇺",
        "symbol": "EURUSD=X",
        "instrument": "EUR_USD",
        "auto_start": True,
        "base_sl_pips": 3.5,
        "active_hours_utc": (7, 17),  # v7.0: London+NY (07-09 London WR=60%+, 13-15 NY peak volume). Asia除外(WR<20%). Spread/SL Gate(v7.0)でFast Exit防止
    },
    "daytrade_eur": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "5d",
        "signal_fn": "compute_daytrade_signal",
        "label": "デイトレEUR",
        "icon": "📊🇪🇺",
        "symbol": "EURUSD=X",
        "instrument": "EUR_USD",
        "auto_start": True,
        "base_sl_pips": 15,
    },
    "daytrade_1h_eur": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1Hブレイクアウト EUR(KSB+DMB)",
        "icon": "🕐🇪🇺",
        "symbol": "EURUSD=X",
        "instrument": "EUR_USD",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "scalp_eurjpy": {
        "interval_sec": 10,
        "tf": "1m",
        "period": "1d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプEUR/JPY",
        "icon": "⚡💶",
        "symbol": "EURJPY=X",
        "instrument": "EUR_JPY",
        "auto_start": False,  # v8.6: 停止 — BT friction/ATR=43.6%, PF=0.649 構造的に不可能
        "base_sl_pips": 3.5,
        "active_hours_utc": (0, 15),
    },
    # ── USD/JPY Scalp 5m — v6.8 Sentinel A/Bテスト ──
    # 1mスキャルプと並行稼働。5m足のノイズ削減(49.8%→3.4%)とSpread/ATR改善(13.8%→5.2%)を本番検証
    # BT: 164t WR=65.9% EV=+0.195 Sharpe=+0.138 (30d, 1m比 EV +0.347 改善)
    # OANDA遮断 (Sentinel) → N≥50後に1m vs 5m本番データ比較で移行判断
    "scalp_5m": {
        "interval_sec": 30,       # 5m足に合わせた間隔 (1mの10sから緩和)
        "tf": "5m",
        "period": "5d",           # EMA200確保 (200本×5m=16.7h → 5d十分)
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプ5m",
        "icon": "⚡5️⃣",
        "symbol": "USDJPY=X",
        "instrument": "USD_JPY",
        "auto_start": True,
        "base_sl_pips": 5.0,      # 5m ATR≈5.8pip → SL余裕確保
    },
    # ── v8.6: EUR_USD Scalp 5m — 1m→5m移行（摩擦/ATR 30.6%→10-12%に改善）──
    # BT根拠: 5m USD_JPY 164t WR=65.9% EV=+0.195 (1m比 +0.347改善)
    # EUR_USDは1m bb_rsi EV=+0.943の唯一の正EVペア → 5m移行で摩擦改善しつつエッジ維持
    "scalp_5m_eur": {
        "interval_sec": 30,
        "tf": "5m",
        "period": "5d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプ5m EUR",
        "icon": "⚡5️⃣🇪🇺",
        "symbol": "EURUSD=X",
        "instrument": "EUR_USD",
        "auto_start": True,
        "base_sl_pips": 3.5,
    },
    # ── v8.6: GBP_USD Scalp 5m — 1mのPF=0.447を5mで改善（摩擦/ATR 48.7%→15-18%）──
    "scalp_5m_gbp": {
        "interval_sec": 30,
        "tf": "5m",
        "period": "5d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプ5m GBP",
        "icon": "⚡5️⃣🇬🇧",
        "symbol": "GBPUSD=X",
        "instrument": "GBP_USD",
        "auto_start": True,
        "base_sl_pips": 5.0,
    },
    # ── GBP/USD Daytrade (15m) — Phase3 水平展開 ──
    "daytrade_gbpusd": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "60d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT GBP/USD",
        "icon": "📊🇬🇧",
        "symbol": "GBPUSD=X",
        "instrument": "GBP_USD",
        "auto_start": True,
        "base_sl_pips": 15,
    },
    # ── EUR/JPY Daytrade (15m) — v2.1 VWAP MR JPY crosses (Bonferroni p<10^-7) ──
    # BT: EUR_JPY 15m 16bar WR=55.8% EV=+3.85pip annual +2,837pip
    "daytrade_eurjpy": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "5d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT EUR/JPY",
        "icon": "📊💶",
        "symbol": "EURJPY=X",
        "instrument": "EUR_JPY",
        "auto_start": True,
        "base_sl_pips": 15,
    },
    # ── GBP/JPY Daytrade (15m) — v2.1 VWAP MR JPY crosses (Bonferroni p<10^-7) ──
    # BT: GBP_JPY 15m 16bar WR=56.2% EV=+5.17pip annual +3,827pip (strongest α)
    "daytrade_gbpjpy": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "5d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT GBP/JPY",
        "icon": "📊🇬🇧",
        "symbol": "GBPJPY=X",
        "instrument": "GBP_JPY",
        "auto_start": True,
        "base_sl_pips": 20,
    },
    # ── AUD/JPY Daytrade (15m) — SHADOW-ONLY (2026-07-10 user 承認 D2) ──
    # 目的: WS3 stage-2 (htf_false_breakout×AUD_JPY 15m, pre-reg 🔒LOCKED
    # ws3-stage2-barrier-ev-prereg-2026-07-09) の shadow parity 検証準備 +
    # AUD_JPY 実測摩擦 (spread/slippage) の取得。従来 AUD_JPY は 1h モード
    # (daytrade_1h_audjpy) のみで 15m shadow 発火ゼロだった。
    # shadow_only=True は mode レベルの構造ガード: _mode_is_shadow_only() が
    # OANDA 送信ガード最終段 + resend gate + write-path で強制 shadow 化。
    # sentinel (N<10 minlot) / _SHIELD_EUR_DT_WHITELIST bypass を含む全経路で
    # OANDA 発注ゼロを保証する。live 転送資格は一切付与しない。
    # base_sl_pips=15: 既存 JPY クロス (eurjpy=15, gbpjpy=20) と AUD_JPY の
    # 中間ボラを踏まえ eurjpy 同値で開始。
    "daytrade_audjpy": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "60d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT AUD/JPY (shadow)",
        "icon": "📊🇦🇺",
        "symbol": "AUDJPY=X",
        "instrument": "AUD_JPY",
        "auto_start": True,
        "base_sl_pips": 15,
        "shadow_only": True,  # 構造的 shadow-only 保証 — OANDA 送信全経路 block
    },
    # ── EUR/GBP Daytrade (15m) — eurgbp_daily_mr 専用 ──
    # v6.6 全停止 → v6.7 日足MR戦略のみ再有効化 (Sentinel, 0.01lot)
    # 15m足で20日レンジ極値フェード (発火頻度: 2-4回/月)
    "daytrade_eurgbp": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "60d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT EUR/GBP",
        "icon": "📊🇪🇺🇬🇧",
        "symbol": "EURGBP=X",
        "instrument": "EUR_GBP",
        "auto_start": True,
        "base_sl_pips": 15,
    },
    "daytrade_1h_eurgbp": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock EUR/GBP",
        "icon": "🕐🇪🇺🇬🇧",
        "symbol": "EURGBP=X",
        "instrument": "EUR_GBP",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    # ── Price-Shock Reversion Phase B-1 surface slots ──
    # Shadow ramp candidates only. auto_start=True activates HourlyEngine;
    # _shadow_always owns live/demo separation and promotion decisions.
    "daytrade_1h_usdcad": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock USD/CAD",
        "icon": "🕐🇺🇸🇨🇦",
        "symbol": "USDCAD=X",
        "instrument": "USD_CAD",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "daytrade_1h_usdchf": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock USD/CHF",
        "icon": "🕐🇺🇸🇨🇭",
        "symbol": "USDCHF=X",
        "instrument": "USD_CHF",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "daytrade_1h_audjpy": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock AUD/JPY",
        "icon": "🕐🇦🇺",
        "symbol": "AUDJPY=X",
        "instrument": "AUD_JPY",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "daytrade_1h_nzdjpy": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock NZD/JPY",
        "icon": "🕐🇳🇿",
        "symbol": "NZDJPY=X",
        "instrument": "NZD_JPY",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "daytrade_1h_audusd": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock AUD/USD",
        "icon": "🕐🇦🇺",
        "symbol": "AUDUSD=X",
        "instrument": "AUD_USD",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    # ── AUD/USD 15m — weekend_gap_fade 専用スロット (pre-reg LOCK 2026-07-24) ──
    # weekend_gap_only=True: _tick は scoped Sunday runner のみ実行し通常の
    # compute_daytrade_signal 経路を走らせない (他戦略の挙動を AUD_USD に
    # 波及させないため)。EUR_USD/USD_JPY は既存 daytrade_eur/daytrade の
    # runner が scoped runner を兼ねる。
    "daytrade_audusd": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "5d",
        "signal_fn": "compute_daytrade_signal",  # 未使用 (weekend_gap_only)
        "label": "DT AUD/USD (weekend_gap)",
        "icon": "📊🇦🇺",
        "symbol": "AUDUSD=X",
        "instrument": "AUD_USD",
        "auto_start": True,
        "base_sl_pips": 15,
        "weekend_gap_only": True,
    },
    "daytrade_1h_nzdusd": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock NZD/USD",
        "icon": "🕐🇳🇿",
        "symbol": "NZDUSD=X",
        "instrument": "NZD_USD",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    "daytrade_1h_euraud": {
        "interval_sec": 60,
        "tf": "1h",
        "period": "60d",
        "signal_fn": "compute_hourly_signal",
        "label": "1H PriceShock EUR/AUD",
        "icon": "🕐🇪🇺🇦🇺",
        "symbol": "EURAUD=X",
        "instrument": "EUR_AUD",
        "auto_start": True,    # 2026-05-18: HourlyEngine Shadow ramp activation。v2.1 α 不在判定を _shadow_always 多層防御で再評価。decisions/hourly-engine-shadow-ramp-2026-05-18.md
        "base_sl_pips": 30,
    },
    # ── XAU/USD Scalp (1m) — gold_pips_hunter + vol_momentum + ema_ribbon ──
    # pip=0.01 (JPYスケール), OANDA XAU_USD
    # 稼働時間: UTC 0-12 (Tokyo+London, gold_pips_hunter のセッションフィルター準拠)
    "scalp_xau": {
        "interval_sec": 10,
        "tf": "1m",
        "period": "1d",
        "signal_fn": "compute_scalp_signal",
        "label": "スキャルプXAU",
        "icon": "⚡🥇",
        "symbol": "XAUUSD=X",
        "instrument": "XAU_USD",
        "auto_start": False,       # v8.4: XAU停止 — post-cutoff損失の102%がXAU由来。FXのみで+96.8pip黒字
        "base_sl_pips": 50,        # Gold 1m ATR ≈ 30-80 pips (0.01 scale)
        "active_hours_utc": (0, 16),  # UTC 0-15 (Tokyo+London+NY_Overlap)
    },
    # ── XAU/USD Daytrade (15m) — Phase5 SMC戦略展開 ──
    # SMC 3/4戦略(turtle_soup, trendline_sweep, inducement_ob)+LRC が XAUUSD 対応済み
    # pip=0.01 (JPYスケール), OANDA XAU_USD
    "daytrade_xau": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "60d",
        "signal_fn": "compute_daytrade_signal",
        "label": "DT XAU/USD",
        "icon": "📊🥇",
        "symbol": "XAUUSD=X",
        "instrument": "XAU_USD",
        "auto_start": False,       # v8.4: XAU停止 — post-cutoff XAU損失 -2,280pip (FXは+96.8pip黒字)
        "base_sl_pips": 200,       # Gold ATR(15m)≈100-300pips(0.01 scale)
    },
    # ── LCR: FROZEN (Phase2 BT全ペア負EV) ──
    # ── EUR/JPY, GBP/JPY RNB: REMOVED (spread負け) ──
    # ── Round Number Barrier (RNB) — USD/JPY 15m BUY-only — SHADOW-ONLY ──
    # 2026-09-10 stage-1 構造的 shadow-only 登録 (rule:R1, user 承認 2026-09-10
    # 「進めて」, packet: wiki/decisions/rnb-support-bounce-r1-packet-2026-09-10.md
    # §4/§7 D1 GO)。2026-04-05 db5e3e4c 以来 QUALIFIED_TYPES 未登録で shadow
    # 1 行も出せない dead mode (158 日) だった — 登録は「勝てる戦略」ではなく
    # 「観測レーンの開通」(365d ablated BT: N=126 net EV +0.04p NS / 730d −2.20p
    # = live 昇格根拠なし)。shadow_only=True は daytrade_audjpy 前例の mode
    # レベル構造ガード: _mode_is_shadow_only() が送信ガード最終段 + resend
    # gate + write-path の 3 点で OANDA 発注ゼロを保証。_UNIVERSAL_SENTINEL には
    # 意図的に入れない (sentinel = minlot live 経路 — stage-1 では開けない)。
    # stage-2 (live 1000u) は pre-reg LOCK rnb-support-bounce-shadow-forward の
    # first look (shadow N>=41 or 2027-01-15) 通過後の別 R1。
    "rnb_usdjpy": {
        "interval_sec": 30,
        "tf": "15m",
        "period": "60d",
        "signal_fn": "compute_rnb_signal",
        "label": "RNB USD/JPY (shadow)",
        "icon": "🎯",
        "symbol": "USDJPY=X",
        "instrument": "USD_JPY",
        "auto_start": True,
        "base_sl_pips": 15,
        "active_hours_utc": (7, 20),
        # BUY-only。⚠️ 「SELL EV=-0.7, BUY EV=+7.7」は BE/Trail ablation 前
        # (2026-04-05 BT) の数字で引用禁止 — ablated 実測は packet §3。
        "direction_filter": "BUY",
        "shadow_only": True,  # 構造的 shadow-only 保証 — OANDA 送信全経路 block
    },
}

# ── ベースモード抽出ヘルパー ──
# scalp_eur -> scalp, scalp_eurjpy -> scalp, lcr_gbpjpy -> lcr, daytrade_1h_eur -> daytrade_1h
def _get_base_mode(mode: str) -> str:
    for suffix in ("_usdjpy", "_gbpjpy", "_eurjpy", "_gbpusd", "_eurgbp", "_usdcad",
                   "_audjpy", "_nzdjpy", "_audusd", "_nzdusd", "_euraud",
                   "_eur", "_xau"):  # longest first
        if mode.endswith(suffix):
            return mode[:-len(suffix)]
    return mode


def _squeeze_v2_live_hold_active(entry_type: str) -> bool:
    """SQUEEZE_V2_LIVE_HOLD (2026-09-10 rule:R3) が winner を shadow 強制する条件。

    _tick_entry の hold ブロックと R2 shadow demote gate の両方が同じ述語を
    読む (2026-12-05 rule:R2 batch 3、PR #401 Codex P2): hold が効く cell は
    live 送信が構造的にゼロ = shadow-only primary 経路なので、live-tier exempt
    (_PAIR_PROMOTED) による demote 免除を適用しない。
    """
    return (
        str(entry_type or "") == "bb_squeeze_breakout"
        and _os.environ.get("SQUEEZE_REDESIGN_V2") == "1"
        and _os.environ.get("SQUEEZE_V2_LIVE_HOLD", "1") == "1"
    )


def _mode_is_shadow_only(mode: str) -> bool:
    """MODE_CONFIG で shadow_only=True のモードか (構造的 shadow-only 保証)。

    2026-07-10 (user 承認 D2): shadow_only モード発のシグナルは「資格」
    (tier/promote/whitelist/sentinel) に関係なく OANDA へ送信しない。
    「資格」ではなく「実状態」の gate としてチェックする — 判定箇所:
      1. _tick_entry の送信ガード最終段 (PRIME/GRAIL/C1/kalman/edge-cell の
         全 force-live override より後、OANDA 送信判定より前)
      2. _resend_promote_gate_block_reason (再送/補完送信 gate)
      3. _resolve_is_shadow_for_write (write-path safeguard)
    これにより N<10 sentinel minlot 経路・_SHIELD_EUR_DT_WHITELIST bypass を
    含む全経路で live 発火しない。
    """
    return bool(MODE_CONFIG.get(mode, {}).get("shadow_only", False))


# ── shadow_only mode 限定の下流 live 保護 gate 迂回 (rule:R3, 2026-09-23) ──
# rnb lane-health precheck (wiki/analyses/rnb-shadow-lane-health-precheck-2026-09-22
# §6/§8 (i)): rnb_usdjpy の shadow 行ゼロ (09-12 以降 BUY bar 6/6) の真因は
# _tick_entry 下流の live 保護 gate (velocity_down / mtf_strong_bias / 1h_rr_low)
# の hard block だった。shadow_only mode は OANDA 送信が構造的にゼロ
# (_mode_is_shadow_only 3 点 block) でこれらの gate が守る資本が存在せず、
# 365d ablated BT も同 gate を適用していない (BT⇄live 母集団の非同期)。
# よって対象 mode ではこの 3 gate だけ hard block → shadow 化 (_is_shadow=True)
# に振り替え、N 蓄積路を開く (4 原則 #4)。
#
# 意図的に狭くしている:
#   * mode 単位の明示 allowlist — _mode_is_shadow_only() の汎用化は不可。
#     daytrade_audjpy (shadow_only=True) は WS3 stage-2 pre-reg 🔒 の母集団定義
#     に触るため、拡張は当該 pre-reg の amendment (Rule 1) が先。
#   * _is_shadow_eligible_full には足さない — 同 flag は session / regime /
#     gbp_asia / recent_emit / session_pair / spread / spike 等 9 経路で参照され、
#     帰属していない gate まで母集団が変わる。
#   * session_hours (UTC 7-20) は rnb でも hard block のまま (窓外行を LOCK
#     母集団に入れない — stale bar アーティファクト対策、precheck §5/§8 (d))。
#   * gate 閾値 (8.0pip / RR 1.2 / strength) は不変。
# 実効条件は「allowlist ∈ ∧ MODE_CONFIG.shadow_only=True」の AND — mode が live 化
# (shadow_only=False) されれば迂回は自動で消える (fail-closed)。
# LOCK rnb-support-bounce-shadow-forward の母集団 gate 構成が変わるため、registry
# message に AMENDMENT (デプロイ日 / 変更前 N=2 / 層別既定) を同 PR で事前宣言。
# pin: tests/test_rnb_shadow_only_downstream_relax.py
_SHADOW_ONLY_DOWNSTREAM_RELAX_MODES = frozenset({"rnb_usdjpy"})
_SHADOW_ONLY_DOWNSTREAM_RELAX_GATES = ("velocity_down", "mtf_strong_bias", "1h_rr_low")
# relax 経由で生まれた行の per-row provenance — reasons に永続する
# ([HOURBLOCK_CLASS_EXEMPT] marker と同型)。LOCK amendment の層別キー (一次):
# 「relax が無ければ存在しなかった行」をデプロイ時刻に依存せず識別する。
_SHADOW_RELAX_REASON_TAG = "[SHADOW_RELAX]"
# 送信前拒否・shadow 化の観測性 (rule:R3 2026-09-23、pre-send-guard-observability-r3):
#   [SHADOW_BYPASS] <gate> — _UNIVERSAL_SENTINEL 等 `_is_shadow_eligible_full` 分岐の
#     shadow bypass (`[SHADOW] <gate> bypass:` ログ) を row reasons に永続 (DB logs は
#     8000 行で刈り込まれる)。gate ラベルは `_block` reason の正規化キーと同じ語彙。
#   [PROMO_BLOCK] <cause> — `_is_promoted_ex` の block cause (mode_off / pair_demoted /
#     force_demoted / session_filter …) を post-gate escalation の event 時点で永続。
#     転記時に現在の strategy mode を読むと誤帰属する (Codex P2 4075642847)。
#   order_bar_dedup_first:<reason_key> — order-bar 予約後の terminal `_block` の最初の
#     理由を gate_block_daily に 1 回だけ永続 (以後の tick は `order_bar_dedup` に固定され
#     本当の blocker が消えるため)。既存の reason 正規化 (`split('(')[0]`) を使う。
# pin: tests/test_pre_send_guard_observability_r3.py
_SHADOW_BYPASS_REASON_TAG = "[SHADOW_BYPASS]"
_PROMO_BLOCK_REASON_TAG = "[PROMO_BLOCK]"
# entry 時 SL/TP 構築の分岐 provenance (rule:R3 2026-09-26、record-only):
#   [SLTP_CONSTRUCT] sl=<preserve|sr|atr_nosr|atr_rrlow> clamp=<none|min|max> lowliq=<0|1>
#     fastsl=<0|1> ct=<0|1> rn=<0|1> mtf_tp=<1.0|1.3> range_tp=<0|1>
#     decl_sl_p=<sig SL 距離 pip|na> sl_p=<row SL 距離> decl_tp_p=<sig TP 距離|na> tp_p=<row TP 距離>
#     entry_drift_p=<|current_price − sig.entry| pip|na>
#     — decl_* は **signal entry (sig["entry"]) からの距離**、sl_p / tp_p は **実約定基準価格
#     (current_price = bid/ask) からの距離**。基準を分けるのは、closed-bar signal を後の tick で
#     執行する rebase (`rebase_tp_to_current_price`) や slippage で current_price が sig.entry から
#     ずれると、両方を current_price から測ると宣言側が偽の拡大/縮小に見えるため
#     (PR #300 review P2 4110716471)。ずれ自体は entry_drift_p で読む。
#     — `_tick_entry` の共有 SL/TP 経路 (C0a: SR/ATR 選択 + MIN/MAX clamp、C0c: 低流動性 /
#     fast-SL / カウンタートレンド / ラウンドナンバー、C0d: MTF TP ×1.3、range BB_mid TP) が
#     どの分岐を通ったかを fill 行に残す。宣言 (sig) と実発注の乖離を fill 毎に復元するための
#     計装で、kalman_d7 / carry_dip の「SL 契約破棄の機構は未特定」を live 実測率で閉じる前提。
#   [BROKER_TP] basis=<qh|exempt|range_mr|wg_none|passthrough> mult=<0.85|1.0> tp_p=<broker TP 距離|na>
#     — OANDA へ送った TP (C0b quick-harvest) を row に永続 (demo 行 tp 列は宣言のまま)。
#     tp_p は [SLTP_CONSTRUCT] の tp_p と同じ current_price 基準 (readout で直接比較可)。
#   どちらも選択子 (is_shadow / gate / lot) には触れない。読み手: tools/sltp_construct_readout.py
# pin: tests/test_sltp_construct_marker_r3.py
_SLTP_CONSTRUCT_REASON_TAG = "[SLTP_CONSTRUCT]"
_BROKER_TP_REASON_TAG = "[BROKER_TP]"
_SLTP_TRACE_KEYS = ("sl", "clamp", "lowliq", "fastsl", "ct", "rn", "mtf_tp", "range_tp")


def _new_sltp_trace(decl_entry: float, decl_sl: float, decl_tp: float) -> dict:
    """SL/TP 構築 provenance の初期状態。`sl="unset"` が残る行は構築経路を通っていない。
    decl_entry = sig["entry"] (宣言 SL/TP 距離の基準)。"""
    return {
        "sl": "unset", "clamp": "none", "lowliq": 0, "fastsl": 0, "ct": 0, "rn": 0,
        "mtf_tp": 1.0, "range_tp": 0,
        "decl_entry": float(decl_entry or 0.0),
        "decl_sl": float(decl_sl or 0.0), "decl_tp": float(decl_tp or 0.0),
    }


def _pip_dist(a: float, b: float, pip_mult: float) -> str:
    try:
        if a and b and a > 0 and b > 0:
            return f"{abs(float(a) - float(b)) * pip_mult:.1f}"
    except (TypeError, ValueError):
        pass
    return "na"


def _format_sltp_construct_marker(trace: dict, *, current_price: float, sl: float,
                                  tp: float, pip_mult: float) -> str:
    parts = [f"{k}={trace.get(k)}" for k in _SLTP_TRACE_KEYS]
    # 宣言側は signal entry 基準 (無ければ current_price に退避)、実発注側は current_price 基準
    decl_entry = trace.get("decl_entry") or current_price
    parts.append(f"decl_sl_p={_pip_dist(trace.get('decl_sl'), decl_entry, pip_mult)}")
    parts.append(f"sl_p={_pip_dist(sl, current_price, pip_mult)}")
    parts.append(f"decl_tp_p={_pip_dist(trace.get('decl_tp'), decl_entry, pip_mult)}")
    parts.append(f"tp_p={_pip_dist(tp, current_price, pip_mult)}")
    parts.append(f"entry_drift_p={_pip_dist(trace.get('decl_entry'), current_price, pip_mult)}")
    return f"{_SLTP_CONSTRUCT_REASON_TAG} " + " ".join(parts)


def _format_broker_tp_marker(basis: str, mult: float, *, broker_tp, entry_price: float,
                             pip_mult: float) -> str:
    """broker TP の距離は **実約定基準価格 (current_price = row entry_price)** から測る —
    [SLTP_CONSTRUCT] の tp_p と同じ基準にして readout で比較可能にする (quick-harvest の
    計算基準 `_signal_price` ではない — PR #300 review P2 4110734587)。"""
    tp_p = _pip_dist(broker_tp, entry_price, pip_mult) if broker_tp is not None else "na"
    return f"{_BROKER_TP_REASON_TAG} basis={basis} mult={mult} tp_p={tp_p}"


def parse_sltp_construct_marker(reasons) -> "dict | None":
    """row reasons から [SLTP_CONSTRUCT] を 1 件読む (読み手用)。無ければ None。"""
    if not isinstance(reasons, (list, tuple)):
        return None
    for r in reasons:
        if isinstance(r, str) and r.startswith(_SLTP_CONSTRUCT_REASON_TAG + " "):
            out: dict = {}
            for kv in r[len(_SLTP_CONSTRUCT_REASON_TAG) + 1:].split(" "):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    out[k] = v
            return out
    return None
ORDER_BAR_FIRST_BLOCK_REASON_PREFIX = "order_bar_dedup_first:"
# oanda_audit block_reason の promo cause 表記は 2 世代ある:
#   * `shadow_tracking(session_filter_out)` — P-V4 (2026-07-02) の legacy variant。
#     exact pin (tests/test_session_filter_promotion_guard.py) と KB 参照を持つ契約
#     なので書き換えない。意味は promo cause `session_filter` と同一。
#   * `shadow_tracking(promo_block:<cause>)` — 2026-09-23 R3 の標準表記 (他 cause)。
# 消費側 (転記 / 集計) は文字列比較ではなく本 helper で cause に正規化する
# (PR #293 review P2 4078290940)。row reasons の `[PROMO_BLOCK] <cause>` は両世代とも
# 標準表記で付く。
_LEGACY_PROMO_BLOCK_AUDIT_ALIASES = {"session_filter_out": "session_filter"}


def promo_block_cause_from_audit(block_reason) -> str:
    """oanda_audit block_reason → promotion gate の block cause ("" = promo 由来でない)."""
    s = str(block_reason or "")
    if not s.startswith("shadow_tracking(") or not s.endswith(")"):
        return ""
    inner = s[len("shadow_tracking("):-1]
    if inner.startswith("promo_block:"):
        return inner[len("promo_block:"):]
    return _LEGACY_PROMO_BLOCK_AUDIT_ALIASES.get(inner, "")


def _mode_downstream_relax(mode: str) -> bool:
    """shadow_only mode 限定の下流 live 保護 gate 迂回が有効か。

    allowlist 所属 **かつ** 現に shadow_only=True の両方を要求する (「資格」ではなく
    「実状態」で gate する — lesson: eligible と effective を区別する)。
    """
    return mode in _SHADOW_ONLY_DOWNSTREAM_RELAX_MODES and _mode_is_shadow_only(mode)


# SL/TPチェック間隔（秒）— シグナル計算とは独立して高頻度実行
# 旧2秒 → 0.5秒: スリッページ削減（本番で50%のSL_HITが0.5p超過していた）
SLTP_CHECK_INTERVAL = 0.5


class _NoPriceError(Exception):
    """価格取得不可を示す内部例外"""
    pass


class DemoTrader:
    def __init__(self, db: DemoDB):
        self._db = db
        # price_shock_rev watchdog verdict must be loaded before the startup
        # resend path (and any classmethod gate) runs — the class-level set
        # starts empty on every restart (Codex P1 4214808057).
        try:
            self._refresh_price_shock_rev_in_process_demotions(force=True)
        except Exception:
            pass
        self._engine = LearningEngine(db)
        self._daily_review = DailyReviewEngine(db, self._engine)
        self._oanda = OandaBridge(db=self._db)
        # P0-6: surface any pending_oanda_ops that survived a previous crash
        # so an operator can reconcile rather than losing the failure
        # silently. Best-effort — never block startup on this.
        try:
            import logging as _logging
            _recovered = self._oanda.recover_pending_ops()
            if _recovered.get("pending") or _recovered.get("failed"):
                _logging.getLogger(__name__).warning(
                    f"[DemoTrader] OANDA pending-ops recovery: {_recovered}"
                )
        except Exception as _exc:
            import logging as _logging
            _logging.getLogger(__name__).warning(
                f"[DemoTrader] OANDA pending-ops recovery failed: {_exc}"
            )
        self._lock = threading.Lock()

        # モード別ランナー管理
        self._runners = {}   # mode -> {"running": bool, "thread": Thread}

        # SL/TPチェッカー（全モード共通、高頻度）
        self._sltp_running = False
        self._sltp_thread = None

        # HMM Regime overlay (logging-only comparison with rule-based)
        self._hmm = HMMRegime()
        # v9.0: Warm-start HMM agreement data from DB (deploy survivable)
        try:
            _ag_str = self._db.get_system_kv("hmm_agreement", "{}")
            _ag_data = json.loads(_ag_str)
            if _ag_data:
                self._hmm._agreement = _ag_data
                _ag_summary = ', '.join(f'{k}:{v.get("total",0)}obs' for k,v in _ag_data.items())
                print(f"[HMM] Agreement warm-start: {_ag_summary}", flush=True)
        except Exception:
            pass
        # v9.0: Auto-fit HMM on startup (background thread).
        # Skip under pytest: many DemoTrader instances are constructed and
        # each fit is CPU-heavy, while tests do not assert fitted HMM params.
        self._hmm_fit_thread = None
        if "pytest" not in sys.modules:
            self._hmm_fit_thread = threading.Thread(
                target=self._auto_fit_hmm, daemon=True, name="hmm-autofit"
            )
            self._hmm_fit_thread.start()

        # デイリーレビューエンジン — **defer 起動** (rule:R3, 2026-09-22)。
        # ここは gunicorn master の import 時に走る。旧 `start()` は UTC 0 時台の
        # 起動で即レビュー + 204MB backup を master で回し、その最中に fork された
        # worker の SQLite が永久ハングした (HTTP 全盲 3h19m〜3h31m × 3 回:
        # 09-12 / 09-15 / 09-22)。スレッド実起動は serving process の heartbeat
        # (app.py `_positioning_heartbeat` → `ensure_daily_review_running`) に一本化。
        # 詳細: knowledge-base/wiki/analyses/http-blind-fork-poisoning-2026-09-22.md
        self._daily_review.start(defer=True)

        # OANDA trade mappings をDBから復元（デプロイ後のリスタート対策）
        try:
            mappings = self._db.get_oanda_mappings()
            self._oanda.restore_mappings(mappings)
        except Exception as e:
            print(f"[OandaBridge] mapping restore skipped: {e}", flush=True)

        # ── v9.2: Regime Guardrail cache ──
        # SELL bias 法医学 (2026-04-17) で特定された 2 悪性 regime×direction cell を block
        #   * uncertain × SELL — Live N=72 -121.8p WR 27.8% (t=-3.29, p=0.0016)
        #   * up_trend  × BUY  — Live N=60  -89.1p WR 31.7%
        # 独立 regime labeler (slope_t + ADX) で M30 足から判定、5分 TTL でキャッシュ。
        # Rollback: 環境変数 REGIME_GUARDRAIL_ENABLED=0 で即 off。
        # 詳細: knowledge-base/wiki/analyses/sell-bias-forensics-2026-04-17.md
        self._regime_cache = {}  # instrument -> (fetched_at: datetime, regime: str)
        self._regime_cache_ttl_sec = 300  # 5分 — M30 足の粒度に対して十分頻繁

        # ── v9.3: MTF Regime Engine shadow monitor ──
        # D1 dominant × H4 confirm × H1 trigger の 7-class ラベラ.
        # 6.5年 × 3 pair 検証で baseline labeler に対し η² improvement:
        #   USD_JPY 3.3×, EUR_USD 105×, GBP_USD 4.8× (fwd-120h)
        # 115 trade retrospective 検証で aligned vs conflict:
        #   LIVE: WR 57.9% vs 35.0% (ΔWR +22.9pp, ΔEV +17.3p)
        #   counterfactual: MTF gate で LIVE PnL -6.7p → +162.1p
        # 当面は monitor-only (log 出力 + DB 記録). Live gate は N≥30 / 14日観察後.
        # 詳細: knowledge-base/wiki/analyses/mtf-regime-validation-2026-04-17.md
        self._mtf_cache: dict = {}  # instrument -> (fetched_at, mtf_regime, d1_label, h4_label)
        self._mtf_cache_ttl_sec = 1800  # 30分 — H4 足の粒度に合わせ長めに取る

        # ── v9.x (2026-04-22): Alpha158 Bonferroni 有意 factor snapshot ──
        # tools/alpha_factor_snapshot.py の 5 factor (KSFT2/KSFT/RSV10/ROC10/QTLD5)
        # を signal fire 時点で demo_trades.alpha_snapshot (JSON) に記録.
        # Shadow N≥30 到達後に post-hoc IC 再測定 → 既存戦略 filter 合成判断.
        # demo_db.py schema 編集を避けるため trader 側で idempotent ALTER 実行.
        # literal SQL (CWE-89 safe).
        try:
            with self._db._safe_conn() as _conn:
                _conn.execute(
                    "ALTER TABLE demo_trades ADD COLUMN alpha_snapshot TEXT DEFAULT ''"
                )
        except Exception:
            pass  # column already exists

        # デプロイ中にOANDA未連携のOPENトレードを補完送信
        self._resend_pending_oanda_trades()

        # ── 戦略自動昇格: デモで実績を積んだ戦略のみOANDA実行 ──
        # 昇格条件: N >= 30 かつ EV > 0（デモ実績ベース）
        # 降格条件: N >= 30 かつ EV < -0.5
        # 未評価（N < 30）: デモのみ（OANDA連携しない）
        self._promoted_types: dict = {}  # {entry_type: {"status": "promoted"|"demoted"|"pending", "n": N, "wr": WR, "ev": EV}}
        # v6.2 fix: N-cache を _evaluate_promotions() の前に復元
        # → _evaluate_promotions() が DB集計で権威あるデータに上書き
        try:
            _n_str = self._db.get_system_kv("strategy_n_cache", "{}")
            self._strategy_n_cache = json.loads(_n_str)
            if self._strategy_n_cache:
                print(f"[v6.2] N-cache warm-start: {len(self._strategy_n_cache)} strategies", flush=True)
        except Exception:
            self._strategy_n_cache = {}
        self._evaluate_promotions()  # 起動時に評価 → _strategy_n_cache を DB集計で上書き

        # チューナブルパラメータ（学習エンジンが調整、全モード共通）
        # NOTE: sl_adjust / tp_adjust / session_blacklist は廃止
        #   SMC戦略(turtle_soup, trendline_sweep)の精密SL/TPを
        #   グローバル乗数で破壊するリスクがあるため完全パージ
        #   (2026-04-05 learning engine audit)
        self._params = {
            "confidence_threshold": 30,  # デモ: 30%（学習データ蓄積優先、本番は40推奨）
            "max_open_trades": 8,  # グローバル安全上限（実際の制御は通貨ペア×モードクラス別）
            "entry_type_blacklist": [],
            "learn_every_n": 10,
            # 同方向連敗制御: N連敗で同方向エントリーを一時停止
            "max_consecutive_losses": 3,           # 同方向3連敗で一時停止
            "daily_loss_limit_pips": -99999,      # デモ: 制限なし
            "max_drawdown_pips": -99999,           # デモ: 制限なし
        }
        self._trade_count_since_learn = 0
        self._last_learning_ts = 0.0  # epoch — dedup guard for _trigger_learning
        self._last_signals = {}   # mode -> last signal dict
        # 連敗トラッカー: mode -> {"direction": str, "count": int}
        self._consec_losses = {}  # mode -> {dir -> consecutive_loss_count}
        # SL後クールダウン: mode -> {"price": float, "time": datetime, "direction": str}
        # Cooldown tracking. Key:
        #   (mode, instrument, direction, is_shadow) -> {time, price, exit_price, ...}
        # 2026-04-30 (rule:R3): mode 単独 key だと USD_JPY scalp の SL 直後に
        # EUR_USD scalp や 反対方向 signal も全停止し N 蓄積を毀損していた。
        # 連敗カウンタは direction-aware なのに cooldown は両方向停止という
        # 設計の非対称も解消。shadow と live を分離 (shadow exit は live cooldown
        # を発火しない) するため is_shadow も key に含める。
        self._last_exit = {}
        # ── リバウンド対策: 全方向連敗トラッカー + 価格ベロシティ ──
        self._total_losses_window = []  # [(timestamp, mode, pips)] 直近の全損失記録
        self._price_history = {}        # {instrument: [(timestamp, price)]} 通貨ペア別価格推移
        # ── Cross-thread dedup: race-condition下での同一シグナル二重発火を抑制 ──
        # キー: (entry_type, instrument, direction) → 最終 reserve 時刻
        # 60秒以内の同一キーをブロック (DB commit を待たない即時判定で
        # 並行モードスレッドの open_trades fetch race を回避)
        self._recent_signal_emits = {}
        # Closed-bar order-layer dedup. Keyed by
        # (entry_type, instrument, direction, closed_bar_ts), shared by primary
        # and shadow emit paths because strategy instances are rebuilt per poll.
        self._order_bar_signal_emits = {}
        # 2026-04-30 diagnostics: count dedup outcomes per emit path so we can
        # tell from /api/admin/dedup_status whether the gate is actually being
        # called and whether it's blocking or passing.
        self._dedup_stats = self._new_dedup_stats()
        # 2026-04-30 (rule:R3): Restart-resilient state recovery — dedup gate
        # is in-memory only, so each gunicorn restart loses the 60s history.
        # During active development with multiple deploys/hour, this lets
        # clusters slip through (observed: 19 leak rows during 17min deploy
        # storm @07:57-08:14 UTC). Hydrate the dict from recent DB
        # rows so the gate keeps blocking even immediately post-restart.
        # Look back one hour because tf-aware dedup windows can be 1h.
        try:
            hydrated = self._db.get_recent_signal_emits(window_sec=3600) or {}
            for key, ts in hydrated.items():
                self._recent_signal_emits[key] = ts
            self._dedup_stats["hydrated_from_db"] = len(hydrated)
            if hydrated:
                print(
                    f"[startup/dedup_hydrate] restored {len(hydrated)} keys "
                    f"from last 3600s DB rows",
                    flush=True,
                )
        except Exception as _he:
            print(f"[startup/dedup_hydrate] skipped: {_he}", flush=True)

        # ── Equity Curve Protector: 段階的DDロット縮小 v7.0 ──
        # v7.0: binary ON/OFF -> graduated reduction (risk_analytics.DD_LOT_TIERS)
        #   DD >= 2%: lot * 0.80 | DD >= 4%: lot * 0.60
        #   DD >= 6%: lot * 0.40 | DD >= 8%: lot * 0.20
        #   Recovery uses same thresholds (no instant full-open)
        # v9.0: DD計算基準を環境変数で設定可能。OANDA口座残高の成長に追従。
        # デフォルト1000pip。OANDA_EQ_BASE_PIPS で実口座残高のpip換算値を設定。
        # 例: 残高454,816円 / pip_value≈100円 = ~4,548pip → OANDA_EQ_BASE_PIPS=4548
        self._EQ_BASE_CAPITAL_PIPS = float(
            _os.environ.get("OANDA_EQ_BASE_PIPS", "1000.0")
        )

        # ── Track C D-b (user 承認 2026-07-28): JPY 台帳が DD multiplier の SSOT ──
        # pip/1000 台帳は (a) 分母が実資本と無関係 (b) lot-blind で JPY 感応度を最大
        # 1/16 圧縮 (c) 回復非対称 14 倍 (+928p vs +4,088 JPY) の恒久ロック構造だった
        # (track-c-plumbing-audit-2026-07-28 / D-a broker 実測)。tiers と MC ruin gate は
        # 存続 — 測り方 (estimand) のみ実 NAV 比 (JPY) に訂正する。
        # 分母 = clean 期初期資本 (D-a: 入金推定 359,109 JPY)。
        self._EQ_BASE_CAPITAL_JPY = float(
            _os.environ.get("OANDA_EQ_BASE_JPY", "359109.0")
        )
        # D-a 実測の clean live 加重平均 pip 価値 (ruin 計量の pip→JPY 整合用)
        self._JPY_PER_PIP_AVG = float(
            _os.environ.get("OANDA_JPY_PER_PIP_AVG", "61.9")
        )

        # ── v8.9: Equity Reset — クリーンデータ起点 ──
        # v8.4以前のXAU損失(-2,280pip)+pre-cutoffバグデータが永久にDDを汚染していた。
        # v8.4(XAU停止+Shadow除去)以降のFX-onlyデータからequityを再計算する。
        # v8.9c: 毒性ブロック+is_shadow修正デプロイ後のクリーンデータ起点
        # 4/10-4/13 15:00: FORCE_DEMOTED戦略がshadow=0で走りDD計算を汚染
        # 4/13 15:00以降: 毒性ブロック5件+is_shadow修正+EUR_USD SELLブロック適用済み
        _EQ_RESET_CUTOFF = "2026-04-13T15:00:00"
        _eq_reset_flag = "eq_reset_v89c"
        _eq_reset_done = self._db.get_system_kv(_eq_reset_flag, "0")
        if _eq_reset_done != "1":
            try:
                _all_trades = self._db.get_all_closed()
                _eq_r = 0.0
                _eq_r_peak = 0.0
                for _t in _all_trades:
                    _et = _t.get("entry_time", "") or _t.get("created_at", "") or ""
                    if _et < _EQ_RESET_CUTOFF:
                        continue
                    if _t.get("is_shadow", 0) == 1:
                        continue
                    _inst = _t.get("instrument", "")
                    if "XAU" in _inst:
                        continue
                    _pnl = float(_t.get("pnl_pips", 0) or 0)
                    _eq_r += _pnl
                    if _eq_r > _eq_r_peak:
                        _eq_r_peak = _eq_r
                _dd_r = _eq_r_peak - _eq_r
                _dd_r_pct = _dd_r / max(self._EQ_BASE_CAPITAL_PIPS, 1.0)
                _new_mult = get_dd_lot_multiplier(_dd_r_pct)
                self._eq_peak = _eq_r_peak
                self._eq_current = _eq_r
                self._dd_lot_mult = _new_mult
                self._defensive_mode = _new_mult < 1.0
                self._db.set_system_kv("eq_peak", str(round(self._eq_peak, 2)))
                self._db.set_system_kv("eq_current", str(round(self._eq_current, 2)))
                self._db.set_system_kv("dd_lot_mult", str(round(self._dd_lot_mult, 2)))
                self._db.set_system_kv("defensive_mode", "1" if self._defensive_mode else "0")
                self._db.set_system_kv(_eq_reset_flag, "1")
                print(f"[v8.9b] EquityReset: Recalculated from {_EQ_RESET_CUTOFF} "
                      f"(FX-only, non-shadow). peak={self._eq_peak:.1f} "
                      f"current={self._eq_current:.1f} DD={_dd_r_pct:.1%} "
                      f"lot_mult={self._dd_lot_mult}", flush=True)
            except Exception as e:
                print(f"[v8.9] EquityReset failed, falling back to DB restore: {e}",
                      flush=True)
                self._eq_peak = 0.0
                self._eq_current = 0.0
                self._defensive_mode = False
                self._dd_lot_mult = 1.0
        else:
            # Normal restore path (post-reset)
            try:
                self._eq_peak = float(self._db.get_system_kv("eq_peak", "0.0"))
                self._eq_current = float(self._db.get_system_kv("eq_current", "0.0"))
                self._defensive_mode = self._db.get_system_kv("defensive_mode", "0") == "1"
                self._dd_lot_mult = float(self._db.get_system_kv("dd_lot_mult", "1.0"))
                if self._eq_peak != 0 or self._eq_current != 0:
                    _dd = self._eq_peak - self._eq_current
                    _dd_pct = _dd / max(self._EQ_BASE_CAPITAL_PIPS, 1.0)
                    print(f"[v7.0] EquityProtector restored: peak={self._eq_peak:.1f} "
                          f"current={self._eq_current:.1f} DD={_dd_pct:.1%} "
                          f"lot_mult={self._dd_lot_mult}", flush=True)
            except Exception as e:
                self._eq_peak = 0.0
                self._eq_current = 0.0
                self._defensive_mode = False
                self._dd_lot_mult = 1.0
                print(f"[v7.0] EquityProtector DB restore failed, defaults: {e}",
                      flush=True)

        # ── Track C D-b: JPY 台帳の初期化/復元 ──
        # 初回は D-a broker 実測 (2026-07-28、oanda_trades.realized_pl N=339) の値で
        # 再基準化 (eq_peak 再アンカー)。以後は per-close で JPY 累積。
        # 母集団 = broker 実約定 (oanda_trade_id != '') ∧ 非 XAU (close path 参照)。
        _jpy_flag = "eq_jpy_ledger_v1"
        if self._db.get_system_kv(_jpy_flag, "0") != "1":
            self._eq_peak_jpy = float(_os.environ.get(
                "OANDA_EQ_JPY_PEAK_INIT", "359288.47"))   # D-a: clean 期 equity peak
            self._eq_current_jpy = float(_os.environ.get(
                "OANDA_EQ_JPY_CURRENT_INIT", "326472.58"))  # D-a: 2026-07-28 実測
            try:
                self._db.set_system_kv("eq_peak_jpy", str(round(self._eq_peak_jpy, 2)))
                self._db.set_system_kv("eq_current_jpy", str(round(self._eq_current_jpy, 2)))
                self._db.set_system_kv(_jpy_flag, "1")
            except Exception as _je:
                print(f"[track-c] JPY ledger anchor persist failed: {_je}", flush=True)
            print(f"[track-c] JPY ledger anchored (D-a 実測): "
                  f"peak={self._eq_peak_jpy:.0f} current={self._eq_current_jpy:.0f} "
                  f"DD={(self._eq_peak_jpy - self._eq_current_jpy) / max(self._EQ_BASE_CAPITAL_JPY, 1.0):.2%}",
                  flush=True)
        else:
            try:
                self._eq_peak_jpy = float(self._db.get_system_kv("eq_peak_jpy", "0.0"))
                self._eq_current_jpy = float(self._db.get_system_kv("eq_current_jpy", "0.0"))
            except Exception:
                self._eq_peak_jpy = 0.0
                self._eq_current_jpy = 0.0
        # JPY 台帳が有効な場合は起動時に multiplier を JPY DD で整合させる
        if self._eq_peak_jpy > 0:
            _dd_jpy_pct = (self._eq_peak_jpy - self._eq_current_jpy) / max(
                self._EQ_BASE_CAPITAL_JPY, 1.0)
            self._dd_lot_mult = get_dd_lot_multiplier(_dd_jpy_pct)
            self._defensive_mode = self._dd_lot_mult < 1.0
            try:
                self._db.set_system_kv("dd_lot_mult", str(round(self._dd_lot_mult, 2)))
                self._db.set_system_kv("defensive_mode",
                                       "1" if self._defensive_mode else "0")
            except Exception:
                pass
            print(f"[track-c] DD multiplier from JPY ledger: "
                  f"DD={_dd_jpy_pct:.2%} lot_mult={self._dd_lot_mult}", flush=True)

        self._trade_high_water = {}     # trade_id -> max favorable price（BE/トレーリング用）
        # ── MAFE (Max Adverse / Favorable Excursion) ──
        # 2026-05-01 audit P0-5: protect read-modify-write sequences on
        # the per-trade trackers below. They are touched from at least
        # _sltp_loop, _main_loop and _sync_oanda_closures concurrently;
        # without a lock the inner-dict mutations (`_mt["max_high"] = ...`)
        # and the pop+cleanup sequences race. RLock so a tick can hold it
        # across nested helpers without self-deadlock.
        self._tracker_lock = threading.RLock()
        self._mafe_tracker = {}         # {trade_id: {"max_high": float, "min_low": float}}
        # ── 建値ガード用: エントリー時ATR保存 ──
        self._entry_atr = {}            # {trade_id: atr_value (raw price units)}
        # 2026-10-21 (rule:R3, SL storm family A/B の根): LIVE 行の「最終 broker 確認済み
        # SL」の in-memory 写し {trade_id: sl}。耐久脚は DB (update_sl_tp) で、本 dict は
        # DB 書込み失敗 (2026-08-21 Disk 満杯型) でも次 tick の baseline が ON_FILL SL へ
        # 戻らないための保険。shadow 行には使わない。storm-guard-design-2026-09-22 §8
        self._live_sl_sent = {}
        # ── SL狩り対策: クロス戦略カスケード防御 + Fast-SL検出 ──
        self._sl_hit_history = []       # [(timestamp, instrument, entry_type, hold_sec)] SL_HIT履歴
        # ── MTF連携: 15m DT → 1m Scalp 戦略バイアス（通貨ペア別）──
        self._15m_tactical_bias = {}  # {instrument: {direction, entry_type, ...}}
        # ── Confluence Scalp v2: MSS追跡 + Profit Extender ──
        self._mss_tracker = {}        # {trade_id: {"choch": dict|None, "msb": bool, "adx": float, "updated": datetime}}
        self._profit_extended = set() # Set of trade_ids that have been profit-extended (TP延伸済み)
        self._pyramided_trades = set()  # v6.4: 追加ポジション済みtrade_ids
        self._pyramid_inflight = set()  # trade_ids reserved before PYR broker calls
        self._entry_adx = {}            # v6.4: {trade_id: adx at entry}
        # ── v6.5: Cross-pair Exposure Manager ──
        self._exposure_mgr = ExposureManager()
        # ── ExposureManager: DB同期 (再起動時ゴースト防止) ──
        try:
            _open_for_exp = self._db.get_open_trades()
            for _ot_exp in _open_for_exp:
                _tid_exp = _ot_exp.get("trade_id", "")
                _inst_exp = _ot_exp.get("instrument", "USD_JPY")
                _dir_exp = _ot_exp.get("direction", "BUY")
                _units_exp = _ot_exp.get("units", 10000)
                _is_shadow_exp = bool(_ot_exp.get("is_shadow", 0))
                if _tid_exp:
                    self._exposure_mgr.add_position(_tid_exp, _inst_exp, _dir_exp,
                                                    _units_exp, is_shadow=_is_shadow_exp)
            if _open_for_exp:
                print(f"[ExposureManager] DB sync: {len(_open_for_exp)} open positions restored", flush=True)
        except Exception as _exp_err:
            print(f"[ExposureManager] DB sync failed: {_exp_err}", flush=True)
        # ── v6.5: External Alerting (Discord Webhook) ──
        self._alert_mgr = AlertManager()
        if self._alert_mgr.is_enabled:
            print("[v6.5] AlertManager: Discord Webhook enabled", flush=True)
        # ── v6.5: DD Phase Tagging (デモDDブレーカー代替) ──
        self._dd_phase_at_entry = {}  # {trade_id: bool} DD期間中のエントリーか
        # ── v9.0: Risk gate cache initialization (thread safety) ──
        self._agg_kelly_cache = None
        self._agg_kelly_cache_ts = 0.0
        self._ruin_prob_cache = None
        self._ruin_prob_cache_ts = 0.0
        # NOTE: _pending_limits はインメモリのみ。プロセス再起動(Render deploy等)で消失する。
        # 未約定の指値注文はリスタート後に失われるため、起動時ログで警告する。
        # 将来: OANDA APIのpending orders確認で復元する（要実装）
        self._pending_limits = {}     # {key: {signal, sl, tp, entry_type, sig, limit_price, created, mode, cfg, ...}}
        # v6.2: N-cache は L244 の _evaluate_promotions() で DB集計から構築済み
        # (warm-start復元は L244 の前で実行、_evaluate_promotions() が上書き)
        # v6.1: GBP_USD Strict Friction Guard — 指値失効後クールダウン
        self._limit_expired_cd = {}   # {f"{inst}_{direction}": expiry_datetime}
        # 起動済みモード追跡（ヘルスチェッカー用）
        self._started_modes = set()
        self._user_stopped_modes = set()  # 明示的にstop()されたモード（ウォッチドッグ対象外）
        self._health_thread = None
        self._watchdog_thread = None
        self._last_request_tick = {}  # mode -> timestamp (リクエスト駆動tick用)
        # ── OANDA専用サーキットブレーカー (デモは制限なし) ──
        self._oanda_was_active = False  # 前回のOANDA active状態 (再開検出用)
        self._oanda_resume_ts = None    # OANDA最終再開時刻 (リミットリセット基準)
        # ── Emergency Kill Switch (persistent, survives watchdog/deploy) ──
        self._emergency_killed = self._db.get_system_kv("emergency_killed", "0") == "1"
        if self._emergency_killed:
            print("[EMERGENCY_KILL] System is in KILLED state — all trading suspended. "
                  "Use emergency_resume() to restart.", flush=True)

    def _add_oanda_audit(self, *, trade_id: str, entry_type: str,
                         is_live: bool, bridge_status: str, block_reason: str,
                         direction: str = "", instrument: str = "",
                         units: int = 0, sr_meta=None):
        """Forward OANDA audit rows with optional SR metadata."""
        return self._oanda._add_audit(
            demo_trade_id=trade_id,
            entry_type=entry_type,
            is_live=is_live,
            bridge_status=bridge_status,
            block_reason=block_reason,
            direction=direction,
            instrument=instrument,
            units=units,
            sr_meta=sr_meta,
        )

    @staticmethod
    def _should_audit_shadow_emit(entry_type: str) -> bool:
        """Return True for all shadow-emit rows that need OANDA audit visibility.

        Pre-fix behavior (sr_-only) created a systematic shadow.n undercount for
        SENTINEL / Phase B-1 / FORCE_DEMOTED strategies via the
        shadow_emit_signals loop. See decision doc 2026-05-27 + ai/tasks queue
        entry of this date.
        """
        return True

    @staticmethod
    def _new_dedup_stats() -> dict:
        return {
            "primary_called": 0, "primary_blocked": 0, "primary_passed": 0,
            "shadow_called": 0, "shadow_blocked": 0, "shadow_passed": 0,
            "shadow_pass_log": [],  # last 20 events for forensic
            "hydrated_from_db": 0,  # rows hydrated at startup (set below)
        }

    def _ensure_dedup_path_stats(self, path: str) -> None:
        if not isinstance(getattr(self, "_dedup_stats", None), dict):
            self._dedup_stats = self._new_dedup_stats()
        for suffix in ("called", "blocked", "passed"):
            self._dedup_stats.setdefault(f"{path}_{suffix}", 0)
        self._dedup_stats.setdefault("shadow_pass_log", [])
        self._dedup_stats.setdefault("hydrated_from_db", 0)

    @staticmethod
    def _normalize_order_bar_ts(bar_ts):
        """Normalize closed-bar timestamps for order-layer per-bar dedup keys."""
        if bar_ts is None or bar_ts == "":
            return None
        try:
            if hasattr(bar_ts, "to_pydatetime"):
                bar_ts = bar_ts.to_pydatetime()
            elif isinstance(bar_ts, str):
                bar_ts = datetime.fromisoformat(bar_ts.replace("Z", "+00:00"))
            if isinstance(bar_ts, datetime):
                if bar_ts.tzinfo is None:
                    bar_ts = bar_ts.replace(tzinfo=timezone.utc)
                else:
                    bar_ts = bar_ts.astimezone(timezone.utc)
                return bar_ts.replace(microsecond=0).isoformat()
        except Exception:
            return str(bar_ts)
        return str(bar_ts)

    @classmethod
    def _closed_bar_ts_from_df(cls, df):
        """Return the timestamp of the latest closed bar used by signal compute."""
        try:
            if df is None or len(df) == 0:
                return None
            idx = getattr(df, "index", None)
            if idx is None or len(idx) == 0:
                return None
            return cls._normalize_order_bar_ts(idx[-1])
        except Exception:
            return None

    def _record_order_bar_dedup_block(self, *, mode: str, entry_type: str) -> None:
        if not hasattr(self, "_block_counts") or not isinstance(self._block_counts, dict):
            self._block_counts = {}
        if (
            not hasattr(self, "_block_counts_per_strategy")
            or not isinstance(self._block_counts_per_strategy, dict)
        ):
            self._block_counts_per_strategy = {}
        reason_key = "order_bar_dedup"
        mode_key = f"{mode}:{reason_key}"
        strat_key = f"{entry_type}:{reason_key}"
        self._block_counts[mode_key] = self._block_counts.get(mode_key, 0) + 1
        self._block_counts_per_strategy[strat_key] = (
            self._block_counts_per_strategy.get(strat_key, 0) + 1
        )

    def _persist_gate_block(self, *, mode: str, entry_type: str,
                            instrument: str, reason_key: str,
                            metric: float | None = None) -> None:
        """Best-effort durable gate-block aggregate (recording only).

        2026-09-11 (rule:R3, P8 hull 残余帰属): in-memory の _block_counts は
        再起動/デプロイで消え、Render ログは ~2 週で失効するため、block 帰属が
        永続面に存在しなかった (hull 残余 4.7x が 49 日間 localize 不能だった
        真因の 2 段目)。ここは記録のみ — 例外は握りつぶし、発注判断・ゲート
        挙動には一切影響しない。estimand 宣言:
        monitoring/estimand_declarations.yml: gate_block_attribution。
        """
        try:
            from modules.block_event_logger import record_block
            db_path = getattr(self._db, "_path", None)
            if db_path:
                record_block(db_path, mode=mode, entry_type=entry_type,
                             instrument=instrument, reason_key=reason_key,
                             metric=metric)
        except Exception:
            pass

    def _record_entry_block(self, mode: str, entry_type: str,
                            instrument: str, reason: str) -> None:
        """_tick_entry の _block() 実体 — in-memory 記帳 + 永続集計 + 診断ログ.

        2026-09-11 (rule:R3): 旧 _tick_entry 内 closure から抽出。in-memory
        カウンタのキー生成 (`reason.split('(')[0]` による動的値除去) と
        SENTINEL_BLOCK_DIAG 条件は旧 closure と同一 (挙動不変 pin:
        tests/test_block_event_logger.py)。追加は gate_block_daily への
        永続集計のみ。
        """
        if not hasattr(self, '_block_counts') or not isinstance(self._block_counts, dict):
            self._block_counts = {}
        if (
            not hasattr(self, '_block_counts_per_strategy')
            or not isinstance(self._block_counts_per_strategy, dict)
        ):
            self._block_counts_per_strategy = {}
        # 動的値(秒数,pip数等)を除去してキー爆発を防止 (2026-04-05 audit fix)
        _reason_key = reason.split('(')[0]
        k = f"{mode}:{_reason_key}"
        self._block_counts[k] = self._block_counts.get(k, 0) + 1
        # SENTINEL silent-block diagnosis (2026-05-27): preserve strategy attribution
        # without changing gate behavior.
        k_strat = f"{entry_type}:{_reason_key}"
        self._block_counts_per_strategy[k_strat] = (
            self._block_counts_per_strategy.get(k_strat, 0) + 1
        )
        # 2026-09-21 (rule:R3): keep the magnitude the gate measured. The
        # in-memory key drops everything after '(' to bound the key space, and
        # until today the durable table dropped it too — so the ps-seat readout
        # could prove `spread_wide` killed 6/6 opportunities but not whether the
        # spread was 3.1p (tunable) or 15p (structural). The daily rollup folds
        # it into min/mean/max per key, so the key space is unchanged.
        # 詳細: knowledge-base/wiki/analyses/ps-seat-supply-remeasure-2026-09-10.md §10
        try:
            from modules.block_event_logger import parse_reason_metric
            _reason_metric = parse_reason_metric(reason)
        except Exception:
            _reason_metric = None
        self._persist_gate_block(mode=mode, entry_type=entry_type,
                                 instrument=instrument, reason_key=_reason_key,
                                 metric=_reason_metric)
        if (
            entry_type in self._UNIVERSAL_SENTINEL
            or entry_type in self._SCALP_SENTINEL
            or entry_type in self._SILENT_DROP_DIAG_TYPES
        ):
            self._add_log(f"[SENTINEL_BLOCK_DIAG] {entry_type} blocked at: {reason}")
        return

    def _maybe_reserve_order_bar_emit(
        self,
        entry_type: str,
        instrument: str,
        signal: str,
        bar_ts,
        *,
        tf: str,
        mode: str,
        _path: str,
    ):
        """Reserve one order-layer emit per closed bar.

        Key space is shared by primary and shadow emit paths. The key does not
        include mode or is_shadow so parallel mode threads and SHADOW_ALWAYS
        bypass rows cannot duplicate the same bar-level observation.
        """
        norm_bar_ts = self._normalize_order_bar_ts(bar_ts)
        if not norm_bar_ts:
            return None
        key = (entry_type, instrument, signal, norm_bar_ts)
        now = datetime.now(timezone.utc)
        window_sec = self._tf_to_window_sec(tf)
        blocked = False
        with self._lock:
            if not isinstance(getattr(self, "_order_bar_signal_emits", None), dict):
                self._order_bar_signal_emits = {}
            if key in self._order_bar_signal_emits:
                self._record_order_bar_dedup_block(mode=mode, entry_type=entry_type)
                blocked = True
            else:
                self._order_bar_signal_emits[key] = now
                stale_cutoff = now - timedelta(seconds=max(7200, 2 * window_sec))
                self._order_bar_signal_emits = {
                    k: v for k, v in self._order_bar_signal_emits.items() if v > stale_cutoff
                }
        if blocked:
            # 永続集計は lock の外 (SQLite 書込みでモードスレッドを塞がない)。
            # 2026-09-11 rule:R3 P8 — 記録のみ、dedup 判定自体は不変。
            self._persist_gate_block(mode=mode, entry_type=entry_type,
                                     instrument=instrument,
                                     reason_key="order_bar_dedup")
            return key
        return None

    def _note_order_bar_first_block(self, key, *, mode: str, entry_type: str,
                                    instrument: str, reason: str) -> bool:
        """order-bar 予約後 terminal `_block` の最初の理由を 1 回だけ永続 (record-only).

        rule:R3 2026-09-23 (pre-send-guard-observability-r3): 予約 (`_maybe_reserve_
        order_bar_emit`) は後段 `_block` (recent_emit / cooldown / circuit-breaker /
        spike / spread・SL guard …) より前にあるため、一度 block されると同じ closed bar
        の以後の tick は `order_bar_dedup` で固定され、`gate_block_daily` の末尾が本当の
        blocker を隠す。ここでは同じ reason 正規化 (`split('(')[0]`) を使い、reason_key
        `order_bar_dedup_first:<reason_key>` を予約 key ごとに 1 回だけ記録する (キー空間
        は既存 reason 集合と同数で爆発しない)。判定・ゲート挙動には影響しない。
        """
        reason_key = str(reason).split("(")[0]
        with self._lock:
            store = getattr(self, "_order_bar_first_block", None)
            if not isinstance(store, dict):
                store = {}
                self._order_bar_first_block = store
            if key in store:
                return False
            store[key] = reason_key
            emits = getattr(self, "_order_bar_signal_emits", None)
            if isinstance(emits, dict) and len(store) > 512:
                for _k in [k for k in store if k not in emits]:
                    store.pop(_k, None)
        self._persist_gate_block(
            mode=mode, entry_type=entry_type, instrument=instrument,
            reason_key=f"{ORDER_BAR_FIRST_BLOCK_REASON_PREFIX}{reason_key}",
        )
        self._add_log(
            f"[ORDER_BAR_DEDUP] first terminal block after reservation: "
            f"{entry_type} {instrument} {key[2]} bar_ts={key[3]} reason={reason}"
        )
        return True

    def _order_bar_first_block_reason(self, key) -> str:
        """予約 key に記録済みの最初の terminal block reason_key ("" = 未記録)."""
        store = getattr(self, "_order_bar_first_block", None)
        if not isinstance(store, dict):
            return ""
        with self._lock:
            return str(store.get(key) or "")

    def _persist_promo_block_marker(self, trade_id: str, cause: str) -> None:
        """`[PROMO_BLOCK] <cause>` を row reasons に永続 (record-only、失敗はログのみ)."""
        if not trade_id or not cause:
            return
        try:
            self._db.append_trade_reason(trade_id, f"{_PROMO_BLOCK_REASON_TAG} {cause}")
        except Exception as exc:
            self._add_log(f"[PROMO_BLOCK] reason persist failed trade={trade_id}: {exc}")

    def _open_shadow_emit_trade(self, *, direction: str, entry_price: float,
                                sl: float, tp: float, entry_type: str,
                                confidence: int, tf: str, reasons: list,
                                score: float, mode: str, instrument: str,
                                sr_entry_map: dict | None = None,
                                signal_price: float = 0.0,
                                spread_at_entry: float = 0.0,
                                slippage_pips: float = 0.0,
                                cooldown_elapsed: float = 0.0,
                                regime: dict | None = None,
                                layer1_dir: str = "",
                                ema_conf: int | None = None,
                                edge_cell_id: str | None = None,
                                dow_regime: str = None, v2_regime: str = None,
                                confluence_score: str = None,
                                confluence_details: str = None,
                                mtf_regime: str | None = None,
                                mtf_d1_label: int | None = None,
                                mtf_h4_label: int | None = None,
                                mtf_vol_state: str | None = None,
                                gate_group: str = "",
                                mtf_alignment: str = "",
                                mtf_gate_action: str = "",
                                alpha_snapshot=None,
                                sr_meta=None,
                                dedup_already_reserved: bool = False,
                                dedup_path: str = "shadow",
                                dedup_window_sec: int | None = None,
                                signal_bar_ts=None) -> str | None:
        """Persist a shadow-emit trade and audit OANDA skip visibility."""
        if not dedup_already_reserved:
            bar_key = self._maybe_reserve_order_bar_emit(
                entry_type,
                instrument,
                direction,
                signal_bar_ts,
                tf=tf,
                mode=mode,
                _path=dedup_path,
            )
            if bar_key is not None:
                self._add_log(
                    f"[ORDER_BAR_DEDUP] blocked shadow {entry_type} {instrument} "
                    f"{direction}: bar_ts={bar_key[3]}"
                )
                return None
            window_sec = dedup_window_sec or self._tf_to_window_sec(tf)
            dedup_age = self._maybe_reserve_signal_emit(
                entry_type,
                instrument,
                direction,
                window_sec=window_sec,
                _path=dedup_path,
            )
            if dedup_age is not None:
                self._add_log(
                    f"[SHADOW_EMIT_DEDUP] blocked {entry_type} {instrument} "
                    f"{direction}: {int(dedup_age)}s<{window_sec}s"
                )
                return None
        sr_map = sr_entry_map or {}
        rec = sr_map.get("recommended", {}) if isinstance(sr_map, dict) else {}
        if ema_conf is None:
            ema_conf = int(rec.get("ema_confidence", confidence) if rec else confidence)
        sr_basis = float(rec.get("sr_basis", 0) if rec else 0)

        _entry_time = datetime.now(timezone.utc)
        _edge_cell_id = edge_cell_id or ""
        if not _edge_cell_id:
            try:
                from modules import edge_cell_promote
                _edge_cell = edge_cell_promote.match(
                    strategy=entry_type,
                    symbol=instrument,
                    entry_time=_entry_time,
                    direction=direction,
                    v2_regime=v2_regime or "",
                    mtf_gate_action=mtf_gate_action or "",
                )
                if _edge_cell is not None:
                    _edge_cell_id = _edge_cell.cell_id
            except Exception as _edge_exc:
                self._add_log(f"[EDGE_CELL] shadow_emit match failed: {_edge_exc}")

        _pip_m = 100 if ("JPY" in instrument or "XAU" in instrument) else 10000
        _spread_entry = float(spread_at_entry or 0.0)
        if _spread_entry <= 0:
            try:
                from modules.data import fetch_oanda_bid_ask
                _ba = fetch_oanda_bid_ask(instrument)
                if _ba:
                    _spread_entry = round((_ba["ask"] - _ba["bid"]) * _pip_m, 2)
            except Exception:
                _spread_entry = 0.0

        _mtf_payload = None
        if any(v is None for v in (mtf_regime, mtf_d1_label, mtf_h4_label, mtf_vol_state)):
            try:
                _mtf_payload = self._get_mtf_regime(instrument) or {}
            except Exception:
                _mtf_payload = {}
        else:
            _mtf_payload = {}
        if mtf_regime is None:
            mtf_regime = str(_mtf_payload.get("regime", ""))
        if mtf_d1_label is None:
            mtf_d1_label = int(_mtf_payload.get("d1", 3) or 3)
        if mtf_h4_label is None:
            mtf_h4_label = int(_mtf_payload.get("h4", 3) or 3)
        if mtf_vol_state is None:
            mtf_vol_state = str(_mtf_payload.get("vol", ""))

        # rule:R3 2026-09-24: emit したプロセス (import=master / forked=worker)
        # を row に永続 — 二重エンジンの solo emission 帰属 (record-only)。
        reasons = list(reasons or []) + [self._emit_proc_marker()]

        trade_id = self._db.open_trade(
            direction=direction,
            entry_price=entry_price,
            sl=sl, tp=tp,
            entry_type=entry_type,
            confidence=confidence,
            tf=tf,
            reasons=reasons,
            regime=regime or {},
            layer1_dir=layer1_dir,
            score=score,
            ema_conf=ema_conf,
            sr_basis=sr_basis,
            mode=mode,
            instrument=instrument,
            signal_price=signal_price,
            spread_at_entry=_spread_entry,
            slippage_pips=slippage_pips,
            cooldown_elapsed=cooldown_elapsed,
            is_shadow=True,
            dow_regime=dow_regime,
            v2_regime=v2_regime,
            edge_cell_id=_edge_cell_id,
            confluence_score=confluence_score,
            confluence_details=confluence_details,
            mtf_regime=mtf_regime,
            mtf_d1_label=int(mtf_d1_label),
            mtf_h4_label=int(mtf_h4_label),
            mtf_vol_state=mtf_vol_state,
            gate_group=gate_group,
            mtf_alignment=mtf_alignment,
            mtf_gate_action=mtf_gate_action,
        )
        if trade_id and tf == "15m":
            try:
                _snap = alpha_snapshot
                if _snap is None:
                    from tools.alpha_factor_snapshot import snapshot_at
                    _snap = snapshot_at(instrument, tf="15m")
                if _snap and not (isinstance(_snap, dict) and "error" in _snap):
                    _snap_json = json.dumps(_snap, default=str)
                    with self._db._safe_conn() as _conn:
                        _cols = {
                            r[1] for r in _conn.execute("PRAGMA table_info(demo_trades)").fetchall()
                        }
                        if "alpha_snapshot" in _cols:
                            _conn.execute(
                                "UPDATE demo_trades SET alpha_snapshot = ? WHERE trade_id = ?",
                                (_snap_json, trade_id),
                            )
                            _conn.commit()
            except Exception as _snap_err:
                print(f"[alpha_snapshot] shadow_emit skip tid={trade_id}: {_snap_err}", flush=True)
        if self._should_audit_shadow_emit(entry_type):
            # 2026-09-02 (rule:R3): self-describe the hardcoded units=0.
            # This emit-path row records a select_best loser routed to a parallel
            # shadow trade — it is a tracking marker, not a sized order. The
            # units=0 here means "no lot was ever assigned to this shadow-emit
            # row", NOT "a zero-size order was placed". Readers MUST NOT use this
            # row's units as a size. The "shadow_tracking" prefix is preserved so
            # existing startswith()-based guards/tools stay compatible
            # (drift_guard / breakdown / counterfactual all match by prefix).
            self._add_oanda_audit(
                trade_id=trade_id,
                entry_type=entry_type,
                is_live=False,
                bridge_status="skipped",
                block_reason=f"{SHADOW_TRACKING_BLOCK_REASON}(shadow_emit_no_lot)",
                direction=direction,
                instrument=instrument,
                units=0,  # marker only — see note above; not an order size
                sr_meta=sr_meta,
            )
        return trade_id

    def _apply_force_demoted_final_gate(self, *, entry_type: str,
                                        instrument: str = "",
                                        is_shadow: bool,
                                        is_promoted: bool,
                                        shadow_at_open: bool):
        """Last OANDA-send guard: demoted tiers cannot be live."""
        if self._is_force_demoted_entry(entry_type, instrument) and not is_shadow:
            is_shadow = True
            is_promoted = False
            shadow_at_open = True
            self._add_log(
                f"[FORCE_DEMOTED_GATE] {entry_type} forced to shadow "
                "(downstream gate, depth-in-defense)"
            )
        elif self._is_pair_demoted_entry(entry_type, instrument) and not is_shadow:
            is_shadow = True
            is_promoted = False
            shadow_at_open = True
            self._add_log(
                f"[PAIR_DEMOTED_GATE] {entry_type} {instrument} forced to shadow "
                "(downstream gate, depth-in-defense)"
            )
        return is_shadow, is_promoted, shadow_at_open

    def _resend_promote_gate_block_reason(self, entry_type: str,
                                          instrument: str, mode: str,
                                          confidence: float = 0.0):
        """P1-6 (fable5 audit 2026-07-02, rule:R3): 再送前 promote gate の共通再実行.

        旧 resend 経路は FORCE/PAIR demotion しか再チェックせず、
        Q4/aggregate Kelly/MC-ruin/SHIELD mode を素通しだった。insert 時の
        `enforce_oanda_live_invariant` + post-gate shadow escalation が一次防御
        だが、is_shadow 反転バグ 1 つで gate 迂回の直通経路になる
        (defense-in-depth 欠如)。本 helper は主経路 (v9.x SHIELD 群) と同じ
        判定を resend 直前に再実行し、block 理由タグ (str) か None を返す。

        主経路との意図的差分 (fail-closed 側に倒す):
        - PRIME lock / edge-cell force-live の bypass は再現しない (per-signal
          コンテキストが resend 時に存在しないため。5 分窓の補完送信を
          落とすだけで実害なし)
        - agg Kelly min-lot bypass は units 不明のため、1000u 固定契約
          (_AGG_KELLY_GATE_MINLOT_BYPASS_TYPES) の定義値
          _AGG_KELLY_GATE_MINLOT_MAX_UNITS で評価する
        """
        # SHADOW-ONLY MODE (2026-07-10 user 承認 D2): mode 単位の構造 shadow
        # ガードは再送/補完送信でも外れない (whitelist/env override 免除なし)。
        if _mode_is_shadow_only(mode):
            return "SHADOW_ONLY_MODE_GATE"
        if self._is_force_demoted_entry(entry_type, instrument):
            return "FORCE_DEMOTED_GATE"
        if self._is_pair_demoted_entry(entry_type, instrument):
            return "PAIR_DEMOTED_GATE"
        # v10 Q4 GATE (ELITE は主経路同様に免除)
        if (not self._is_elite_live(entry_type, instrument)
                and _q4_should_shadow(entry_type, float(confidence or 0))):
            return "Q4_GATE"
        # v6.4 SHIELD: OANDA mode block (whitelist / env LIVE override は主経路同様に免除)
        if (mode in self._OANDA_MODE_BLOCKED
                and entry_type not in self._SHIELD_EUR_DT_WHITELIST
                and not self._sweep_reversion_eurgbp_live_eligible(entry_type, instrument)):
            return "SHIELD_MODE_GATE"
        _strat_mode = self._oanda.get_strategy_mode(entry_type)
        _is_xau = "XAU" in (instrument or "")
        if _strat_mode != "sentinel":
            # v9.0 SHIELD: Aggregate Kelly Gate
            _agg_kelly = self._get_aggregate_kelly()
            if (_agg_kelly is not None and _agg_kelly < 0
                    and not self._agg_kelly_gate_minlot_bypass(
                        entry_type, self._AGG_KELLY_GATE_MINLOT_MAX_UNITS, _is_xau)):
                return "AGG_KELLY_GATE"
            # v9.1 SHIELD: Monte Carlo Ruin Gate
            _ruin_prob = self._get_ruin_probability()
            if _ruin_prob is not None and _ruin_prob > 0.7:
                return "MC_RUIN_GATE"
        return None

    def _resend_pending_oanda_trades(self):
        """デプロイ中にOANDA未連携だったOPENトレードを補完送信.
        5分以上前のトレードはスキップ（価格乖離が大きいため）."""
        # resend gate は _is_force_demoted_entry (classmethod) を直接読むので、
        # ここで watchdog verdict を強制 refresh してから判定する (Codex P1 4214808057)。
        try:
            self._refresh_price_shock_rev_in_process_demotions(force=True)
        except Exception:
            pass
        if not self._oanda.active:
            return
        try:
            pending = self._db.get_open_trades_without_oanda()
            if not pending:
                return
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
            sent = 0
            skipped = 0
            for t in pending:
                mode = t.get("mode", "")
                if not self._oanda.is_mode_allowed(mode):
                    skipped += 1
                    continue
                # 古いトレードはスキップ（エントリー価格と現在価格の乖離が大きい）
                entry_time = t.get("entry_time", "")
                if entry_time:
                    try:
                        et = datetime.fromisoformat(entry_time.replace("Z", "+00:00"))
                        if et < cutoff:
                            skipped += 1
                            continue
                    except Exception:
                        pass
                instrument = t.get("instrument", "USD_JPY")
                entry_type = t.get("entry_type", "")
                if entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE:
                    # pre-reg §2.2「1 週末 1 ペア 1 回 (リトライなし)」= 試行は
                    # 生涯 1 回。補完再送は凍結執行契約をどれも保持できない
                    # (bridge default units=env 10000u ≠ 固定 1000u §3.1 /
                    #  500p sentinel TP が実 takeProfitOnFill 化 §2.3 /
                    #  max_attempts=3 §2.2 / spread cap 10.0p 再チェックなし /
                    #  record_fill_slippage なし → G1 blind) ため entry_type
                    # ごと除外する。system_kv latch は当該週末を消費済み扱い
                    # (review blocker fix 2026-07-25)。
                    skipped += 1
                    self._add_log(
                        f"[WEEKEND_GAP] resend excluded (pre-reg §2.2 "
                        f"single-attempt contract): trade={t['trade_id']} "
                        f"{instrument}"
                    )
                    continue
                # P1-6: promote gate 共通ヘルパーを再送直前に再実行 (defense-in-depth)
                _block = self._resend_promote_gate_block_reason(
                    entry_type, instrument, mode,
                    confidence=t.get("confidence") or 0,
                )
                if _block:
                    skipped += 1
                    self._add_log(
                        f"[{_block}] resend skipped: {entry_type} "
                        f"{instrument} trade={t['trade_id']}"
                    )
                    continue
                self._oanda.open_trade(
                    demo_trade_id=t["trade_id"],
                    direction=t["direction"],
                    sl=t["sl"],
                    tp=t["tp"],
                    mode=mode,
                    instrument=instrument,
                    callback=lambda tid, oid: self._db.set_oanda_trade_id(tid, oid),
                    entry_type=entry_type or "resend_pending",
                )
                sent += 1
            if sent or skipped:
                self._add_log(f"🔗 OANDA補完: {sent}件送信, {skipped}件スキップ（古い/モード外）")
                print(f"[OandaBridge] Resend: {sent} sent, {skipped} skipped", flush=True)
        except Exception as e:
            print(f"[OandaBridge] Resend pending failed: {e}", flush=True)

    # ── HMM Auto-Fit (background, startup) ──────────

    _HMM_PAIRS = {
        "USD_JPY": "USDJPY=X",
        "EUR_USD": "EURUSD=X",
        "EUR_JPY": "EURJPY=X",
        "GBP_JPY": "GBPJPY=X",
        "GBP_USD": "GBPUSD=X",
        "EUR_GBP": "EURGBP=X",
        "USD_CAD": "USDCAD=X",
        "USD_CHF": "USDCHF=X",
        "AUD_JPY": "AUDJPY=X",
        "NZD_JPY": "NZDJPY=X",
        "AUD_USD": "AUDUSD=X",
        "NZD_USD": "NZDUSD=X",
        "EUR_AUD": "EURAUD=X",
    }

    def _auto_fit_hmm(self):
        """Startup background task: fit HMM on 120d 1h data for all pairs.

        Baum-Welch推定により遷移行列・平均・分散をペア毎にフィッティング。
        これにより predict() が heuristic fallback ではなく
        真のHMM forward algorithm で状態推定を行うようになる。

        失敗しても取引ループには影響しない（predict は fallback に自動退行）。
        """
        time.sleep(15)  # サーバー起動安定化を待つ
        print("[HMM] Auto-fit starting for all pairs...", flush=True)

        from modules.data import fetch_ohlcv_massive, fetch_ohlcv

        fitted = []
        failed = []
        for instrument, yf_symbol in self._HMM_PAIRS.items():
            try:
                # 120日 1hデータ取得（Massive API優先、fallback yfinance）
                df = None
                try:
                    df = fetch_ohlcv_massive(yf_symbol, interval="1h", days=120)
                except Exception:
                    pass
                if df is None or len(df) < 200:
                    try:
                        df = fetch_ohlcv(yf_symbol, period="120d", interval="1h")
                    except Exception:
                        pass
                if df is None or len(df) < 200:
                    failed.append(f"{instrument}(data)")
                    continue

                close_col = "Close" if "Close" in df.columns else "close"
                closes = df[close_col].values.astype(float)
                returns = np.diff(np.log(closes))
                returns = returns[np.isfinite(returns)]

                if len(returns) < 100:
                    failed.append(f"{instrument}(N={len(returns)})")
                    continue

                params = self._hmm.fit(returns, symbol=instrument)
                fitted.append(
                    f"{instrument}(N={params['n_obs']},iter={params['n_iter']},"
                    f"σ=[{params['sigma'][0]:.5f},{params['sigma'][1]:.5f}])"
                )
            except Exception as e:
                failed.append(f"{instrument}({e})")

        summary = f"[HMM] Auto-fit complete: {len(fitted)}/{len(self._HMM_PAIRS)} pairs"
        if fitted:
            summary += f" | fitted={', '.join(fitted)}"
        if failed:
            summary += f" | failed={', '.join(failed)}"
        print(summary, flush=True)
        self._add_log(summary)

        # DB永続化: fit結果をsystem_kvに保存（再起動時のウォームスタート用）
        try:
            import json as _json_hmm
            _fit_data = {}
            for sym, p in self._hmm._params.items():
                _fit_data[sym] = {
                    "mu": p["mu"], "sigma": p["sigma"],
                    "A": p["A"], "pi": p["pi"],
                    "n_obs": p["n_obs"],
                }
            self._db.set_system_kv("hmm_fit_params", _json_hmm.dumps(_fit_data))
        except Exception as e:
            print(f"[HMM] fit params save failed: {e}", flush=True)

    # ── Public API ────────────────────────────────────

    def start(self, mode: str = "daytrade"):
        """指定モードのデモトレーダーを起動"""
        if self._emergency_killed:
            return {"status": "blocked", "message": "Emergency kill is active. Use emergency_resume() first."}
        if mode not in MODE_CONFIG:
            return {"status": "error", "message": f"Unknown mode: {mode}"}

        with self._lock:
            # 既に起動中ならスキップ（多重起動防止）
            runner = self._runners.get(mode, {})
            if runner.get("running", False):
                return {"status": "already_running", "mode": mode}

            # モードを有効化
            self._runners[mode] = {"running": True, "thread": None}
            self._started_modes.add(mode)
            self._user_stopped_modes.discard(mode)

            # メインループスレッドが未起動なら起動
            self._ensure_main_loop()
            # SL/TPチェッカーが未起動なら起動
            self._ensure_sltp_checker()
            # ウォッチドッグスレッド（独立監視）
            self._ensure_watchdog()

            cfg = MODE_CONFIG[mode]
            self._add_log(f"{cfg['icon']} {cfg['label']}モード起動")
            return {"status": "started", "mode": mode}

    def stop(self, mode: str = None):
        """指定モードを停止。mode=Noneなら全モード停止"""
        with self._lock:
            modes_to_stop = [mode] if mode else list(self._runners.keys())
            stopped = []
            for m in modes_to_stop:
                runner = self._runners.get(m, {})
                if runner.get("running"):
                    runner["running"] = False
                    # ウォッチドッグ自動復旧を防止するためユーザー停止セットに記録
                    self._user_stopped_modes.add(m)
                    cfg = MODE_CONFIG.get(m, {})
                    self._add_log(f"🔴 {cfg.get('label', m)}モード停止")
                    stopped.append(m)

            # 全モード停止ならSL/TPチェッカーも停止
            if not self.is_running():
                self._sltp_running = False

            return {"status": "stopped", "modes": stopped}

    # ── Emergency Kill Switch ─────────────────────────

    def emergency_kill(self, reason: str = "Manual kill switch") -> dict:
        """Emergency full stop: stops ALL modes + closes ALL OANDA positions.

        Sets a persistent flag that prevents auto-restart by watchdog, self-healing,
        and auto-start. Requires explicit emergency_resume() to restart.
        """
        ts = datetime.now(timezone.utc).isoformat()
        print(f"[EMERGENCY_KILL] ACTIVATED at {ts}: {reason}", flush=True)

        # 1. Set persistent kill flag (survives deploy/restart)
        self._emergency_killed = True
        self._db.set_system_kv("emergency_killed", "1")
        self._db.set_system_kv("emergency_kill_time", ts)
        self._db.set_system_kv("emergency_kill_reason", reason[:500])

        # 2. Stop ALL demo modes
        modes_stopped = []
        with self._lock:
            for m in list(self._runners.keys()):
                runner = self._runners.get(m, {})
                if runner.get("running"):
                    runner["running"] = False
                    self._user_stopped_modes.add(m)
                    modes_stopped.append(m)
            self._sltp_running = False

        # 3. Close ALL open OANDA positions
        oanda_closed = 0
        oanda_errors = 0
        if self._oanda.active:
            # Close via trade_map (known OANDA positions)
            trade_ids = list(self._oanda._trade_map.keys())
            for demo_id in trade_ids:
                try:
                    oanda_id = self._oanda._trade_map.get(demo_id)
                    if oanda_id:
                        ok, _ = self._oanda._client.close_trade(oanda_id)
                        if ok:
                            oanda_closed += 1
                            with self._oanda._lock:
                                self._oanda._trade_map.pop(demo_id, None)
                        else:
                            oanda_errors += 1
                except Exception as e:
                    oanda_errors += 1
                    print(f"[EMERGENCY_KILL] OANDA close error for {demo_id}: {e}", flush=True)

            # Also kill OANDA allowed modes
            self._oanda._allowed_modes = set()
            self._oanda._save_allowed_modes()

        # 3b. Clear ExposureManager (all positions closed)
        self._exposure_mgr.clear()

        # 4. Log the event
        self._add_log(
            f"🚨 [EMERGENCY_KILL] 全停止発動: {reason} | "
            f"モード停止: {len(modes_stopped)}件 | "
            f"OANDA決済: {oanda_closed}件 (エラー: {oanda_errors}件)")

        # 5. Discord alert
        self._alert_mgr.alert_custom(
            "EMERGENCY KILL ACTIVATED",
            f"Reason: {reason}\n"
            f"Modes stopped: {len(modes_stopped)}\n"
            f"OANDA closed: {oanda_closed} (errors: {oanda_errors})")

        return {
            "status": "killed",
            "timestamp": ts,
            "reason": reason,
            "modes_stopped": modes_stopped,
            "oanda_closed": oanda_closed,
            "oanda_errors": oanda_errors,
        }

    def emergency_resume(self, confirm: bool = False) -> dict:
        """Resume from emergency kill state. Requires confirm=True as safety check."""
        if not self._emergency_killed:
            return {"status": "not_killed", "message": "System is not in emergency kill state"}

        if not confirm:
            return {
                "status": "confirmation_required",
                "message": "Pass confirm=true to resume trading. "
                           "Kill reason: " + self._db.get_system_kv("emergency_kill_reason", "unknown"),
                "killed_at": self._db.get_system_kv("emergency_kill_time", "unknown"),
            }

        ts = datetime.now(timezone.utc).isoformat()
        print(f"[EMERGENCY_KILL] RESUMED at {ts}", flush=True)

        # Clear persistent kill flag
        self._emergency_killed = False
        self._db.set_system_kv("emergency_killed", "0")
        self._db.set_system_kv("emergency_resume_time", ts)

        # Clear user_stopped_modes so watchdog can restart
        self._user_stopped_modes.clear()

        # Restart all auto-start modes
        restarted = []
        for m, cfg in MODE_CONFIG.items():
            if cfg.get("auto_start", True):
                try:
                    result = self.start(mode=m)
                    if result.get("status") in ("started", "already_running"):
                        restarted.append(m)
                except Exception as e:
                    print(f"[EMERGENCY_KILL] Resume start {m} failed: {e}", flush=True)

        self._add_log(
            f"🟢 [EMERGENCY_KILL] 復旧完了: {len(restarted)}モード再起動 | "
            f"resume_time={ts}")

        self._alert_mgr.alert_custom(
            "EMERGENCY KILL RESUMED",
            f"Modes restarted: {len(restarted)} ({', '.join(restarted)})")

        return {
            "status": "resumed",
            "timestamp": ts,
            "modes_restarted": restarted,
        }

    def emergency_status(self) -> dict:
        """Return current emergency kill state."""
        return {
            "killed": self._emergency_killed,
            "kill_time": self._db.get_system_kv("emergency_kill_time", ""),
            "kill_reason": self._db.get_system_kv("emergency_kill_reason", ""),
            "resume_time": self._db.get_system_kv("emergency_resume_time", ""),
        }

    def is_running(self, mode: str = None) -> bool:
        # メインループが生きていて、かつモードがrunning=Trueならば動作中
        _loop_alive = self._health_thread and self._health_thread.is_alive()
        if mode:
            return _loop_alive and self._runners.get(mode, {}).get("running", False)
        return _loop_alive and any(r.get("running", False) for r in self._runners.values())

    def _emit_proc_marker(self) -> str:
        """row reasons 用 `[EMIT_PROC] <role>:<origin>` (rule:R3, 2026-09-24)。
        origin は _engine_start_origin (autostart / statusheal / unknown)。"""
        return emit_proc_marker(
            getattr(self, "_engine_start_origin", ENGINE_START_ORIGIN_UNKNOWN)
        )

    def get_status(self) -> dict:
        # ── Self-healing: 30秒ごとに死んだスレッドを自動復旧（毎回実行は帯域浪費） ──
        _now = time.time()
        _last_heal = getattr(self, '_last_heal_time', 0)
        _healed = []
        if _now - _last_heal >= 30:
            self._last_heal_time = _now

            # ── Emergency Kill: skip ALL self-healing when killed ──
            if self._emergency_killed:
                pass  # No healing — system intentionally stopped
            else:
                # _started_modesが空でも自動起動対象モードを起動（デプロイ直後のauto_start未完了対策）
                _auto_modes = [m for m, c in MODE_CONFIG.items() if c.get("auto_start", True)]
                _target_modes = list(self._started_modes) if self._started_modes else _auto_modes

                # スレッド復旧
                if not (self._health_thread and self._health_thread.is_alive()):
                    print("[StatusHeal] MainLoop dead — restarting", flush=True)
                    # rule:R3 2026-09-24: このプロセスのエンジンを起こした経路を記録
                    # (worker では fork 後の空状態を「死亡」と判定してここに来る)。
                    self._engine_start_origin = "statusheal"
                    self._ensure_main_loop()
                    _healed.append("MainLoop")
                if not (self._watchdog_thread and self._watchdog_thread.is_alive()):
                    print("[StatusHeal] Watchdog dead — restarting", flush=True)
                    self._ensure_watchdog()
                    _healed.append("Watchdog")
                if not (self._sltp_thread and self._sltp_thread.is_alive()):
                    print("[StatusHeal] SLTP dead — restarting", flush=True)
                    self._ensure_sltp_checker()
                    _healed.append("SLTP")

                # モード復旧（_started_modesが空でも全モード起動）
                for m in _target_modes:
                    if m in self._user_stopped_modes:
                        continue
                    runner = self._runners.get(m)
                    if runner is None or not runner.get("running", False):
                        print(f"[StatusHeal] Mode {m} not running — restarting", flush=True)
                        self._runners[m] = {"running": True, "thread": None}
                        self._started_modes.add(m)
                        _healed.append(m)

            if _healed:
                print(f"[StatusHeal] Healed: {_healed} | pid={_os.getpid()} role={engine_process_role()} | started={list(self._started_modes)} "
                      f"user_stopped={list(self._user_stopped_modes)}", flush=True)
                try:
                    self._add_log(f"🔄 StatusHeal自動復旧: {', '.join(_healed)}")
                except Exception:
                    pass

        # ── ステータス計算（self-healing後の最新状態を反映） ──
        open_trades = self._db.get_open_trades()
        modes_status = {}
        _loop_alive = self._health_thread and self._health_thread.is_alive()
        for m, cfg in MODE_CONFIG.items():
            runner = self._runners.get(m, {})
            _actually_running = runner.get("running", False) and _loop_alive
            modes_status[m] = {
                "running": _actually_running,
                "label": cfg["label"],
                "icon": cfg["icon"],
                "tf": cfg["tf"],
                "interval": cfg["interval_sec"],
                "instrument": cfg.get("instrument", "USD_JPY"),
                "symbol": cfg.get("symbol", "USDJPY=X"),
                "last_signal": self._last_signals.get(m),
            }
        pairs_status = {}
        for mode_name, mode_status in modes_status.items():
            inst = mode_status.get("instrument", "USD_JPY")
            slot = pairs_status.setdefault(inst, {"instrument": inst, "modes": []})
            slot["modes"].append(mode_name)

        # ── オープンポジションに現在価格・含み損益を付与 ──
        _status_price_cache = {}
        for t in open_trades:
            try:
                _inst = t.get("instrument") or "USD_JPY"
                _mode = t.get("mode", "")
                _sym = MODE_CONFIG.get(_mode, {}).get("symbol", "USDJPY=X")
                if _inst not in _status_price_cache:
                    # _price_history から最新価格を取得（API呼び出し不要）
                    _ph = self._price_history.get(_inst, [])
                    if _ph:
                        _status_price_cache[_inst] = _ph[-1][1]
                    else:
                        _status_price_cache[_inst] = 0
                _cp = _status_price_cache[_inst]
                t["current_price"] = _cp
                _ep = t.get("entry_price", 0) or 0
                if _cp and _ep:
                    _pip_mult = 100 if (_inst.endswith("_JPY") or "XAU" in _inst) else 10000
                    if t.get("direction") == "BUY":
                        t["unrealized_pips"] = round((_cp - _ep) * _pip_mult, 1)
                    else:
                        t["unrealized_pips"] = round((_ep - _cp) * _pip_mult, 1)
                else:
                    t["unrealized_pips"] = 0
            except Exception:
                t["current_price"] = 0
                t["unrealized_pips"] = 0

        # log_count: 5秒キャッシュ（SELECT COUNT(*)を毎回回避）
        if _now - getattr(self, '_log_count_cache_ts', 0) >= 5:
            try:
                self._log_count_cache = self._db.get_log_count()
            except Exception:
                self._log_count_cache = getattr(self, '_log_count_cache', 0)
            self._log_count_cache_ts = _now

        # 鮮度は 3 箇所 (生値 2 系統 + 画面判定) で同じ観測を使う。dict 内で
        # 別々に呼ぶと判定と生値がずれた瞬間の値になりうるので、先に確定させる。
        _freshness_raw = self._row_freshness_payload()
        _engine_raw = self._engine_tick_payload()
        try:
            from modules.freshness_policy import classify_freshness
            _freshness_ui = classify_freshness({**_freshness_raw, **_engine_raw})
        except Exception as e:  # noqa: BLE001 - status 応答自体は落とさない
            _freshness_ui = {"families": [], "worst_level": "unknown", "error": str(e)}

        return {
            "running": self.is_running(),
            "modes": modes_status,
            "pairs": pairs_status,
            "open_trades": open_trades,
            "log_count": getattr(self, '_log_count_cache', 0),
            "oanda": self._oanda.status,
            "strategy_status": self._get_strategy_status_cached(),
            # healthz用（軽量フィールドのみ残す）
            "main_loop_alive": bool(_loop_alive),
            "watchdog_alive": bool(self._watchdog_thread and self._watchdog_thread.is_alive()),
            "sltp_checker_active": bool(self._sltp_thread and self._sltp_thread.is_alive()),
            "tick_counts": getattr(self, '_tick_counts', None),
            "main_loop_restarts": getattr(self, '_main_loop_restart_count', 0),
            # price_shock_rev watchdog verdict as seen by THIS process (rule:R3 2026-10-08,
            # registry ps-watchdog-demotion-state-unreachable) — the readout that proves
            # a DEMOTE reaches the order gate. `in_process` = DB evaluation, `effective`
            # = in_process ∪ state file (what `_is_promoted_ex` actually consults).
            "price_shock_rev_auto_demotions": {
                "in_process": sorted(list(c) for c in type(self)._PS_REV_INPROCESS_DEMOTIONS),
                "effective": sorted(list(c) for c in self._read_price_shock_rev_auto_demotions()),
                "persisted": (lambda s: None if s is None else sorted(list(c) for c in s))(
                    self._load_persisted_price_shock_rev_demotions()),
                "latch_loaded": type(self)._PS_REV_LATCH_LOADED,
                "fail_closed": type(self)._PS_REV_FAIL_CLOSED,
                "persist_pending": type(self)._PS_REV_PERSIST_PENDING,
                "refreshed_at": (
                    datetime.fromtimestamp(type(self)._PS_REV_INPROCESS_REFRESHED_AT, tz=timezone.utc).isoformat()
                    if type(self)._PS_REV_INPROCESS_REFRESHED_AT else None
                ),
                "ttl_sec": type(self).PRICE_SHOCK_REV_INPROCESS_TTL_SEC,
                "last_error": type(self)._PS_REV_INPROCESS_LAST_ERROR or None,
            },
            # ── プロセス帰属 (rule:R3, 2026-09-24): この payload を返した
            #    エンジンの PID / role。gunicorn では常に worker (forked) 側 —
            #    master のエンジンは API から不可視 (二重起動 §1)。
            "engine_pid": _os.getpid(),
            "engine_process_role": engine_process_role(),
            # self-check 用: import 時に凍結した PID。worker が master から fork
            # されたなら engine_pid != engine_import_pid。等しければ worker 自身が
            # import している (gunicorn --preload なし等) = role 軸は使えない。
            "engine_import_pid": _MODULE_IMPORT_PID,
            "engine_start_origin": getattr(self, "_engine_start_origin", ENGINE_START_ORIGIN_UNKNOWN),
            # ── ブロック理由カウント (2026-04-07: 発火拒否の可視化) ──
            "block_counts": dict(sorted(
                getattr(self, '_block_counts', {}).items(),
                key=lambda x: x[1], reverse=True
            )[:30]),  # 上位30件のみ (キー爆発防止)
            # ── Emergency Kill Switch status ──
            "emergency_killed": self._emergency_killed,
            # ── 行鮮度 (rule:R3, 2026-08-27): 「凍結」と「静かな相場」の分離 ──
            **_freshness_raw,
            # ── engine 生存 (rule:R3, 2026-08-28): tick 前進の実時刻 ──
            **_engine_raw,
            # ── 画面用の鮮度判定 (rule:R3, 2026-08-29) ──
            # 生値だけを出しても人は読まない。3.5 日の書込み停止が「静かな
            # 相場」に見えたのは、画面に閾値超過の判定が出ていなかったから。
            # 閾値は modules/freshness_policy.py が SSOT で、ブラウザには
            # 判定済みの level だけを渡す (JS に閾値を書き写さない)。
            "freshness_ui": _freshness_ui,
        }

    def _record_tick(self, mode: str) -> dict:
        """1 モードの tick 完遂を記録する (カウンタ + 実時刻).

        rule:R3 (2026-08-28). ``_tick_counts`` の increment を **この 1 箇所に
        集約する**のが本メソッドの主目的。同じ 2 行を各 tick 経路にコピーする
        設計だと、新しい経路が足されたときに片方だけ更新され黙って壊れる —
        本プロジェクトはこの call-site 欠落を PR #168 (``ctx.hour_utc`` が
        live で 123 日定数固着) / PR #204 (``bar_time`` 全行 NULL) など
        **4 回**踏んでいる。increment とタイムスタンプを別々に書けば 5 回目に
        なるだけなので、最初から不可分にする。

        ``_tick_last_advance[mode]`` は **tick が例外なく完遂した時刻** (epoch
        秒)。呼び出し側は必ず「``_tick`` が戻った後」で呼ぶこと — 開始時刻を
        入れると、毎回 30 秒でタイムアウトして中身が何も実行されていない
        エンジンが「生存」に見えてしまう。

        Returns:
            更新後の ``_tick_counts`` (呼び出し側のログ出力用)。
        """
        _tc = getattr(self, '_tick_counts', {})
        _tc[mode] = _tc.get(mode, 0) + 1
        self._tick_counts = _tc
        _adv = getattr(self, '_tick_last_advance', {})
        _adv[mode] = time.time()
        self._tick_last_advance = _adv
        return _tc

    def _engine_tick_payload(self) -> dict:
        """エンジンが「今も評価を回しているか」を status payload に出す.

        rule:R3 (2026-08-28). 既存の観測系はいずれもエンジン本体の生存を
        測っていなかった:

        - ``main_loop_alive`` / ``watchdog_alive`` は ``Thread.is_alive()``。
          **スレッドが生きたまま中で無限に詰まっている状態を alive と報告する**。
        - ``tick_counts`` は単調増加カウンタだが**絶対値しか出ていない**ため、
          単発の観測では「前進しているか」が判定できない。cron は前回値を
          保存できないので、watcher 側で差分を取ることもできなかった
          (2026-08-27 の積み残し)。
        - ``candidate_stagnation`` (PR #207) は HTF Hard Block **後**の行を
          数えるので、「全候補がブロックされた」と「エンジンが死んだ」を
          区別できない (08-27 の 73 分ゼロ行が実際にこれで、benign だった)。

        そこで **差分をサーバ側で取り、watcher には経過秒だけを渡す**。
        ``write_probe.last_ok_at`` と同じ形で、cron を状態レスに保てる。
        tick の前進は HTF ゲートにもシグナル有無にも市場の開閉にも依存
        しない (カウンタは ``_tick`` が戻った後に加算され、``_tick`` は
        週末でも early-return するだけ) ので、**エンジン停止の estimand と
        して candidate 行より素直**である。

        出力 (``engine_tick_*`` 名前空間 — 汎用キーとの衝突回避は PR #207 と
        同じ理由):

        - ``engine_tick_status``: ``ok`` / ``never_ticked`` / ``not_running``
        - ``engine_tick_age_sec``: **走っている全モードのうち最も新しい**
          tick 前進からの経過秒。エンジンは単一の main loop が全モードを
          順に回すため、これが engine レベルの生存指標になる
        - ``engine_tick_stalest_mode`` / ``engine_tick_stalest_age_sec``:
          最も古いモードとその経過秒 (**診断用の生データ**。個別モードの
          wedge 検知は閾値がモード別 interval 10-60s に依存し較正が別問題
          なので、本 PR では検知器を作らず数値の露出に留める)
        - ``engine_tick_running_modes``: 走っているモード数 (分母)

        ``never_ticked`` は「プロセスは上がっているが 1 度も tick 完遂して
        いない」= デプロイ直後の正常状態でもあり、起動に失敗した異常でも
        ある。``engine_tick_age_sec`` にはプロセス起動からの経過秒を入れて
        呼び出し側が閾値で区別できるようにする (``None`` を返して黙って
        skip させない — 沈黙が 126 日 no-op を生んだ)。
        """
        now = time.time()
        adv = dict(getattr(self, '_tick_last_advance', {}) or {})
        try:
            running = [m for m, r in (self._runners or {}).items()
                       if isinstance(r, dict) and r.get("running", False)]
        except Exception:
            running = []

        payload: dict = {"engine_tick_running_modes": len(running)}

        if not running:
            # user が全モードを止めている等。生存を問う対象が無い状態を
            # 「停止」と混同しない (資格 vs 実状態、lesson 2026-06)。
            payload["engine_tick_status"] = "not_running"
            payload["engine_tick_age_sec"] = None
            return payload

        ages = [(m, now - adv[m]) for m in running if m in adv]
        if not ages:
            # main loop が一度も起動していなければ _main_loop_start_ts 自体が
            # 無い。そこで None を返すと watcher 側で「web が旧版」と区別が
            # つかず沈黙する = 最悪ケースが無検知になる。プロセス起動時刻を
            # フォールバックにして、**必ず数値を返す**。
            started = getattr(self, '_main_loop_start_ts', None) or _PROCESS_START_TS
            payload["engine_tick_status"] = "never_ticked"
            payload["engine_tick_age_sec"] = round(now - started, 1)
            return payload

        newest = min(a for _, a in ages)
        stalest_mode, stalest_age = max(ages, key=lambda x: x[1])
        payload["engine_tick_status"] = "ok"
        payload["engine_tick_age_sec"] = round(newest, 1)
        payload["engine_tick_stalest_mode"] = stalest_mode
        payload["engine_tick_stalest_age_sec"] = round(stalest_age, 1)
        return payload

    def _row_freshness_payload(self) -> dict:
        """最終書込みからの経過秒を status payload 用に平坦化する.

        rule:R3 (2026-08-27). 2026-08-21〜08-25 の Disk 満杯事故では全書込みが
        3.5 日停止したにもかかわらず、ダッシュボードは最終書込み時刻を持た
        ないため「静かな相場」と区別できず正常に見えた。alert 経路は
        PR #205/#206 で塞いだが、status payload 自身は blind のままだった。

        `demo_trades` (書込み) と `evaluated_candidates` (シグナル評価) は
        **独立した系列**である点が肝: candidate が進んでいて trade が
        止まっているなら「相場は静か/ゲートが弾いている」、両方止まって
        いるなら「書込みが死んでいる」と切り分けられる。

        2026-09-03 追加 (rule:R3): 第3系列 `live_fill` = `oanda_trade_id`
        を持つ行だけの鮮度。`demo_trades` は shadow が 99.8% を占めるため、
        `last_trade_row_*` は**実弾が約定したかには答えられない** — 実際
        2026-08-26〜09-03 に LIVE 約定が 133 市場オープン時間ゼロだった間、
        `last_trade_row_status` は数分以内の `ok` を返し続けた。
        「候補は出ている / 行は書けている / だが実弾は出ていない」を
        分離できるのは 3 系列を畳まずに並べたときだけである。

        本メソッドは status 取得を絶対に落とさない (取引パスの隣) が、
        失敗は握り潰さず `row_freshness_error` として表面化させる。

        注意: `get_row_freshness()` の `error` / `now` はそのまま展開すると
        `/api/demo/status` の汎用 `error` キー (endpoint の例外ハンドラが
        使う) と衝突し、鮮度クエリの失敗が status 全体の失敗に見える。
        そのため名前空間付きに詰め替えてから返す。
        """
        keys = (
            "last_trade_row_at",
            "last_trade_row_age_sec",
            "last_trade_row_status",
            "last_candidate_row_at",
            "last_candidate_row_age_sec",
            "last_candidate_row_status",
            "last_live_fill_row_at",
            "last_live_fill_row_age_sec",
            "last_live_fill_row_status",
        )
        try:
            raw = self._db.get_row_freshness()
        except Exception as e:  # noqa: BLE001 - status 応答自体は落とさない
            out = {k: None for k in keys}
            out["last_trade_row_status"] = "error"
            out["last_candidate_row_status"] = "error"
            out["last_live_fill_row_status"] = "error"
            out["row_freshness_error"] = f"row_freshness: {e}"
            return out

        out = {k: raw.get(k) for k in keys}
        out["row_freshness_error"] = raw.get("error")
        out["row_freshness_now"] = raw.get("now")
        return out

    def request_tick(self):
        """リクエスト駆動tick: バックグラウンドスレッドが死んでいる場合のフォールバック。
        APIリクエスト時に呼ばれ、各モードのtickを実行する。
        スレッドが生きている場合はスキップ（二重実行防止）。"""
        if self._health_thread and self._health_thread.is_alive():
            return  # メインループが生きていれば不要
        # _started_modesが空なら自動起動対象モードをターゲット
        if not self._started_modes:
            for m, c in MODE_CONFIG.items():
                if m not in self._user_stopped_modes and c.get("auto_start", True):
                    self._started_modes.add(m)
                    self._runners[m] = {"running": True, "thread": None}
            print(f"[RequestTick] Force-started auto modes: {list(self._started_modes)}", flush=True)
        now = time.time()
        ticked = []
        for mode in list(self._started_modes):
            if mode in self._user_stopped_modes:
                continue
            runner = self._runners.get(mode, {})
            if not runner.get("running", False):
                continue
            cfg = MODE_CONFIG[mode]
            interval = cfg["interval_sec"]
            last = self._last_request_tick.get(mode, 0)
            if now - last < interval:
                continue
            try:
                self._tick(mode)
                self._last_request_tick[mode] = time.time()
                self._record_tick(mode)
                ticked.append(mode)
            except Exception as e:
                print(f"[RequestTick/{mode}] Error: {e}", flush=True)
                self._last_request_tick[mode] = time.time()
        if ticked:
            print(f"[RequestTick] Executed: {ticked}", flush=True)

        # SL/TPチェックも実行（SLTPスレッドが死んでいる場合）
        if not (self._sltp_thread and self._sltp_thread.is_alive()):
            try:
                self._check_sltp_realtime()
            except Exception:
                pass

    def get_all_logs(self) -> list:
        """DBから最新30件を古い順(時系列)で取得"""
        try:
            db_logs = self._db.get_logs(30)   # 最新30件 (newest first)
            return list(reversed(db_logs))     # oldest first → 時系列表示用
        except Exception:
            return []

    def get_params(self) -> dict:
        return self._params.copy()

    def set_params(self, updates: dict) -> dict:
        allowed = {"confidence_threshold", "max_open_trades", "learn_every_n"}
        applied = {}
        for k, v in updates.items():
            if k in allowed:
                self._params[k] = v
                applied[k] = v
        if applied:
            self._add_log(f"⚙️ パラメータ更新: {applied}")
        return {"applied": applied, "params": self._params.copy()}

    def ensure_daily_review_running(self) -> dict:
        """DailyReview スケジューラの heal (serving process 専用の呼び手).

        呼び手は app.py の before_request heartbeat **だけ** — request を処理する
        プロセス = fork 後の worker であることが構造的に保証される。StatusHeal
        (``get_status``) からは呼ばない: それは master 側 (AutoStart/Verify) からも
        呼ばれるので、DailyReview が master に戻ってしまう (pin:
        tests/test_daily_review_fork_safety.py)。
        """
        return self._daily_review.ensure_running()

    def run_daily_review(self, target_date: str = None) -> dict:
        """手動でデイリーレビューを実行"""
        return self._daily_review.run_review_now(
            target_date=target_date, params=self._params
        )

    def get_daily_reviews(self, limit: int = 30, mode: str = None) -> list:
        """デイリーレビュー履歴を取得"""
        return self._daily_review.get_review_history(limit=limit, mode=mode)

    def get_algo_changes(self, limit: int = 50) -> list:
        """アルゴリズム変更ログを取得"""
        return self._daily_review.get_algo_changes(limit=limit)

    def run_learning(self, mode: str = None) -> dict:
        """手動学習トリガー。modeなしで全モード実行、指定で個別実行"""
        if mode:
            result = self._engine.evaluate(self._params, mode=mode)
            self._apply_adjustments(result.get("adjustments", []))
            return result
        # 全モード分析
        all_results = {}
        for m in MODE_CONFIG.keys():
            r = self._engine.evaluate(self._params, mode=m)
            self._apply_adjustments(r.get("adjustments", []))
            all_results[m] = r
        return all_results

    # ── SL/TP Realtime Checker ────────────────────────
    # シグナル計算とは独立して、リアルタイム価格で2秒ごとにSL/TPチェック

    def _ensure_sltp_checker(self):
        """SL/TPリアルタイムチェッカーを起動（未起動またはスレッド死亡時に再起動）"""
        if self._sltp_thread and self._sltp_thread.is_alive():
            return  # スレッドが生きていれば何もしない
        self._sltp_running = True
        self._sltp_thread = threading.Thread(
            target=self._sltp_loop, daemon=True,
            name="DemoTrader-SLTP-Checker"
        )
        self._sltp_thread.start()
        print(f"[EnsureSLTP] Thread started: {self._sltp_thread.is_alive()}", flush=True)

        # v8.9: 含み益検知は SLTPチェッカー(0.5秒)内に統合済み
        # 別スレッドの5分監視は不要 — 削除

    _PROFIT_MONITOR_INTERVAL = 300  # 5分
    _PROFIT_ALERT_THRESHOLD = 15.0  # pip
    _SHADOW_PROFIT_THRESHOLD = 8.0  # pip
    _last_profit_alert_ts = 0.0

    def _profit_monitor_loop(self):
        """v8.9: オープンポジションの含み益を5分毎に監視。
        大幅含み益やShadow含み益を検知してログ+Discord通知。"""
        import time
        time.sleep(60)  # 起動直後はスキップ
        while True:
            try:
                open_trades = self._db.get_open_trades()
                if not open_trades:
                    time.sleep(self._PROFIT_MONITOR_INTERVAL)
                    continue

                total_unreal = 0.0
                shadow_unreal = 0.0
                best_trade = None
                best_pnl = 0.0

                for t in open_trades:
                    pnl = float(t.get("unrealized_pips", 0) or 0)
                    total_unreal += pnl
                    if t.get("is_shadow", 0):
                        shadow_unreal += max(pnl, 0)
                    if pnl > best_pnl:
                        best_pnl = pnl
                        best_trade = t

                now = time.time()
                # 30分に1回以上は通知しない（スパム防止）
                if now - self._last_profit_alert_ts < 1800:
                    time.sleep(self._PROFIT_MONITOR_INTERVAL)
                    continue

                alerts = []
                if total_unreal > self._PROFIT_ALERT_THRESHOLD:
                    bt = best_trade or {}
                    alerts.append(
                        f"💰 含み益+{total_unreal:.1f}pip "
                        f"(Top: {bt.get('entry_type','?')}×{bt.get('instrument','?')} "
                        f"+{best_pnl:.1f}pip)"
                    )
                if shadow_unreal > self._SHADOW_PROFIT_THRESHOLD:
                    alerts.append(
                        f"⚠️ Shadow含み益+{shadow_unreal:.1f}pip — OANDA未送信"
                    )

                if alerts:
                    self._last_profit_alert_ts = now
                    for a in alerts:
                        self._add_log(f"[PROFIT-MONITOR] {a}")
                    # Discord送信（webhook設定がある場合）
                    try:
                        import os, urllib.request, json as _json
                        webhook = os.environ.get("DISCORD_WEBHOOK_URL")
                        if webhook and webhook.startswith("https://discord.com/api/webhooks/"):
                            msg = "📊 **ポジション監視**\n" + "\n".join(alerts)
                            data = _json.dumps({"content": msg}).encode()
                            req = urllib.request.Request(
                                webhook, data=data,
                                headers={"Content-Type": "application/json",
                                         "User-Agent": "FX-AI-Trader/1.0"})
                            urllib.request.urlopen(req, timeout=10)  # nosemgrep: dynamic-urllib-use-detected
                    except Exception:
                        pass
            except Exception as e:
                print(f"[ProfitMonitor] error: {e}", flush=True)
            time.sleep(self._PROFIT_MONITOR_INTERVAL)

    def _ensure_main_loop(self):
        """メインループスレッドを起動（未起動の場合のみ）"""
        if self._health_thread and self._health_thread.is_alive():
            return
        try:
            self._health_thread = threading.Thread(
                target=self._main_loop, daemon=True,
                name="DemoTrader-MainLoop"
            )
            self._health_thread.start()
            print(f"[EnsureMainLoop] Thread started: {self._health_thread.is_alive()}", flush=True)
        except Exception as e:
            print(f"[EnsureMainLoop] FAILED to start thread: {e}", flush=True)
            import traceback; traceback.print_exc()

    def _ensure_watchdog(self):
        """独立ウォッチドッグスレッドを起動（メインループとは別スレッド）"""
        if self._watchdog_thread and self._watchdog_thread.is_alive():
            return
        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop, daemon=True,
            name="DemoTrader-Watchdog"
        )
        self._watchdog_thread.start()

    def _watchdog_loop(self):
        """独立ウォッチドッグ: 30秒毎にモード生存確認・自動復旧"""
        print("[Watchdog] Independent watchdog thread started", flush=True)
        time.sleep(30)  # 初回は30秒待機（auto_start完了を待つ）
        _check_count = 0
        _restart_count = 0  # 自身のリスタート回数
        while True:
            try:
                _check_count += 1
                restored = []

                # Emergency kill: skip all auto-restart
                if self._emergency_killed:
                    time.sleep(60)
                    continue

                # 全モードを動的取得（MODE_CONFIG定義と自動同期）
                _all_modes = list(MODE_CONFIG.keys())
                for m in _all_modes:
                    if m in self._user_stopped_modes:
                        continue  # ユーザーが明示的に停止したモードはスキップ
                    if m not in self._started_modes:
                        continue  # 一度もstart()されていないモードはスキップ
                    runner = self._runners.get(m)
                    if runner is None or not runner.get("running", False):
                        print(f"[Watchdog] {m} found stopped — auto-restarting", flush=True)
                        self._runners[m] = {"running": True, "thread": None}
                        restored.append(m)

                # メインループスレッドが死んでいたら再起動
                if self._started_modes and not (self._health_thread and self._health_thread.is_alive()):
                    print("[Watchdog] MainLoop thread dead — restarting", flush=True)
                    self._ensure_main_loop()
                    restored.append("MainLoop")

                # SL/TPチェッカーが死んでいたら再起動
                if self._started_modes and not (self._sltp_thread and self._sltp_thread.is_alive()):
                    print("[Watchdog] SLTP thread dead — restarting", flush=True)
                    self._ensure_sltp_checker()
                    restored.append("SLTP")

                if restored:
                    try:
                        labels = [MODE_CONFIG.get(m, {}).get('label', m) for m in restored]
                        self._add_log(f"🔄 ウォッチドッグ自動復旧: {', '.join(labels)}")
                    except Exception:
                        pass

                # 10回毎（5分毎）にヘルスビート出力
                if _check_count % 10 == 0:
                    _running = [m for m in _all_modes
                                if self._runners.get(m, {}).get("running", False)]
                    _stopped = [m for m in _all_modes
                                if m in self._started_modes and not self._runners.get(m, {}).get("running", False)]
                    _ml = "alive" if (self._health_thread and self._health_thread.is_alive()) else "DEAD"
                    _tc = getattr(self, '_tick_counts', {})
                    print(f"[Watchdog/HB] #{_check_count} running={_running} stopped={_stopped} "
                          f"started={list(self._started_modes)} user_stopped={list(self._user_stopped_modes)} "
                          f"mainloop={_ml} ticks={_tc} restarts={_restart_count}", flush=True)
            except BaseException as e:
                # SystemExit, KeyboardInterruptも含め全例外をcatch（スレッド死亡防止）
                _restart_count += 1
                print(f"[Watchdog] BaseException caught (restart #{_restart_count}): "
                      f"{type(e).__name__}: {e}", flush=True)
                import traceback; traceback.print_exc()
                # SystemExitの場合でも30秒待って再試行（スレッドを殺さない）
                time.sleep(30)
                continue

            time.sleep(30)  # 30秒間隔でチェック

    def _sltp_loop(self):
        """高頻度でリアルタイム価格を取得してSL/TPチェック
        BaseException耐性: キャッチして継続（スレッド不死化） (2026-04-05 audit fix)
        """
        print("[SLTP-Checker] Thread started", flush=True)
        _no_price_count = 0
        _oanda_sync_counter = 0
        _demo2oanda_counter = 0
        _heartbeat_counter = 0
        while self._sltp_running:
            try:
                try:
                    self._check_sltp_realtime()
                    _no_price_count = 0
                except _NoPriceError:
                    _no_price_count += 1
                    if _no_price_count == 30:
                        self._add_log("⚠️ [SLTP] 価格取得不可が15秒継続 — API障害の可能性")
                    if _no_price_count % 120 == 0:
                        print(f"[SLTP-Checker] No price for {_no_price_count * SLTP_CHECK_INTERVAL:.0f}s", flush=True)
                except Exception as e:
                    print(f"[SLTP-Checker] Error: {e}", flush=True)

                # ── OANDA決済同期: 10秒ごと（SLTPループは0.5秒間隔 → 20回に1回）──
                _oanda_sync_counter += 1
                if _oanda_sync_counter >= 20:
                    _oanda_sync_counter = 0
                    try:
                        self._sync_oanda_closures()
                    except Exception as e:
                        print(f"[SLTP-Checker] OANDA sync error: {e}", flush=True)

                # ── Demo→OANDA同期: 5秒ごと（10回に1回）──
                # デモCloseだがOANDA Openの孤児ポジションを検出・クローズ
                _demo2oanda_counter += 1
                if _demo2oanda_counter >= 10:
                    _demo2oanda_counter = 0
                    try:
                        self._sync_demo_to_oanda()
                    except Exception as e:
                        print(f"[SLTP-Checker] Demo→OANDA sync error: {e}", flush=True)

                # ── OANDA Heartbeat: 60秒ごと（120回に1回）──
                # Account Details取得 + レイテンシ計測 → ヘルスチェック
                _heartbeat_counter += 1
                if _heartbeat_counter >= 120:
                    _heartbeat_counter = 0
                    try:
                        hb = self._oanda.run_heartbeat()
                        if hb.get("status") == "error":
                            self._add_log(
                                f"💓 OANDA Heartbeat ERROR: {hb.get('error', 'unknown')}"
                            )
                    except Exception as e:
                        print(f"[SLTP-Checker] Heartbeat error: {e}", flush=True)

                time.sleep(SLTP_CHECK_INTERVAL)
            except BaseException as e:
                # SystemExit/KeyboardInterruptでもスレッドを殺さない
                print(f"[SLTP-Checker] BaseException caught, continuing: {type(e).__name__}: {e}", flush=True)
                import traceback; traceback.print_exc()
                time.sleep(1)
                continue
        print("[SLTP-Checker] Thread terminated cleanly (sltp_running=False)", flush=True)

    def _get_realtime_price(self, instrument: str = "USD_JPY",
                            symbol: str = "USDJPY=X") -> float:
        """
        リアルタイム価格を最速で取得:
        1. _price_cache（TwelveData/yfinance）が10秒以内なら使用（USD_JPYのみ）
        2. OANDA v20 pricing API
        3. フォールバック: 1m足の最新Close
        """
        # (1) USD_JPYのみ: 既存のprice_cacheを確認
        if instrument == "USD_JPY":
            try:
                from modules.data import _price_cache, _cache_lock
                with _cache_lock:
                    pc = dict(_price_cache)
                if pc.get("ts"):
                    ts = pc["ts"]
                    now = datetime.now(ts.tzinfo) if ts.tzinfo else datetime.now()
                    age = (now - ts).total_seconds()
                    if age < 15:
                        return float(pc["data"]["price"])
            except Exception:
                pass

        # (2) OANDA v20 リアルタイム価格
        try:
            from modules.data import fetch_oanda_price
            p = fetch_oanda_price(instrument)
            if p > 0:
                return p
        except Exception:
            pass

        # (3) フォールバック: 1m足の最新Close
        try:
            from app import fetch_ohlcv
            df = fetch_ohlcv(symbol, period="1d", interval="1m")
            if df is not None and len(df) > 0:
                return float(df.iloc[-1]["Close"])
        except Exception:
            pass

        return 0

    def _resolve_ledger_units(self, trade: dict) -> tuple:
        """台帳計上に使う units と出所 ("row" / "audit_or_oanda" / "default")。

        2026-11-19 (rule:R3)。row に units があればそれ、無ければ DB
        (oanda_audit sent/filled → oanda_trades.initial_units) を引く。どちらも
        無ければ (0, "default") = pip_value_jpy の 1,000 既定に委ねる。失敗は
        決済処理をブロックしない。
        """
        try:
            _row_units = int(abs(float(trade.get("units") or 0)))
        except (TypeError, ValueError):
            _row_units = 0
        if _row_units > 0:
            return _row_units, "row"
        try:
            _db_units = self._db.get_live_units(
                str(trade.get("trade_id", "") or ""),
                str(trade.get("oanda_trade_id", "") or ""),
            )
        except Exception:
            _db_units = None
        if _db_units:
            return int(_db_units), "audit_or_oanda"
        return 0, "default"

    def _book_equity_close(self, trade: dict, pnl: float) -> bool:
        """決済 1 件を pip 台帳 / JPY 台帳 (SSOT) に計上し DD lot multiplier を更新する。

        Track C D-b (2026-07-28): 母集団 = broker 実約定 (oanda_trade_id) ∧ 非 shadow
        ∧ 非 XAU。multiplier の SSOT は JPY 台帳、pip 台帳は継続監視用に併記維持。

        2026-11-04 (rule:R3, registry `dd-ledger-nonbooking-consumer-audit`):
        engine 側決済 (_main_loop の close_trade 経路) だけが本計上を行い、broker 側
        決済 (`_sync_oanda_closures` → close_reason `OANDA_SL_TP`) は DB close のみで
        台帳を素通りしていた (14 例 / 累積 155.0 pip 未計上、[[2026-10-20]] 発見 3)。
        台帳 DD が真の strategy DD より小さく出る = lever (0.2x) が**早期に緩む**側の
        歪み。writer を本メソッドに一本化し、両経路から呼ぶ。冪等性は呼び出し側の
        `close_trade` (status='OPEN' の行だけ CLOSED に更新、二重 close は error dict)
        が保証する — error dict の経路からは呼ばない。

        Returns True if booked (eligible), False otherwise. 失敗しても決済処理は
        ブロックしない (KV 永続化は best effort)。
        """
        _is_eq_eligible = (
            bool(trade.get("oanda_trade_id"))
            and not trade.get("is_shadow", 0)
            and "XAU" not in (trade.get("instrument", "") or "")
        )
        if not _is_eq_eligible:
            return False
        # legacy pip 台帳 (継続監視用 — multiplier には使わない)
        self._eq_current += pnl
        if self._eq_current > self._eq_peak:
            self._eq_peak = self._eq_current
        _eq_dd = self._eq_peak - self._eq_current

        # JPY 台帳 (SSOT): pnl_pips × units × pip価値(JPY)
        # 2026-11-19 (rule:R3): `demo_trades` に units 列が無く trade["units"] は
        # 常に欠落 → pip_value_jpy の 1,000 既定に落ちていた (D-b 宣言「pnl_pips ×
        # units」と code の不一致、dd-ledger-broker-close-booking-r3 §6-2)。
        # 送信/約定 units は oanda_audit / oanda_trades に永続化済みなのでそこから
        # 解決し、出所を marker に残す。未解決時のみ従来どおり 1,000 既定。
        _units, _units_src = self._resolve_ledger_units(trade)
        _pnl_jpy = pnl * pip_value_jpy(
            trade.get("instrument", "") or "",
            _units, self._rate_mid)
        self._add_log(
            f"[LEDGER_UNITS] trade={trade.get('trade_id', '')} "
            f"oanda={trade.get('oanda_trade_id', '')} units={_units or 1000} "
            f"source={_units_src} pnl_jpy={_pnl_jpy:+.1f}"
        )
        self._eq_current_jpy += _pnl_jpy
        if self._eq_current_jpy > self._eq_peak_jpy:
            self._eq_peak_jpy = self._eq_current_jpy
        _eq_dd_jpy = self._eq_peak_jpy - self._eq_current_jpy
        _eq_dd_pct = _eq_dd_jpy / max(self._EQ_BASE_CAPITAL_JPY, 1.0)
        _prev_dd_mult = self._dd_lot_mult
        _new_dd_mult = get_dd_lot_multiplier(_eq_dd_pct)
        self._dd_lot_mult = _new_dd_mult
        # v7.0: backward compat flag (True if any DD reduction active)
        self._defensive_mode = _new_dd_mult < 1.0

        if _new_dd_mult < _prev_dd_mult:
            self._add_log(
                f"🛡️ DD REDUCTION: DD={_eq_dd_jpy:.0f}JPY ({_eq_dd_pct:.1%}, "
                f"pip台帳 {_eq_dd:.1f}p) "
                f"lot_mult={_prev_dd_mult:.2f}->{_new_dd_mult:.2f}"
            )
        elif _new_dd_mult > _prev_dd_mult:
            self._add_log(
                f"🟢 DD RECOVERY: DD={_eq_dd_jpy:.0f}JPY ({_eq_dd_pct:.1%}, "
                f"pip台帳 {_eq_dd:.1f}p) "
                f"lot_mult={_prev_dd_mult:.2f}->{_new_dd_mult:.2f}"
            )

        # ── v7.0: Equity state DB永続化 (deploy survive) ──
        try:
            self._db.set_system_kv("eq_peak", str(round(self._eq_peak, 2)))
            self._db.set_system_kv("eq_current", str(round(self._eq_current, 2)))
            self._db.set_system_kv("eq_peak_jpy", str(round(self._eq_peak_jpy, 2)))
            self._db.set_system_kv("eq_current_jpy", str(round(self._eq_current_jpy, 2)))
            self._db.set_system_kv("defensive_mode", "1" if self._defensive_mode else "0")
            self._db.set_system_kv("dd_lot_mult", str(round(self._dd_lot_mult, 2)))
        except Exception:
            pass  # DB書き込み失敗は決済処理をブロックしない
        return True

    def _sync_oanda_closures(self):
        """OANDA側で決済済みだがデモ側OPENのトレードを同期クローズ"""
        if not self._oanda.active:
            return
        open_trades = self._db.get_open_trades()
        oanda_ids = {t.get("oanda_trade_id"): t for t in open_trades
                     if t.get("oanda_trade_id")}
        if not oanda_ids:
            return
        try:
            ok, data = self._oanda._client.get_trades(state="CLOSED", count=50)
            if not ok:
                return
            closed_oanda = {str(t["id"]): t for t in data.get("trades", [])}
            for oid, demo_trade in oanda_ids.items():
                if oid in closed_oanda:
                    ot = closed_oanda[oid]
                    close_price = float(ot.get("averageClosePrice", 0))
                    if close_price <= 0:
                        continue
                    trade_id = demo_trade["trade_id"]
                    mode = demo_trade.get("mode", "")
                    cfg = MODE_CONFIG.get(mode, {})
                    # ── MAFE計算 (OANDA_SL_TP決済パス) ──
                    _mafe_adv_oa = 0.0
                    _mafe_fav_oa = 0.0
                    _dir_oa = demo_trade.get("direction", "")
                    _inst_oa = demo_trade.get("instrument", "USD_JPY")
                    _pip_m_oa = 100 if ("JPY" in _inst_oa or "XAU" in _inst_oa) else 10000
                    _ep_oa = demo_trade.get("entry_price", 0)
                    # 2026-05-01 audit P0-5: pop+cleanup must be atomic
                    with self._tracker_lock:
                        _mt_oa = self._mafe_tracker.pop(trade_id, None)
                        self._entry_atr.pop(trade_id, None)
                        self._entry_adx.pop(trade_id, None)
                    self._pyramided_trades.discard(trade_id)
                    self._dd_phase_at_entry.pop(trade_id, None)
                    if hasattr(self, "_be_lock_fired"):
                        self._be_lock_fired.pop(trade_id, None)
                    self._exposure_mgr.remove_position(trade_id)
                    if _mt_oa and _ep_oa:
                        if _dir_oa == "BUY":
                            _mafe_adv_oa = round((_ep_oa - _mt_oa["min_low"]) * _pip_m_oa, 1)
                            _mafe_fav_oa = round((_mt_oa["max_high"] - _ep_oa) * _pip_m_oa, 1)
                        else:
                            _mafe_adv_oa = round((_mt_oa["max_high"] - _ep_oa) * _pip_m_oa, 1)
                            _mafe_fav_oa = round((_ep_oa - _mt_oa["min_low"]) * _pip_m_oa, 1)
                        _mafe_adv_oa = max(_mafe_adv_oa, 0.0)
                        _mafe_fav_oa = max(_mafe_fav_oa, 0.0)
                    # v6.3: spread_at_exit をOANDA決済パスにも追加
                    _spread_exit_oa = 0.0
                    try:
                        from modules.data import fetch_oanda_bid_ask as _fab_oa
                        _ba_oa_exit = _fab_oa(_inst_oa)
                        if _ba_oa_exit:
                            _pip_m_exit_oa = 100 if ("JPY" in _inst_oa or "XAU" in _inst_oa) else 10000
                            _spread_exit_oa = round((_ba_oa_exit["ask"] - _ba_oa_exit["bid"]) * _pip_m_exit_oa, 2)
                    except Exception:
                        pass
                    result = self._db.close_trade(trade_id, close_price, "OANDA_SL_TP",
                                                  spread_at_exit=_spread_exit_oa,
                                                  mafe_adverse_pips=_mafe_adv_oa,
                                                  mafe_favorable_pips=_mafe_fav_oa)
                    # 2026-10-21 (PR #346 Codex P1): 確認済み SL の写しは DB close が返ってから捨てる
                    if hasattr(self, "_live_sl_sent"):
                        self._live_sl_sent.pop(trade_id, None)
                    if "error" not in result:
                        pnl = result.get("pnl_pips", 0)
                        outcome = result.get("outcome", "?")
                        icon = "✅" if outcome == "WIN" else "❌"
                        self._add_log(
                            f"{cfg.get('icon','')} 📤 OUT [{cfg.get('label','?')}]: {icon} {outcome} | "
                            f"{demo_trade['direction']} @ {demo_trade['entry_price']:.3f} → {close_price:.3f} | "
                            f"PnL: {pnl:+.1f} pips | "
                            f"Reason: OANDA_BROKER_CLOSE | ID: {trade_id}"
                        )
                        # Remove from bridge mapping
                        self._oanda._trade_map.pop(trade_id, None)
                        # 2026-11-04 (rule:R3, registry dd-ledger-nonbooking-consumer-audit):
                        # broker 側決済も engine 側と同じ台帳 writer に通す (OANDA_SL_TP
                        # が pip/JPY 台帳と DD lot multiplier を素通りしていた構造の修理)。
                        self._book_equity_close(demo_trade, pnl)
        except Exception as e:
            import logging
            logging.getLogger(__name__).debug(f"oanda sync check error: {e}")

    # P0-2 (fable5 audit 2026-07-03, rule:R3): 孤児クローズの最小年齢。
    # fire-and-forget fill → DB write-back 完了前の再起動/デプロイで、正規 live
    # ポジションが一時的に「孤児」に見える競合窓 (Render deploy ~数分) を覆う。
    _ORPHAN_MIN_AGE_SEC = 600

    def _sync_demo_to_oanda(self):
        """デモ側でクローズ済みだがOANDA側でまだオープンのトレードを強制クローズ。
        デモを正として、OANDA孤児ポジションを解消する。

        P0-2: openTime が _ORPHAN_MIN_AGE_SEC 未満 (または読めない) trade は
        誤クローズ防止でスキップし次周期に再判定する (fail-safe)。真の孤児は
        最大 ~10 分遅れでクローズされる (許容コスト)。
        """
        if not self._oanda.active:
            return
        try:
            # 1. OANDA側のオープントレードを取得
            ok, data = self._oanda._client.get_open_trades()
            if not ok:
                return
            oanda_open = data.get("trades", [])
            if not oanda_open:
                return

            # 2. デモ側のオープントレードを取得
            demo_open = self._db.get_open_trades()
            demo_oanda_ids = set()
            for t in demo_open:
                oid = t.get("oanda_trade_id")
                if oid:
                    demo_oanda_ids.add(str(oid))

            # 3. bridge内のマッピングも考慮（まだDB書き込み前の可能性）
            with self._oanda._lock:
                for oid in self._oanda._trade_map.values():
                    demo_oanda_ids.add(str(oid))

            # 4. OANDA側にあるがデモ側にないトレードをクローズ
            for ot in oanda_open:
                oid = str(ot.get("id", ""))
                if oid and oid not in demo_oanda_ids:
                    # P0-2: openTime 年齢ガード — OANDA v20 はナノ秒精度 RFC3339
                    # ("2026-07-03T13:08:45.123456789Z") で fromisoformat 非対応の
                    # ため秒精度で切って UTC 比較。parse 不能も fail-safe skip。
                    _age_sec = None
                    try:
                        _ot_raw = str(ot.get("openTime", ""))[:19]
                        _ot_dt = datetime.strptime(
                            _ot_raw, "%Y-%m-%dT%H:%M:%S"
                        ).replace(tzinfo=timezone.utc)
                        _age_sec = (
                            datetime.now(timezone.utc) - _ot_dt
                        ).total_seconds()
                    except Exception:
                        _age_sec = None
                    if _age_sec is None or _age_sec < self._ORPHAN_MIN_AGE_SEC:
                        print(
                            f"[DemoToOanda] Orphan candidate #{oid} skipped "
                            f"(age={_age_sec}s < {self._ORPHAN_MIN_AGE_SEC}s "
                            f"or unknown openTime)",
                            flush=True,
                        )
                        continue
                    # デモ側にマッピングがない → 孤児ポジション → クローズ
                    _inst = ot.get("instrument", "?")
                    _units = ot.get("currentUnits", "?")
                    self._add_log(
                        f"🔄 OANDA孤児クローズ: #{oid} {_inst} {_units}units "
                        f"(デモ側にマッピングなし)"
                    )
                    ok2, _ = self._oanda._client.close_trade(oid)
                    if ok2:
                        print(f"[DemoToOanda] Closed orphan OANDA #{oid} ({_inst})", flush=True)
                    else:
                        print(f"[DemoToOanda] Failed to close orphan #{oid}", flush=True)
        except Exception as e:
            import logging
            logging.getLogger(__name__).debug(f"demo-to-oanda sync error: {e}")

    def _check_sltp_realtime(self):
        """全オープントレードをリアルタイム価格でSL/TPチェック + 最大保持時間 + 週末クローズ"""
        open_trades = self._db.get_open_trades()
        if not open_trades:
            return
        if not hasattr(self, "_live_sl_sent"):      # __new__ 構築 (tests) 互換
            self._live_sl_sent = {}

        # 通貨ペア別にリアルタイム価格を取得（キャッシュ）— bid/ask対応
        _price_cache_rt = {}
        _bidask_cache_rt = {}  # {instrument: {"bid":, "ask":, "mid":}}
        def _get_price_for_instrument(inst, sym):
            if inst not in _price_cache_rt:
                # まずbid/askを取得（スプレッド反映の決済価格に使用）
                try:
                    from modules.data import fetch_oanda_bid_ask
                    _ba = fetch_oanda_bid_ask(inst)
                    if _ba:
                        _bidask_cache_rt[inst] = _ba
                        _price_cache_rt[inst] = _ba["mid"]
                        return _price_cache_rt[inst]
                except Exception:
                    pass
                _price_cache_rt[inst] = self._get_realtime_price(inst, sym)
            return _price_cache_rt[inst]

        # 少なくとも1つの通貨の価格が取れないとエラー
        _default_inst = "USD_JPY"
        _default_sym = "USDJPY=X"
        # 最初のトレードの通貨で価格チェック
        _first_trade = open_trades[0]
        _first_mode = _first_trade.get("mode", "")
        _first_cfg = MODE_CONFIG.get(_first_mode, {})
        _first_inst = _first_cfg.get("instrument", _default_inst)
        _first_sym = _first_cfg.get("symbol", _default_sym)
        price = _get_price_for_instrument(_first_inst, _first_sym)
        if price <= 0:
            raise _NoPriceError("realtime price unavailable")

        # 最大保持時間（秒）: scalp=30分, daytrade=8時間, daytrade_1h=18時間, swing=72時間
        MAX_HOLD_SEC = {"scalp": 1800, "daytrade": 28800, "daytrade_1h": 64800, "swing": 259200}

        # 週末クローズ判定（金曜21:45 UTC以降 = 閉場15分前に全ポジクローズ）
        _now_utc = datetime.now(timezone.utc)
        # 金曜21:45 UTC以降 = 閉場15分前に全ポジクローズ (2026-04-05 audit fix)
        _is_pre_weekend = (
            _now_utc.weekday() == 4
            and (_now_utc.hour > 21 or (_now_utc.hour == 21 and _now_utc.minute >= 45))
        )

        # EUR/USD用MAX_HOLD追加
        MAX_HOLD_SEC["scalp_5m"] = 3600     # 5m足: max 1h hold (12バー)
        MAX_HOLD_SEC["scalp_eur"] = 1800
        MAX_HOLD_SEC["scalp_eurjpy"] = 1800
        MAX_HOLD_SEC["daytrade_eur"] = 28800
        MAX_HOLD_SEC["daytrade_1h_eur"] = 64800
        MAX_HOLD_SEC["rnb_usdjpy"] = 7200   # RNB: max 2h hold
        MAX_HOLD_SEC["daytrade_eurjpy"] = 28800
        MAX_HOLD_SEC["daytrade_gbpjpy"] = 28800
        MAX_HOLD_SEC["daytrade_gbpusd"] = 28800   # 8h (same as daytrade)
        MAX_HOLD_SEC["daytrade_eurgbp"] = 28800    # 8h (same as daytrade)
        MAX_HOLD_SEC["daytrade_xau"] = 28800       # 8h (same as daytrade)
        MAX_HOLD_SEC["scalp_5m_eur"] = 3600        # 1h (same as scalp_5m)
        MAX_HOLD_SEC["scalp_5m_gbp"] = 3600        # 1h (same as scalp_5m)
        MAX_HOLD_SEC["scalp_xau"] = 1800           # 30m (same as scalp)

        # v2.1: per-entry_type MAX_HOLD override (BT validated optimal hold periods)
        _ENTRY_TYPE_MAX_HOLD = {
            "vwap_mean_reversion": 14400,  # 4h = 16bars@15m (BT: 8-16bar optimal, EV peaks at 16bar)
            "price_shock_rev_eur_gbp_h1_long": 3 * 3600,
            "price_shock_rev_usd_cad_h1_long": 3 * 3600,
            "price_shock_rev_eur_aud_h1_long": 12 * 3600,
            "price_shock_rev_nzd_jpy_h1_long": 12 * 3600,
            "price_shock_rev_aud_jpy_h1_long": 12 * 3600,
            # 2026-06-12: 12y survivor cell H=48bars@15m。mode default 8h を 12h に延長。
            "sweep_reversion_eurgbp_late": 12 * 3600,
            # 2026-06-12: hull_donchian_fade hold<=96bar@15m=24h (holdout p90=11.5h、8h cap は
            # 検証分布の尾を切る)。
            "hull_donchian_fade": 24 * 3600,
            # 2026-07-24: weekend_gap_fade — pre-reg §2.3 凍結: entry+4h 成行
            # time-exit のみ (close_reason="horizon")。exact override (max() 合成
            # 禁止 — mode default 8h に負けると estimand 崩壊)。
            WEEKEND_GAP_FADE_ENTRY_TYPE: WEEKEND_GAP_MAX_HOLD_SEC,
        }

        for trade in open_trades:
          try:
            direction = trade["direction"]
            sl = trade["sl"]
            tp = trade["tp"]
            trade_id = trade["trade_id"]
            tf = trade.get("tf", "")
            mode = trade.get("mode", "")
            entry_price = trade["entry_price"]

            # ── 2026-10-21 (rule:R3): LIVE 行の SL baseline ──
            # 以下の BE / trail writer は全て `new_sl > sl` (BUY) で緩め防止するが、
            # 比較対象 `sl` が毎 tick DB から読み直す ON_FILL 値のままだと恒真になり、
            # 同値再送 (family A) と trail⇄BE 往復 (family B) の根になる
            # (#1254773: 46,091 送信 / 11.8 h)。DB sl は送信口で persist する (下記) が、
            # DB 書込み失敗に備え最終 broker 確認値との保護側 (BUY: max / SELL: min) を
            # baseline にする。shadow 行は従来どおり DB sl のみ。
            if trade.get("is_shadow", 0) != 1 and sl is not None:
                _sent_prev = self._live_sl_sent.get(trade_id)
                if _sent_prev is not None:
                    _db_lags = (_sent_prev > sl) if direction == "BUY" else (_sent_prev < sl)
                    if _db_lags:
                        # 2026-10-21 (PR #346 Codex P1 5 巡目): 前 tick の persist が一時的に
                        # 失敗して DB が写しより古い。broker への新規送信とは独立に、治るまで
                        # 毎 tick 書き直す (再起動で写しが消えても DB が確認値を持つように)。
                        try:
                            self._db.update_sl_tp(trade_id, _sent_prev, tp)
                        except Exception:
                            pass  # best-effort — 次 tick で再試行
                    sl = max(sl, _sent_prev) if direction == "BUY" else min(sl, _sent_prev)

            # 通貨ペア別価格取得
            _mode_cfg = MODE_CONFIG.get(mode, {})
            _inst = _mode_cfg.get("instrument", _default_inst)
            _sym = _mode_cfg.get("symbol", _default_sym)
            price = _get_price_for_instrument(_inst, _sym)
            if price <= 0:
                continue  # この通貨の価格が取れない場合はスキップ
            # pip計算用桁数
            _pip_decimals = 3 if ("JPY" in _inst or "XAU" in _inst) else 5

            # ── OANDAスプレッド反映: SL/TP判定もbid/askベース ──
            # BUYポジの決済=売り(bid), SELLポジの決済=買い(ask)
            _ba_rt = _bidask_cache_rt.get(_inst)
            if _ba_rt:
                if direction == "BUY":
                    price = _ba_rt["bid"]   # BUY決済 → bid
                else:
                    price = _ba_rt["ask"]   # SELL決済 → ask

            # ══════════════════════════════════════════════════════════════
            # ── MAFE追跡: Max Adverse / Favorable Excursion ──
            # 各バーの価格でmax_high/min_lowを更新し、決済時にMAE/MFEをDB保存
            # 2026-05-01 audit P0-5: read-modify-write は _tracker_lock 配下で実行
            # ══════════════════════════════════════════════════════════════
            with self._tracker_lock:
                if trade_id not in self._mafe_tracker:
                    self._mafe_tracker[trade_id] = {"max_high": price, "min_low": price}
                else:
                    _mt = self._mafe_tracker[trade_id]
                    if price > _mt["max_high"]:
                        _mt["max_high"] = price
                    if price < _mt["min_low"]:
                        _mt["min_low"] = price

            # ══════════════════════════════════════════════════════════════
            # ── ブレイクイーブン (共通建値ガード) ──
            # 通常: ATR*0.8 到達でBE (建値+スプレッド)
            # SMC戦略(inducement_ob, turtle_soup): 3pips含み益でBE+0.1pip
            # ══════════════════════════════════════════════════════════════
            tp_dist = abs(tp - entry_price)
            if direction == "BUY":
                favorable_move = price - entry_price
            else:
                favorable_move = entry_price - price

            _original_sl = sl  # OANDA SL変更検出用
            _entry_type_t = trade.get("entry_type", "")
            _SMC_TYPES = {"inducement_ob", "turtle_soup", "trendline_sweep"}
            _is_smc = _entry_type_t in _SMC_TYPES
            # weekend_gap_fade (pre-reg §2.3): BE/Trail/TP/C1/SIGNAL_REVERSE
            # 一切なし — exit-free 4h horizon が凍結 estimand。disaster SL のみ。
            _is_weekend_gap = _entry_type_t == WEEKEND_GAP_FADE_ENTRY_TYPE

            if _ba_rt:
                _spread_amt = _ba_rt["ask"] - _ba_rt["bid"]
            else:
                _spread_amt = 0.008 if "JPY" in _inst else 0.00008

            _is_jpy_or_xau_be = "JPY" in _inst or "XAU" in _inst
            _pip_val_be = 0.01 if _is_jpy_or_xau_be else 0.0001

            # ══════════════════════════════════════════════════════════════
            # ── v9.x: MFE-pip Break-Even Lock (含み益ロック) ──
            # See module-level audit comment (2026-06-03 giveback audit).
            # Fires before the ATR-based BE so the +2 pip class of MFE that
            # ATR*0.8 misses gets locked in. Existing BE/trail guarded by
            # `if new_sl > sl: sl = new_sl` so this composes cleanly.
            # ══════════════════════════════════════════════════════════════
            # BE_LOCK A/B 実験は verdict FAIL でクローズ (2026-07-29,
            # mfe-be-lock-design-2026-06-03 §8: aggregate ΔEV −0.034 p=0.855)。
            # env SHADOW_BE_LOCK_ENABLE では再武装できない code close —
            # 再実験は §5 基準 + R1 再起案 + 本行の変更が必要 (env/KV は pin に
            # ならない教訓の対偶: クローズも code で不可逆化する)。
            _be_lock_enable = False  # closed; was: _os.environ.get("SHADOW_BE_LOCK_ENABLE", "0") == "1"
            if _be_lock_enable:
                try:
                    _be_ab_frac = float(_os.environ.get("SHADOW_BE_LOCK_AB_FRACTION", "0.5"))
                except (TypeError, ValueError):
                    _be_ab_frac = 0.5
                _be_group = _mfe_be_lock_group(trade_id, _be_ab_frac)
                if _be_group == "B":
                    try:
                        _be_trig_default = float(_os.environ.get(
                            "SHADOW_BE_LOCK_TRIGGER_PIPS",
                            str(MFE_BE_LOCK_DEFAULT_TRIGGER_PIPS),
                        ))
                    except (TypeError, ValueError):
                        _be_trig_default = MFE_BE_LOCK_DEFAULT_TRIGGER_PIPS
                    try:
                        _be_floor_pips = float(_os.environ.get(
                            "SHADOW_BE_LOCK_FLOOR_PIPS",
                            str(MFE_BE_LOCK_DEFAULT_FLOOR_PIPS),
                        ))
                    except (TypeError, ValueError):
                        _be_floor_pips = MFE_BE_LOCK_DEFAULT_FLOOR_PIPS
                    _be_trig = _mfe_be_lock_trigger_for(_entry_type_t, _be_trig_default)
                    if _be_trig > 0:
                        with self._tracker_lock:
                            _mt_be = self._mafe_tracker.get(trade_id)
                        if _mt_be:
                            _mfe_price = (_mt_be["max_high"] if direction == "BUY"
                                          else _mt_be["min_low"])
                            _new_sl, _be_fired = _compute_mfe_be_lock_sl(
                                direction=direction,
                                entry_price=entry_price,
                                current_sl=sl,
                                mfe_favorable_price=_mfe_price,
                                instrument=_inst,
                                spread_amt=_spread_amt,
                                trigger_pips=_be_trig,
                                floor_pips=_be_floor_pips,
                            )
                            if _be_fired and _new_sl is not None:
                                sl = _new_sl
                                # Telemetry: first-fire log per trade
                                if not hasattr(self, "_be_lock_fired"):
                                    self._be_lock_fired = {}
                                if trade_id not in self._be_lock_fired:
                                    _mfe_pip_now = (
                                        (_mfe_price - entry_price) / _pip_val_be
                                        if direction == "BUY"
                                        else (entry_price - _mfe_price) / _pip_val_be
                                    )
                                    self._be_lock_fired[trade_id] = {
                                        "mfe_pips_at_fire": round(_mfe_pip_now, 2),
                                        "new_sl": _new_sl,
                                        "trigger": _be_trig,
                                        "floor": _be_floor_pips,
                                    }
                                    self._add_log(
                                        f"🔒 [BE_LOCK_B] {_entry_type_t}×{_inst} "
                                        f"MFE={_mfe_pip_now:.1f}p≥trig{_be_trig:.1f} → "
                                        f"SL→entry+{_be_floor_pips:.1f}p (id={trade_id[:8]})"
                                    )

            # weekend_gap_fade: ATR-BE / SMC-BE / ATR-trail を全スキップ
            # (pre-reg §2.3 — disaster SL 150p は固定のまま動かさない)
            # price_shock_rev ×5 も同免除 — LOCK 済み estimand は horizon-exit or
            # 2×ATR catastrophic SL のみ (preserve-exit-overlay-2026-07-28 §5(b)+§6:
            # 3.5mo counterfactual でクリップ 4 rows の foregone +23p、実 SL 発火 0)
            _is_ps_rev_sltp = _entry_type_t in PRICE_SHOCK_REV_TIER1_TYPES
            if (favorable_move > 0 and tp_dist > 0
                    and not _is_weekend_gap and not _is_ps_rev_sltp):
                # ── 共通建値ガード: ATR*0.8 到達で SL→建値 ──
                # SMC戦略: FX=3pip即BE / XAU=10pip(ノイズ回避)
                # 通常戦略: ATR*0.8 到達でBE
                _entry_atr_be = self._entry_atr.get(trade_id,
                    0.07 if _is_jpy_or_xau_be else 0.00070)
                # ATR=0/NaN防御: 最低ATRフロア (3pip相当) → TS即死を防止
                _min_atr_floor = 0.03 if _is_jpy_or_xau_be else 0.00030
                if not _entry_atr_be or _entry_atr_be != _entry_atr_be:  # 0, None, NaN
                    _entry_atr_be = _min_atr_floor
                _entry_atr_be = max(_entry_atr_be, _min_atr_floor)
                _be_threshold = _entry_atr_be * 0.8  # raw price units

                # XAU 3pip BE → ノイズで建値撤退連発("BE貧乏")のため10pipに拡大
                _is_xau_be = "XAU" in _inst
                _smc_be_pips = 10.0 if _is_xau_be else 3.0

                if _is_smc and favorable_move >= _smc_be_pips * _pip_val_be:
                    # SMC専用: BE+0.1pip (負けを物理消去)
                    _be_buffer = 0.1 * _pip_val_be
                    if direction == "BUY":
                        new_sl = round(entry_price + _spread_amt + _be_buffer, _pip_decimals)
                        if new_sl > sl:
                            sl = new_sl
                    else:
                        new_sl = round(entry_price - _spread_amt - _be_buffer, _pip_decimals)
                        if new_sl < sl:
                            sl = new_sl

                elif favorable_move >= _be_threshold:
                    # ── Tier2: ATRトレイリングストップ ──
                    # ATR*1.5到達で動的TS: SL = price - ATR*0.5 (利益ロックイン)
                    # MFE>0→LOSSの25.5%を救済 (推定+64.7p)
                    _ts_threshold = _entry_atr_be * 1.5
                    if favorable_move >= _ts_threshold:
                        _ts_trail = _entry_atr_be * 0.5  # ATR*0.5幅でトレイル
                        if direction == "BUY":
                            new_sl = round(price - _ts_trail, _pip_decimals)
                            if new_sl > sl:
                                sl = new_sl
                        else:
                            new_sl = round(price + _ts_trail, _pip_decimals)
                            if new_sl < sl:
                                sl = new_sl
                    else:
                        # Tier1: 共通建値ガード: ATR*0.8到達でBE (建値+スプレッド)
                        if direction == "BUY":
                            new_sl = round(entry_price + _spread_amt, _pip_decimals)
                            if new_sl > sl:
                                sl = new_sl
                        else:
                            new_sl = round(entry_price - _spread_amt, _pip_decimals)
                            if new_sl < sl:
                                sl = new_sl

            # ── OANDA連携 / Shadow Persist: トレーリングSL変更を反映 ──
            # 2026-06-03 BE-lock A/B 配信後、shadow trade で BE-lock が無効化
            # されていることが発覚。shadow trade は OANDA mapping を持たないため
            # modify_sl_sync が False を返し、ここで sl が原 SL に rollback される
            # 構造的バグ。以後:
            #   - LIVE trade: 既存通り OANDA mirror + 失敗時 rollback (動作保全)
            #   - Shadow trade: OANDA 不要 → DB に直接 persist し SL_HIT 判定で
            #     新 SL が有効になるようにする
            # 副次効果: 既存 ATR-BE / SMC-BE / ATR-trail も shadow で動作開始する
            # (本来の design intent だが、これまで実行されていなかった)。
            if sl != _original_sl:
                _is_shadow_t = trade.get("is_shadow", 0) == 1
                if _is_shadow_t:
                    # shadow: persist locally; next iteration will read the new SL
                    try:
                        self._db.update_sl_tp(trade_id, sl, tp)
                    except Exception:
                        pass  # best-effort — never crash the SL loop
                else:
                    # LIVE: mirror to OANDA; rollback on failure (preserves contract)
                    if not self._oanda.modify_sl_sync(trade_id, sl, instrument=_inst):
                        sl = _original_sl  # OANDA失敗時はSLを元に戻す
                    else:
                        # 2026-10-21 (rule:R3): broker 受理後に shadow 分岐と対称に
                        # persist。ここが無いと次 tick の baseline が ON_FILL SL へ戻り
                        # 同値再送 / trail⇄BE 往復の根になる (2026-06-03 ab7a4931 以来の
                        # 非対称、storm-guard-design-2026-09-22 §8)。in-memory 脚は
                        # DB 書込み失敗の保険。
                        self._live_sl_sent[trade_id] = sl
                        try:
                            self._db.update_sl_tp(trade_id, sl, tp)
                        except Exception:
                            pass  # best-effort — never crash the SL loop

            # ── v8.9: 含み益リアルタイム検知 (0.5秒ループ内) ──
            # 大幅含み益のDiscord通知 + Shadow含み益警告
            if favorable_move > 0 and hasattr(self, '_rt_profit_cache'):
                _key = f"{trade_id}"
                _prev = self._rt_profit_cache.get(_key, 0)
                _fav_pips = favorable_move * (100 if "JPY" in _inst else 10000)
                # 含み益が+10pip超えかつ前回通知から5pip以上増加した場合
                if _fav_pips > 10 and _fav_pips - _prev > 5:
                    self._rt_profit_cache[_key] = _fav_pips
                    _is_sh = trade.get("is_shadow", 0)
                    self._add_log(
                        f"💰 [{_entry_type_t}×{_inst}] 含み益+{_fav_pips:.1f}pip"
                        f"{' (SHADOW⚠️)' if _is_sh else ''}"
                    )
            if not hasattr(self, '_rt_profit_cache'):
                self._rt_profit_cache = {}

            close_reason = None

            # ── シナリオ崩壊撤退（1H Zone用）──
            # エントリー時のシナリオ根拠が崩れたら即撤退（SL到達前に損切り）
            _inv = None
            _trade_reasons = trade.get("reasons", [])
            if isinstance(_trade_reasons, str):
                import json as _json
                try:
                    _trade_reasons = _json.loads(_trade_reasons)
                except Exception:
                    _trade_reasons = []
            for _r in _trade_reasons:
                if isinstance(_r, str) and _r.startswith("__INV__:"):
                    try:
                        _inv = float(_r.split(":")[1])
                    except Exception:
                        pass
                    break
            if _inv is not None and not close_reason:
                if direction == "BUY" and price < _inv:
                    close_reason = "SCENARIO_INVALID"
                elif direction == "SELL" and price > _inv:
                    close_reason = "SCENARIO_INVALID"

            # ══════════════════════════════════════════════════════════════
            # ── v6.4: Generalized 50% TP Profit Extender ──
            # トレンドフォロー戦略がTP距離の50%到達 + ADX>30 → TP200%延伸
            # ══════════════════════════════════════════════════════════════
            _entry_type_pe = trade.get("entry_type", "")
            _tp_hit_buy = (direction == "BUY" and price >= tp)
            _tp_hit_sell = (direction == "SELL" and price <= tp)
            _should_extend_tp = False

            if (_entry_type_pe in self._PE_50PCT_ELIGIBLE
                    and trade_id not in self._profit_extended):
                _tp_dist_pe = abs(tp - entry_price)
                if _tp_dist_pe > 0:  # guard: TP距離0はスキップ
                    _50pct_dist = _tp_dist_pe * 0.5
                    _reached_50 = (
                        (direction == "BUY" and price >= entry_price + _50pct_dist) or
                        (direction == "SELL" and price <= entry_price - _50pct_dist)
                    )
                    _pe_adx_entry = self._entry_adx.get(trade_id, 0)
                else:
                    _reached_50 = False
                    _pe_adx_entry = 0
                if _reached_50 and _pe_adx_entry > 30:
                    # TP → 200% of original distance
                    if direction == "BUY":
                        tp = round(entry_price + _tp_dist_pe * 2.0, _pip_decimals)
                    else:
                        tp = round(entry_price - _tp_dist_pe * 2.0, _pip_decimals)
                    self._profit_extended.add(trade_id)
                    # Trailing stop: ATR×0.5
                    _pe_atr_50 = self._entry_atr.get(
                        trade_id, 0.07 if "JPY" in _inst or "XAU" in _inst else 0.00070
                    )
                    _pe_trail_50 = _pe_atr_50 * 0.5
                    if direction == "BUY":
                        new_sl = round(price - _pe_trail_50, _pip_decimals)
                        if new_sl > sl:
                            sl = new_sl
                    else:
                        new_sl = round(price + _pe_trail_50, _pip_decimals)
                        if new_sl < sl:
                            sl = new_sl
                    if self._oanda.modify_sl_sync(trade_id, sl, instrument=_inst):
                        # 2026-10-21 (PR #346 Codex P1): broker 受理値は persist の前に写す
                        # (update_sl_tp が失敗しても次 tick の baseline が戻らない)
                        self._live_sl_sent[trade_id] = sl
                        self._db.update_sl_tp(trade_id, sl, tp)
                        self._add_log(
                            f"🚀 [v6.4] 50% TP Extender: {trade_id} ({_entry_type_pe}) "
                            f"ADX={_pe_adx_entry:.1f}>30 → TP200%={tp:.{_pip_decimals}f} "
                            f"Trail={_pe_trail_50*(100 if 'JPY' in _inst or 'XAU' in _inst else 10000):.1f}pip"
                        )
                        _should_extend_tp = True

            # ══════════════════════════════════════════════════════════════
            # ── v6.4: Risk-Free Pyramiding ──
            # 1.0 ATR有利方向移動 + OANDA昇格済み → 追加ポジション + SL→BE
            # ══════════════════════════════════════════════════════════════
            # v6.5 fix: OANDA trade IDがないトレードはPYRAMID対象外
            # (OANDA停止中に開設されたデモ専用トレードのmodify_sl_sync無限失敗を防止)
            # 2026-05-01 audit P0-8 / Pillar 2.4 — DO NOT REMOVE this gate.
            # PYR was burning -1.56pip/event for 3 weeks. DISABLE_PYRAMIDING=1
            # short-circuits the emit branch before any OANDA call.
            _pyramiding_disabled = _os.environ.get(
                "DISABLE_PYRAMIDING", ""
            ).strip().lower() in ("1", "true", "yes")
            _has_oanda_id = bool(trade.get("oanda_trade_id"))
            if (not _PYRAMIDING_CODE_PIN_DISABLED
                    and not _pyramiding_disabled
                    and trade_id not in self._pyramided_trades
                    and _has_oanda_id
                    and _entry_type_pe in self._PE_50PCT_ELIGIBLE):
                _pyr_atr = self._entry_atr.get(
                    trade_id, 0.07 if "JPY" in _inst or "XAU" in _inst else 0.00070
                )
                _pyr_favorable = (
                    (direction == "BUY" and price >= entry_price + _pyr_atr) or
                    (direction == "SELL" and price <= entry_price - _pyr_atr)
                )
                if _pyr_favorable and self._is_promoted(_entry_type_pe, _inst):
                    with self._tracker_lock:
                        _pyr_inflight = getattr(self, "_pyramid_inflight", None)
                        if _pyr_inflight is None:
                            self._pyramid_inflight = set()
                            _pyr_inflight = self._pyramid_inflight
                        if (trade_id in self._pyramided_trades
                                or trade_id in _pyr_inflight):
                            continue
                        _pyr_inflight.add(trade_id)
                        self._pyramided_trades.add(trade_id)
                    # SL → BE for original trade (同期版: 成功確認後のみpyramid)
                    try:
                        _pyr_spread = _ba_rt["ask"] - _ba_rt["bid"] if _ba_rt else (
                            0.008 if "JPY" in _inst else 0.00008
                        )
                        if direction == "BUY":
                            _be_sl = round(entry_price + _pyr_spread, _pip_decimals)
                            if _be_sl > sl:
                                sl = _be_sl
                        else:
                            _be_sl = round(entry_price - _pyr_spread, _pip_decimals)
                            if _be_sl < sl:
                                sl = _be_sl
                        # 同期SL変更: 失敗時はpyramid中止 (2.0lotフルリスク防止)
                        _sl_ok = self._oanda.modify_sl_sync(
                            trade_id, sl, instrument=_inst
                        )
                        if not _sl_ok:
                            with self._tracker_lock:
                                self._pyramided_trades.discard(trade_id)
                                self._pyramid_inflight.discard(trade_id)
                            self._add_log(
                                f"⚠️ [PYRAMID] SL→BE変更失敗、ピラミッド中止 "
                                f"({trade_id})"
                            )
                        else:
                            self._live_sl_sent[trade_id] = sl  # 2026-10-21 (PR #346 Codex P1): persist 前に写す
                            self._db.update_sl_tp(trade_id, sl, tp)
                            # Open pyramid OANDA position
                            _pyr_id = f"PYR_{trade_id}"
                            _pyr_units = min(10000, self._OANDA_LOT_CAP)
                            _pyr_tp = tp
                            _pyr_sl_price = entry_price  # risk-free: SL at original entry
                            _pyr_entry_type = _entry_type_pe or trade.get("entry_type", "")
                            self._oanda.open_trade(
                                demo_trade_id=_pyr_id,
                                direction=direction,
                                sl=_pyr_sl_price, tp=_pyr_tp,
                                mode=mode,
                                instrument=_inst,
                                units=_pyr_units,
                                log_callback=self._add_log,
                                lot_label="(🔺PYR)",
                                entry_type=_pyr_entry_type,
                            )
                            self._add_log(
                                f"🔺 [PYRAMID] {trade_id}: +{_pyr_units}u {direction} "
                                f"SL=BE({_be_sl:.{_pip_decimals}f}) "
                                f"TP={_pyr_tp:.{_pip_decimals}f}"
                            )
                    finally:
                        with self._tracker_lock:
                            self._pyramid_inflight.discard(trade_id)

            # ── Profit Extender (Confluence Scalp v2 + DT) ──
            # TP到達時にMSS継続+ADX>30なら → TP延伸+トレイリング
            # クライマックス検出時は即利確

            # v6.1: DT Profit Extender (orb_trap, london_ny_swing × EUR)
            # EUR/USDの緩やかトレンドに合わせADX閾値緩和 + TP50%延伸
            if _entry_type_pe in self._PE_DT_ELIGIBLE and (_tp_hit_buy or _tp_hit_sell):
                if trade_id not in self._profit_extended:
                    _pe_adx_dt = self._PE_ADX_THRESHOLD.get(_inst, 30)
                    _pe_atr_dt = self._entry_atr.get(trade_id, 0.07 if "JPY" in _inst or "XAU" in _inst else 0.00070)
                    # ADX確認 (DF不要: 最新sigのadxを使用)
                    _pe_adx_val = sig.get("adx", 0) if sig else 0
                    if _pe_adx_val > _pe_adx_dt:
                        _ext_dist_dt = abs(tp - entry_price) * 0.5  # 50%延伸 (CSv2の2x より控えめ)
                        if direction == "BUY":
                            tp = round(tp + _ext_dist_dt, _pip_decimals)
                        else:
                            tp = round(tp - _ext_dist_dt, _pip_decimals)
                        self._profit_extended.add(trade_id)
                        _pe_trail_dt = _pe_atr_dt * 0.5  # 標準トレイリング幅
                        if direction == "BUY":
                            new_sl = round(price - _pe_trail_dt, _pip_decimals)
                            if new_sl > sl:
                                sl = new_sl
                        else:
                            new_sl = round(price + _pe_trail_dt, _pip_decimals)
                            if new_sl < sl:
                                sl = new_sl
                        if self._oanda.modify_sl_sync(trade_id, sl, instrument=_inst):
                            self._live_sl_sent[trade_id] = sl  # 2026-10-21 (PR #346 Codex P1): persist 前に写す
                            self._db.update_sl_tp(trade_id, sl, tp)
                            self._add_log(
                                f"🚀 DT Profit Extender: {trade_id} ({_entry_type_pe}) "
                                f"TP+50% (ADX={_pe_adx_val:.1f}>{_pe_adx_dt}) → "
                                f"新TP={tp:.{_pip_decimals}f}"
                            )
                            _should_extend_tp = True

            if _entry_type_pe == "confluence_scalp" and (_tp_hit_buy or _tp_hit_sell):
                _mss = self._mss_tracker.get(trade_id)
                _pe_adx_cs = self._PE_ADX_THRESHOLD.get(_inst, 30)
                if _mss and _mss.get("msb") and _mss.get("adx", 0) > _pe_adx_cs:
                    if trade_id not in self._profit_extended:
                        # ── TP延伸: 現在TPの2倍距離に拡大 ──
                        _ext_dist = abs(tp - entry_price)
                        if direction == "BUY":
                            tp = round(tp + _ext_dist, _pip_decimals)
                        else:
                            tp = round(tp - _ext_dist, _pip_decimals)
                        self._profit_extended.add(trade_id)
                        # ── 強化トレイリング: ATR*0.4幅 (通常0.5より狭く利益ロック) ──
                        _pe_atr = self._entry_atr.get(trade_id, 0.07 if "JPY" in _inst or "XAU" in _inst else 0.00070)
                        _pe_trail = _pe_atr * 0.4
                        if direction == "BUY":
                            new_sl = round(price - _pe_trail, _pip_decimals)
                            if new_sl > sl:
                                sl = new_sl
                        else:
                            new_sl = round(price + _pe_trail, _pip_decimals)
                            if new_sl < sl:
                                sl = new_sl
                        # SL/TP変更をDBに反映 (OANDA成功時のみ)
                        if self._oanda.modify_sl_sync(trade_id, sl, instrument=_inst):
                            self._live_sl_sent[trade_id] = sl  # 2026-10-21 (PR #346 Codex P1): persist 前に写す
                            self._db.update_sl_tp(trade_id, sl, tp)
                            self._add_log(
                                f"🚀 Profit Extender: {trade_id} TP延伸 "
                                f"(MSB+ADX={_mss.get('adx', 0):.1f}>{_pe_adx_cs}) → "
                                f"新TP={tp:.{_pip_decimals}f} Trail={_pe_trail*(100 if 'JPY' in _inst or 'XAU' in _inst else 10000):.1f}pip"
                            )
                            _should_extend_tp = True
                elif trade_id in self._profit_extended:
                    # 既にTP延伸済み → トレイリング継続 (Tier2と同じだが狭い)
                    _pe_atr = self._entry_atr.get(trade_id, 0.07 if "JPY" in _inst or "XAU" in _inst else 0.00070)
                    _pe_trail = _pe_atr * 0.4
                    if direction == "BUY":
                        new_sl = round(price - _pe_trail, _pip_decimals)
                        if new_sl > sl:
                            if self._oanda.modify_sl_sync(trade_id, new_sl, instrument=_inst):
                                sl = new_sl
                                # 2026-10-21 (rule:R3): 同形状の兄弟 — 成功後に persist
                                self._live_sl_sent[trade_id] = sl
                                try:
                                    self._db.update_sl_tp(trade_id, sl, tp)
                                except Exception:
                                    pass
                    else:
                        new_sl = round(price + _pe_trail, _pip_decimals)
                        if new_sl < sl:
                            if self._oanda.modify_sl_sync(trade_id, new_sl, instrument=_inst):
                                sl = new_sl
                                self._live_sl_sent[trade_id] = sl
                                try:
                                    self._db.update_sl_tp(trade_id, sl, tp)
                                except Exception:
                                    pass

            # ── Climax Exit (Confluence Scalp v2) ──
            # TP延伸中にクライマックス検出 → 即利確
            if _entry_type_pe == "confluence_scalp" and trade_id in self._profit_extended:
                # 簡易クライマックス検出: 大ウィック判定 (price-based)
                # _sltp_loopにはDFがないため、MFE/current priceの乖離で代替
                _mss_c = self._mss_tracker.get(trade_id)
                if _mss_c and _mss_c.get("climax"):
                    close_reason = "CLIMAX_EXIT"
                    self._add_log(
                        f"🎯 Climax Exit: {trade_id} トレンド疲弊検出 → 利確"
                    )

            _is_price_shock_rev = trade.get("entry_type", "") in PRICE_SHOCK_REV_TIER1_TYPES
            if not close_reason and not _should_extend_tp:
                # weekend_gap_fade: TP なし (pre-reg §2.3) — TP-hit 判定を両方向で
                # スキップ (price_shock 前例は LONG-only のため BUY 側のみだった)。
                # SL 発火は disaster SL — estimand 逸脱イベントとして個別 flag
                # できるよう close_reason="disaster_sl" (G3 ③ 審査対象)。
                if direction == "BUY":
                    if price <= sl:
                        close_reason = ("sl_2atr" if _is_price_shock_rev
                                        else ("disaster_sl" if _is_weekend_gap else "SL_HIT"))
                    elif not _is_price_shock_rev and not _is_weekend_gap and price >= tp:
                        close_reason = "TP_HIT"
                else:
                    if price >= sl:
                        close_reason = "disaster_sl" if _is_weekend_gap else "SL_HIT"
                    elif not _is_weekend_gap and price <= tp:
                        close_reason = "TP_HIT"

            # ── 週末前クローズ（金曜21:45 UTC以降に全ポジ強制クローズ）──
            if not close_reason and _is_pre_weekend:
                close_reason = "WEEKEND_CLOSE"

            # ── 最大保持時間チェック（SL/TPに到達していなくても強制クローズ）──
            if not close_reason:
                try:
                    entry_time = datetime.fromisoformat(trade.get("entry_time", ""))
                    if entry_time.tzinfo is None:
                        entry_time = entry_time.replace(tzinfo=timezone.utc)
                    hold_sec = (datetime.now(timezone.utc) - entry_time).total_seconds()
                    _mode = mode or {"1m": "scalp", "15m": "daytrade", "4h": "swing"}.get(tf, "")
                    max_hold = MAX_HOLD_SEC.get(_mode, MAX_HOLD_SEC.get(_get_base_mode(_mode), 259200))
                    # v2.1: per-entry_type override (VWAP MR: 4h hold BT validated)
                    _et_hold = trade.get("entry_type", "")
                    if _et_hold in _ENTRY_TYPE_MAX_HOLD:
                        if (_et_hold in PRICE_SHOCK_REV_TIER1_TYPES
                                or _et_hold == WEEKEND_GAP_FADE_ENTRY_TYPE):
                            # exact override (weekend_gap: 4h 凍結 — mode default
                            # 8h との max() 合成は estimand 破壊のため禁止)
                            max_hold = _ENTRY_TYPE_MAX_HOLD[_et_hold]
                        else:
                            max_hold = max(max_hold, _ENTRY_TYPE_MAX_HOLD[_et_hold])
                    if hold_sec > max_hold:
                        close_reason = ("horizon"
                                        if (_et_hold in PRICE_SHOCK_REV_TIER1_TYPES
                                            or _et_hold == WEEKEND_GAP_FADE_ENTRY_TYPE)
                                        else "MAX_HOLD_TIME")
                except Exception:
                    pass

            # ── SL狩り対策C1: 時間ベース撤退 ──
            # 保持時間50%経過で含み損 → SL到達前に早期損切り（損失額を削減）
            # 2026-06-12 Codex review Important#3: sweep_reversion_eurgbp_late は C1 免除。
            # research は 48-bar close-to-close 計測 (6-12h で回復する loser が WR59.7% に
            # 寄与している)。半分時点の損切りは測定済み分布を破壊する。
            # 2026-06-12 hull_donchian_fade も C1 免除: basis 回帰前の含み損 loser が WR78% に
            # 寄与 (MFE/MAE 構造)。半分時点損切りは holdout 分布を破壊 (ATR2 stop と同型)。
            # 2026-07-24 weekend_gap_fade も C1 免除 (pre-reg §2.3: 「C1 半分時点
            # 損切りなし」凍結 — 4h exit-free horizon が検証済み estimand)。
            # NOTE: 既存タプルは test_hull_donchian_fade の source pin 対象のため
            # 別条件 (_is_weekend_gap) で除外する。
            if not close_reason and not _is_weekend_gap \
                    and trade.get("entry_type", "") not in PRICE_SHOCK_REV_TIER1_TYPES \
                    and trade.get("entry_type", "") not in (
                        "sweep_reversion_eurgbp_late", "hull_donchian_fade"):
                try:
                    entry_time_c1 = datetime.fromisoformat(trade.get("entry_time", ""))
                    if entry_time_c1.tzinfo is None:
                        entry_time_c1 = entry_time_c1.replace(tzinfo=timezone.utc)
                    _hold_c1 = (datetime.now(timezone.utc) - entry_time_c1).total_seconds()
                    _mode_c1 = mode or {"1m": "scalp", "15m": "daytrade", "4h": "swing"}.get(tf, "")
                    _max_c1 = MAX_HOLD_SEC.get(_mode_c1, MAX_HOLD_SEC.get(_get_base_mode(_mode_c1), 1800))
                    # v2.1: per-entry_type override for C1 consistency
                    _et_c1 = trade.get("entry_type", "")
                    if _et_c1 in _ENTRY_TYPE_MAX_HOLD:
                        if _et_c1 in PRICE_SHOCK_REV_TIER1_TYPES:
                            _max_c1 = _ENTRY_TYPE_MAX_HOLD[_et_c1]
                        else:
                            _max_c1 = max(_max_c1, _ENTRY_TYPE_MAX_HOLD[_et_c1])
                    _half_hold = _max_c1 * 0.5
                    if _hold_c1 > _half_hold:
                        _in_loss = (direction == "BUY" and price < entry_price) or \
                                   (direction == "SELL" and price > entry_price)
                        if _in_loss:
                            close_reason = "TIME_DECAY_EXIT"
                except Exception:
                    pass

            if close_reason:
                # モード判定
                if not mode:
                    mode = {"1m": "scalp", "15m": "daytrade", "4h": "swing"}.get(tf, "")
                cfg = MODE_CONFIG.get(mode, {})

                # ── P0監視: 決済時スプレッド記録 ──
                _spread_exit = 0.0
                _is_jpy_or_xau_exit = "JPY" in _inst or "XAU" in _inst
                _pip_m_exit = 100 if _is_jpy_or_xau_exit else 10000
                if _ba_rt:
                    _spread_exit = round((_ba_rt["ask"] - _ba_rt["bid"]) * _pip_m_exit, 2)

                # ── MAFE計算: 保持中のmax/min → MAE/MFE (pips) ──
                # 2026-05-01 audit P0-5: pop+cleanup must be atomic
                _mafe_adverse = 0.0
                _mafe_favorable = 0.0
                with self._tracker_lock:
                    _mt = self._mafe_tracker.pop(trade_id, None)
                    self._entry_atr.pop(trade_id, None)
                    self._entry_adx.pop(trade_id, None)
                self._pyramided_trades.discard(trade_id)
                self._dd_phase_at_entry.pop(trade_id, None)
                # MFE BE-lock telemetry cleanup
                if hasattr(self, "_be_lock_fired"):
                    self._be_lock_fired.pop(trade_id, None)
                if _mt:
                    if direction == "BUY":
                        _mafe_adverse = round((entry_price - _mt["min_low"]) * _pip_m_exit, 1)
                        _mafe_favorable = round((_mt["max_high"] - entry_price) * _pip_m_exit, 1)
                    else:
                        _mafe_adverse = round((_mt["max_high"] - entry_price) * _pip_m_exit, 1)
                        _mafe_favorable = round((entry_price - _mt["min_low"]) * _pip_m_exit, 1)
                    # MAE/MFE は常に正値
                    _mafe_adverse = max(_mafe_adverse, 0.0)
                    _mafe_favorable = max(_mafe_favorable, 0.0)

                result = self._db.close_trade(trade_id, price, close_reason,
                                              spread_at_exit=_spread_exit,
                                              mafe_adverse_pips=_mafe_adverse,
                                              mafe_favorable_pips=_mafe_favorable)
                # 2026-10-21 (PR #346 Codex P1): broker 確認済み SL の写しは DB close が
                # **返ってから** 捨てる。close_trade が例外で失敗すると行は OPEN のまま
                # 残り (per-trade except)、先に pop していると次 tick の baseline が
                # ON_FILL SL に戻って再送 / 緩めが起きる (= この写しが防ぐ故障そのもの)。
                # 戻り値が error dict でも行はもう OPEN ではないので捨ててよい。
                self._live_sl_sent.pop(trade_id, None)
                if "error" in result:
                    continue  # 別スレッドで既にクローズ済み → スキップ

                # ── ExposureManager: ポジション除去 (ゴースト防止) ──
                self._exposure_mgr.remove_position(trade_id)

                # ── 決済分析生成・保存 ──
                try:
                    _ca = self._generate_close_analysis(
                        trade, close_reason,
                        result.get("pnl_pips", 0), result.get("outcome", ""))
                    self._db.update_close_analysis(trade_id, _ca)
                except Exception:
                    pass

                # ── OANDA連携: ポジションクローズ ──
                self._oanda.close_trade(trade_id, reason=close_reason)

                pnl = result.get("pnl_pips", 0)
                outcome = result.get("outcome", "?")
                icon = "✅" if outcome == "WIN" else "❌"

                # ── Friction Ratio: 摩擦純度 (P2監視タグ) ──
                _spread_at_entry = trade.get("spread_at_entry", 0)
                _slippage_entry = abs(trade.get("slippage_pips", 0))
                _total_friction = _spread_at_entry + _spread_exit + _slippage_entry
                _fr_str = ""
                if abs(pnl) > 0.01:
                    _friction_ratio = _total_friction / abs(pnl)
                    _fr_str = f" FR={_friction_ratio:.0%}"
                    if _friction_ratio > 1.0:
                        _fr_str += "⚠️"  # 摩擦がPnL超過

                # ── Equity Curve Protector: 段階的DDロット縮小 v7.0 ──
                # 2026-11-04 (rule:R3, registry dd-ledger-nonbooking-consumer-audit):
                # 台帳 writer は _book_equity_close に一本化 — broker 側決済
                # (_sync_oanda_closures / OANDA_SL_TP) と同じ経路で計上する。
                self._book_equity_close(trade, pnl)

                self._add_log(
                    f"{cfg.get('icon','')} 📤 OUT [{cfg.get('label','?')}]: {icon} {outcome} | "
                    f"{direction} @ {trade['entry_price']:.3f} → {price:.3f} | "
                    f"PnL: {pnl:+.1f} pips | "
                    f"Reason: {close_reason} | spread={_spread_exit:.1f}p{_fr_str} | ID: {trade_id}"
                )

                # ── クールダウン記録（SL後の即再エントリー防止、WINは除外）──
                # 2026-04-30 (rule:R3): key を (mode, instrument, direction, is_shadow)
                # に拡張。pair/方向/shadow が独立カウントされ、他ペアや反対方向の
                # entry を巻き添えに止めない。
                if outcome != "WIN":
                    _ck = self._cooldown_key(mode, _inst, direction,
                                             bool(trade.get("is_shadow", False)))
                    self._last_exit[_ck] = {
                        "price": trade["entry_price"],
                        "exit_price": price,
                        "time": datetime.now(timezone.utc),
                        "direction": direction,
                        "reason": close_reason,
                        "outcome": outcome,
                    }
                    # ── 全方向連敗ウィンドウに記録 ──
                    with self._lock:
                        self._total_losses_window.append(
                            (datetime.now(timezone.utc), mode, pnl))
                        # 古い記録を削除（最大4時間保持）
                        _cutoff = datetime.now(timezone.utc) - timedelta(hours=4)
                        self._total_losses_window = [
                            t for t in self._total_losses_window if t[0] > _cutoff]

                # ── SL狩り対策: SL_HIT履歴記録（カスケード防御 + Fast-SL検出用）──
                # 2026-08-07 (rule:R3): `outcome != "WIN"` を追加。close_reason
                # "SL_HIT" は「現在の SL に価格が触れた」の意味しかなく、BE-lock /
                # トレーリング / Profit Extender が SL を entry より利益側へ動かした
                # 後の**利確 exit** も同じラベルになる。本番実測 (N=3308, 2026-08-07):
                # SL_HIT の 54.2% が outcome=WIN (SL が利益側 1894 本のうち 97.6% が
                # 正 PnL、中央値 +2.00p / MFE 中央値 5.70p)。ガード無しでは
                #   - cascade_cd (L5427): 勝ちトレール決済が同ペア全戦略を 45-600s ブロック
                #   - Fast-SL 適応防御 (L6178): 勝ち決済が次エントリーの SL を ATR×0.3 拡大
                # となり、原則1「攻める」/原則4 に反する。直前の cooldown 記録ブロック
                # (L3421 `if outcome != "WIN"`) は同じ「SL 後の再エントリー防止」目的で
                # 既に WIN を除外済み — 同一意図の 2 ブロックで扱いが非対称だったのが本バグ。
                # 根拠: wiki/analyses/sl-hit-label-collision-2026-08-07.md
                if close_reason == "SL_HIT" and outcome != "WIN":
                    _hold_s = 9999
                    try:
                        _et = datetime.fromisoformat(trade.get("entry_time", ""))
                        if _et.tzinfo is None:
                            _et = _et.replace(tzinfo=timezone.utc)
                        _hold_s = (datetime.now(timezone.utc) - _et).total_seconds()
                    except Exception:
                        pass
                    self._sl_hit_history.append((
                        datetime.now(timezone.utc), _inst,
                        trade.get("entry_type", ""), _hold_s))
                    # 古い記録を削除（最大2時間保持）
                    _sl_cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
                    self._sl_hit_history = [
                        h for h in self._sl_hit_history if h[0] > _sl_cutoff]

                # ── 連敗カウンター更新 ──
                if mode not in self._consec_losses:
                    self._consec_losses[mode] = {}
                if outcome == "WIN":
                    # 勝ち → 同方向のカウンターリセット
                    self._consec_losses[mode][direction] = 0
                else:
                    # 負け → 同方向のカウンターを+1
                    self._consec_losses[mode][direction] = \
                        self._consec_losses[mode].get(direction, 0) + 1

                self._trade_count_since_learn += 1
                if self._trade_count_since_learn >= self._params["learn_every_n"]:
                    self._trigger_learning(current_mode=mode)

          except Exception as _per_trade_err:
            # 1トレードの例外で他トレードのSL/TP/MAX_HOLDチェックを止めない
            _tid = trade.get("trade_id", "?") if isinstance(trade, dict) else "?"
            print(f"[SLTP-Checker] Trade {_tid} error: {_per_trade_err}", flush=True)
            continue

    # ── Main Loop (全モード統合・シングルスレッド) ──────────────────────────

    def _main_loop(self):
        """全モードを順次処理するメインループ（タイムアウト最適化版）。
        scalp=10s, daytrade=30s, 1h=60s の間隔で各モードをtick。
        (2026-04-06 perf: tick timeout 60s→30s, sleep 0.5→1s, 初回stagger)"""
        import sys
        self._main_loop_status = "starting"
        self._main_loop_error = None
        print("[DemoTrader] MainLoop started (serial, timeout=30s)", flush=True)
        sys.stdout.flush()
        _last_tick = {}
        _consecutive_errors = {}
        _restart_count = getattr(self, '_main_loop_restart_count', 0)
        self._main_loop_restart_count = _restart_count + 1

        self._main_loop_status = "running"
        self._main_loop_start_ts = time.time()
        _loop_iter = 0

        try:
            while True:
                if not self._started_modes:
                    time.sleep(2)
                    continue

                try:
                    now = time.time()
                    _loop_iter += 1
                    if _loop_iter <= 5 or _loop_iter % 30 == 0:
                        _modes_list = list(self._started_modes)
                        _running_modes = [m for m in _modes_list if self._runners.get(m, {}).get("running", False)]
                        _tc = getattr(self, '_tick_counts', {})
                        print(f"[MainLoop] iter={_loop_iter} pid={_os.getpid()} role={engine_process_role()} origin={getattr(self, '_engine_start_origin', ENGINE_START_ORIGIN_UNKNOWN)} started={_modes_list} "
                              f"running={_running_modes} ticks={_tc} restart#{_restart_count}", flush=True)
                    for mode in list(self._started_modes):
                        runner = self._runners.get(mode, {})
                        if not runner.get("running", False):
                            continue

                        cfg = MODE_CONFIG[mode]
                        interval = cfg["interval_sec"]
                        last = _last_tick.get(mode, 0)

                        # 初回tick分散: 起動直後は mode index × 3秒ずらし
                        if last == 0:
                            _idx = list(MODE_CONFIG.keys()).index(mode) if mode in MODE_CONFIG else 0
                            _stagger = _idx * 3
                            if now - self._main_loop_start_ts < _stagger:
                                continue

                        if now - last < interval:
                            continue

                        # ── このモードのtickを実行（30秒タイムアウト）──
                        try:
                            _tick_start = time.time()
                            _tick_result = [None]
                            _tick_thread = threading.Thread(
                                target=self._tick_with_catch, args=(mode, _tick_result), daemon=True)
                            _tick_thread.start()
                            _tick_thread.join(timeout=30)  # 60s→30sに短縮
                            if _tick_thread.is_alive():
                                print(f"[MainLoop/{mode}] TIMEOUT after 30s — skipping", flush=True)
                                _last_tick[mode] = time.time()
                                errs = _consecutive_errors.get(mode, 0) + 1
                                _consecutive_errors[mode] = errs
                                continue
                            if _tick_result[0] is not None:
                                raise _tick_result[0]
                            _tick_dur = time.time() - _tick_start
                            _consecutive_errors[mode] = 0
                            _last_tick[mode] = time.time()
                            _tick_count = self._record_tick(mode)
                            if _tick_count[mode] <= 3 or _tick_count[mode] % 10 == 0 or _tick_dur > 15:
                                print(f"[MainLoop/{mode}] tick #{_tick_count[mode]} ok ({_tick_dur:.1f}s) pid={_os.getpid()}", flush=True)
                        except Exception as e:
                            errs = _consecutive_errors.get(mode, 0) + 1
                            _consecutive_errors[mode] = errs
                            try:
                                self._add_log(f"❌ [{cfg['label']}] エラー({errs}): {e}")
                            except Exception:
                                pass
                            print(f"[MainLoop/{mode}] Error #{errs}: {e}", flush=True)
                            import traceback; traceback.print_exc()
                            _last_tick[mode] = time.time()
                            if errs >= 10:
                                print(f"[MainLoop/{mode}] Too many errors, backing off 60s", flush=True)
                                time.sleep(60)

                except Exception as e:
                    print(f"[MainLoop] Outer error: {e}", flush=True)
                    import traceback; traceback.print_exc()

                # GIL yield + 1s間隔でdue判定（API応答性確保）
                time.sleep(1.0)

        except BaseException as fatal:
            # SystemExit, KeyboardInterrupt等も含む全致命的エラーをキャッチ
            self._main_loop_status = "DEAD"
            self._main_loop_error = f"{type(fatal).__name__}: {fatal}"
            print(f"[MainLoop] FATAL: {type(fatal).__name__}: {fatal}", flush=True)
            import traceback; traceback.print_exc()
            try:
                self._add_log(f"💀 メインループ致命的エラー: {type(fatal).__name__}: {fatal}")
            except Exception:
                pass
            # watchdogが30秒以内に検出して再起動する (2026-04-05 audit fix M4)
            # NOTE: ここで _ensure_main_loop() を呼ぶと、自スレッドが
            #       まだ alive なため is_alive() チェックを通過し再起動が失敗する
            print("[MainLoop] Thread exiting — watchdog will restart", flush=True)

    def _check_drawdown(self) -> bool:
        """OANDA専用サーキットブレーカー: 日次 -30pip / DD -100pip。
        制限到達 → OANDA全モード自動停止（デモは常に継続 = 常にFalse返却）。
        OANDA非稼働時は何もしない（データ蓄積優先）。
        ユーザーがOAモードを再ON → リミット自動リセット。"""
        _DAILY_LIMIT = -30   # 日次損失リミット (pip)
        _DD_LIMIT = -100     # 最大DD リミット (pip, OANDA再開以降の累計)
        try:
            # ── OANDA再開検出 → リミットリセット ──
            _oa_active = self._oanda.active and bool(self._oanda._allowed_modes)
            if _oa_active and not self._oanda_was_active:
                self._oanda_resume_ts = datetime.now(timezone.utc)
                self._add_log(
                    f"🟢 OANDA再開: 日次({_DAILY_LIMIT}pip)/DD({_DD_LIMIT}pip)リミット適用開始")
                print(f"[CB] OANDA resumed — limits reset at "
                      f"{self._oanda_resume_ts.isoformat()}", flush=True)
            self._oanda_was_active = _oa_active

            if not _oa_active or not self._oanda_resume_ts:
                return False  # OANDA非稼働 → 制限なし、デモ継続

            # ── 再開以降のクローズ済みトレードの PnL を集計 ──
            closed = self._db.get_closed_trades(limit=200)
            resume_iso = self._oanda_resume_ts.isoformat()
            recent = [t for t in closed
                      if (t.get("exit_time") or "") >= resume_iso]

            # DD制限: 再開以降の累計 PnL
            pnl_since_resume = sum(t.get("pnl_pips", 0) for t in recent)
            if pnl_since_resume <= _DD_LIMIT:
                self._oanda_kill("DD制限到達", pnl_since_resume, _DD_LIMIT)
                return False  # デモ継続

            # 日次制限: 今日の再開以降 PnL
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            daily_pnl = sum(
                t.get("pnl_pips", 0) for t in recent
                if (t.get("exit_time") or "").startswith(today))
            if daily_pnl <= _DAILY_LIMIT:
                self._oanda_kill("日次損失制限到達", daily_pnl, _DAILY_LIMIT)
                return False  # デモ継続

            return False  # デモは常に継続
        except Exception:
            return False

    def _oanda_kill(self, reason: str, pnl: float, limit: float):
        """OANDA全モード自動停止（デモは継続）。
        ユーザーがダッシュボードからOAモードを再ONすればリセット＆再適用。"""
        modes_before = sorted(self._oanda._allowed_modes) if self._oanda._allowed_modes else []
        self._oanda._allowed_modes = set()
        self._oanda._save_allowed_modes()
        self._add_log(
            f"🔴 OANDA CB発動: {reason} ({pnl:+.1f}pip / limit {limit}pip) "
            f"— OANDA全モード停止 [{','.join(modes_before)}]、デモ継続")
        print(f"[CB] OANDA killed: {reason} ({pnl:+.1f}pip / {limit}pip) "
              f"modes={modes_before}", flush=True)
        # v6.5: 外部アラート (CB発動は最重要イベント)
        self._alert_mgr.alert_oanda_kill(
            f"{reason} ({pnl:+.1f}pip / limit {limit}pip) modes={modes_before}")

    def _tick_with_catch(self, mode: str, result: list):
        """_tickを実行して例外をresult[0]に格納。タイムアウト用ワーカー。"""
        try:
            self._tick(mode)
        except Exception as e:
            result[0] = e

    @staticmethod
    def _is_fx_market_closed() -> bool:
        """FX市場が閉場中か判定（金曜22:00 UTC 〜 日曜22:00 UTC）"""
        now = datetime.now(timezone.utc)
        wd = now.weekday()  # 0=Mon ... 6=Sun
        h = now.hour
        # 土曜 全日
        if wd == 5:
            return True
        # 日曜 22:00 UTCまで閉場
        if wd == 6 and h < 22:
            return True
        # 金曜 22:00以降閉場
        if wd == 4 and h >= 22:
            return True
        return False

    # ══════════════════════════════════════════════════════════════════════
    # weekend_gap_fade — scoped Sunday-open runner + system_kv latch +
    # G1/G2 R2 auto-stop (pre-reg LOCKED 2026-07-24)
    # ══════════════════════════════════════════════════════════════════════

    @staticmethod
    def _weekend_gap_latch_kv_key(instrument: str, weekend_key: str) -> str:
        """per-pair per-weekend latch key (pre-reg §2.5)."""
        return f"weekend_gap_fade:{instrument}:{weekend_key}"

    def _weekend_gap_latch_get(self, instrument: str, weekend_key: str) -> str:
        """Return latch value ('' if not latched). DB error = fail-closed
        (treat as latched — a double market order is worse than a missed one;
        the shadow denominator is protected by the weekly audit row)."""
        try:
            return self._db.get_system_kv(
                self._weekend_gap_latch_kv_key(instrument, weekend_key), "")
        except Exception as e:
            print(f"[WEEKEND_GAP] latch read failed ({instrument}): {e}", flush=True)
            return "LATCH_READ_ERROR"

    def _weekend_gap_latch_set(self, instrument: str, weekend_key: str,
                               state: str, trade_id: str = "",
                               spread_pips: float = 0.0) -> None:
        """Persist the latch BEFORE any OANDA send (pre-reg §2.5).

        state: 'EXECUTED' | 'SKIPPED_SPREAD' | 'ABANDONED_HALT' |
        'ABANDONED_DRIFT' (後者 2 つは執行契約(B) AMENDMENT 2026-09-10
        §4.2/§4.3 の live 執行放棄 — shadow row は記録済み = 分母保存)。
        Deploy-restart safe (system_kv)."""
        try:
            self._db.set_system_kv(
                self._weekend_gap_latch_kv_key(instrument, weekend_key),
                json.dumps({
                    "state": state,
                    "trade_id": trade_id,
                    "spread_pips": round(float(spread_pips or 0.0), 2),
                    "ts": datetime.now(timezone.utc).isoformat(),
                }),
            )
        except Exception as e:
            # 書けない場合は per-pair 1 position 制限が二重防御 (pre-reg §2.5)
            print(f"[WEEKEND_GAP] latch write failed ({instrument}): {e}", flush=True)

    def _weekend_gap_live_stopped(self) -> bool:
        """True when the permanent R2 stop flag is set (G1/G2, pre-reg §5).

        Once set the flag is NEVER auto-cleared and nothing in code re-arms
        live sends (lesson: watchdog DECREMENT re-arm bug / KV disable is not
        a pin — the *stop* is the fail-safe direction here, and un-stopping
        requires a manual R1 decision + KV removal outside this code path).
        DB error = fail-closed (treat as stopped)."""
        try:
            return bool(self._db.get_system_kv(WEEKEND_GAP_LIVE_STOP_KV_KEY, ""))
        except Exception as e:
            print(f"[WEEKEND_GAP] stop-flag read failed: {e}", flush=True)
            return True

    def _weekend_gap_set_live_stop(self, reason: str) -> None:
        """Set the permanent live-stop flag (idempotent — never overwrites,
        never clears; no re-arm path exists in code)."""
        try:
            if self._db.get_system_kv(WEEKEND_GAP_LIVE_STOP_KV_KEY, ""):
                return  # already stopped — keep the original evidence
            self._db.set_system_kv(
                WEEKEND_GAP_LIVE_STOP_KV_KEY,
                json.dumps({
                    "reason": reason,
                    "stopped_at": datetime.now(timezone.utc).isoformat(),
                }),
            )
        except Exception as e:
            print(f"[WEEKEND_GAP] stop-flag write failed: {e}", flush=True)
        print(f"[ALERT][WEEKEND_GAP] R2 auto-stop fired: {reason} — live sends "
              f"halted permanently (kv {WEEKEND_GAP_LIVE_STOP_KV_KEY}); shadow "
              f"accumulation continues", flush=True)
        try:
            self._add_log(
                f"🔴 [WEEKEND_GAP] R2 auto-stop: {reason} → live 恒久停止 "
                f"(shadow 継続, 解除は R1 のみ)"
            )
        except Exception:
            print("[WEEKEND_GAP] add_log failed during stop alert", flush=True)
        try:
            self._alert_mgr.alert_custom(
                "WEEKEND_GAP R2 live stop",
                f"{reason} — weekend_gap_fade live sends permanently halted "
                f"(pre-reg §5 G1/G2). Shadow continues.",
            )
        except Exception as e:
            print(f"[WEEKEND_GAP] alert_custom failed: {e}", flush=True)

    def _weekend_gap_live_rows(self) -> list:
        """CLOSED clean-live weekend_gap_fade rows (oanda fill 確認済みのみ =
        oanda_trade_id != '' AND is_shadow=0), oldest → newest."""
        try:
            with self._db._safe_conn() as conn:
                rows = conn.execute(
                    "SELECT slippage_pips, pnl_pips FROM demo_trades "
                    "WHERE entry_type = ? AND is_shadow = 0 "
                    "AND oanda_trade_id IS NOT NULL AND oanda_trade_id != '' "
                    "AND status = 'CLOSED' "
                    "ORDER BY exit_time ASC",
                    (WEEKEND_GAP_FADE_ENTRY_TYPE,),
                ).fetchall()
            return [{"slippage_pips": float(r[0] or 0.0),
                     "pnl_pips": float(r[1] or 0.0)} for r in rows]
        except Exception as e:
            print(f"[WEEKEND_GAP] live-row query failed: {e}", flush=True)
            return []

    @staticmethod
    def _weekend_gap_r2_gate_verdict(live_rows: list) -> tuple:
        """Pure G1/G2 verdict (pre-reg §5) — unit-testable, no I/O.

        G1: live N>=6, rolling (last 6) mean slippage > +2.0p → stop.
        G2: live N>=12, cumulative net pips < -60p → stop.
        Returns (stop: bool, reason: str)."""
        n = len(live_rows)
        if n >= WEEKEND_GAP_G1_MIN_N:
            recent = live_rows[-WEEKEND_GAP_G1_MIN_N:]
            mean_slip = sum(r["slippage_pips"] for r in recent) / len(recent)
            if mean_slip > WEEKEND_GAP_G1_SLIPPAGE_PIPS:
                return True, (f"G1_slippage(rolling_mean={mean_slip:+.2f}p>"
                              f"+{WEEKEND_GAP_G1_SLIPPAGE_PIPS:.1f}p,liveN={n})")
        if n >= WEEKEND_GAP_G2_MIN_N:
            cum = sum(r["pnl_pips"] for r in live_rows)
            if cum < WEEKEND_GAP_G2_CUM_NET_PIPS:
                return True, (f"G2_first_look(cum_net={cum:+.1f}p<"
                              f"{WEEKEND_GAP_G2_CUM_NET_PIPS:.0f}p,liveN={n})")
        return False, ""

    def _weekend_gap_check_r2_gates(self) -> bool:
        """Evaluate G1/G2 from clean-live history; set the permanent stop flag
        on breach. Returns True when live sends must be halted. Once the flag
        exists this returns True without re-evaluating (no re-arm)."""
        if self._weekend_gap_live_stopped():
            return True
        stop, reason = self._weekend_gap_r2_gate_verdict(self._weekend_gap_live_rows())
        if stop:
            self._weekend_gap_set_live_stop(reason)
        return stop

    def _weekend_gap_tick(self, mode: str, cfg: dict) -> None:
        """Scoped Sunday-open evaluation for weekend_gap_fade (one pair/mode).

        Runs on every tick but exits in O(1) outside the Sunday >=21:00 UTC
        window or when the per-weekend latch is already set. On signal it
        feeds the NORMAL _tick_entry guard chain (shared is_shadow/is_promoted
        checks, daily-loss gate, watchdog etc.) — no separate send path."""
        from strategies.daytrade.weekend_gap_fade import (
            WEEKEND_GAP_DRIFT_ABANDON_PIPS,
            WEEKEND_GAP_FADE_PAIRS,
            WEEKEND_GAP_LATCH_ABANDONED_DRIFT,
            WEEKEND_GAP_LATCH_ABANDONED_HALT,
            build_weekend_gap_sig,
            detect_weekend_gap_signal,
            weekend_gap_entry_send_decision,
            weekend_key_for,
        )
        now = datetime.now(timezone.utc)
        weekend_key = weekend_key_for(now)
        if weekend_key is None:
            return
        instrument = cfg.get("instrument", "")
        if instrument not in WEEKEND_GAP_FADE_PAIRS:
            return
        # cheap pre-checks before any data fetch
        if self._weekend_gap_latch_get(instrument, weekend_key):
            return
        symbol = cfg.get("symbol", "")
        from app import add_indicators, fetch_ohlcv
        df = fetch_ohlcv(symbol, period=cfg.get("period", "5d"),
                         interval=cfg.get("tf", "15m"))
        if df is None or len(df) < 10:
            return
        try:
            df = add_indicators(df)
        except Exception as e:
            print(f"[WEEKEND_GAP] add_indicators failed ({instrument}): {e}",
                  flush=True)
        _wg_diag: dict = {}
        det = detect_weekend_gap_signal(df, instrument, now, diag=_wg_diag)
        if det is None:
            # 2026-07-28 rule:R3 観測性: no-qualify でも週末ごと 1 行 gap 値を
            # ログ (07-26 EUR_USD +19.9p near-miss が無音だった欠陥の修正)。
            # 診断ログのみ — 行挿入なし = 分母保存 (シグナル定義は不変)。
            if _wg_diag.get("gap_pips") is not None:
                if not hasattr(self, "_wg_noqualify_logged"):
                    self._wg_noqualify_logged = set()
                _nq_key = (instrument, weekend_key)
                if _nq_key not in self._wg_noqualify_logged:
                    self._wg_noqualify_logged.add(_nq_key)
                    print(
                        f"[WEEKEND_GAP] {instrument} "
                        f"gap={_wg_diag['gap_pips']:+.1f}p < "
                        f"{_wg_diag['qualify_pips']:.1f}p no-qualify "
                        f"(weekend={weekend_key})",
                        flush=True,
                    )
            return
        _mid = float(df["Close"].iloc[-1])
        try:
            _atr = float(df["atr"].iloc[-1])
            if not _atr or _atr != _atr:
                raise ValueError("atr nan")
        except Exception:
            _atr = 0.07 if "JPY" in instrument else 0.00070

        # ══ 執行契約 (B) 前置条件 — pre-reg §2.2 AMENDMENT (user 承認 2026-09-10, rule:R1) ══
        # 決裁: wiki/decisions/weekend-gap-execution-contract-r1-packet-2026-09-10 §4。
        # エンジン発火 (21:01 UTC) は OANDA 実開場 (21:04-21:05、48/48 実測)
        # より常に早く、旧契約 (即時 FOK 1 回) は MARKET_HALTED cancel が
        # 決定論的 = live fill 0% (イベント ②③ tx 実測)。live 送信は
        # 「instrument tradeable (quote age <10s) 確認後の最初の評価 tick」
        # まで保留する。HOLD 中は latch を立てない — 検出は entry 窓 (4 bars)
        # ガードの下で次 tick も継続、poll はエンジン tick 周期 (≤60s, §4.1)。
        # 打ち切り: 初バー ts +15 分超で halt 継続 → ABANDONED_HALT (§4.2)。
        # 放棄境界: fade 方向 adverse drift > +8.0p → ABANDONED_DRIFT (§4.3)。
        # cap 10.0p 判定 (§4.6) は本前置条件の下流 = 実開場後の実 quote で
        # 行われる (halt 中 indicative quote による cap 判定は構造的に消滅)。
        # G1/G2/G3・qualify 閾値・cap・1000u・4h exit は一切不変更。
        _ps = {}
        try:
            from modules.data import fetch_oanda_pricing_state
            _ps = fetch_oanda_pricing_state(instrument) or {}
        except Exception as _ps_err:
            print(f"[WEEKEND_GAP] pricing state fetch failed ({instrument}): "
                  f"{_ps_err}", flush=True)
        _send_mid = float(_ps.get("mid") or 0.0) or _mid
        _wg_decision, _wg_drift_p = weekend_gap_entry_send_decision(
            direction=det["direction"], instrument=instrument, now_utc=now,
            first_bar_ts=det["first_bar_ts"],
            tradeable=(_ps.get("tradeable") if _ps else None),
            quote_age_sec=(_ps.get("quote_age_sec") if _ps else None),
            sunday_open=det["sunday_open"], current_mid=_send_mid,
        )
        # §4.6 観測強化: 評価ごとに halt/tradeable 状態・quote age・drift を
        # ログ (weekend 窓内のみ = 低コスト)。
        _wg_exec_obs = (
            f"decision={_wg_decision} "
            f"tradeable={_ps.get('tradeable') if _ps else None} "
            f"quote_age={_ps.get('quote_age_sec') if _ps else None}s "
            f"drift={_wg_drift_p:+.2f}p (abandon>+{WEEKEND_GAP_DRIFT_ABANDON_PIPS:.1f}p) "
            f"send_mid={_send_mid} sunday_open={det['sunday_open']}")
        print(f"[WEEKEND_GAP][EXEC_B] {instrument} {_wg_exec_obs} "
              f"first_bar={det['first_bar_ts']} weekend={weekend_key}",
              flush=True)
        if _wg_decision == "HOLD":
            return  # latch なし — 次の評価 tick で再判定 (§4.1)

        sig = build_weekend_gap_sig(det, instrument, _mid, _atr)
        sig["_wg_exec_contract"] = {
            "decision": _wg_decision,
            "tradeable": (_ps.get("tradeable") if _ps else None),
            "quote_age_sec": (_ps.get("quote_age_sec") if _ps else None),
            "drift_pips": round(_wg_drift_p, 2),
            "send_mid": _send_mid,
            "sunday_open": det["sunday_open"],
        }
        # §4.6: demo row への永続化は reasons 経由 (スキーマ変更なし)
        sig["reasons"].append(
            f"[WG_EXEC_B] {_wg_exec_obs} (AMENDMENT 2026-09-10)")
        if _wg_decision in (WEEKEND_GAP_LATCH_ABANDONED_HALT,
                            WEEKEND_GAP_LATCH_ABANDONED_DRIFT):
            # §4.2/§4.3: live 執行の放棄 — shadow row は従来どおり記録
            # (分母保存)。_tick_entry 側で shadow 固定 + latch=放棄状態を永続化。
            sig["_wg_exec_abandon"] = _wg_decision
        else:
            # 実開場確認済み (SEND) — この marker が無い sig の live 送信は
            # _tick_entry 側 backstop が拒否する (冗長エンジン経路を含む)。
            sig["_wg_exec_send_ok"] = True
        print(f"[WEEKEND_GAP] {instrument} qualifying event: "
              f"gap={det['gap_pips']:+.1f}p (>= {det['qualify_pips']:.1f}p) "
              f"→ {det['direction']} fade, first_bar={det['first_bar_ts']}, "
              f"weekend={weekend_key} → _tick_entry", flush=True)
        self._tick_entry(mode, cfg, sig, cfg.get("tf", "15m"), instrument)

    def _tick(self, mode: str):
        """One cycle for a specific mode — シグナル計算 + 新規エントリー判定のみ。
        SL/TPチェックは _sltp_loop が2秒間隔で独立実行。"""
        cfg = MODE_CONFIG[mode]

        # ── weekend_gap_fade scoped Sunday runner (pre-reg LOCK 2026-07-24) ──
        # _is_fx_market_closed() は日曜 22:00 UTC まで True だが、OANDA の週明けは
        # 夏時間 21:00 UTC open。pre-reg estimand は「日曜 open 初バー確定後の最初の
        # 評価 tick (21:05±2 / 冬 22:05±2)」を要求するため、market-closed gate より
        # 前に本 entry_type 専用の評価だけを走らせる。発注経路は通常の _tick_entry
        # (共有 guard chain) — 別送信経路は作らない。他戦略の評価は一切走らない。
        try:
            from strategies.daytrade.weekend_gap_fade import (
                WEEKEND_GAP_FADE_PAIRS as _WG_PAIRS,
            )
            if (cfg.get("instrument") in _WG_PAIRS
                    and _get_base_mode(mode) == "daytrade"):
                self._weekend_gap_tick(mode, cfg)
        except Exception as _wg_err:
            # 2026-07-28 rule:R3 観測性: メッセージのみでは診断コスト大 —
            # full traceback を出力 (UnboundLocalError 3.5ヶ月潜伏の教訓)。
            import traceback as _wg_tb
            print(
                f"[WEEKEND_GAP] tick error ({mode}): {_wg_err}\n"
                f"{_wg_tb.format_exc()}",
                flush=True,
            )
        if cfg.get("weekend_gap_only"):
            # daytrade_audusd: weekend_gap_fade 専用スロット — 通常エンジン経路は
            # 走らせない (他戦略を AUD_USD 15m に波及させない)
            return

        # FX市場閉場中はスキップ（週末ギャップ回避）
        if self._is_fx_market_closed():
            return

        # ── 時間帯フィルター (EUR/JPY等の限定稼働) ──
        # NOTE: datetime/timezone はモジュールレベルで import 済み (L12)
        # v7.0: Shadow Tracking — 時間帯外でもシグナル計算を実行しデータ収集
        _active_hours = cfg.get("active_hours_utc")
        _outside_active_hours = False
        if _active_hours is not None:
            _now_utc = datetime.now(timezone.utc)
            if not (_active_hours[0] <= _now_utc.hour <= _active_hours[1]):
                _outside_active_hours = True  # 下流でshadow判定に使用

        # Import here to avoid circular imports
        from app import fetch_ohlcv, add_indicators, find_sr_levels, find_sr_levels_weighted

        _base_mode_fn = _get_base_mode(mode)
        if _base_mode_fn == "daytrade":
            from app import compute_daytrade_signal as compute_fn
        elif _base_mode_fn == "swing":
            from app import compute_swing_signal as compute_fn
        elif _base_mode_fn == "daytrade_1h":
            from app import compute_hourly_signal as compute_fn
        elif _base_mode_fn == "rnb":
            from app import compute_rnb_signal as compute_fn
        else:
            from app import compute_scalp_signal as compute_fn

        tf = cfg["tf"]
        period = cfg["period"]
        symbol = cfg.get("symbol", "USDJPY=X")
        instrument = cfg.get("instrument", "USD_JPY")
        # (2026-04-05 perf) 毎tick printを抑制 → 10tick毎 or 遅延時のみ出力
        _tc = getattr(self, '_tick_counts', {}).get(mode, 0)
        _verbose = (_tc <= 3 or _tc % 50 == 0)
        if _verbose:
            print(f"[DemoTrader/{mode}] _tick start: tf={tf}, period={period}, symbol={symbol}", flush=True)

        # 1. データ取得 + シグナル計算
        try:
            # scalp(1m)はperiod拡大でEMA200を確保
            fetch_period = "5d" if tf == "1m" else period
            df = fetch_ohlcv(symbol, period=fetch_period, interval=tf)
            if _verbose:
                print(f"[DemoTrader/{mode}] fetched {len(df)} bars")
            df = add_indicators(df)
            # EMA200がNaNの行のみ除去（全列dropnaだと必要な行まで消える）
            essential_cols = [c for c in ["Close", "EMA9", "EMA21", "RSI", "ADX", "ATR"]
                             if c.lower() in [x.lower() for x in df.columns]]
            # 大文字小文字を実際のカラム名に合わせる
            actual_cols = []
            lower_map = {c.lower(): c for c in df.columns}
            for c in ["close", "ema9", "ema21", "rsi", "adx", "atr"]:
                if c in lower_map:
                    actual_cols.append(lower_map[c])
            if actual_cols:
                df = df.dropna(subset=actual_cols)
            else:
                df = df.dropna()
            if len(df) < 50:
                print(f"[DemoTrader/{mode}] Insufficient data: {len(df)} bars (need 50)")
                return

            try:
                _bars_per_day = 288 if tf == "5m" else (96 if tf in ("15m", "30m") else 24)
                sr = find_sr_levels_weighted(
                    df, window=5, tolerance_pct=0.003, min_touches=2,
                    max_levels=8, bars_per_day=_bars_per_day)
            except Exception:
                sr = find_sr_levels(df)

            sr_for_signal = sr
            if _base_mode_fn != "daytrade" and not _base_mode_fn.startswith("scalp"):
                sr_for_signal = [
                    float(s.get("price")) if isinstance(s, dict) else s
                    for s in (sr or [])
                ]

            # ── 1H Breakout mode: HourlyEngine (KSB+DMB) ──
            if _base_mode_fn == "daytrade_1h":
                sig = compute_fn(df, tf, sr_for_signal, symbol)
            else:
                sig = compute_fn(df, tf, sr_for_signal, symbol)

            # ── 5m補完: sr_channel_reversal / macdh_reversal は5mの方が高EV ──
            # 1m: WR=48.5%/-0.162, WR=46.7%/-0.023
            # 5m: WR=63.6%/+0.318, WR=78.4%/+0.722
            _5M_ONLY_STRATEGIES = {"macdh_reversal", "fib_reversal", "ema_pullback"}  # sr_channel_reversal除外(7d BTで赤字)
            if mode in ("scalp", "scalp_eur", "scalp_eurjpy") and mode != "scalp_5m" and sig.get("signal") == "WAIT":
                try:
                    df_5m = fetch_ohlcv(symbol, period="5d", interval="5m")
                    df_5m = add_indicators(df_5m)
                    _5m_cols = [c for c in ["close", "ema9", "ema21", "rsi", "adx", "atr"]
                                if c in {x.lower() for x in df_5m.columns}]
                    _5m_actual = [c for c in df_5m.columns if c.lower() in _5m_cols]
                    if _5m_actual:
                        df_5m = df_5m.dropna(subset=_5m_actual)
                    if len(df_5m) >= 50:
                        try:
                            sr_5m = find_sr_levels_weighted(
                                df_5m, window=5, tolerance_pct=0.003,
                                min_touches=2, max_levels=8, bars_per_day=288)
                        except Exception:
                            sr_5m = find_sr_levels(df_5m)
                        sig_5m = compute_fn(df_5m, "5m", sr_5m, symbol)
                        if (sig_5m.get("signal") != "WAIT"
                                and sig_5m.get("entry_type") in _5M_ONLY_STRATEGIES):
                            sig_5m["_closed_bar_ts"] = self._closed_bar_ts_from_df(df_5m)
                            sig = sig_5m
                            sig["_tf_override"] = "5m"
                            print(f"[DemoTrader/scalp] 5m補完: {sig_5m.get('entry_type')} {sig_5m.get('signal')}")
                except Exception as _e5:
                    print(f"[DemoTrader/scalp] 5m補完エラー: {_e5}")

            # ── Massive Signal Enhancement (VWAP zone / Volume Profile / Inst Flow) ──
            try:
                if "vwap" in df.columns:
                    from modules.massive_signals import MassiveSignalEnhancer
                    _enhancer = MassiveSignalEnhancer()
                    sig = _enhancer.enhance(df, sig, symbol)
            except Exception as _me:
                print(f"[DemoTrader/{mode}] Massive enhancement error: {_me}")

            # ── Shadow variant routing (Phase 1, 2026-04-23) ──
            # Filter-specialized entry_type for independent N accumulation in PHASE0_SHADOW.
            try:
                from modules.shadow_variants import derive_variant_entry_type
                _variant = derive_variant_entry_type(sig, df, symbol)
                if _variant:
                    sig["_base_entry_type"] = sig.get("entry_type")
                    sig["entry_type"] = _variant
            except Exception as _ve:
                print(f"[DemoTrader/{mode}] variant routing error: {_ve}")

            if sig.get("_closed_bar_ts") is None:
                sig["_closed_bar_ts"] = self._closed_bar_ts_from_df(df)

        except Exception as e:
            self._add_log(f"⚠️ [{cfg['label']}] シグナル取得失敗: {e}")
            import traceback; traceback.print_exc()
            return

        self._last_signals[mode] = {
            "signal": sig.get("signal"),
            "confidence": sig.get("confidence"),
            "entry": sig.get("entry"),
            "entry_type": sig.get("entry_type"),
            "mode": mode,
            "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        }

        # ── HMM Regime overlay: comparison + data accumulation (v9.0) ──
        # HMM予測とルールベースregimeを比較し、一致率をDB永続化。
        # Phase 2でHMM vs Rule の勝率差分を分析するためのデータ蓄積。
        try:
            if len(df) >= 60:
                _close = df["Close"].values if "Close" in df.columns else df["close"].values
                _rets = np.diff(np.log(_close))
                _hmm_regime = self._hmm.predict(_rets, symbol=instrument)
                _hmm_proba = self._hmm.predict_proba(_rets, symbol=instrument)
                _hmm_fitted = instrument in self._hmm._params
                _rule_regime = sig.get("regime", {})
                _rule_regime_str = (_rule_regime.get("regime", "")
                                    if isinstance(_rule_regime, dict) else "")
                _agree = (
                    (_rule_regime_str == "RANGE" and _hmm_regime == "ranging") or
                    (_rule_regime_str in ("TREND_BULL", "TREND_BEAR") and _hmm_regime == "trending")
                )
                self._hmm.record_agreement(instrument, _rule_regime_str, _hmm_regime)
                _agree_rate = self._hmm.get_agreement_rate(instrument)

                # v9.0: DB永続化 — agreement data を system_kv に定期保存
                _tc_hmm = getattr(self, '_tick_counts', {}).get(mode, 0)
                if _tc_hmm % 100 == 0:  # 100tick毎にDB保存（パフォーマンス配慮）
                    try:
                        import json as _json_ag
                        _ag_data = {}
                        for _sym, _stats in self._hmm._agreement.items():
                            _ag_data[_sym] = _stats
                        self._db.set_system_kv("hmm_agreement", _json_ag.dumps(_ag_data))
                    except Exception:
                        pass

                # Log: fitted状態を明示 + 不一致時は常にログ
                if _tc_hmm <= 3 or _tc_hmm % 50 == 0 or not _agree:
                    _fit_tag = "HMM" if _hmm_fitted else "HMM-heuristic"
                    print(
                        f"[{_fit_tag}] {instrument} rule={_rule_regime_str} hmm={_hmm_regime} "
                        f"agree={_agree} rate={_agree_rate:.1%} "
                        f"proba={{t={_hmm_proba['trending']:.2f},r={_hmm_proba['ranging']:.2f}}}",
                        flush=True
                    )
                # Attach HMM info to sig for downstream reference (read-only)
                sig["_hmm_regime"] = _hmm_regime
                sig["_hmm_proba"] = _hmm_proba
                sig["_hmm_agree"] = _agree
        except Exception as _hmm_err:
            # Never let HMM overlay break the main trading loop
            if getattr(self, '_tick_counts', {}).get(mode, 0) <= 3:
                print(f"[HMM] overlay error: {_hmm_err}", flush=True)

        # ── Confluence Scalp v2: MSS状態追跡 (Profit Extender用) ──
        # スキャルプモードで毎tick (10s間隔) に open confluence_scalp トレードの
        # MSS状態を更新 → _check_sltp_realtime でTP延伸判定に使用
        if _base_mode_fn == "scalp":
            try:
                _open_trades_mss = self._db.get_open_trades()
                for _ot_mss in _open_trades_mss:
                    if _ot_mss.get("entry_type") != "confluence_scalp":
                        continue
                    _tid_mss = _ot_mss["trade_id"]
                    try:
                        from strategies.scalp.confluence_scalp import (
                            detect_mss_state, detect_climax
                        )
                        _mss_result = detect_mss_state(df, lookback=30)
                        _adx_mss = float(df.iloc[-1].get("adx", 25.0)) if "adx" in df.columns else 25.0
                        _dir_mss = _ot_mss.get("direction", "BUY")
                        _climax = detect_climax(df, _dir_mss, lookback=10)
                        self._mss_tracker[_tid_mss] = {
                            "choch": _mss_result.get("choch"),
                            "msb": _mss_result.get("msb", False),
                            "direction": _mss_result.get("direction"),
                            "adx": _adx_mss,
                            "climax": _climax,
                            "updated": datetime.now(timezone.utc),
                        }
                    except Exception as _mss_err:
                        print(f"[MSS] tracker error for {_tid_mss}: {_mss_err}")
                # Cleanup: 閉じたトレードのMSSデータを削除
                _open_ids = {t["trade_id"] for t in _open_trades_mss}
                for _stale_id in list(self._mss_tracker.keys()):
                    if _stale_id not in _open_ids:
                        self._mss_tracker.pop(_stale_id, None)
                        self._profit_extended.discard(_stale_id)
                        self._pyramided_trades.discard(_stale_id)
                        self._entry_adx.pop(_stale_id, None)
            except Exception as _mss_outer:
                print(f"[MSS] outer error: {_mss_outer}")

        # ── Friction Minimizer: pending limit order check ──
        # 保留中の指値注文の価格到達チェック (10s間隔)
        if self._pending_limits:
            _now_lm = datetime.now(timezone.utc)
            _expired = []
            for _lm_key, _lm in list(self._pending_limits.items()):
                _lm_mode = _lm.get("mode", "")
                if _lm_mode != mode:
                    continue
                # 5分 (300秒) で期限切れ
                _lm_age = (_now_lm - _lm["created"]).total_seconds()
                if _lm_age > 300:
                    _expired.append(_lm_key)
                    # v6.1: Strict Friction Guard — GBP_USD指値失効時クールダウン
                    _lm_inst = _lm.get("instrument", "")
                    if _lm_inst in self._LIMIT_ONLY_SCALP:
                        _cd_key = f"{_lm_inst}_{_lm.get('signal', '')}"
                        self._limit_expired_cd[_cd_key] = _now_lm
                        self._add_log(
                            f"🛑 Friction Guard: {_lm_inst} 指値失効 → "
                            f"{self._LIMIT_EXPIRE_CD_SEC}s 追っかけ禁止 "
                            f"({_lm.get('signal', '')})"
                        )
                    continue
                # 価格チェック: 指値に到達したか
                _lm_price = sig.get("entry", 0)
                _lm_limit = _lm["limit_price"]
                _lm_signal = _lm["signal"]
                _filled = False
                if _lm_signal == "BUY" and _lm_price <= _lm_limit:
                    _filled = True
                elif _lm_signal == "SELL" and _lm_price >= _lm_limit:
                    _filled = True
                if _filled:
                    # 指値約定 → エントリー実行
                    self._add_log(
                        f"📍 Limit Fill: {_lm_signal} @ {_lm_price:.5f} "
                        f"(limit={_lm_limit:.5f}, waited={_lm_age:.0f}s)"
                    )
                    # ── 🔗 OANDA: 指値到達ログ ──
                    self._add_log(
                        f"🔗 OANDA: [LIMIT_FILL] {_lm_signal} {_lm.get('instrument', '')} "
                        f"@ {_lm_price:.5f} (limit={_lm_limit:.5f}, "
                        f"waited={_lm_age:.0f}s) → OANDA order dispatching"
                    )
                    # sig を limit order の保存時シグナルで上書きしてエントリー
                    _lm_sig = _lm["sig"]
                    _lm_sig["entry"] = _lm_price  # 現在価格で約定
                    try:
                        self._tick_entry(mode, cfg, _lm_sig, tf, instrument)
                    except Exception as _le:
                        print(f"[LimitEntry] error: {_le}")
                    _expired.append(_lm_key)
            for _ek in _expired:
                self._pending_limits.pop(_ek, None)

        # ── 後半処理: エントリー判定（例外でスレッドハングを防止）──
        try:
            self._tick_entry(mode, cfg, sig, tf, instrument)
        except Exception as _entry_err:
            print(f"[DemoTrader/{mode}] _tick_entry error: {_entry_err}", flush=True)
            import traceback; traceback.print_exc()

        # ══════════════════════════════════════════════════════════════
        # 2026-05-19 (rule:R3): LIVE_PROMOTE_LOSERS side-channel
        # ──────────────────────────────────────────────────────────────
        # PAIR_PROMOTED (xs_momentum_rsi USD_JPY) / SCALP_SENTINEL
        # (macd_rsi_pullback) として Live 発火意図を持つ戦略が select_best
        # max-score 競争で他 primary に負けて prod 0-fire になる構造バグの修正。
        #
        # shadow_emit_signals ループと違い、こちらは _tick_entry を再呼び出し
        # することで PAIR_PROMOTED / Sentinel tier の live/shadow 判定を自然に
        # 通す。slot/hedge/dedup で詰まれば _tick_entry 内で shadow 降格、
        # spread/SL gate も PAIR_PROMOTED 免除が効く。
        #
        # 60s dedup は primary と key 空間共有 (_maybe_reserve_signal_emit) で
        # 同一 (entry_type,instrument,signal) の二重発火を抑止する。
        # ══════════════════════════════════════════════════════════════
        try:
            _lp_emits = sig.get("live_promote_emit_signals") or []
            for _lp in _lp_emits:
                if not isinstance(_lp, dict):
                    continue
                _lp_signal = _lp.get("signal")
                if _lp_signal not in ("BUY", "SELL"):
                    continue
                _lp_entry_type = _lp.get("entry_type") or ""
                if not _lp_entry_type:
                    continue
                _lp_entry = float(_lp.get("entry") or sig.get("entry") or 0)
                if _lp_entry <= 0:
                    continue
                _lp_sl = float(_lp.get("sl") or 0)
                _lp_tp = float(_lp.get("tp") or 0)
                if _lp_sl <= 0 or _lp_tp <= 0:
                    continue
                # 各 emit に対して primary 同形の sig dict を組み立て、
                # _tick_entry を再呼び出し。元 sig の reasons/score 等は
                # primary が既に消費済みなので emit 側のものに置換する。
                _lp_sig = dict(sig)  # shallow copy
                _lp_sig["signal"] = _lp_signal
                _lp_sig["entry"] = _lp_entry
                _lp_sig["sl"] = _lp_sl
                _lp_sig["tp"] = _lp_tp
                _lp_sig["entry_type"] = _lp_entry_type
                _lp_sig["confidence"] = int(_lp.get("confidence") or 50)
                _lp_sig["score"] = float(_lp.get("score") or 0)
                _lp_sig["reasons"] = list(_lp.get("reasons") or []) + [
                    f"[LIVE_PROMOTE_EMIT] {_lp_entry_type} "
                    f"score={_lp_sig['score']:.2f} "
                    f"(primary={sig.get('entry_type','?')} won)"
                ]
                # primary 側 emit を二重処理しないようクリア
                _lp_sig["live_promote_emit_signals"] = []
                _lp_sig["shadow_emit_signals"] = []
                _lp_sig["sr_meta"] = _lp.get("sr_meta")
                _lp_sig["max_hold_bars"] = _lp.get("max_hold_bars")
                try:
                    self._tick_entry(mode, cfg, _lp_sig, tf, instrument)
                except Exception as _lp_err:
                    print(f"[DemoTrader/{mode}] live_promote_emit error "
                          f"({_lp_entry_type}): {_lp_err}", flush=True)
        except Exception as _lp_outer_err:
            print(f"[DemoTrader/{mode}] live_promote_emit outer error: "
                  f"{_lp_outer_err}", flush=True)

        # 2026-04-28 (sr-strategies-signal-track): SHADOW_ALWAYS strategies の
        # 並行 Shadow trade 記録。primary 競争で敗北した SR 系 candidate を
        # is_shadow=1 で DB 永続化し、N 蓄積路を確保する。
        # 詳細: knowledge-base/wiki/decisions/sr-strategies-signal-track-2026-04-28.md
        #
        # 2026-04-30 (rule:R3 構造バグ修正): shadow_emit ループは _tick_entry を
        # 経由しないため、primary trade 側の 60s dedup (self._recent_signal_emits)
        # を共有していなかった。結果として SHADOW_ALWAYS 戦略 (vsg_jpy_reversal /
        # rsk_gbpjpy_reversion / mqe_gbpusd_fix) が tick 毎に shadow を量産し、
        # 同一 (entry_type,instrument,signal) が秒〜分単位で複数発火する症状が
        # 発生していた。primary と同じ key 空間を使う 60s dedup を移植して抑止する。
        try:
            _shadow_emits = sig.get("shadow_emit_signals") or []
            for _se in _shadow_emits:
                if not isinstance(_se, dict):
                    continue
                _se_signal = _se.get("signal")
                if _se_signal not in ("BUY", "SELL"):
                    continue
                _se_entry_type = _se.get("entry_type") or ""
                if is_shadow_demoted(_se_entry_type, instrument):
                    self._add_log(
                        f"[R2_SHADOW_DEMOTE] skipped shadow_emit "
                        f"{_se_entry_type} x {instrument}"
                    )
                    continue
                # 2026-08-11 (rule:R1, price-shock-seat-supply-audit §9): primary 側
                # SCORE_GATE (direction-aware misalign) のミラー。shadow_emit 経路は
                # このゲートを共有していなかったため、席優先 select で displaced した
                # guest の SELL (正 score = primary なら SCORE_GATE block、row なし) が
                # shadow row 化し、hedge_block 経由で席の BUY を最大 18h 再抑制し得た。
                # 「bypass 経路は primary の guard chain のどれを共有するか明示する」
                # 教訓に従い、primary と同一条件 (sentinel bypass 込み) を適用する。
                _se_score_pre = float(_se.get("score") or 0)
                _se_misaligned = (
                    (_se_signal == "BUY" and _se_score_pre < 0)
                    or (_se_signal == "SELL" and _se_score_pre > 0)
                )
                _se_sentinel_bypass = (
                    _se_entry_type in self._SCALP_SENTINEL
                    or _se_entry_type in self._UNIVERSAL_SENTINEL
                )
                if _se_misaligned and not _se_sentinel_bypass:
                    self._add_log(
                        f"[SCORE_GATE] shadow_emit mirror blocked: {_se_entry_type} "
                        f"score={_se_score_pre:.2f} misaligned with "
                        f"signal={_se_signal} | {instrument} {mode}"
                    )
                    continue
                _se_entry = float(_se.get("entry") or sig.get("entry") or 0)
                if _se_entry <= 0:
                    continue
                _se_sl = float(_se.get("sl") or 0)
                _se_tp = float(_se.get("tp") or 0)
                if _se_sl <= 0 or _se_tp <= 0:
                    continue
                _se_conf = int(_se.get("confidence") or 50)
                _se_score = float(_se.get("score") or 0)
                _se_reasons = list(_se.get("reasons") or [])
                _se_reasons.append(
                    f"[SHADOW_EMIT] {_se_entry_type} score={_se_score:.2f} "
                    f"(primary={sig.get('entry_type','?')} won)"
                )
                _se_dow_regime = self._compute_dow_regime(
                    instrument, datetime.now(timezone.utc)
                )
                _se_v2_regime = self._compute_v2_regime(
                    instrument, datetime.now(timezone.utc)
                )
                _se_confluence = self._compute_confluence_tag(
                    instrument, _se_signal, datetime.now(timezone.utc)
                )
                self._open_shadow_emit_trade(
                    direction=_se_signal,
                    entry_price=_se_entry,
                    sl=_se_sl, tp=_se_tp,
                    entry_type=_se_entry_type,
                    confidence=_se_conf,
                    tf=tf,
                    reasons=_se_reasons,
                    score=_se_score,
                    mode=mode,
                    instrument=instrument,
                    sr_entry_map=_se.get("sr_entry_map") or sig.get("sr_entry_map"),
                    signal_price=float(_se.get("entry") or sig.get("entry") or 0),
                    regime=sig.get("regime") if isinstance(sig.get("regime"), dict) else {},
                    layer1_dir=(
                        (sig.get("layer_status", {}).get("layer1", {}) or {}).get("direction", "")
                        if isinstance(sig.get("layer_status"), dict) else ""
                    ),
                    dow_regime=_se_dow_regime,
                    v2_regime=_se_v2_regime,
                    confluence_score=_se_confluence.get("score"),
                    confluence_details=_se_confluence.get("details"),
                    sr_meta=_se.get("sr_meta"),
                    signal_bar_ts=(
                        _se.get("bar_ts")
                        or _se.get("_closed_bar_ts")
                        or sig.get("_closed_bar_ts")
                    ),
                    dedup_path="shadow",
                )
        except Exception as _se_err:
            print(f"[DemoTrader/{mode}] shadow_emit error: {_se_err}", flush=True)

    def _cooldown_key(self, mode: str, instrument: str, direction: str,
                      is_shadow: bool):
        """Cooldown lookup key.

        2026-04-30 (rule:R3): pair/direction/shadow を分離し、
        他ペア・反対方向・shadow exit が live entry を巻き添えに止めないようにする。
        """
        return (mode, instrument, direction, bool(is_shadow))

    def _get_cooldown_age(self, mode: str, instrument: str, direction: str,
                          *, is_shadow: bool = False):
        """Return seconds since matching exit, or None if no record."""
        key = self._cooldown_key(mode, instrument, direction, is_shadow)
        last = self._last_exit.get(key)
        if not last:
            return None
        return (datetime.now(timezone.utc) - last["time"]).total_seconds()

    @staticmethod
    def _tf_to_window_sec(tf) -> int:
        """Map a strategy timeframe label to its bar duration in seconds.

        Used by the dedup gate so a 15m strategy is blocked for 15 minutes
        (one bar), not the legacy 60-second window. Audit (2026-05-03)
        showed 318 unflagged per-bar dedup violations across 28 combos
        because the 60s default missed 15m / 5m bars.
        """
        return {
            "1m": 60, "5m": 300, "15m": 900,
            "30m": 1800, "1h": 3600, "4h": 14400,
        }.get((tf or "").strip(), 60)

    def _maybe_reserve_signal_emit(self, entry_type: str, instrument: str,
                                   signal: str, *, window_sec: int = 60,
                                   _path: str = "shadow"):
        """Reserve a (entry_type, instrument, signal) slot for `window_sec`.

        Returns None if the slot was free and is now reserved (caller may emit).
        Returns the age (float seconds) of the blocking prior emit if a recent
        emit is still within the window (caller should skip / log age).

        _path: "primary" or "shadow" — for diagnostic counters (2026-04-30).

        Centralizes the dedup logic shared by primary trade (_tick_entry) and
        shadow_emit loop. Single key space across all emit paths so a primary
        emit naturally suppresses immediately-following shadow emits of the same
        (entry_type, instrument, signal) tuple, and vice versa.

        rule:R3 (2026-04-30): extracted from inline dedup at _tick_entry to
        prevent the same class of bug as lesson-shadow-emit-dedup-2026-04-30
        (bypass paths missing the dedup gate).
        """
        key = (entry_type, instrument, signal)
        now = datetime.now(timezone.utc)
        window = timedelta(seconds=window_sec)
        with self._lock:
            self._ensure_dedup_path_stats(_path)
            self._dedup_stats[f"{_path}_called"] += 1
            last = self._recent_signal_emits.get(key)
            if last and (now - last) < window:
                age_sec = (now - last).total_seconds()
                self._dedup_stats[f"{_path}_blocked"] += 1
                return age_sec
            self._recent_signal_emits[key] = now
            # 古いエントリ掃除 (メモリ保護) — long-TF keys must survive
            # short-TF calls, so cleanup keeps at least two hours.
            stale_cutoff = now - timedelta(seconds=max(7200, 2 * window_sec))
            self._recent_signal_emits = {
                k: v for k, v in self._recent_signal_emits.items() if v > stale_cutoff
            }
            self._dedup_stats[f"{_path}_passed"] += 1
            if _path == "shadow":
                age_to_last = (now - last).total_seconds() if last else None
                log = self._dedup_stats.get("shadow_pass_log") or []
                log.append({
                    "ts": now.isoformat(),
                    "entry_type": entry_type,
                    "instrument": instrument,
                    "signal": signal,
                    "age_to_last": age_to_last,
                    "had_prior": last is not None,
                    "dict_size": len(self._recent_signal_emits),
                })
                self._dedup_stats["shadow_pass_log"] = log[-20:]
        return None

    @staticmethod
    def _eur_base_shock_lock_reason(entry_type: str, open_trades: list[dict]) -> str | None:
        """Shared EUR_GBP/EUR_AUD Price-Shock lock, applied to Live and Shadow."""
        eur_base_shock = {
            "price_shock_rev_eur_gbp_h1_long",
            "price_shock_rev_eur_aud_h1_long",
        }
        if entry_type not in eur_base_shock:
            return None
        others = eur_base_shock - {entry_type}
        for trade in open_trades:
            if (
                trade.get("entry_type") in others
                and str(trade.get("status", "")).lower() == "open"
            ):
                return f"eur_base_shock_lock({entry_type}_vs_{trade.get('entry_type')})"
        return None

    @staticmethod
    def _rebase_tp_to_current_price(*, signal: str, current_price: float,
                                    signal_price: float, tp: float) -> float:
        """Preserve strategy TP distance when a closed-bar signal is executed later."""
        if signal not in ("BUY", "SELL") or current_price <= 0 or signal_price <= 0 or tp <= 0:
            return tp
        tp_dist = abs(float(tp) - float(signal_price))
        if tp_dist <= 0:
            return tp
        return float(current_price) + tp_dist if signal == "BUY" else float(current_price) - tp_dist

    @staticmethod
    def _fmt_tp_for_sent_log(tp_oanda, price_dec: int) -> str:
        """[SENT] 成功ログの TP 表示 — None セーフ必須。

        weekend_gap_fade は OANDA 注文に takeProfit を付けない (pre-reg §2.3
        → _tp_oanda=None)。f"{None:.5f}" は TypeError となり、fire-and-forget
        送信後に例外が飛んで caller 側 'sent' audit row / PRIME tag / 最終 IN
        ログが全て失われる (2026-07-25 review blocker fix)。
        """
        if tp_oanda is None:
            return "none(horizon-only)"
        return f"{tp_oanda:.{price_dec}f}"

    def _tick_entry(self, mode: str, cfg: dict, sig: dict,
                    tf: str, instrument: str):
        """_tickの後半: エントリー判定・実行。例外は呼び出し元でキャッチ。"""
        current_price = sig.get("entry", 0)
        signal = sig.get("signal", "WAIT")
        _base_mode = _get_base_mode(mode)  # scalp_eur/scalp_eurjpy -> scalp

        # ── OANDAスプレッド反映: bid/askで実際のエントリー価格を使用 ──
        # BUY → ask価格, SELL → bid価格（OANDAと同じ約定価格）
        _ba = None  # P0監視用にスコープ拡張
        if signal in ("BUY", "SELL"):
            try:
                from modules.data import fetch_oanda_bid_ask
                _ba = fetch_oanda_bid_ask(instrument)
                if _ba:
                    if signal == "BUY":
                        current_price = _ba["ask"]
                    else:
                        current_price = _ba["bid"]
            except Exception:
                pass
            # フォールバック: bid/ask取得失敗時はrealtime価格を使用
            if current_price <= 0:
                _fb = self._get_realtime_price(instrument, cfg.get("symbol", "USDJPY=X"))
                if _fb and _fb > 0:
                    current_price = _fb

        # ══════════════════════════════════════════════════════════════
        # ── MTF連携: 15m DT シグナル → 1m Scalp バイアス更新 ──
        # DT/DT1hの構造的パターン（三尊/逆三尊/SR等）を記録し、
        # スキャルプが順方向エントリーを強化 / 逆方向を抑制する
        # ══════════════════════════════════════════════════════════════
        if _base_mode in ("daytrade", "daytrade_1h") and signal != "WAIT":
            _dt_etype = sig.get("entry_type", "")
            # 構造的パターン（強いバイアス）とトレンドシグナル（軽いバイアス）
            _strong_patterns = {"hs_neckbreak", "ihs_neckbreak", "dual_sr_bounce",
                                "dual_sr_breakout", "sr_fib_confluence"}
            _trend_patterns = {"ema_cross", "mtf_momentum", "pivot_breakout",
                                "keltner_squeeze_breakout", "donchian_momentum_breakout"}
            if _dt_etype in _strong_patterns or _dt_etype in _trend_patterns:
                _bias_strength = "strong" if _dt_etype in _strong_patterns else "trend"
                with self._lock:
                    self._15m_tactical_bias[instrument] = {
                        "direction": signal,
                        "entry_type": _dt_etype,
                        "confidence": sig.get("confidence", 0),
                        "updated_at": datetime.now(timezone.utc),
                        "signal_price": current_price,
                        "strength": _bias_strength,
                    }

        # ── 価格ヒストリー記録（ベロシティ計算用・通貨ペア別）──
        # rule:R3 0価格ガード: fetch全滅時の 0/None が混入すると spike/velocity gate
        # が range=価格そのもの で誤発火し当該ペアの live 送信を封鎖する
        # (2026-07-02 vix Overlap pilot 14/14 shadow 事故, KB zero-fire-diagnosis §2.6)
        _now_rec = datetime.now(timezone.utc)
        _inst = instrument
        if current_price and current_price > 0:
            with self._lock:
                if _inst not in self._price_history:
                    self._price_history[_inst] = []
                self._price_history[_inst].append((_now_rec, current_price))
                # 古いデータを削除（最大4時間保持）
                _cutoff = _now_rec - timedelta(hours=4)
                self._price_history[_inst] = [(t, p) for t, p in self._price_history[_inst] if t > _cutoff]
        else:
            print(f"[PRICE_HISTORY_GUARD] drop contaminated tick: {_inst} "
                  f"price={current_price!r} mode={mode}", flush=True)
        confidence = sig.get("confidence", 0)
        entry_type = sig.get("entry_type", "unknown")

        # 2. シグナル反転によるクローズ判定（SL/TPは _sltp_loop が処理）
        open_trades = self._db.get_open_trades()
        mode_trades = [t for t in open_trades
                       if t.get("mode") == mode or (not t.get("mode") and t.get("tf") == tf)]
        for trade in mode_trades:
            self._check_signal_reverse(trade, current_price, signal, confidence, mode, sig)

        # 3. 新規エントリー判定
        # 再取得（SIGNAL_REVERSEでクローズされた可能性）
        open_trades = self._db.get_open_trades()
        mode_trades = [t for t in open_trades
                       if t.get("mode") == mode or (not t.get("mode") and t.get("tf") == tf)]

        # ══════════════════════════════════════════════════════════════
        # ── Phase 4d-II R2-A: stoch_trend_pullback × Overlap session 抑制 ──
        # Evidence: knowledge-base/wiki/analyses/phase4d-II-nature-pooling-result-2026-04-26.md
        #   N=54  WR=11.1%  Wilson 95%=[5.2,22.2]%  vs baseline 24.4%  lift=-13.3%
        #   本日 7 検定中で唯一の clean session-only suppress 候補
        # Asymmetric Agility R2 framework (lot↓/suppression, Bonferroni不要)
        # rule:R2  撤回: confidence×1.0 に戻して即時 revert 可能
        # ══════════════════════════════════════════════════════════════
        if entry_type == "stoch_trend_pullback":
            _hour_utc = datetime.now(timezone.utc).hour
            if 13 <= _hour_utc < 17:  # Overlap session (London×NY, UTC 13:00-17:00)
                _orig_conf = confidence
                confidence = int(confidence * 0.5)
                self._add_log(
                    f"[R2_PHASE4D_II] {instrument} stoch_trend_pullback × Overlap "
                    f"suppress conf {_orig_conf}->{confidence} "
                    f"(WR=11.1% N=54 vs base 24.4%)"
                )

        # ── エントリーフィルター（ブロック理由カウント付き） ──
        # 2026-09-11 (rule:R3, P8 hull 残余帰属): 記帳本体を _record_entry_block
        # に抽出 (挙動不変 — in-memory カウンタ/SENTINEL ログは同一キー・同一条件)。
        # 加えて gate_block_daily へ永続集計する (再起動/デプロイで消えない唯一の
        # block 帰属面)。詳細: [[hull-fire-rate-funnel-2026-08-24]] §8。
        # rule:R3 2026-09-23 (pre-send-guard-observability-r3):
        #  * _order_bar_reserved_key — この tick で order-bar 予約が成立した key。予約後の
        #    terminal `_block` は以後の tick が `order_bar_dedup` に固定されるため、最初の
        #    理由を 1 回だけ gate_block_daily へ永続する (closure は call 時に読む)。
        #  * _shadow_bypass_gates — `[SHADOW] <gate> bypass:` で shadow 化した gate ラベル。
        #    row 生成時に reasons へ `[SHADOW_BYPASS] <gate>` として永続する。
        _order_bar_reserved_key = None
        _shadow_bypass_gates: list = []

        def _block(reason, *, terminal=True):
            # terminal=False = 記帳のみで _tick_entry を抜けない呼び出し
            # (session_filter_live_downgrade: row は作られ shadow 化される)。
            # 予約後 first-block は「本当に終端した block」だけを記録する
            # (PR #293 review P2 4078430621 — 成功した shadow 降格を最初の terminal
            # block として metric に混ぜない)。
            if terminal and _order_bar_reserved_key is not None:
                self._note_order_bar_first_block(
                    _order_bar_reserved_key, mode=mode, entry_type=entry_type,
                    instrument=instrument, reason=reason,
                )
            return self._record_entry_block(mode, entry_type, instrument, reason)

        # ── 方向フィルター (RNB BUY-only等) ── (2026-04-05 audit fix)
        # ⚠️ estimand 分離 (2026-09-05, rule:R3 — 挙動不変、理由ラベルのみ):
        # この分岐は「方向が逆」と「そもそもシグナルが無い (WAIT)」を同じ
        # カウンタ名で数えていた。direction_filter を持つ唯一のモード
        # rnb_usdjpy の signal_fn (app.compute_rnb_signal) は構造上
        # WAIT / BUY しか返さず SELL への return path が存在しないため、
        # 旧ラベルの中身は **常に 100% が WAIT** = 「方向棄却」を一度も
        # 測っていなかった (12.8y / 315,623 bar 実測 SELL=0、BUY 0.705%)。
        # カウンタが測っていない量を名乗ると監視が偽陽性を出し続ける
        # (2026-08-26〜09-04 に 8 回連続で 🔴 escalation を発生させた)。
        # 分析: knowledge-base/wiki/analyses/rnb-dead-mode-and-block-estimand-2026-09-05.md
        _dir_filter = cfg.get("direction_filter")
        if _dir_filter and signal != _dir_filter:
            _block("no_signal" if signal not in ("BUY", "SELL") else "direction_filter")
            return

        # ══════════════════════════════════════════════════════════════
        # ── v9.x: Score Gate — 負スコア戦略のエントリー遮断 ──
        # IC=0.089: scoreは勝敗予測で唯一の有効特徴量
        # score<=0: WR=22% EV=-1.79pip / score>0: WR=34% EV=-0.98pip
        # score=0 は未実装戦略(60%)のデフォルト → ブロックしない
        # score<0 のみブロック（戦略自身が「入るな」と言っている）
        #
        # v9.x: Sentinel 経路は score_gate をバイパス
        #   Clean Slate(2026-04-16)以降 N=0〜1 停滞 → データ蓄積が最優先
        #   Sentinel は is_shadow=True 強制 (L4179 safety net) で学習汚染なし
        #   Live 昇格戦略(_ELITE_LIVE / _PAIR_PROMOTED)には適用しない
        #     → この判定時点ではまだ _is_shadow_eligible_full 未定義のため
        #       (L2781) 同じ条件をインラインで評価する (L3483/3522 と同形)
        # ══════════════════════════════════════════════════════════════
        _entry_score = sig.get("score", 0)
        _sentinel_score_bypass = (
            entry_type in self._SCALP_SENTINEL
            or entry_type in self._UNIVERSAL_SENTINEL
        )
        # v9.x M3 (2026-04-28, rule:R1): direction-aware misalignment SCORE_GATE
        # 旧: `_entry_score < 0` 一律block。daytrade pipeline (app.py L2544/2552/2554)
        # は SELL signal を `score = -strategy_score * 0.5` で符号反転して方向情報に
        # するため、ELITE_LIVE SELL 戦略 (session_time_bias 等) が構造的にLIVE発火不可
        # だった (本番過去12日で session_time_bias 全期間 0件、trendline_sweep/
        # gbp_deep_pullback も SELL 0件 / BUY のみ発火)。
        # 新: 戦略 signal と sig['score'] の符号アラインメントで判定。
        #   BUY signal × score>0 = aligned (通過)
        #   SELL signal × score<0 = aligned (通過)
        #   符号不一致のみ block (戦略自身が「入るな」と言っている本来意図を保持)
        # Pre-reg LOCK: knowledge-base/wiki/decisions/score-gate-direction-aware-2026-04-28.md
        # Re-evaluation: 2026-05-12 (N≥15で WR<40% or PF<0.8 or 6連敗 → 即 revert)
        _score_misaligned = (
            (signal == "BUY" and _entry_score < 0)
            or (signal == "SELL" and _entry_score > 0)
        )
        if _score_misaligned and not _sentinel_score_bypass:
            self._add_log(
                f"[SCORE_GATE] Blocked: {entry_type} score={_entry_score:.2f} "
                f"misaligned with signal={signal} | {instrument} {mode}"
            )
            _block(f"score_gate(misalign:{signal},{_entry_score:.2f})")
            return
        elif _score_misaligned and _sentinel_score_bypass:
            # shadow 側に通すための観測ログ (ボリュームに注意: Sentinelのみ)
            self._add_log(
                f"[SCORE_GATE] Sentinel bypass: {entry_type} score={_entry_score:.2f} "
                f"misaligned with {signal} | {instrument} {mode} (is_shadow will be enforced)"
            )

        # ══════════════════════════════════════════════════════════════
        # ── v7.0/v8.9: Shadow Tracking — 観測データ最大化 ──
        # FORCE_DEMOTED/Sentinel戦略は OANDA送信されない → フィルター緩和して
        # デモデータを収集。is_shadow=True でマークし学習エンジンから除外。
        # OANDA送信ロジック (_is_promoted) は一切変更しない。
        #
        # v8.9: _is_shadow_eligible を2段階に分離
        #   _is_shadow_eligible_full: 全フィルター(active_hours,regime等)のバイパス対象
        #   _is_slot_shadow_eligible: スロット制約(max_per_mode_pair,hedge,max_open)のみバイパス
        #     → 全戦略がスロット制約をバイパスしてshadow入り可能
        #     → スロットが空いていればnormal(OANDA送信可)、埋まっていればshadowで入る
        # ══════════════════════════════════════════════════════════════
        _is_shadow_eligible_full = (
            self._is_force_demoted_entry(entry_type)
            or entry_type in self._SCALP_SENTINEL
            or entry_type in self._UNIVERSAL_SENTINEL
            or self._is_trendline_sweep_v2_shadow_pair(entry_type, instrument)
        )
        _is_shadow_eligible = _is_shadow_eligible_full  # 後方互換 (他のbypassはこれを参照)
        _is_slot_shadow_eligible = True  # v8.9: 全戦略がスロットbypass可能
        _is_shadow = False  # 実際にフィルターをバイパスした場合にTrueになる
        # shadow_only mode 限定の下流 live 保護 gate 迂回 (rule:R3 2026-09-23、
        # _SHADOW_ONLY_DOWNSTREAM_RELAX_MODES 参照)。参照するのは velocity_down /
        # mtf_strong_bias / 1h_rr_low の 3 箇所のみ — 他 gate には渡さない。
        _downstream_relax = _mode_downstream_relax(mode)
        # demoted tier (FORCE_DEMOTED 静的 + price-shock runtime / PAIR_DEMOTED
        # 静的 + watchdog runtime) は PAIR_PROMOTED より先勝ち (fail-closed)。
        # 2026-06-12 rule:R3 live-tier-exempt-leak-audit (9b16ebb5) で意図的に
        # 導入。_is_promoted_ex / _apply_force_demoted_final_gate と同じ
        # precedence (2026-07-09 rule:R3 で全経路統一済み)。FD∩PP は禁止構成
        # (tier_integrity_check.py check#1 + tests/
        # test_pair_promoted_force_demoted_precedence.py) のため、このガードが
        # 実際に効くのは runtime demotion (price-shock / watchdog) のみ。
        _is_demoted_tier = (
            self._is_force_demoted_entry(entry_type, instrument)
            or self._is_pair_demoted_entry(entry_type, instrument)
        )
        _is_pair_promoted_live = (
            (entry_type, instrument) in self._PAIR_PROMOTED
            and not _is_demoted_tier
        )
        _is_live_tier_exempt = (
            not _is_demoted_tier
            and (self._is_elite_live(entry_type, instrument) or _is_pair_promoted_live)
        )
        _entry_time = datetime.now(timezone.utc)
        _v2_regime = self._compute_v2_regime(instrument, _entry_time)

        # ══════════════════════════════════════════════════════════════
        # ── weekend_gap_fade: allowlist + per-weekend latch + G1/G2 stop ──
        # (pre-reg LOCKED 2026-07-24)。latch は system_kv 永続 — エンジン毎 tick
        # 再構築で instance dedup は live 無効 (MEMORY
        # project_engine_reconstruction_live_dedup_dead)、recent_emit 60-900s
        # では entry 窓 (~15分) を跨げないため。
        # ══════════════════════════════════════════════════════════════
        _wg_entry = entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE
        _wg_shadow_cause = ""
        _wg_spread_skipped = False
        _wg_weekend_key = ""
        _wg_abandon = ""
        if _wg_entry and signal in ("BUY", "SELL"):
            from strategies.daytrade.weekend_gap_fade import (
                WEEKEND_GAP_FADE_PAIRS as _wg_pairs,
                weekend_key_for as _wg_key_for,
            )
            if instrument not in _wg_pairs:
                # GBP_USD ほか対象外ペアへの拡張は pre-reg §8 で禁止 (code 上も固定)
                _block(f"weekend_gap_pair_not_allowed({instrument})")
                return
            _wg_weekend_key = _wg_key_for(datetime.now(timezone.utc)) or ""
            if not _wg_weekend_key:
                _block("weekend_gap_outside_window")
                return
            if self._weekend_gap_latch_get(instrument, _wg_weekend_key):
                _block("weekend_gap_latched")
                return
            # G1/G2 R2 auto-stop (pre-reg §5): 送信前に必ず評価。flag は恒久 —
            # 一度 fire したら以後 live へ再武装しない (shadow は継続 = 分母保存)。
            if self._weekend_gap_check_r2_gates():
                if not _is_shadow:
                    _is_shadow = True
                _wg_shadow_cause = "weekend_gap_live_stopped(G1/G2 R2 stop)"
                self._add_log(
                    f"[WEEKEND_GAP] live stopped (kv {WEEKEND_GAP_LIVE_STOP_KV_KEY}) "
                    f"→ {instrument} shadow record only"
                )
            # ── 執行契約 (B) AMENDMENT 2026-09-10 (rule:R1 user 承認) ──
            # 決裁: weekend-gap-execution-contract-r1-packet-2026-09-10 §4。
            # (a) scoped runner が放棄判定 (ABANDONED_HALT / ABANDONED_DRIFT)
            #     した sig は live 送信せず shadow row として記録 (分母保存)。
            #     latch は放棄状態で永続化 (下の latch_set 参照)。
            # (b) backstop: runner の tradeable 確認 (§4.1) を通過した sig
            #     (_wg_exec_send_ok) 以外の live 送信は禁止。row/latch を作らず
            #     block = HOLD 相当 — scoped runner が次 tick に決定する。
            #     冗長エンジン経路 (WeekendGapFade.evaluate、market-closed gate
            #     が開く冬 22:00+ に通常 tick から到達) はここで足止めされ、
            #     開場前の即時 FOK (MARKET_HALTED 決定論 cancel) を再導入しない。
            _wg_abandon = str(sig.get("_wg_exec_abandon") or "")
            if _wg_abandon:
                _exec_meta = sig.get("_wg_exec_contract") or {}
                if not _is_shadow:
                    _is_shadow = True
                if not _wg_shadow_cause:
                    _wg_shadow_cause = (
                        f"weekend_gap_exec_abandon({_wg_abandon},"
                        f"drift={float(_exec_meta.get('drift_pips') or 0.0):+.2f}p)")
                self._add_log(
                    f"[WEEKEND_GAP] {instrument} live execution abandoned "
                    f"({_wg_abandon}) → shadow record (分母保存, AMENDMENT §4)"
                )
            elif not _is_shadow and not sig.get("_wg_exec_send_ok"):
                _block("weekend_gap_tradeable_unconfirmed")
                return

        # ── 2026-12-05 (rule:R2 batch 3, PR #401 Codex P2) ──
        # live-tier exempt (_PAIR_PROMOTED / ELITE) は「live に行く行」にだけ
        # demote 免除を与える。bb_squeeze_breakout × EUR_USD は _PAIR_PROMOTED
        # 在籍のまま後段 SQUEEZE_V2_LIVE_HOLD で winner → shadow 強制される
        # (live 送信 = 構造的ゼロ、R1 未了) ため、免除すると R2 で止めたセルの
        # shadow 行が primary 経路から蓄積し続け、shadow_emit 経路 (上の
        # [R2_SHADOW_DEMOTE] skipped shadow_emit) だけが止まる非対称になる。
        # hold の述語は _squeeze_v2_live_hold_active (hold ブロックと同一)。
        # PRIME A/B lock は bb_squeeze に候補がない (modules/prime_gate.py) ので
        # ここで参照しない。pin: tests/test_bb_squeeze_v2_live_hold.py。
        _r2_demote_exempt = (
            _is_live_tier_exempt
            and not _squeeze_v2_live_hold_active(entry_type)
        )
        if is_shadow_demoted(entry_type, instrument) and not _r2_demote_exempt:
            _ec_eligible, _ec_id = self._edge_cell_eligible_at_pre_block(
                entry_type=entry_type,
                instrument=instrument,
                direction=signal,
                entry_time=_entry_time,
                v2_regime=_v2_regime or "",
                mtf_gate_action="",
            )
            if _ec_eligible:
                _is_shadow = True
                self._add_log(
                    f"[R2_SHADOW_DEMOTE] edge cell {_ec_id} bypass: "
                    f"{entry_type} x {instrument} marked shadow, will flip live"
                )
            else:
                self._add_log(
                    f"[R2_SHADOW_DEMOTE] blocked shadow-tracking cell "
                    f"{entry_type} x {instrument}"
                )
                _block("r2_shadow_demoted_cell")
                return

        # ── WAIT 早期 return (2026-09-23, rule:R3 — 計数器契約バグ 3 例目) ──
        # 本 guard は元々 max_open の直後 (旧 5347 行) にあり、コメントも
        # 「WAITはカウントしない」と宣言していた。しかし下流 3 つの計数ゲート
        # (max_per_mode_pair / hedge_block / max_open) は **WAIT でも述語が真に
        # なる** ため、宣言と裏腹に WAIT tick を自分の理由名で数えていた:
        #   - hedge_block: 述語が `_ot["direction"] != signal`。signal="WAIT" は
        #     全建玉と不一致 → 建玉がある限り毎 tick 発火
        #   - max_open:    述語が signal 非依存 (全体建玉数のみ)
        # 実測 (本番 gate_block_daily 30d, 2026-08-24〜09-23):
        #   hedge_block 59,881 件中 55,219 件 (92.2%) が entry_type unknown/wait
        #   max_open     6,501 件中  5,928 件 (91.2%) が同上
        #   他の全 reason は 0.0% — 汚染は「WAIT で述語が真になるゲート」に限る
        # 補正後の真の順位: hedge_block は 27.3% (#1) → 3.0% (#5) へ降格。
        # 同 family: direction_filter が 100% WAIT を「方向棄却」と名乗っていた
        # 件 (5057-5065 行, 2026-09-05 修正) / 計数器契約バグ (2026-08-18)。
        # ⚠️ 取引挙動は不変 — WAIT は元々どの経路でもエントリーしない。
        #    変わるのは block 帰属カウンタと 3 ゲートの診断ログのみ。
        # 分析: knowledge-base/wiki/analyses/wait-tick-block-attribution-2026-09-23.md
        if signal == "WAIT":
            return  # WAITはカウントしない（大半がWAIT）

        # ── 通貨ペア×モードクラス別ポジション制限 ──
        # scalp/DT/1H/swingが独立してポジションを持てる
        # scalp: 高頻度のため2本まで（シグナル方向転換に対応）
        # DT/1H/swing: 1本ずつ
        _base_mode = _get_base_mode(mode)
        _mode_limits = {"scalp": 2, "scalp_5m": 1, "daytrade": 1, "daytrade_1h": 1, "swing": 1}
        _mode_limit = _mode_limits.get(_base_mode, 1)
        # 2026-04-30 (rule:R2 / H1): shadow を per-cell で別カウント。
        # 旧版は shadow をスロットカウントから完全除外 → 同 cell に shadow 5 本以上
        # 同時保有可能で、価格過程が単一なため duplicate observations を量産。
        # Wilson CI が √n で偽縮小し、demote/promote の false positive を生んでいた。
        # Live 上限の概ね 2 倍を shadow per-cell 上限として明示し artefact を限界づける。
        _shadow_per_cell_limits = {
            "scalp": 4, "scalp_5m": 2, "daytrade": 2, "daytrade_1h": 2, "swing": 2,
        }
        _shadow_per_cell_limit = _shadow_per_cell_limits.get(_base_mode, 2)
        _mode_inst_live = [t for t in open_trades
                           if t.get("instrument", "USD_JPY") == instrument
                           and _get_base_mode(t.get("mode", "")) == _base_mode
                           and not t.get("is_shadow", False)]
        _mode_inst_shadow = [t for t in open_trades
                             if t.get("instrument", "USD_JPY") == instrument
                             and _get_base_mode(t.get("mode", "")) == _base_mode
                             and t.get("is_shadow", False)]
        if len(_mode_inst_live) >= _mode_limit:
            if entry_type in self._COUNT_GATE_BYPASS_LIVE_EXCEPTIONS:
                # 2026-06-02 (rule:R3): LIVE intentional exception bypasses
                # mode/pair slot cap. User-declared LIVE intent overrides the
                # standard slot guard. See _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS.
                self._add_log(
                    f"[LIVE_EXCEPTION_BYPASS] {entry_type} max_per_mode_pair "
                    f"bypass ({_base_mode}/{instrument}: "
                    f"live={len(_mode_inst_live)}/{_mode_limit}) → LIVE allowed"
                )
            elif _is_slot_shadow_eligible and len(_mode_inst_shadow) < _shadow_per_cell_limit:
                _is_shadow = True
                _shadow_bypass_gates.append("max_per_mode_pair")
                self._add_log(
                    f"[SHADOW] Slot bypass: {entry_type} {mode}/{instrument} "
                    f"(live={len(_mode_inst_live)}/{_mode_limit} "
                    f"shadow={len(_mode_inst_shadow)}/{_shadow_per_cell_limit} → shadow)"
                )
            else:
                _block(
                    f"max_per_mode_pair({_base_mode}/{instrument}:"
                    f"live={len(_mode_inst_live)}/{_mode_limit},"
                    f"shadow={len(_mode_inst_shadow)}/{_shadow_per_cell_limit})"
                )
                return
        # ── 同一ペア逆方向ヘッジ防止 (2026-04-06 audit fix) ──
        # scalp limit=2 でもBUY+SELL同時保有はスプレッド二重消費 → ブロック。
        # 2026-04-30 (rule:R2 / H2): shadow バイパスを撤廃。同時刻に逆方向 sample を
        # 二重記録すると score-max selection で「負けた方の戦略」も shadow に入り、
        # 戦略間ランキング情報を破壊する。dedup 60s で shadow 経路は十分守られる。
        # ヘッジは Live/Shadow 問わず常に block する。
        # 2026-06-02 (rule:R3): LIVE intentional exception bypass (user judgment).
        # Spread double-consumption explicitly accepted for the small set of
        # user-declared LIVE 1.0x / 0.5x intentional exceptions.
        _hedge_opposing = None
        for _ot in _mode_inst_live + _mode_inst_shadow:
            if _ot.get("direction") and _ot["direction"] != signal:
                _hedge_opposing = _ot.get("direction")
                break
        if _hedge_opposing is not None:
            if entry_type in self._COUNT_GATE_BYPASS_LIVE_EXCEPTIONS:
                self._add_log(
                    f"[LIVE_EXCEPTION_BYPASS] {entry_type} hedge bypass "
                    f"({_base_mode}/{instrument}: existing {_hedge_opposing} "
                    f"vs new {signal}) → LIVE allowed (spread x2 accepted)"
                )
            else:
                _block(f"hedge_block({_base_mode}/{instrument}:{signal})")
                return
        # グローバル安全上限（全通貨ペア・全モード合計）
        # v8.9: Shadow trades は別上限 (max_open + 8) — N蓄積を優先しつつメモリ保護
        # 2026-11-03 (rule:R3, O-2026-11-02-1 / registry max-open-live-cap-counts-shadow-r3):
        #   旧実装は `_n_open = len(open_trades)` (live + shadow の総数) を live 上限と
        #   比較していたため、open live 0 でも shadow 建玉 8 本で live-eligible 型
        #   (carry_dip = _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS 非所属) が
        #   `[SHADOW_BYPASS] max_open` に落ちた (10-30 08:02:59Z row 20285 = 実測 1/12)。
        #   shadow が live を削る = Live vs Shadow 厳格分離の違反 (原則 1)。
        #   per-cell 上限 (max_per_mode_pair、2026-04-30) と同じく live / shadow を
        #   別カウントする:
        #     * live 上限 `max_open_trades` は **is_shadow 偽の建玉数** で判定
        #     * shadow 上限 `max_open + 8` は従来どおり **総数** (メモリ保護) で判定し、
        #       上流で既に shadow 化された行にも適用する (旧実装では総数 ≥ max_open の
        #       分岐内でしか効かなかったが、閾値・母数は同一)
        #   lot / シグナル / bypass 例外集合 / 凍結値は非接触。
        _max_open = self._params["max_open_trades"]
        _shadow_max = _max_open + 8
        _n_open = len(open_trades)
        _n_open_live = sum(1 for _t in open_trades if not _t.get("is_shadow", False))
        if _n_open_live >= _max_open:
            if entry_type in self._COUNT_GATE_BYPASS_LIVE_EXCEPTIONS:
                # 2026-06-02 (rule:R3): LIVE intentional exception bypass.
                # Global open cap of 8 may be exceeded for user-declared LIVE
                # intentional exceptions. See _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS.
                self._add_log(
                    f"[LIVE_EXCEPTION_BYPASS] {entry_type} max_open bypass "
                    f"(live={_n_open_live}/{_max_open} total={_n_open}) → LIVE allowed"
                )
            elif _is_slot_shadow_eligible and _n_open < _shadow_max:
                _is_shadow = True
                _shadow_bypass_gates.append("max_open")
                self._add_log(
                    f"[SHADOW] max_open bypass: {entry_type} {mode} "
                    f"(live={_n_open_live}/{_max_open} total={_n_open}/{_shadow_max} → shadow)"
                )
            else:
                _block(f"max_open({_n_open_live}/{_max_open})"); return
        elif _is_shadow and _n_open >= _shadow_max:
            # 上流で shadow 化済みの行にも総数上限 (max_open + 8) を適用 (メモリ保護)。
            # live 候補ではないので `[SHADOW_BYPASS] max_open` marker は付けない。
            _block(f"max_open_shadow_cap({_n_open}/{_shadow_max})"); return
        if self._check_drawdown():
            _block("drawdown"); return

        # ── v7.0: Shadow Tracking — active_hours_utc バイパス ──
        # NOTE: _outside_active_hours は _tick() のローカル変数のため
        #       _tick_entry() 内で再計算が必要 (スコープ分離)
        _active_hours_cfg = cfg.get("active_hours_utc")
        _outside_active_hours = False
        if _active_hours_cfg is not None:
            _now_ah = datetime.now(timezone.utc)
            if not (_active_hours_cfg[0] <= _now_ah.hour <= _active_hours_cfg[1]):
                _outside_active_hours = True
        if _outside_active_hours:
            if _is_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("session_hours")
                self._add_log(
                    f"[SHADOW] Session bypass: {entry_type} {mode} (outside active_hours → shadow)"
                )
            else:
                _block(f"session_hours(outside_active)"); return

        # ── v6.5: MARKET_CLOSE Entry Prevention (セッション終了30分前の新規エントリー禁止) ──
        # MARKET_CLOSE損失の構造対策: 保有中にセッション終了 → 含み損確定を防止
        _now_mc = datetime.now(timezone.utc)
        _active_hrs = cfg.get("active_hours_utc")
        if _active_hrs is not None:
            _session_end_hour = _active_hrs[1]
            _minutes_to_end = (_session_end_hour - _now_mc.hour) * 60 - _now_mc.minute
            if 0 < _minutes_to_end <= 30:
                _block(f"market_close_30min(end={_session_end_hour}:00UTC)"); return

        # ── v6.5: Cross-pair Exposure Check (通貨集中リスク防止) ──
        # v9.0: Shadow trade のみ bypass — ExposureManagerはOANDA実弾専用リスク管理。
        # 2026-04-30 (rule:R3): 旧版は `_is_shadow_eligible` で gating していたため、
        # FORCE_DEMOTED/Sentinel 戦略が Live スロット空き時に normal Live で
        # OANDA 注文を出す経路でも 20k currency cap / same-direction 3件 cap を
        # 全バイパスしていた (実弾リスク漏洩)。実際に shadow flag が立った場合
        # のみ skip するのが正しい意図。
        if not _is_shadow:
            import os as _os_exp
            _exp_units_est = int(_os_exp.environ.get("OANDA_UNITS", "10000"))
            if _wg_entry:
                # 固定 1000u sentinel (pre-reg §3.1) — env 見積 10000u のままだと
                # 3 ペア同時 qualify (§2.4 で全執行が凍結) が 20k cap に誤衝突する。
                _exp_units_est = WEEKEND_GAP_FADE_UNITS
            _exp_ok, _exp_reason = self._exposure_mgr.check_new_trade(
                instrument, signal, _exp_units_est)
            if not _exp_ok:
                self._alert_mgr.alert_exposure_blocked(instrument, signal, _exp_reason)
                _block(f"exposure:{_exp_reason}"); return

        # ══════════════════════════════════════════════════════════════
        # ── v6.5 Phase 2: Range Sub-classification & MR Score Control ──
        # RANGE → SQUEEZE / WIDE_RANGE / TRANSITION サブ分類
        # MR戦略: SQUEEZE=ブロック, WIDE_RANGE=ブースト, TRANSITION=通過
        # ══════════════════════════════════════════════════════════════
        _RANGE_MR_STRATEGIES = {
            "bb_rsi_reversion", "macdh_reversal", "fib_reversal", "vol_surge_detector",
            "eurgbp_daily_mr",  # EUR/GBP 日足MR: レンジ極値フェード
            "dt_bb_rsi_mr",              # DT BB RSI MR: 15m BB%B+RSI14+Stoch 平均回帰 (Bollinger 1992)
            "dt_sr_channel_reversal",    # v8.1: DT SR Channel Reversal — TREND_BULL MR免除対象
        }
        _sig_regime_r = sig.get("regime", {})
        _regime_type_r = _sig_regime_r.get("regime", "") if isinstance(_sig_regime_r, dict) else ""
        _range_sub = _sig_regime_r.get("range_sub") if isinstance(_sig_regime_r, dict) else None
        _is_mr_entry = entry_type in _RANGE_MR_STRATEGIES

        # ── v6.5 Phase 0: vol_surge_detector momentum/climax 二面性解決 ──
        # vol_surge_detector は climax(MR) と momentum(TF) の2モードを持つ。
        # momentum モードはトレンド初動であり MR ではない →
        # SQUEEZE ブロック・BB_mid TP・SL widening 等の MR 専用調整から免除。
        # climax モードは MR → 従来通り全 MR ロジック適用。
        _is_vol_surge_momentum = False
        if _is_mr_entry and entry_type == "vol_surge_detector":
            _vs_reasons = sig.get("reasons", [])
            _is_vol_surge_momentum = any(
                "モメンタム初動" in str(r) for r in _vs_reasons
            )
            if _is_vol_surge_momentum:
                _is_mr_entry = False  # MR分類から除外 → 全MR専用調整をバイパス

        if _regime_type_r == "RANGE" and _is_mr_entry and _range_sub:
            if _range_sub == "SQUEEZE":
                self._add_log(
                    f"[REGIME] SQUEEZE detected — MR Blocked | "
                    f"{entry_type} {signal} {instrument} | "
                    f"bb_width_pct={_sig_regime_r.get('bb_width_pct', '?')}"
                )
                _block("regime_squeeze_mr"); return
            elif _range_sub == "WIDE_RANGE":
                _orig_conf_wr = confidence
                confidence = min(confidence + 5, 100)
                _orig_score_wr = sig.get("score", 0)
                sig["score"] = _orig_score_wr + 1.0
                self._add_log(
                    f"[REGIME] WIDE_RANGE detected — MR Score Boosted | "
                    f"{entry_type} {signal} {instrument} | "
                    f"Conf: {_orig_conf_wr}→{confidence} "
                    f"Score: {_orig_score_wr:+.1f}→{sig['score']:+.1f}"
                )
            # TRANSITION: no adjustment — standard evaluation continues

        # v6.5 Phase 0: vol_surge momentum が SQUEEZE を通過した場合のテレメトリ
        if _is_vol_surge_momentum and _range_sub == "SQUEEZE":
            self._add_log(
                f"[REGIME] SQUEEZE — vol_surge MOMENTUM bypassed MR block | "
                f"{signal} {instrument} | "
                f"bb_width_pct={_sig_regime_r.get('bb_width_pct', '?')} "
                f"squeeze_bars={_sig_regime_r.get('squeeze_bars', '?')}"
            )

        # ══════════════════════════════════════════════════════════════
        # ── v6.7: DT Trend-Following RANGE Regime Block ──
        # 本番実績: DT RANGE 74%発火 WR=25.7% (構造的負EV)
        # TREND_BULL WR=35.7% が唯一の収益レジーム
        # TF戦略はRANGEで構造的に失敗 → DT(15m)のみブロック
        # MR戦略 (orb_trap, htf_false_breakout, gbp_deep_pullback,
        #         squeeze_release_momentum) はブロック対象外
        # ══════════════════════════════════════════════════════════════
        _DT_TREND_STRATEGIES = {
            "sr_fib_confluence", "ema_cross", "sr_break_retest",
            "adx_trend_continuation", "lin_reg_channel", "trendline_sweep",
            "london_ny_swing", "turtle_soup", "jpy_basket_trend",
        }
        # M2 (2026-04-27, rule:R3): ELITE_LIVE / PAIR_PROMOTED は本 gate を免除。
        # 理由: pre-registered として 365日 BT STRONG 又は WF クロスTF stable を
        # 確認済み。regime safety net は混在で LIVE を封じ込めていた (M1 の
        # spread_sl_gate と同型)。詳細: lesson-trend-bull-gate-overblock-2026-04-27
        _regime_gate_exempt = (
            self._is_elite_live(entry_type, instrument)
            or (entry_type, instrument) in self._PAIR_PROMOTED
        )
        if (_base_mode == "daytrade"
                and _regime_type_r == "RANGE"
                and entry_type in _DT_TREND_STRATEGIES
                and not _regime_gate_exempt):
            if _is_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("regime_range_dt_tf")
                self._add_log(
                    f"[SHADOW] DT RANGE bypass: {entry_type} (TF in RANGE → shadow) | "
                    f"{signal} {instrument}"
                )
            else:
                self._add_log(
                    f"[REGIME] DT RANGE blocked: {entry_type} (TF strategy in RANGE) | "
                    f"{signal} {instrument} | "
                    f"range_sub={_range_sub}"
                )
                _block(f"regime_range_dt_tf({entry_type})")
                return

        # ── v8.0→v8.1: DT TREND_BULL TF戦略遮断（MR免除）──
        # TF戦略: N=17 WR=0% (ema_cross/sr_fib/sr_break — トレンド末期追っかけ)
        # MR戦略: N=3 WR=100% (dt_bb_rsi_mr/dt_sr_channel_reversal — 逆張り成功)
        # M2 (2026-04-27, rule:R3): negation form (`not _is_mr_entry`) から
        # 明示的 positive list (`_DT_TREND_STRATEGIES`) へ変更。RANGE gate と
        # 対称的に揃え、`_RANGE_MR_STRATEGIES` 未登録の MR-style 戦略
        # (streak_reversal 等) と ELITE_LIVE / PAIR_PROMOTED の過剰 block を解消。
        # streak_reversal × USD_JPY (PAIR_PROMOTED): Live N=0 / Shadow N=4 だった
        # 主因。session_time_bias / gbp_deep_pullback (ELITE) も同根因。
        if (_base_mode == "daytrade" and _regime_type_r == "TREND_BULL"
                and entry_type in _DT_TREND_STRATEGIES
                and not _regime_gate_exempt):
            if _is_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("regime_trend_bull_dt_tf")
                self._add_log(
                    f"[SHADOW] DT TREND_BULL TF bypass: {entry_type} "
                    f"(TF in TREND_BULL WR=0% → shadow) | {signal} {instrument}"
                )
            else:
                _block(f"regime_trend_bull_dt_tf({entry_type})")
                return

        # ── v8.6: GBPアジアセッション除外 — フラッシュクラッシュ対策 ──
        # BIS 2017: 2016/10/7 GBP 9%暴落(アジア早朝)。2022/9にも4.5%急落
        # アジア時間帯(UTC 21-06)はGBPの流動性が極端に低い
        # Spread/SL Gateでは防げないテールリスク → 静的ブロック（原則#3の例外）
        _now_h = datetime.now(timezone.utc).hour
        if "GBP" in instrument and (_now_h >= 21 or _now_h < 6):
            # 2026-08-12 (rule:R3 zero-fire forensic): sweep_reversion_eurgbp_late は
            # cell 定義 (LATE 21-24 UTC × EUR_GBP) がこのブロック帯に 100% 内包される。
            # 7月は上流 HTF Hard Block → HTF_BLOCK_SHADOW_RESCUE 経由で shadow row が
            # 残っていたが、EUR_GBP の HTF regime が range 化して HTF block が外れた
            # 07-16 以降は本 gate の hard block (_block+return) に落ち、行が一切残らず
            # P-S1(a) トリガ (unique N>=10) の分母が silent 枯渇した (実測: 07-26/07-29/
            # 08-06/08-09 の 4 イベント消失、Render logs で 07-29/08-06 の
            # SENTINEL_BLOCK_DIAG gbp_asia_flash_crash を確認)。4原則#3 (Shadow 蓄積は
            # 削らない) 違反の構造バグにつき、当該 cell のみ shadow 退避 (is_shadow=1、
            # OANDA 送信なし — live 例外は P-S1(a) Option B の user 決裁事項のまま)。
            # 詳細: knowledge-base/wiki/analyses/sweep-zero-fire-forensic-2026-08-12.md
            _gbp_asia_shadow_rescue = (
                (entry_type, instrument) in self._GBP_ASIA_SHADOW_RESCUE_CELLS
            )
            if not _is_shadow_eligible and not _gbp_asia_shadow_rescue:
                _block(f"gbp_asia_flash_crash(UTC{_now_h})")
                return
            else:
                _is_shadow = True
                _shadow_bypass_gates.append("gbp_asia_flash_crash")
                self._add_log(
                    f"[SHADOW] GBP Asia bypass: {entry_type} (flash crash zone → shadow)"
                )

        if confidence < self._params["confidence_threshold"]:
            _block(f"conf<{self._params['confidence_threshold']}(was:{confidence})"); return

        # ── 重複エントリー防止 ──
        # (Pre) Cross-thread reservation: 並行モードスレッドが同一(entry_type,instrument,direction)を
        # 同時刻に評価し、各々 get_open_trades() で「open なし」と判定して両者 INSERT する
        # race condition を防ぐ。DB を介さず in-memory + self._lock で即時判定。
        # 観測実例: vol_spike_mr 389/390 (0.0002s), sr_fib_confluence 360/361 (0.0002s),
        #           intraday_seasonality 436/437 (6s), stoch_trend_pullback 183/184 (35s)
        # rule:R3 (2026-04-30): shadow_emit 経路と key 空間共有のため
        # _maybe_reserve_signal_emit() に集約。詳細: lesson-shadow-emit-dedup-2026-04-30
        # rule:R3 (2026-05-03): TF-aware window — 60s default leaked 15m/5m bar
        # re-emits (audit found 318 violations across 28 combos pre-fix).
        # rule:R3 (2026-07-06): order-layer per-bar dedup. DaytradeEngine /
        # HourlyEngine are rebuilt every poll, so strategy instance guards are
        # live-dead. This guard keys on closed bar identity and is shared by
        # primary and shadow emit paths; shadow bypasses do not bypass it.
        _primary_window = self._tf_to_window_sec(tf)
        _signal_bar_ts = sig.get("_closed_bar_ts") or sig.get("bar_ts")
        _bar_dedup_key = self._maybe_reserve_order_bar_emit(
            entry_type,
            instrument,
            signal,
            _signal_bar_ts,
            tf=tf,
            mode=mode,
            _path="primary",
        )
        if _bar_dedup_key is not None:
            _first_block = self._order_bar_first_block_reason(_bar_dedup_key)
            self._add_log(
                f"[ORDER_BAR_DEDUP] blocked {entry_type} {instrument} "
                f"{signal}: bar_ts={_bar_dedup_key[3]}"
                + (f" first_block={_first_block}" if _first_block else "")
            )
            return
        _reserved_bar_ts = self._normalize_order_bar_ts(_signal_bar_ts)
        if _reserved_bar_ts:
            _order_bar_reserved_key = (entry_type, instrument, signal, _reserved_bar_ts)
        _dedup_age = self._maybe_reserve_signal_emit(
            entry_type, instrument, signal,
            window_sec=_primary_window, _path="primary",
        )
        if _dedup_age is not None:
            if entry_type in self._COUNT_GATE_BYPASS_LIVE_EXCEPTIONS:
                # 2026-06-02 (rule:R3): LIVE intentional exception bypass.
                # Same entry_type can re-fire within the dedup window for
                # user-declared LIVE intentional exceptions. M15 cadence makes
                # this rare in practice. See _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS.
                self._add_log(
                    f"[LIVE_EXCEPTION_BYPASS] {entry_type} recent_emit bypass "
                    f"({int(_dedup_age)}s<{_primary_window}s) → LIVE allowed"
                )
            elif _is_shadow_eligible_full:
                _is_shadow = True
                _shadow_bypass_gates.append("recent_emit")
                self._add_log(
                    f"[SHADOW] recent_emit bypass: {entry_type} "
                    f"({int(_dedup_age)}s<{_primary_window}s → shadow)"
                )
            else:
                _block(f"recent_emit({entry_type},{int(_dedup_age)}s<{_primary_window}s)")
                return
        # (A) 同価格帯ブロック（モード別: scalp=1.0pip, DT=5pip, other=3pip）
        # scalp: 1.5→1.0pip (エントリー機会増), DT: 1.5→5pip (マシンガン防止)
        _is_jpy = "JPY" in instrument
        _is_jpy_or_xau = _is_jpy or "XAU" in instrument
        if _is_jpy_or_xau:
            _same_price_dist = {"scalp": 0.010, "daytrade": 0.050}.get(_base_mode, 0.03)
        else:
            _same_price_dist = {"scalp": 0.00010, "daytrade": 0.00050}.get(_base_mode, 0.00030)
        _blocked_same_price = False
        for t in mode_trades:
            if abs(t["entry_price"] - current_price) < _same_price_dist:
                _blocked_same_price = True
                break
        if _blocked_same_price:
            _ec_eligible, _ec_id = self._edge_cell_eligible_at_pre_block(
                entry_type=entry_type,
                instrument=instrument,
                direction=signal,
                entry_time=_entry_time,
                v2_regime=_v2_regime or "",
                mtf_gate_action="",
            )
            if _ec_eligible:
                _is_shadow = True
                self._add_log(
                    f"[SAME_PRICE] edge cell {_ec_id} bypass: "
                    f"{entry_type} x {instrument} marked shadow, will flip live"
                )
            else:
                _block(f"same_price_{_same_price_dist*100:.0f}pip")
                return
        # (B) 同方向ポジション上限 — モードクラス×通貨ペア別制限で暗黙制御
        # scalp:2本/DT:1本なので、同価格帯チェックで十分

        # ══════════════════════════════════════════════════════════════
        # ── エントリー理由の品質ゲート ──
        # 「なぜここでエントリーするのか」が明確な場合のみ通す
        # ══════════════════════════════════════════════════════════════
        reasons = sig.get("reasons", [])

        # 明確な技術的根拠を持つエントリータイプ
        # 2026-04-03 FXアナリストレビューで33→9戦略に統廃合
        QUALIFIED_TYPES = {
            # ═══ スキャルプ (9戦略) ═══
            "bb_rsi_reversion",      # BB+RSI平均回帰 — 主力 (318t WR59% EV+0.26)
            "macdh_reversal",        # MACD-H方向転換 — ライブEV正 (171t WR59% EV+0.21)
            "stoch_trend_pullback",  # Stochトレンドプルバック — 最高効率 (85t WR64% EV+0.59)
            "bb_squeeze_breakout",   # BBスクイーズブレイクアウト (5t WR60% EV+1.08)
            "london_breakout",       # ロンドン開場ブレイクアウト 07-09UTC
            "tokyo_bb",              # 東京BB（金曜ブロック）
            "mtf_reversal_confluence",  # MTF RSI+MACD一致（ライブ専用）
            "fib_reversal",          # フィボ38.2-61.8%反発 — BB中央補完 (BT 61t WR57% EV+0.29)
            "ema_pullback",          # EMAプルバック反発 — BB中央帯でも発火 (FXアナリスト推奨新戦略)
            "session_vol_expansion",  # SVE: EUR/USD ロンドンオープン圧縮ブレイク (2026-04-04)
            "vol_momentum_scalp",    # VolMomスキャルプ: ADX+OBV+VWAP順張り (2026-04-07)
            "ema_ribbon_ride",       # EMAリボンライド: EMA9/21/50リボン順張り (2026-04-07)
            "gold_pips_hunter",      # ゴールドPipsハンター: XAU専用スキャルプ (2026-04-07)
            "london_shrapnel",       # LDN異常ヒゲ反転 EUR/GBP専用 (2026-04-07)
            "vol_surge_detector",    # 出来高急増ブレイクアウト (2026-04-07)
            "confluence_scalp",      # Triple Confluence + MSS (UTC 12-17, HTF Hard Block) (2026-04-07)
            # v7.0 Sentinel再有効化 — デモデータ蓄積で再検証 (2026-04-09)
            "v_reversal",            # V字反転 — Sentinel蓄積中
            "trend_rebound",         # トレンドリバウンド — Sentinel蓄積中
            "sr_channel_reversal",   # SRチャネル反転 — Sentinel蓄積中
            "engulfing_bb",          # 包み足+BB — Sentinel蓄積中
            "three_bar_reversal",    # 三本足反転 — Sentinel蓄積中
            "ema_trend_scalp",       # EMAトレンドスキャルプ — Sentinel蓄積中
            # 2026-04-29: 教科書的 MTF 15m→5m→1m カスケード scalp 2 戦略 (rule:R1, Sentinel)
            "mtf_trend_follow_scalp",   # MTF 順張り USD_JPY/EUR_USD low-spread hour only
            "mtf_counter_trend_scalp",  # MTF 逆張り 5m BB%B+RSI div → 固定小幅 TP
            # 2026-04-30: 別軸 — spread_gate 最上位 + 15m regime classifier + 既存戦略継承 (rule:R1, Sentinel)
            "mtf_regime_trend_cascade_scalp",   # regime classifier → trend cell → ema_pullback 継承 (enabled)
            # "mtf_regime_range_cascade_scalp", # range cell → bb_rsi 継承 (enabled=False, deprecated v1)
            # 2026-04-30: MA-Generic Family v1 (ma_generic_family_v1, rule:R1) — USD_JPY 限定
            # v1b は Shadow 稼働 (BT 180d Tokyo/NY 6/6 PASS), v1a/c/d は __init__.py で
            # REDESIGN_PENDING (登録のみ、エンジン未投入)
            "ma_trend_perfect",                 # v1b: H1+M15 大循環 + M5 EMA21 再ブレイク順張り (active)
            "ma_mr_hybrid",                     # v1a-rev: M15 短期 × M5 過熱 MR (REDESIGN)
            "ma_regime_switch",                 # v1c-rev: ATR percentile regime classifier (REDESIGN)
            "bb_rsi_ema_aligned",               # v1d-rev: bb_rsi + ADX>=30 + Gold Hours (REDESIGN)
            # DISABLED (FXアナリストレビュー 2026-04-03):
            # "ihs_neckbreak",       # 廃止: 1m足でパターン認識不適
            # "sr_touch_bounce",     # 廃止: BT結果なし, sr_fib(15m)と重複
            # "rsi_divergence_sr",   # 廃止: EV=-0.607
            # v1互換6種:            # 全廃止: BT結果なし, v2と機能重複
            # "sr_bounce", "ob_retest", "bb_bounce",
            # "donchian", "reg_channel",

            # ═══ デイトレ (2戦略) ═══
            "sr_fib_confluence",     # SR+フィボ合流 — DT主力 (229t WR73% EV+0.50)
            "ema_cross",             # EMAクロスリテスト (39t WR77% EV+0.64)
            "htf_false_breakout",    # FBF: 1H SR False Breakout Fade (2026-04-04)
            "london_session_breakout",  # LSB: アジア→ロンドンブレイクアウト (2026-04-04)
            "tokyo_nakane_momentum",  # TNM: 仲値リバーサル BUY専用 (2026-04-04)
            "adx_trend_continuation",  # ADX TC: トレンド押し目/戻り目 (2026-04-04)
            "sr_break_retest",           # SBR: SR Break & Retest (2026-04-05)
            "lin_reg_channel",           # LRC: Linear Regression Channel (2026-04-05)
            "orb_trap",                      # ORB Trap: Opening Range Fakeout Reversal (2026-04-05)
            "london_close_reversal",         # LCR: London Close Wick Reversal (DISABLED)
            "london_close_reversal_v2",      # LCR v2: H-2026-04-22-005 UTC 20:30-21:00 push+RSI極値 (Sentinel)
            "gbp_deep_pullback",             # GBP Deep PB: BB-2σ/EMA50 deep pullback (2026-04-05)
            "turtle_soup",                   # Turtle Soup: Liquidity Grab Reversal (Phase 5, 2026-04-05)
            "trendline_sweep",               # TL Sweep: Trendline Sweep Trap (Phase 5, 2026-04-05)
            "inducement_ob",                 # IOB: Inducement & Order Block Trap (Phase 5, 2026-04-05)
            "dual_sr_bounce",                # SR Bounce: legacy compute_signal SR回帰 (2026-04-07)
            "london_ny_swing",               # LDN-NYスイング: クロスセッション順張り (2026-04-07)
            "jpy_basket_trend",              # JPYバスケットトレンド: 円通貨連動 (2026-04-07)
            "gold_vol_break",                # ゴールド出来高ブレイク: XAU DT専用 (2026-04-07)
            "gold_trend_momentum",           # ゴールドトレンドモメンタム: XAU EMA21 PB 順張り (Baur 2010) — Sentinel蓄積中
            "liquidity_sweep",               # v8.2: 流動性スイープ: ウィック構造ストップ狩りリバーサル (Osler 2003) — Sentinel蓄積中
            # v8.5: 学術文献リサーチ6新エッジ (2026-04-12)
            "session_time_bias",             # セッション時刻バイアス: 自国時間帯通貨減価 (Breedon & Ranaldo 2013)
            "gotobi_fix",                    # 五十日仲値Fix: USD/JPY BUY (Bessho 2023, Ito & Yamada 2017)
            "london_fix_reversal",           # ロンドンFixリバーサル: Fix前→Fix後反転 (Krohn 2024)
            "vix_carry_unwind",              # VIXキャリー巻戻し: VIX急騰→JPY long (Brunnermeier 2009)
            "xs_momentum",                   # クロスセクション通貨モメンタム (Menkhoff 2012, Eriksen 2019)
            "xs_momentum_rsi",               # XS Momentum + H1 RSI direction filter (USD_JPY Live, 2026-05-13)
            "macd_rsi_pullback",             # MACD hist_dir + H1 RSI 60/40 pullback (USD_JPY 1H, TV 3.5y +EV, SCALP_SENTINEL 2026-05-14)
            "price_shock_reversion",         # Price-Shock Reversion Phase B-1 shadow candidates (AUD/NZD surface)
            "hmm_regime_filter",             # HMMレジームフィルター: 防御オーバーレイ (Nystrup 2024)
            # v8.8: 生データアルファマイニング (2026-04-12)
            "vol_spike_mr",                  # Vol Spike MR: 3x range spike → fade (BT JPY PF=1.92)
            "doji_breakout",                 # Doji Breakout: 3連続doji → breakout follow
            # v8.9: 統計的エッジ戦略 (Bonferroni p<0.000287, 174 hypotheses)
            "ny_close_reversal",             # NYクローズ時間帯バイアス: UTC 20-22 directional bias
            "streak_reversal",               # 連続足反転: 3-5 streak → reversal (USD_JPY)
            "vwap_mean_reversion",           # VWAP-2σ回帰: Price below/above VWAP-2σ → bounce
            # v7.0 Sentinel再有効化 — デモデータ蓄積で再検証 (2026-04-09)
            "post_news_vol",                 # PNV: 指標後ボラ — Sentinel蓄積中
            "dt_fib_reversal",               # DTフィボ反転 — Sentinel蓄積中
            "dt_sr_channel_reversal",        # DT SR/チャネル反転 — Sentinel蓄積中
            "ema200_trend_reversal",         # EMA200トレンド反転 — Sentinel蓄積中
            "squeeze_release_momentum",      # SRM v3: BBスクイーズ解放 — Sentinel蓄積中
            "eurgbp_daily_mr",               # EUR/GBP 日足MR — Sentinel蓄積中
            "dt_bb_rsi_mr",                  # DT BB RSI MR: 15m平均回帰 — Sentinel蓄積中
            # v9.1: Alpha探索戦略 (2026-04-16)
            "intraday_seasonality",          # Alpha#1: 日中リターン季節性 (Breedon & Ranaldo 2013)
            "wick_imbalance_reversion",      # Alpha#2: ヒゲ不均衡平均回帰 (Osler 2003)
            "atr_regime_break",              # Alpha#3: ATRレジーム転換ブレイクアウト (Engle 1982)
            # v9.x: T3 Tokyo Range Breakout (2026-04-23) — Minimum Live USD_JPY BUY-only
            "tokyo_range_breakout_up",       # Andersen-Bollerslev 1997 + WFA STABLE_EDGE (OOS WR=74.5%)
            # 2026-04-27 R-A: Pre-reg LOCK 2 戦略実装 (Phase 3 BT K=7 universe 完全化)
            "pullback_to_liquidity_v1",      # TF Structural: HTF×M15 pullback×liquidity rejection (Moskowitz 2012)
            "asia_range_fade_v1",            # MR Structural: UTC 02-06 range fade with rejection (Lo & MacKinlay 1988)
            # 2026-04-27 SR Anti-Hunt 二段構え (前セッション WIP, Shadow 5 majors 全走で蓄積中)
            "sr_anti_hunt_bounce",           # SR Anti-Hunt Bounce: KDE+hunt-aware SL
            "sr_liquidity_grab",             # SR Liquidity Grab: SMC post-hunt reversal
            "sr_weighted_bounce",            # SR Weighted Bounce v1: heavy wall + composite weight gate (Shadow-only 2026-05-13)
            "sr_weighted_break",             # SR Weighted Break v1: heavy wall breakout retest (Shadow-only 2026-05-13, break family pair)
            "cpd_divergence",                # CPD Divergence: EUR/GBP correlation breakdown (前セッション WIP, Sentinel)
            "vdr_jpy",                       # VDR JPY: yield differential rotation (前セッション WIP, Sentinel)
            "vsg_jpy_reversal",              # VSG JPY Reversal: vol surge reversal (前セッション WIP, Sentinel)
            # 2026-04-27 Phase 5: Bonferroni-significant 統計エッジ (前セッション WIP, Sentinel)
            "rsk_gbpjpy_reversion",          # RSK GBP_JPY: realized skewness reversion (Bonferroni 13通過)
            "mqe_gbpusd_fix",                # MQE GBP_USD: month-end fix reversal (Bonferroni 3通過, WR 69.8%)
            # 2026-04-28 Phase 8 Track A 3-way interaction discovery (Sentinel override)
            "pd_eurjpy_h20_bbpb3_sell",      # EUR_JPY hour=20 bbpb=3 SELL (training Wilson_lo=0.521, holdout EV=+2.14p, override)
            # 2026-05-20 Kalman D7 3-spec trend-follow portfolio (USDJPY M15, regime-bound)
            "kalman_d7_po_dn_flip",          # v17: PF=3.866 BT, max winner ride
            "kalman_d7_ema75_break",         # v18f: PF=2.087 BT, balanced
            "kalman_d7_trail_atr",           # v18e: PF=1.181 BT, high WR + tight trail
            # 2026-05-26: Pivot Detector v2.5 — EUR_USD M15 Long-Only Mean-Reversion
            # LIVE intentional exception (Path B, Rule 1 override per user judgment)
            # TV OOS PF 1.544, WR 64.29%, N=28, Wilson_lo ≈ 0.46
            "pivot_detector_v2_5",
            # 2026-05-28: ZZ Pivot v60 + SizeReduce — EUR_USD M15 MR at Trend Extreme
            # LIVE intentional exception (Path B / Rule 1 override per user judgment)
            # Dual entry_type for SizeReduce: zz_pivot_v60_sr (1.0x) / zz_pivot_v60_sr_lo (0.5x)
            # TV 1y OOS PF 1.294 (SizeReduce), WFO 3/3 directional wins (p=0.125 not sig.)
            "zz_pivot_v60_sr",
            "zz_pivot_v60_sr_lo",
            # DISABLED (FXアナリストレビュー):
            # "ihs_neckbreak",       # 廃止: 2t EV≒0, 低頻度
            # "dual_sr_breakout",    # 廃止: 未評価

            # ═══ 1H Breakout — HourlyEngine (v5.0) ═══
            # 2026-05-18 Phase B-1: Price-Shock Reversion Tier 1 (Shadow-only, rule:R1)
            "price_shock_rev_eur_gbp_h1_long",   # EUR_GBP H1 1%-shock LONG horizon=3 Q5 (BT N=239 WR=72.8%)
            "price_shock_rev_eur_aud_h1_long",   # EUR_AUD H1 1%-shock LONG horizon=12 Q5 (BT N=262 WR=67.6%)
            "price_shock_rev_usd_cad_h1_long",   # USD_CAD H1 1%-shock LONG horizon=3 Q5 (BT N=247 WR=66.4%)
            "price_shock_rev_nzd_jpy_h1_long",   # NZD_JPY H1 1%-shock LONG horizon=12 Q5 (BT N=303 WR=64.0%)
            "price_shock_rev_aud_jpy_h1_long",   # AUD_JPY H1 1%-shock LONG horizon=12 ALL (BT N=426 WR=63.8%)
            "keltner_squeeze_breakout",      # KSB: EUR専用, WR=50% RR=2.0
            "donchian_momentum_breakout",    # DMB: 両ペア, EUR WR=50% / JPY WR=35%
            # 2026-06-08 SHADOW (rule:R1, LIVE は意図的例外 pending): USDJPY carry+cost-push
            # dip-buy。現レジーム(155-160介入天井+上ドリフト)順張り。TV H4 BT 90.9%WR/PF4.35/
            # tail-cap-2円。N<30 単一レジーム=sanity止まり。card: strategies/usdjpy_carry_dip_accumulator
            "usdjpy_carry_dip_accumulator",  # USD_JPY H1 dip-buy LONG, ceiling 159.5, SL-1.5/TP+0.8円
            # 2026-06-12 LIVE (rule:R1 意図的例外, user判断): EUR_GBP LATE thin-session
            # stop-hunt 戻り BUY。12y-first grid scan (m=1728) 唯一の Bonferroni 生存
            # (N=543 WR=59.7% +6.22p t=4.46, WFO全fold正, 年次11/13)。反証3/3通過。
            # MIN lot 1000u + env SWEEP_REVERSION_EURGBP_LIVE_ENABLE 制御 + pre-reg LOCK。
            # card: strategies/sweep_reversion_eurgbp_late / decision: sweep-reversion-eurgbp-late-live-2026-06-12
            "sweep_reversion_eurgbp_late",   # EUR_GBP 15m LATE(21-24UTC) low-sweep reclaim BUY, 12h time-stop
            # 2026-06-12 Hull x Donchian FADE (rule:R1 LIVE 意図的例外, user判断 — Claude直接実装/Codexレビューのみ)。
            # EUR_USD M15 圧縮ゲート二重確認フェード。holdout 2022-2026 忠実度BT: N=1833
            # WR78.0% net+1.342p PF1.191 p=0.0005 (spread0.6p込, L/S両side正)。
            # card: strategies/hull_donchian_fade / memory: project_hull_donchian_fade_15m_2026_06_12
            "hull_donchian_fade",            # EUR_USD M15 fade, TP=basis/SL=4xATR/hold<=96bar
            # 2026-07-24 weekend_gap_fade (rule:R1 pre-reg LOCK, user 承認 option b):
            # 日曜 open 初バー gap fade、{EUR_USD, USD_JPY, AUD_USD} 固定 1000u、
            # +4h horizon exit / disaster SL 150p / TP なし / spread cap 10.0p。
            # OOS arm B PASS N=177 gross+15.60p weekend-block p<1e-4 (凍結統計)。
            # card: strategies/weekend_gap_fade / decision: weekend-gap-stage2-execution-prereg-2026-07-24
            "weekend_gap_fade",
            # 2026-09-10 stage-1 構造的 shadow-only 登録 (rule:R1, user 承認
            # 2026-09-10, packet: rnb-support-bounce-r1-packet-2026-09-10)。
            # 2026-04-05 db5e3e4c の登録漏れ解消 — mode rnb_usdjpy は
            # shadow_only=True のため本登録で開くのは shadow 観測レーンのみ
            # (OANDA 送信は _mode_is_shadow_only 3 点 block で構造的にゼロ)。
            # 365d ablated BT N=126 net+0.04p NS = live 昇格根拠なし。
            # forward LOCK: rnb-support-bounce-shadow-forward (first look
            # shadow N>=41 or 2027-01-15) / R2 demote gate:
            # tools/rnb_shadow_demote_gate.py (N>=30 ∧ Wilson_hi<42.9%)。
            "rnb_support_bounce",   # RNB USD/JPY 15m BUY-only (shadow-only)
        }

        # 弱い理由のエントリータイプ（追加条件が必要）
        # ema_cross: BT 147t WR=72.8% → QUALIFIED に昇格（ADX+EMA整合はapp.py側で制御済み）
        CONDITIONAL_TYPES = set()

        # 完全ブロック（理由なしエントリー）
        BLOCKED_TYPES = {
            "unknown",        # 理由不明
            "momentum",       # スコアのみ、具体的根拠なし
            "wait",           # WAITシグナル
        }

        if entry_type in BLOCKED_TYPES:
            _block(f"blocked_type:{entry_type}"); return

        if entry_type in CONDITIONAL_TYPES:
            sig_adx = sig.get("indicators", {}).get("adx", 0)
            confirmed_count = sum(1 for r in reasons if "✅" in r)
            if not sig_adx or sig_adx < 20:
                _block(f"cond_adx<20:{entry_type}"); return
            if confirmed_count < 2:
                _block(f"cond_reasons<2:{entry_type}"); return

        if entry_type in QUALIFIED_TYPES:
            confirmed_count = sum(1 for r in reasons if "✅" in r)
            if confirmed_count < 1:
                _block(f"no_confirm:{entry_type}"); return

        # ── bb_rsi / macdh 排他制御 ──
        # 相関0.65: 同一環境で同時発火→SLカスケードの原因
        # 同方向で直近3分以内にどちらかがエントリー済みなら他方をブロック
        _mutual_excl = {"bb_rsi_reversion", "macdh_reversal"}
        if entry_type in _mutual_excl:
            _other = _mutual_excl - {entry_type}
            _me_cutoff = datetime.now(timezone.utc) - timedelta(seconds=180)
            for _ot in open_trades:
                if (_ot.get("entry_type") in _other
                    and _ot.get("instrument", "USD_JPY") == instrument
                    and _ot.get("direction") == signal):
                    try:
                        _ot_time = datetime.fromisoformat(_ot.get("entry_time", ""))
                        if _ot_time.tzinfo is None:
                            _ot_time = _ot_time.replace(tzinfo=timezone.utc)
                        if _ot_time > _me_cutoff:
                            _block(f"mutual_excl({entry_type}_vs_{_ot.get('entry_type')})")
                            return
                    except Exception:
                        pass

        # 2026-05-18: EUR base shock 戦略間の同時ポジション 1 個までに制限。
        # Live activation v2 後も Live/Shadow を問わず同じ lock を適用する。
        _eur_base_lock = self._eur_base_shock_lock_reason(entry_type, open_trades)
        if _eur_base_lock:
            _block(_eur_base_lock)
            return

        if entry_type not in QUALIFIED_TYPES and entry_type not in CONDITIONAL_TYPES:
            _block(f"unknown_type:{entry_type}"); return

        from modules.learning_engine import SMC_PROTECTED
        if entry_type in self._params["entry_type_blacklist"] and entry_type not in SMC_PROTECTED:
            _block(f"blacklisted:{entry_type}"); return

        # ── クールダウン（BT統一: 前ポジ決済後1バー分）──
        # BT: COOLDOWN=1バー。本番もBTと同一の1バー分に統一
        # 根拠: BT COOLDOWN=1bar → DT 15m=900s, 1H=3600s
        # 旧設定(DT=30s)ではBT比30倍速で再エントリー → WR 62.2%→40% の乖離原因
        # 2026-04-30 (rule:R3): pair/direction/shadow 別 key で lookup。
        # USD_JPY scalp の SL 直後に EUR_USD scalp や 反対方向 entry を
        # 巻き添えに止めない。連敗カウンタの direction-aware と整合。
        _ex_age = self._get_cooldown_age(mode, instrument, signal, is_shadow=_is_shadow)
        if _ex_age is not None:
            _cooldown_sec = {"scalp": 60, "scalp_5m": 300, "daytrade": 900, "daytrade_1h": 3600, "swing": 14400}.get(_base_mode, 60)
            if _ex_age < _cooldown_sec:
                _block(f"cooldown({int(_ex_age)}s/{_cooldown_sec}s)"); return

        # ── 時間帯フィルター: BT統一 = 制限なし ──
        # BTは時間帯制限なしで WR=56.2%。1本逐次処理なら時間帯問わず利益出る
        # (シグナル関数側のセッションフィルターは維持)

        # ── 連敗制御: 同方向N連敗で一時停止 ──
        max_cl = self._params.get("max_consecutive_losses", 3)
        mode_cl = self._consec_losses.get(mode, {})
        if mode_cl.get(signal, 0) >= max_cl:
            _block(f"consec_loss({mode_cl.get(signal,0)})"); return

        # ── 全方向サーキットブレーカー: 30分以内にN回負けでモード一時停止 ──
        # 本番実績: DT 12連敗(-101pip)を防止するための安全装置
        _cb_limits = {"scalp": 4, "daytrade": 3, "daytrade_1h": 2, "swing": 2}
        _cb_max = _cb_limits.get(_base_mode, 3)
        _cb_window = timedelta(minutes=30)
        _cb_cutoff = datetime.now(timezone.utc) - _cb_window
        _cb_recent = [t for t in self._total_losses_window
                      if t[0] > _cb_cutoff and t[1] == mode]
        if len(_cb_recent) >= _cb_max:
            _cb_total_loss = sum(t[2] for t in _cb_recent)
            _block(f"circuit_breaker({len(_cb_recent)}losses/{_cb_max}max_in_30min, total={_cb_total_loss:+.1f}pip)")
            return

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策①: クロス戦略カスケードクールダウン ──
        # 本番実績: 同価格帯で4戦略同時発火→全滅(-17.1pip/11分)
        # 同一通貨ペアでSL_HITが発生した場合、全戦略に短期クールダウン適用
        # scalp: 90s, DT: 180s（同価格帯の反復エントリーを防止）
        # ══════════════════════════════════════════════════════════════
        _cascade_cd = {"scalp": 45, "scalp_5m": 300, "daytrade": 90, "daytrade_1h": 300, "swing": 600}.get(_base_mode, 60)  # v7.0: scalp 90→45s (1min足1本分未満、SL_HIT後の再攻撃を加速)
        _cascade_cutoff = datetime.now(timezone.utc) - timedelta(seconds=_cascade_cd)
        _recent_sl_same_inst = [h for h in self._sl_hit_history
                                if h[0] > _cascade_cutoff and h[1] == instrument]
        if _recent_sl_same_inst:
            _last_sl = _recent_sl_same_inst[-1]
            _sl_age = (datetime.now(timezone.utc) - _last_sl[0]).total_seconds()
            _block(f"cascade_cd({instrument},{_last_sl[2]},SL {int(_sl_age)}s ago/{_cascade_cd}s)")
            return

        # ══════════════════════════════════════════════════════════════
        # ── セッション×ペア除外フィルター (461t監査) ──
        # 統計的にエッジ消滅を確認したセグメントをOANDA連携・デモ共にブロック
        # EUR_GBP全セッション: WR=11.1%(N=9), 全損-29.9p
        # EUR_USD_Tokyo(UTC0-7): WR=20.4%(N=54), -62.9p
        # EUR_USD_Late_NY(UTC17+): WR=9.5%(N=21), -25.8p
        # コントラリアン検証済み: spread二重控除後 -1.1p → 逆張りもエッジなし
        # ══════════════════════════════════════════════════════════════
        _utc_hour = datetime.now(timezone.utc).hour
        # ── 2026-09-02 (rule:R1): 静的 hour block class exemption ──
        # min-lot carve-out 契約群 (= _STATIC_HOURBLOCK_CLASS_EXEMPT、1000u 固定 +
        # 各 binding R2 registry) は静的 hour/session block を免除する。demoted
        # tier は fail-closed で対象外。免除発火時は [HOURBLOCK_CLASS_EXEMPT]
        # marker を reasons に永続し、registry `hourblock-class-exempt-r2-rollback`
        # (marker 付き live N>=10 ∧ pooled EV<0 → 撤去) が読む。marker は本免除で
        # 通過した行だけに付く — block 帯外の同戦略トレードは母集団に入らない。
        _hourblock_class_exempt = (
            entry_type in self._STATIC_HOURBLOCK_CLASS_EXEMPT
            and not _is_demoted_tier
        )

        def _hourblock_exempt_pass(label: str) -> None:
            """Record a class-exemption pass-through (reader: R2 rollback trigger)."""
            _marker = (
                f"[HOURBLOCK_CLASS_EXEMPT] {label} 通過 "
                f"(min-lot carve-out class, R1 2026-09-02)"
            )
            if isinstance(reasons, list):
                reasons.append(_marker)
            self._add_log(
                f"[HOURBLOCK_CLASS_EXEMPT] {entry_type} {label} {instrument} "
                f"→ 静的 hour block 免除 (min-lot class)"
            )

        # v6.7: eurgbp_daily_mr は日足MR戦略 → EUR_GBP全停止をバイパス (Sentinel)
        # 2026-06-12 Codex review Critical#1: sweep_reversion_eurgbp_late を追加。
        # 未追加だと EUR_GBP 全停止 gate が env LIVE override より先に return し、
        # 戦略が一切発火しない (live どころか shadow にも届かない経路があった)。
        _EURGBP_DAILY_MR_WHITELIST = {"eurgbp_daily_mr", "price_shock_rev_eur_gbp_h1_long",
                                      "sweep_reversion_eurgbp_late"}
        if instrument == "EUR_GBP" and entry_type not in _EURGBP_DAILY_MR_WHITELIST:
            if _is_shadow_eligible_full:
                _is_shadow = True
                _shadow_bypass_gates.append("session_pair(EUR_GBP)")
                self._add_log(
                    f"[SHADOW] session_pair bypass: {entry_type} "
                    f"(EUR_GBP全停止 WR=11% → shadow)"
                )
            else:
                _block(f"session_pair(EUR_GBP全停止,WR=11%)")
                return
        if instrument == "EUR_USD":
            if _utc_hour < 7:  # Tokyo
                if _hourblock_class_exempt:
                    _hourblock_exempt_pass(f"EUR_USD_Tokyo_H{_utc_hour}")
                elif _is_shadow_eligible_full:
                    _is_shadow = True
                    _shadow_bypass_gates.append("session_pair(EUR_USD_Tokyo)")
                    self._add_log(
                        f"[SHADOW] session_pair bypass: {entry_type} "
                        f"(EUR_USD_Tokyo WR=20% → shadow)"
                    )
                else:
                    _block(f"session_pair(EUR_USD_Tokyo,WR=20%)")
                    return
            # 2026-07-24 weekend_gap_fade 免除: 日曜 open (21:0x / 冬 22:0x UTC)
            # は定義上 Late-NY 窓内。pre-reg §2.4 は「cap スキップのみが正当な
            # 未執行」と凍結しており、この静的セッションフィルタで live を
            # 落とすと estimand 違反 (T8 silent-drop 教訓と同型)。本 gate の
            # 母集団 (legacy DT 戦略の平日 Late-NY bleed) とも無関係。
            # 較正時 WR9.5% (N=21) は 2026-09-02 再較正で複製されず (parity) —
            # ただし block は一般母集団向けに維持 (EV は block 側良、詳細:
            # analyses/hourblock-recal-and-ema200-verdict-2026-09-02 Study 1)。
            if _utc_hour >= 17 and entry_type != WEEKEND_GAP_FADE_ENTRY_TYPE:  # Late NY
                if _hourblock_class_exempt:
                    _hourblock_exempt_pass(f"EUR_USD_Late_NY_H{_utc_hour}")
                elif _is_shadow_eligible_full:
                    _is_shadow = True
                    _shadow_bypass_gates.append("session_pair(EUR_USD_Late_NY)")
                    self._add_log(
                        f"[SHADOW] session_pair bypass: {entry_type} "
                        f"(EUR_USD_Late_NY WR=10% → shadow)"
                    )
                else:
                    _block(f"session_pair(EUR_USD_Late_NY,WR=10%)")
                    return
            # v8.9: EUR_USD SELL全面ブロック — Alpha Scan N=43 WR=11.6% EV=-2.714 PnL=-116.7pip
            # 最大のアルファ破壊源。BUYのみ許可。
            if signal == "SELL" and not _is_live_tier_exempt:
                if _is_slot_shadow_eligible:
                    _is_shadow = True
                    _shadow_bypass_gates.append("alpha_scan(EUR_USD_SELL)")
                    self._add_log(f"[SHADOW] EUR_USD SELL block: {entry_type} → shadow (EV=-2.714)")
                else:
                    _block(f"alpha_scan(EUR_USD_SELL,N=43,EV=-2.714)")
                    return
        # v7.0 撤去: USD/JPY scalp UTC 11-12 デスゾーン
        # 静的時間ブロック → Spread/SL Gate(動的)に委譲。
        # マーケット開いてる間は攻める。スプレッド異常時のみ動的に防御。
        # v7.0 撤去: UTC 05 デスゾーン — N=5は統計的に無意味、
        # offending戦略(fib/macdh)は全てFORCE_DEMOTED済み。
        # bb_rsi Gold Hours(UTC 05) +0.8ボーナスと矛盾していた。
        # Spread/SL Gate(v7.0)がFast Exit防止として残存。

        # ══════════════════════════════════════════════════════════════
        # ── v8.9: RANGE SELL 制限 — Alpha Scan N=89 WR=27.0% EV=-1.636 PnL=-145.6pip ──
        # 最大毒性源。RANGE中のSELLをconfidence要件引上げで制限
        # 完全ブロックではなくconf>=65で通過（高確信SELLは許可）
        # ══════════════════════════════════════════════════════════════
        if (_regime_type_r == "RANGE" and signal == "SELL"
                and not _is_live_tier_exempt
                and confidence < 65):
            if _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(RANGE_SELL)")
                self._add_log(f"[SHADOW] RANGE SELL gate: {entry_type} conf={confidence}<65 → shadow")
            else:
                _block(f"alpha_scan(RANGE_SELL,conf={confidence}<65,EV=-1.636)")
                return

        # ══════════════════════════════════════════════════════════════
        # ── v8.9: BUY × TREND_BULL ブロック — Alpha Scan N=70 WR=31.4% EV=-0.776 PnL=-54.3pip ──
        # トレンド追従BUYは高値掴み。MR戦略(押し目買い)は免除。
        # conf>=65 の高確信シグナルは通過許可。
        # ══════════════════════════════════════════════════════════════
        _TREND_BULL_MR_EXEMPT = {
            "bb_rsi_reversion", "fib_reversal", "orb_trap",
            "gbp_deep_pullback", "vol_spike_mr",
        }
        if (_regime_type_r == "TREND_BULL" and signal == "BUY"
                and not _is_live_tier_exempt
                and entry_type not in _TREND_BULL_MR_EXEMPT
                and confidence < 65):
            if _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(TREND_BULL_BUY)")
                self._add_log(f"[SHADOW] TREND_BULL BUY block: {entry_type} conf={confidence}<65 → shadow (EV=-0.776)")
            else:
                _block(f"alpha_scan(TREND_BULL_BUY,{entry_type},conf={confidence}<65,EV=-0.776)")
                return

        # ══════════════════════════════════════════════════════════════
        # ── v8.9: H11 × EUR_USD ブロック — Alpha Scan N=9 WR=22.2% EV=-4.489 PnL=-40.4pip ──
        # London mid-session: EUR_USDが叩かれるデスゾーン
        # ══════════════════════════════════════════════════════════════
        if _utc_hour == 11 and instrument == "EUR_USD" and not _is_live_tier_exempt:
            if _hourblock_class_exempt:
                _hourblock_exempt_pass("H11_EUR_USD")
            elif _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(H11_EUR_USD)")
                self._add_log(f"[SHADOW] H11 EUR_USD block: {entry_type} → shadow (EV=-4.489)")
            else:
                _block(f"alpha_scan(H11_EUR_USD,N=9,EV=-4.489)")
                return

        # ══════════════════════════════════════════════════════════════
        # ── v8.9: H13 × USD_JPY ブロック — Alpha Scan N=14 WR=28.6% EV=-2.486 PnL=-34.8pip ──
        # Pre-NY dead zone: JPYの流動性枯渇帯
        # ══════════════════════════════════════════════════════════════
        if _utc_hour == 13 and instrument == "USD_JPY" and not _is_live_tier_exempt:
            if _hourblock_class_exempt:
                _hourblock_exempt_pass("H13_USD_JPY")
            elif _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(H13_USD_JPY)")
                self._add_log(f"[SHADOW] H13 USD_JPY block: {entry_type} → shadow (EV=-2.486)")
            else:
                _block(f"alpha_scan(H13_USD_JPY,N=14,EV=-2.486)")
                return

        # ── v8.9: 昨日分析ベース追加ブロック (4/14) ──
        # H16-H20 × USD_JPY: 合計-68.2pip (N=27, WR=18.5%)。NY後半のJPY壊滅
        if instrument == "USD_JPY" and 16 <= _utc_hour <= 20 and not _is_live_tier_exempt:
            if _hourblock_class_exempt:
                _hourblock_exempt_pass(f"H{_utc_hour}_USD_JPY")
            elif _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(H16-20_USD_JPY)")
                self._add_log(f"[SHADOW] H{_utc_hour} USD_JPY block: {entry_type} → shadow")
            else:
                _block(f"alpha_scan(H16-20_USD_JPY,EV=-2.4)")
                return
        # BUY × TREND_BEAR: N=19 EV=-1.67 PnL=-31.8pip。下降トレンドでBUYは逆張り自殺
        if (signal == "BUY" and _regime_type_r == "TREND_BEAR"
                and not _is_live_tier_exempt and confidence < 70):
            if _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(BUY_TREND_BEAR)")
                self._add_log(f"[SHADOW] BUY TREND_BEAR block: {entry_type} conf={confidence} → shadow")
            else:
                _block(f"alpha_scan(BUY_TREND_BEAR,conf={confidence}<70,EV=-1.67)")
                return
        # H7-H8 × EUR_USD: N=14 EV=-2.38 PnL=-33.8pip。ロンドンオープン初動のEUR壊滅
        if instrument == "EUR_USD" and _utc_hour in (7, 8) and not _is_live_tier_exempt:
            if _hourblock_class_exempt:
                _hourblock_exempt_pass(f"H{_utc_hour}_EUR_USD")
            elif _is_slot_shadow_eligible:
                _is_shadow = True
                _shadow_bypass_gates.append("alpha_scan(H7-8_EUR_USD)")
                self._add_log(f"[SHADOW] H{_utc_hour} EUR_USD block: {entry_type} → shadow")
            else:
                _block(f"alpha_scan(H7-8_EUR_USD,EV=-2.38)")
                return

        # ══════════════════════════════════════════════════════════════
        # ── v9.3: MTF Regime Monitor + Phase D A/B Gate ──
        # 全 signal candidate に MTF regime label を log.
        # Phase D: hash(signal) % 2 で A/B 振り分け →
        #   Group A (mtf_gated):  alignment=conflict なら LIVE→SHADOW 降格
        #   Group B (label_only): 現状維持 (ラベルのみ)
        # 両群とも LIVE+SHADOW 稼働. gate_group カラムで区別し post-hoc 比較.
        # 詳細: knowledge-base/wiki/analyses/mtf-regime-validation-2026-04-17.md
        # ══════════════════════════════════════════════════════════════
        _mtf_alignment = "unknown"
        _mtf_gate_action = "none"
        _gate_group = "label_only"
        try:
            _mtf = self._get_mtf_regime(instrument)
            _mtf_regime_str = _mtf.get("regime", "uncertain")
            self._add_log(
                f"[MTF_MONITOR] {instrument} entry={entry_type} signal={signal} "
                f"mtf={_mtf_regime_str} d1={_mtf.get('d1')} h4={_mtf.get('h4')} "
                f"vol={_mtf.get('vol')}"
            )

            # Phase D: strategy_aware_alignment 計算 + hash-based A/B 振り分け
            try:
                from research.edge_discovery.strategy_family_map import (
                    strategy_aware_alignment as _sa_align,
                )
                _mtf_alignment = _sa_align(
                    entry_type, _mtf_regime_str, signal, instrument
                )
            except Exception as _ae:
                _mtf_alignment = "unknown"
                self._add_log(f"[MTF_GATE] alignment compute failed: {_ae}")

            # Hash routing: instrument+entry_type+signal+price+timestamp で決定的分岐
            import hashlib as _hl
            _ab_key = (f"{instrument}|{entry_type}|{signal}|"
                        f"{current_price:.5f}|"
                        f"{int(datetime.now(timezone.utc).timestamp() * 1000)}")
            _ab_hash = int(_hl.md5(_ab_key.encode()).hexdigest()[:8], 16)
            _gate_group = "mtf_gated" if (_ab_hash % 2 == 0) else "label_only"

            # Group A (mtf_gated): conflict なら LIVE→SHADOW 降格
            # v2.1 fix (2026-04-24): ELITE_LIVE 戦略は MTF gate から免除
            #   — ELITE は DT幹として BT 365日 STRONG 確認済みで、既存
            #   _SHADOW_MODE Phase0 gate と同じく LIVE 送信を維持する必要あり.
            #   A/B hash の半分で無条件 shadow 降格される実装漏れがあった.
            if _gate_group == "mtf_gated" and not _is_live_tier_exempt:
                if _mtf_alignment == "conflict":
                    if not _is_shadow:
                        _is_shadow = True
                        _mtf_gate_action = "downgraded"
                        self._add_log(
                            f"[MTF_GATE] {instrument} {entry_type} "
                            f"regime={_mtf_regime_str} × {signal} = conflict "
                            f"→ LIVE→SHADOW downgrade (group=A)"
                        )
                    else:
                        _mtf_gate_action = "kept"  # 既に shadow なので変化なし
                else:
                    _mtf_gate_action = "kept"
            elif _gate_group == "mtf_gated" and _is_live_tier_exempt:
                _mtf_gate_action = "live_tier_exempt"
            # Group B (label_only): アクションなし
        except Exception as _e:
            _mtf_regime_str = "uncertain"
            self._add_log(f"[MTF_MONITOR] failed ({_e}) — continuing")

        # ══════════════════════════════════════════════════════════════
        # ── v9.2: Regime-Conditional Guardrail (SELL bias 法医学) ──
        # v9.2.1 (2026-04-17): DEFAULT DISABLED — curve-fit 判定
        #   6.5年 × 3pair H1 検証で baseline labeler の η²(fwd-24h) < 0.003 (trivial)
        #   さらに MTF engine 決定的検証で v9.2 guardrail の方向が逆と判明:
        #     - uncertain × SELL: EUR_USD uncertain fwd-3d = -10.65p (t=-11.12)
        #                        → SELL が profitable、block は逆効果
        #     - up_trend × BUY:  USD_JPY up_trend fwd-1d = +4.52p (t=+4.83)
        #                        → BUY が profitable、block は逆効果
        #   9日 Live サンプル (N=60-72) で偶然サインが反転した curve-fit.
        #   詳細: knowledge-base/wiki/analyses/mtf-regime-validation-2026-04-17.md
        # 再有効化は MTF engine v9.3 guardrail と同時移行後とする.
        # 緊急再有効化: REGIME_GUARDRAIL_ENABLED=1
        # ══════════════════════════════════════════════════════════════
        if _os.environ.get("REGIME_GUARDRAIL_ENABLED", "0") == "1":
            _ind_regime = self._get_independent_regime(instrument)
            _guardrail_hit = None
            if _ind_regime == "uncertain" and signal == "SELL":
                _guardrail_hit = ("uncertain_SELL", -121.8, 72, 27.8)
            elif _ind_regime == "up_trend" and signal == "BUY":
                _guardrail_hit = ("up_trend_BUY", -89.1, 60, 31.7)
            if _guardrail_hit is not None:
                _tag, _pnl, _n, _wr = _guardrail_hit
                if _is_slot_shadow_eligible:
                    _is_shadow = True
                    _shadow_bypass_gates.append("regime_guardrail")
                    self._add_log(
                        f"[SHADOW] Regime guardrail: {entry_type} {signal} "
                        f"regime={_ind_regime} → shadow ({_tag} N={_n} {_pnl:+.1f}p WR={_wr:.1f}%)"
                    )
                else:
                    _block(f"regime_guardrail({_tag},N={_n},{_pnl:+.1f}p,WR={_wr:.1f}%)")
                    return

        # ══════════════════════════════════════════════════════════════
        # ── v7.0: DT Power Session — USD/JPY のみ UTC 7-8, 13-14 限定 ──
        # 本番112t分析(USD/JPY): UTC 13-14 WR=65.2% +122.7pip (z=4.02)
        #                        UTC 7-8   WR=38%  +18.0pip  (London Open)
        #                        他時間帯  WR=19%  -415.7pip (全出血源)
        # Bonferroni多重比較補正後も有意 (z>2.63)
        # v7.0: USD/JPYのみ適用。他ペア(EUR,GBP,XAU,EUR/GBP)は
        #       compute_daytrade_signal 内の独自セッションフィルターで制御
        # v7.0: tokyo_nakane_momentum (UTC 00:45-01:15) は仲値リバーサル
        #       戦略のため Power Session から除外 (Andersen 2003)
        # ══════════════════════════════════════════════════════════════
        # v7.0: DT Power Session 撤去 — 原則#3「静的時間ブロック禁止」準拠
        # BT 30d検証: Power Session(WR=56.6% -5.53ATR) vs Non-Power(WR=66.1% +24.02ATR)
        # → 利益を出している時間帯をブロックし赤字時間帯のみ許可していた。Spread/SL Gateに委ねる
        # _DT_POWER_HOURS = {1, 2, 7, 8, 13, 14}  # REMOVED
        pass

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策E1: スプレッドフィルター ──
        # 異常スプレッド時はSL狩りの前兆 → エントリー見送り
        # USD/JPY通常0.2-0.4pip, 閾値1.2pip(3倍)
        # ══════════════════════════════════════════════════════════════
        try:
            from modules.data import fetch_oanda_bid_ask
            _ba_entry = fetch_oanda_bid_ask(instrument)
        except Exception:
            _ba_entry = None
        if _ba_entry:
            _is_jpy_scale = _is_jpy or "XAU" in instrument
            _spread_pips = (_ba_entry["ask"] - _ba_entry["bid"]) * (100 if _is_jpy_scale else 10000)
            # ══════════════════════════════════════════════════════════
            # ── weekend_gap_fade: E1 置換 — 専用 cap 10.0p (pre-reg §2.2) ──
            # 標準 E1 (EUR 1.2p / JPY 1.0p / AUD 1.5p) は日曜 open の 4〜15p を
            # 必ずブロックするため、本 entry_type に限り実測 p90 由来の 10.0p cap
            # に置換する。**全面バイパスではない**:
            #   置換 = E1 per-pair limit + 動的 spread_guard (spread/TP 比 —
            #          本戦略は TP なしのため定義不能) の 2 つのみ。
            #   共有 = is_shadow/is_promoted チェーン, daily loss gate (bridge),
            #          watchdog/blacklist, exposure, spike/velocity, dedup,
            #          agg-Kelly/MC-ruin gate ほか全て。
            # cap 超過 = live 発注せず shadow row として記録
            # (block_cause=weekend_gap_spread_cap — 「スキップの闇損失」を
            # 作らない分母保存, pre-reg §2.2/§4.0)。
            # ══════════════════════════════════════════════════════════
            if _wg_entry:
                from strategies.daytrade.weekend_gap_fade import (
                    WEEKEND_GAP_SPREAD_CAP_PIPS as _wg_cap,
                    weekend_gap_spread_cap_skip as _wg_cap_skip,
                )
                if _wg_cap_skip(_spread_pips):
                    _is_shadow = True
                    _wg_spread_skipped = True
                    # 執行契約(B): 放棄済み row では放棄 cause を優先 (cap は併記のみ)
                    if not _wg_abandon:
                        _wg_shadow_cause = (
                            f"weekend_gap_spread_cap(spread={_spread_pips:.2f}p"
                            f">{_wg_cap:.1f}p)")
                    reasons.append(
                        f"[WEEKEND_GAP_SPREAD_SKIP] quoted spread "
                        f"{_spread_pips:.2f}p > cap {_wg_cap:.1f}p → live skip, "
                        f"shadow row (分母保存)")
                    self._add_log(
                        f"[WEEKEND_GAP] {instrument} spread cap skip: "
                        f"{_spread_pips:.2f}p > {_wg_cap:.1f}p → shadow record")
                    print(f"[WEEKEND_GAP] {instrument} SPREAD_SKIP "
                          f"{_spread_pips:.2f}p > {_wg_cap:.1f}p", flush=True)
            # ── 通貨ペア別スプレッド閾値 (pips) — 本番乖離解消 ──
            _SPREAD_LIMITS = {
                "USD_JPY": 1.0,
                "EUR_USD": 1.2,
                "GBP_USD": 1.5,     # v7.0: 1.2→1.5 (OANDA実測0.8-1.8pip)
                "EUR_GBP": 1.5,     # v7.0: 1.2→1.5
                "USD_CAD": 1.5,
                "USD_CHF": 1.5,
                "AUD_USD": 1.5,
                "NZD_USD": 1.7,
                "EUR_AUD": 2.0,
                "AUD_JPY": 2.5,
                "NZD_JPY": 3.0,
                "EUR_JPY": 2.5,     # v7.0: 1.2→2.5 (OANDA実測1.5-2.5pip常態)
                "GBP_JPY": 3.0,     # v2.1: OANDA GBP/JPY spread 2.0-3.5pip
                "XAU_USD": 6.0,     # v6.4: 4.0→6.0 (OANDA実測4-5pip、Asia 5pip常態)
            }
            _spread_limit = _SPREAD_LIMITS.get(instrument, 1.2 if _is_jpy else 1.5)
            # v7.0: Sentinel戦略はspread_wideバイパス — 0.01lotのリスク<データ価値
            # NOTE: _is_shadowは立てない。PAIR_PROMOTED戦略がshadow化されOANDA遮断されるのを防止
            # spread過大エントリーはSpread/SL Gate(line 3212)で最終防御される
            # weekend_gap_fade は上の専用 cap 10.0p で置換済み (pre-reg §2.2) —
            # 標準 per-pair limit は適用しない (他 entry_type は従来どおり)。
            if _spread_pips > _spread_limit and not _is_shadow_eligible and not _wg_entry:
                _block(f"spread_wide({_spread_pips:.1f}pip>{_spread_limit})")
                return

            # ══════════════════════════════════════════════════════════════
            # ── 動的スプレッドガード: spread_cost / expected_profit ──
            # スプレッドコスト（往復）が期待利益の閾値を超えるとedge不足で見送り
            # DT最適化: 20% (v2摩擦監査), scalp: 30%
            # ══════════════════════════════════════════════════════════════
            _sig_tp = sig.get("tp", 0)
            _sig_entry = sig.get("entry", current_price)
            _is_jpy_or_xau_sg = _is_jpy or "XAU" in instrument
            _expected_profit_pips = abs(_sig_tp - _sig_entry) * (100 if _is_jpy_or_xau_sg else 10000) if _sig_tp else 0
            # weekend_gap_fade: TP なし (sentinel TP のみ) のため spread/TP 比は
            # 定義不能 — E1 置換 (専用 cap) の一部としてスキップ (pre-reg §2.2)。
            if _expected_profit_pips > 0 and not _wg_entry:
                _spread_cost_ratio = (_spread_pips * 2) / _expected_profit_pips  # 往復スプレッド
                # DT/1H: 20%閾値 (エリート戦略のエッジ防御), scalp: 30%
                _base_mode_sg = _get_base_mode(mode)
                _sg_threshold = 0.20 if _base_mode_sg in ("daytrade", "daytrade_1h") else 0.30
                # v7.2: XAU専用閾値 — スプレッド構造がFXと異なる(4-5pip常態)がATRも10x
                if "XAU" in instrument:
                    _sg_threshold = 0.40 if _base_mode_sg in ("daytrade", "daytrade_1h") else 0.45
                if _spread_cost_ratio > _sg_threshold:
                    if _is_shadow_eligible_full:
                        _is_shadow = True
                        _shadow_bypass_gates.append("spread_guard")
                        self._add_log(
                            f"[SHADOW] spread_guard bypass: {entry_type} "
                            f"(cost={_spread_pips*2:.1f}pip/profit={_expected_profit_pips:.1f}pip="
                            f"{_spread_cost_ratio:.0%}>{_sg_threshold:.0%} → shadow)"
                        )
                    else:
                        _block(f"spread_guard(cost={_spread_pips*2:.1f}pip/profit={_expected_profit_pips:.1f}pip={_spread_cost_ratio:.0%}>{_sg_threshold:.0%})")
                        return

        # weekend_gap_fade: quoted spread が取得できない場合は cap 10.0p を検証
        # できない → fail-closed で live 送信せず shadow record (分母保存)。
        # 「スプレッド低下待ち/リトライ」は estimand 逸脱のため行わない (pre-reg §2.2)。
        if _wg_entry and (_ba_entry is None or _ba is None) and not _wg_spread_skipped:
            # _ba (早期フェッチ) None は current_price が mid フォールバック =
            # 約定価格基準が崩れ G1 slippage を汚染するため、こちらも fail-closed
            _is_shadow = True
            _wg_spread_skipped = True
            if not _wg_abandon:  # 執行契約(B): 放棄 cause を優先
                _wg_shadow_cause = "weekend_gap_spread_cap(spread=unavailable)"
            reasons.append(
                "[WEEKEND_GAP_SPREAD_SKIP] quoted spread unavailable — "
                "cap 検証不能 → fail-closed live skip, shadow row (分母保存)")
            self._add_log(
                f"[WEEKEND_GAP] {instrument} spread unavailable → fail-closed "
                f"shadow record")

        # ── preserve-type live 再武装 pin (2026-07-28, rule:R3) ──
        # _is_xau_inst バグ修正で live 送信が復活する price_shock_rev ×5 /
        # donchian×NZD ×2 は user 再武装決裁まで shadow 固定 (定義はモジュール
        # 定数 _PRESERVE_REARM_LIVE_PIN のコメント参照)。shadow 蓄積は継続。
        if entry_type in _PRESERVE_REARM_LIVE_PIN and not _is_shadow:
            _is_shadow = True
            reasons.append(
                "[PRESERVE_REARM_PIN] live send pinned pending user re-arm "
                "decision (lesson-preserve-sltp-unboundlocal-2026-07-28)")
            self._add_log(
                f"[PRESERVE_REARM_PIN] {entry_type} {instrument} live→shadow "
                f"(user 再武装決裁待ち、バグ修正による自動復活の遮断)")

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策A1: 価格スパイク検出 ──
        # 直近60秒で価格が急変動(>ATR×1.0)→ SL狩りスパイク中のため見送り
        # v7.0: 0.5→1.0 (1m ATR=0.8pipで0.4pip動がスパイク判定は過敏)
        # v7.0: Sentinel戦略はバイパス — データ蓄積優先
        # ══════════════════════════════════════════════════════════════
        _atr_spike = sig.get("atr", 0.07 if (_is_jpy or "XAU" in instrument) else 0.00070)
        _spike_cutoff = datetime.now(timezone.utc) - timedelta(seconds=60)
        _inst_history = self._price_history.get(instrument, [])
        # rule:R3: 0/None 除外 — append ガードと二層 (安全網は単一レイヤーに依存しない)
        _spike_prices = [p for t, p in _inst_history if t > _spike_cutoff and p and p > 0]
        if len(_spike_prices) >= 3:
            _spike_range = max(_spike_prices) - min(_spike_prices)
            # v7.2: XAU 1.0→2.0 (gold moves 1ATR/min routinely, 2ATR is genuine spike)
            _spike_mult = 2.0 if "XAU" in instrument else 1.0
            if _spike_range > _atr_spike * _spike_mult:
                _spike_m = 100 if (_is_jpy or "XAU" in instrument) else 10000
                if _is_shadow_eligible_full:
                    _is_shadow = True
                    _shadow_bypass_gates.append("spike")
                    self._add_log(
                        f"[SHADOW] spike bypass: {entry_type} "
                        f"({_spike_range*_spike_m:.1f}pip/60s → shadow)"
                    )
                else:
                    _block(f"spike({_spike_range*_spike_m:.1f}pip/60s)")
                    return

        # ══════════════════════════════════════════════════════════════
        # ── ベロシティフィルター ──
        # 本番で急騰中のSELL連敗(-36pip)の原因 → 急動時の逆行エントリーをブロック
        # ══════════════════════════════════════════════════════════════
        _now_vel = datetime.now(timezone.utc)
        _vel_window_min = {"scalp": 10, "daytrade": 30, "daytrade_1h": 60}.get(_base_mode, 10)
        # v7.2: XAU ATR is ~10x FX → velocity thresholds scaled accordingly
        if "XAU" in instrument:
            _vel_threshold_pip = {"scalp": 80.0, "daytrade": 120.0, "daytrade_1h": 200.0}.get(_base_mode, 80.0)
        else:
            _vel_threshold_pip = {"scalp": 15.0, "daytrade": 15.0, "daytrade_1h": 20.0}.get(_base_mode, 8.0)  # scalp: 8→15pip（調整局面のカウンタートレード許可）
        _vel_cutoff = _now_vel - timedelta(minutes=_vel_window_min)
        # rule:R3: 0/None 除外 + current_price 無効時スキップ (spike gate と同じ二層防御)
        _recent_prices = [(t, p) for t, p in self._price_history.get(instrument, [])
                          if t > _vel_cutoff and p and p > 0]
        if len(_recent_prices) >= 2 and current_price and current_price > 0:
            _oldest_price = _recent_prices[0][1]
            _price_move = current_price - _oldest_price
            from modules.demo_db import pip_multiplier as _pip_mult_fn
            _pip_m = _pip_mult_fn(cfg.get("instrument", "USD_JPY"))
            _move_pips = abs(_price_move) * _pip_m
            if _move_pips >= _vel_threshold_pip:
                if _price_move > 0 and signal == "SELL":
                    if _is_shadow_eligible_full:
                        _is_shadow = True
                        _shadow_bypass_gates.append("velocity_up")
                        self._add_log(
                            f"[SHADOW] velocity_up bypass: {entry_type} "
                            f"({_move_pips:.0f}pip vs SELL → shadow)"
                        )
                    else:
                        _block(f"velocity_up({_move_pips:.0f}pip)_vs_SELL"); return
                if _price_move < 0 and signal == "BUY":
                    if _is_shadow_eligible_full:
                        _is_shadow = True
                        _shadow_bypass_gates.append("velocity_down")
                        self._add_log(
                            f"[SHADOW] velocity_down bypass: {entry_type} "
                            f"({_move_pips:.0f}pip vs BUY → shadow)"
                        )
                    elif _downstream_relax:
                        # shadow_only mode 限定 (rule:R3 2026-09-23): hard block → shadow 化
                        _is_shadow = True
                        if isinstance(reasons, list):
                            reasons.append(f"{_SHADOW_RELAX_REASON_TAG} velocity_down")
                        self._add_log(
                            f"[SHADOW] velocity_down relax: {entry_type} {mode} "
                            f"({_move_pips:.0f}pip vs BUY → shadow, shadow_only downstream relax)"
                        )
                    else:
                        _block(f"velocity_down({_move_pips:.0f}pip)_vs_BUY"); return

        layer_status = sig.get("layer_status", {})
        if not layer_status.get("trade_ok", True):
            _block(f"layer_trade_not_ok({entry_type})"); return

        # ── Layer1（COT/機関バイアス）方向チェック — スイングのみ ──
        if mode == "swing":
            _l1 = layer_status.get("layer1", {})
            _l1_dir = _l1.get("direction", "neutral") if isinstance(_l1, dict) else "neutral"
            if _l1_dir == "bull" and signal == "SELL":
                _block(f"l1_bull_vs_sell({entry_type})"); return
            if _l1_dir == "bear" and signal == "BUY":
                _block(f"l1_bear_vs_buy({entry_type})"); return

        # ══════════════════════════════════════════════════════════════
        # ── MTF連携: 15m DT バイアス ──
        # v6: スキャルプは方向不問（1m足=短期の波を両方向で取る）
        #     15mバイアスでスキャルプを制御するのは時間軸が粗すぎる
        #     → スキャルプのMTFバイアスを無効化
        #     DT/1H: 引き続き有効（同じ時間軸レベルの制御）
        # ══════════════════════════════════════════════════════════════
        _mtf_tp_bonus = 1.0
        # スキャルプはMTFバイアス不要（両方向で調整局面も取る）
        # DT/1H/swingのみMTFバイアス適用
        # weekend_gap_fade 免除: 15m tactical bias による block/conf 減衰/TP 拡大は
        # いずれも estimand 逸脱 (pre-reg §2.4 — cap スキップのみが正当な未執行)。
        if _base_mode != "scalp" and not _wg_entry:
            with self._lock:
                _bias_snapshot = dict(self._15m_tactical_bias.get(instrument, {}))
            if _bias_snapshot.get("direction"):
                _bias = _bias_snapshot
                _bias_age = (datetime.now(timezone.utc) - _bias["updated_at"]).total_seconds() if _bias["updated_at"] else 99999
                _bias_valid = _bias_age < 3600

                if _bias_valid:
                    _bias_dir = _bias["direction"]
                    _bias_strength = _bias.get("strength", "trend")

                    if _bias_strength == "strong":
                        if signal != _bias_dir:
                            if entry_type != "trend_rebound":
                                if _downstream_relax:
                                    # shadow_only mode 限定 (rule:R3 2026-09-23): hard block →
                                    # shadow 化。TP bonus (順方向のみ) は付けない。
                                    _is_shadow = True
                                    if isinstance(reasons, list):
                                        reasons.append(f"{_SHADOW_RELAX_REASON_TAG} mtf_strong_bias")
                                    self._add_log(
                                        f"[SHADOW] mtf_strong_bias relax: {entry_type} {mode} "
                                        f"({_bias_dir}_vs_{signal} → shadow, shadow_only downstream relax)"
                                    )
                                else:
                                    _block(f"mtf_strong_bias({_bias_dir}_vs_{signal},{entry_type})"); return
                        else:
                            _mtf_tp_bonus = 1.3

                    elif _bias_strength == "trend":
                        if signal != _bias_dir:
                            confidence = int(confidence * 0.8)
                            if confidence < self._params["confidence_threshold"]:
                                _block(f"mtf_trend_conf_decay({confidence}<{self._params['confidence_threshold']},{entry_type})"); return

        # ══════════════════════════════════════════════════════════════
        # ── TP固定 / SL技術的位置ベース ──
        # TPは技術的ターゲット（SR/Fib/BB等）で固定。
        # SLは①SR外側 ②ATRベース の優先順で決定。
        # 技術的に意味のある位置にSLを置くことでノイズ耐性向上。
        # ── 例外: 1H Breakout (KSB/DMB) は戦略SL/TPを完全保存 ──
        # ══════════════════════════════════════════════════════════════
        _1H_PRESERVE_SLTP = {
            "keltner_squeeze_breakout", "donchian_momentum_breakout", "rnb_support_bounce",
            *PRICE_SHOCK_REV_TIER1_TYPES,
            # 2026-06-12 Codex review Critical#2: sweep_reversion_eurgbp_late の
            # SL=4×ATR/TP=6×ATR tail-cap は research 分布保存のための契約。共有 DT 経路の
            # SR/ATR 再計算 (~1×ATR) に上書きさせない。
            "sweep_reversion_eurgbp_late",
            # 2026-06-12 hull_donchian_fade: TP=Donchian basis / SL=4×ATR は holdout 忠実度BT
            # (WR78% net+1.342p) の契約。タイト ATR 再計算は train で MR EV を破壊する実測あり。
            "hull_donchian_fade",
            # 2026-07-24 weekend_gap_fade: disaster SL 150p + sentinel TP 500p は
            # pre-reg §2.3 凍結契約。SR/ATR 再計算 (~1×ATR) は 150p SL を破壊する。
            WEEKEND_GAP_FADE_ENTRY_TYPE,
        }

        tp = sig.get("tp", 0)  # シグナル関数が算出した技術的ターゲット（固定）
        # rule:R3 2026-09-26: SL/TP 構築 provenance (record-only、[SLTP_CONSTRUCT] marker)
        _sltp_trace = _new_sltp_trace(sig.get("entry", 0), sig.get("sl", 0), tp)

        if sig.get("rebase_tp_to_current_price"):
            tp = self._rebase_tp_to_current_price(
                signal=signal,
                current_price=current_price,
                signal_price=float(sig.get("entry") or 0.0),
                tp=float(tp or 0.0),
            )

        # 2026-06-12 hull_donchian_fade: TP=basis は凍結契約 — MTF 拡大 (×1.3) を適用しない
        if entry_type == "hull_donchian_fade":
            _mtf_tp_bonus = 1.0
        tp_dist = abs(tp - current_price) * _mtf_tp_bonus  # MTF順方向時にTP拡大
        _sltp_trace["mtf_tp"] = _mtf_tp_bonus
        if tp_dist <= 0:
            _block(f"tp_invalid(tp={tp},price={current_price},{entry_type})"); return
        if _mtf_tp_bonus > 1.0:
            if signal == "BUY":
                tp = current_price + tp_dist
            else:
                tp = current_price - tp_dist

        _base_mode = _get_base_mode(mode)  # scalp_eur/scalp_eurjpy -> scalp
        _is_jpy = "JPY" in instrument
        _is_jpy_or_xau = _is_jpy or "XAU" in instrument
        # 2026-07-28 rule:R3: 無条件スコープで初期化 — 旧位置 (SR/ATR 再計算
        # ブロック内 = `entry_type not in _1H_PRESERVE_SLTP` 側) では preserve 型
        # (weekend_gap_fade / hull_donchian_fade / KSB / DMB / price_shock_rev /
        # sweep_reversion_eurgbp_late) が代入をスキップし、下流の無条件参照
        # (Sentinel 単位数 / 1000u 丸め / FLAT bypass) で UnboundLocalError →
        # row 挿入後・OANDA 送信前にクラッシュ (2026-04-10 から chronic)。
        # 式・値は旧位置と同一 (スコープ修正のみ)。regression pin:
        # tests/test_preserve_types_tick_entry.py
        _is_xau_inst = "XAU" in instrument.upper() if instrument else False
        _price_dec = 3 if _is_jpy else 5
        _atr = sig.get("atr", 0.07 if _is_jpy_or_xau else 0.00070)
        _sl_margin = _atr * 0.3  # SR外側バッファ

        # ══════════════════════════════════════════════════════════════
        # ── v6.5 Phase 1: Range Exit Optimization — BB_mid TP Targeting ──
        # RANGE regime × MR strategy → TP = BB_mid (自然な吸引点)
        # BB_midが遠すぎる場合はATR×1.2でキャップ
        # トレンドフォロー戦略(orb_trap等)には一切影響なし (safeguarded)
        # _RANGE_MR_STRATEGIES / _regime_type_r / _is_mr_entry は Phase 2 ブロックで定義済み
        # ══════════════════════════════════════════════════════════════
        _is_range_mr = (_regime_type_r == "RANGE" and _is_mr_entry)

        if _is_range_mr:
            _bb_mid_val = sig.get("indicators", {}).get("bb_mid", 0)
            _range_tp_cap = 1.2  # ATR×1.2 TP upper cap
            if _bb_mid_val > 0:
                _original_tp = tp
                _tp_overridden = False
                if signal == "BUY" and _bb_mid_val > current_price:
                    _cap_tp = current_price + _atr * _range_tp_cap
                    tp = round(min(_bb_mid_val, _cap_tp), _price_dec)
                    tp_dist = abs(tp - current_price)
                    _tp_overridden = True
                elif signal == "SELL" and _bb_mid_val < current_price:
                    _cap_tp = current_price - _atr * _range_tp_cap
                    tp = round(max(_bb_mid_val, _cap_tp), _price_dec)
                    tp_dist = abs(tp - current_price)
                    _tp_overridden = True

                if _tp_overridden:
                    _sltp_trace["range_tp"] = 1
                    self._add_log(
                        f"[RANGE_EXIT] {signal} {instrument} | "
                        f"TP: {_original_tp:.{_price_dec}f}→{tp:.{_price_dec}f} "
                        f"(BB_mid={_bb_mid_val:.{_price_dec}f}, "
                        f"cap={round(_atr * _range_tp_cap, _price_dec)}) | "
                        f"Regime={_regime_type_r} | Type={entry_type}"
                    )
                if tp_dist <= 0:
                    _block(f"range_exit_tp_invalid(bb_mid,{entry_type})"); return

        # ── 1H Breakout SL/TP完全保存 ──
        # KSB/DMBはスクイーズ中swing HL / ドンチアン中央から精密にSLを算出済み
        # SR/ATRベース再計算では戦略の意図が破壊されるため、直接使用
        if entry_type in _1H_PRESERVE_SLTP:
            _sig_sl = sig.get("sl", 0)
            if _sig_sl > 0:
                sl = round(_sig_sl, _price_dec)
                sl_dist = abs(current_price - sl)
                _sltp_trace["sl"] = "preserve"
                if sl_dist <= 0:
                    _block(f"1h_sl_invalid(sl={sl},price={current_price},{entry_type})"); return
                # RR検証
                # 2026-06-12 hull_donchian_fade 免除: 高WR/低RR 設計 (WR78%, TP=basis 近接 /
                # SL=4×ATR 災害遠置 → RR≈0.25)。一律 RR 床は全 trade block になり contract 違反。
                if entry_type != "hull_donchian_fade" and tp_dist / sl_dist < 1.2:
                    if _downstream_relax:
                        # shadow_only mode 限定 (rule:R3 2026-09-23): hard block → shadow 化
                        _is_shadow = True
                        if isinstance(reasons, list):
                            reasons.append(f"{_SHADOW_RELAX_REASON_TAG} 1h_rr_low")
                        self._add_log(
                            f"[SHADOW] 1h_rr_low relax: {entry_type} {mode} "
                            f"({tp_dist/sl_dist:.2f}<1.2 → shadow, shadow_only downstream relax)"
                        )
                    else:
                        _block(f"1h_rr_low({tp_dist/sl_dist:.2f}<1.2,{entry_type})"); return
                # SL狩り対策は適用（セッション遷移ワイドニング等）
                # → 下の SL狩り対策②セクションに進む
            else:
                _block(f"1h_no_sl({entry_type})"); return

        # ── SL候補①②: SR/ATRベース（非1H Breakoutモード用）──
        if entry_type not in _1H_PRESERVE_SLTP:
            sr_map = sig.get("sr_entry_map", {})
            _sr_sl = None
            if signal == "BUY":
                _ns = sr_map.get("nearest_support")
                if _ns and _ns.get("price", 0) > 0:
                    _sr_sl = _ns["price"] - _sl_margin
            else:
                _nr = sr_map.get("nearest_resistance")
                if _nr and _nr.get("price", 0) > 0:
                    _sr_sl = _nr["price"] + _sl_margin

            # ── SL候補②: ATRベース（SRがない場合のフォールバック）──
            _atr_mult = {"scalp": 0.8, "daytrade": 1.0, "swing": 1.5}.get(_base_mode, 0.8)
            # v6.5: RANGE MR SL widening — ノイズ許容バッファ (BB反対バンド方向)
            if _is_range_mr:
                _orig_atr_mult = _atr_mult
                _atr_mult = max(_atr_mult, 1.0)  # scalp: 0.8→1.0
                if _atr_mult != _orig_atr_mult:
                    self._add_log(
                        f"[RANGE_EXIT] SL widened: ATR mult {_orig_atr_mult}→{_atr_mult} "
                        f"({entry_type} in RANGE)"
                    )
            if signal == "BUY":
                _atr_sl = current_price - _atr * _atr_mult
            else:
                _atr_sl = current_price + _atr * _atr_mult

            # ── SL選択: SR優先、RR >= 1.0 保証 (v6.5: RANGE MR → 0.8) ──
            _sr_rr_floor = 0.8 if _is_range_mr else 1.0
            if _sr_sl is not None:
                _sr_sl_dist = abs(current_price - _sr_sl)
                _sr_rr = tp_dist / max(_sr_sl_dist, 1e-8)
                if _sr_rr >= _sr_rr_floor:
                    sl = round(_sr_sl, _price_dec)
                    sl_dist = _sr_sl_dist
                    _sltp_trace["sl"] = "sr"
                else:
                    sl = round(_atr_sl, _price_dec)
                    sl_dist = abs(current_price - _atr_sl)
                    _sltp_trace["sl"] = "atr_rrlow"  # SR 候補ありだが RR 床未達で ATR に退避
            else:
                sl = round(_atr_sl, _price_dec)
                sl_dist = abs(current_price - _atr_sl)
                _sltp_trace["sl"] = "atr_nosr"  # sr_entry_map に候補なし

            # 最低SL距離保証 (XAU uses same pip scale as JPY)
            if _is_jpy_or_xau:
                MIN_SL_DIST = {"scalp": 0.030, "daytrade": 0.050, "swing": 0.100}.get(_base_mode, 0.030)
            else:
                MIN_SL_DIST = {"scalp": 0.00030, "daytrade": 0.00050, "swing": 0.00100}.get(_base_mode, 0.00030)
            if sl_dist < MIN_SL_DIST:
                sl_dist = MIN_SL_DIST
                _sltp_trace["clamp"] = "min"
                if signal == "BUY":
                    sl = round(current_price - sl_dist, _price_dec)
                else:
                    sl = round(current_price + sl_dist, _price_dec)

            # v6.7: DT SL最大距離キャップ (外れ値防止)
            # 本番データ: 4外れ値(299.8pip等)がLOSS SL平均を1.8倍に膨張
            # SRベースSLに上限がないため、15m DTで日足SR距離のSLが発生
            # v7.5: XAU専用キャップ追加 (JPY共有の0.200=$0.20はXAU価格帯($4800)に不適)
            # XAU DT ATR≈$12, SL=ATR*1.2≈$14 → 100で外れ値のみキャップ
            # (_is_xau_inst は 2026-07-28 rule:R3 で無条件スコープへ移動済み)
            if _is_xau_inst:
                MAX_SL_DIST = {"scalp": 50.0, "daytrade": 100.0, "daytrade_1h": 200.0}.get(_base_mode, 100.0)
            elif _is_jpy_or_xau:
                MAX_SL_DIST = {"scalp": 0.080, "daytrade": 0.200, "daytrade_1h": 0.500}.get(_base_mode, 0.200)
            else:
                MAX_SL_DIST = {"scalp": 0.00080, "daytrade": 0.00200, "daytrade_1h": 0.00500}.get(_base_mode, 0.00200)
            if sl_dist > MAX_SL_DIST:
                _old_sl_dist = sl_dist
                sl_dist = MAX_SL_DIST
                _sltp_trace["clamp"] = "max"
                if signal == "BUY":
                    sl = round(current_price - sl_dist, _price_dec)
                else:
                    sl = round(current_price + sl_dist, _price_dec)
                self._add_log(
                    f"⚠️ [SL_CAP] {entry_type}: SL距離 {_old_sl_dist:.{_price_dec}f}"
                    f"→{sl_dist:.{_price_dec}f} (MAX_SL_DIST適用)"
                )

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策②: セッション遷移時SLワイドニング ──
        # 本番実績: UTC 18-20h(NY Close), 0-1h(東京早朝)にSL集中(48%)
        # 低流動性時間帯はスプレッド拡大+機関スパイクが多いためSLを拡大
        # ══════════════════════════════════════════════════════════════
        _utc_h = datetime.now(timezone.utc).hour
        _low_liq_hours = {0, 1, 18, 19, 20, 21}  # NY Close + 東京早朝
        # weekend_gap_fade 免除 (②③B1): disaster SL 150p は pre-reg §2.3 の凍結値。
        # SL狩り対策の広げ/ずらしは 150p 距離では無意味かつ凍結値改変になる。
        if _utc_h in _low_liq_hours and not _wg_entry:
            _liq_buffer = _atr * 0.2  # ATR×0.2追加バッファ
            _sltp_trace["lowliq"] = 1
            sl_dist += _liq_buffer
            if signal == "BUY":
                sl = round(current_price - sl_dist, _price_dec)
            else:
                sl = round(current_price + sl_dist, _price_dec)

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策③: Fast-SL適応防御 ──
        # 本番実績: 33%のSLが2分以内に到達（典型的SL狩りパターン）
        # 直近5分以内に同通貨ペアでfast SL(<120s)が発生 → SLを拡大
        # ══════════════════════════════════════════════════════════════
        _fast_sl_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        _recent_fast_sl = [h for h in self._sl_hit_history
                          if h[0] > _fast_sl_cutoff
                          and h[1] == instrument
                          and h[3] < 120]  # hold_sec < 120s = fast SL
        if _recent_fast_sl and not _wg_entry:
            _hunt_buffer = _atr * 0.3  # ATR×0.3追加（SL狩りスパイク回避）
            _sltp_trace["fastsl"] = 1
            sl_dist += _hunt_buffer
            if signal == "BUY":
                sl = round(current_price - sl_dist, _price_dec)
            else:
                sl = round(current_price + sl_dist, _price_dec)

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策④: 平均回帰戦略のカウンタートレンドSLバッファ ──
        # 本番実績: bb_rsi SELL in bull l1 → 10/15 SL (67%)
        # 平均回帰がトレンド逆行する場合、SLを拡大して一時的逆行を吸収
        # ══════════════════════════════════════════════════════════════
        _mean_rev_types = {"bb_rsi_reversion", "macdh_reversal", "v_reversal",
                          "trend_rebound", "fib_reversal"}
        layer1_dir_pre = sig.get("layer_status", {}).get("layer1", {})
        _l1_dir = layer1_dir_pre.get("direction", "neutral") if isinstance(layer1_dir_pre, dict) else "neutral"
        _is_counter_trend = (
            entry_type in _mean_rev_types
            and ((_l1_dir == "bull" and signal == "SELL")
                 or (_l1_dir == "bear" and signal == "BUY"))
        )
        if _is_counter_trend:
            _ct_buffer = _atr * 0.25  # ATR×0.25追加（カウンタートレンド吸収）
            _sltp_trace["ct"] = 1
            sl_dist += _ct_buffer
            if signal == "BUY":
                sl = round(current_price - sl_dist, _price_dec)
            else:
                sl = round(current_price + sl_dist, _price_dec)

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策B1: ラウンドナンバー回避 ──
        # 機関はXX.000, XX.500, XX.050等のSLクラスターを狙う
        # SLがラウンドナンバー近傍(2pip以内)なら外側にずらす
        # ══════════════════════════════════════════════════════════════
        if _is_jpy_or_xau and not _wg_entry:
            # JPY: 50銭刻み, XAU: $0.50刻み — 同じpip scale
            _sl_frac = sl % 0.500
            if _sl_frac < 0.020 or _sl_frac > 0.480:  # 2pip以内
                _nudge = 0.025  # 2.5pip外側
                _sltp_trace["rn"] = 1
                if signal == "BUY":
                    sl = round(sl - _nudge, _price_dec)
                else:
                    sl = round(sl + _nudge, _price_dec)
                sl_dist = abs(current_price - sl)
        elif not _wg_entry:
            _sl_frac_5 = round((sl * 10000) % 50, 1)  # 50pips刻みからの距離
            if _sl_frac_5 < 2 or _sl_frac_5 > 48:  # 2pip以内
                _nudge = 0.00025  # 2.5pip外側
                _sltp_trace["rn"] = 1
                if signal == "BUY":
                    sl = round(sl - _nudge, _price_dec)
                else:
                    sl = round(sl + _nudge, _price_dec)
                sl_dist = abs(current_price - sl)

        # ══════════════════════════════════════════════════════════════
        # ── SL狩り対策F1: SLクラスタ回避 ──
        # 新規SLが既存オープンポジションのSLと2pip以内 → カスケードリスク
        # ══════════════════════════════════════════════════════════════
        _is_jpy_or_xau_cl = _is_jpy or "XAU" in instrument
        _sl_cluster_thresh = 0.020 if _is_jpy_or_xau_cl else 0.00020  # 2pip
        _open_for_cluster = self._db.get_open_trades()
        _sl_clustered = False
        for _ot in _open_for_cluster:
            _ot_sl = _ot.get("sl", 0)
            _ot_inst = _ot.get("instrument", "USD_JPY")
            if _ot_inst == instrument and abs(sl - _ot_sl) < _sl_cluster_thresh:
                _block(f"sl_cluster(new={sl:.3f},exist={_ot_sl:.3f})")
                return

        # RR不足チェック（SL調整後に再判定）
        # v7.0: 全戦略0.8統一 — bb_rsi SELL等がSL調整後RR不足で死亡していた
        # Sentinel(0.01lot)のリスク << データ価値。RR 0.8でも収集価値あり
        _final_rr_floor = 0.8
        # 2026-06-12 Codex review C-1: hull_donchian_fade は高WR/低RR 契約 (RR~0.25) のため
        # 1.2 床と同様にこの最終床も免除 (widened sl_dist でさらに比率が下がる)。
        if entry_type != "hull_donchian_fade" and tp_dist < sl_dist * _final_rr_floor:
            _block(f"rr_floor({tp_dist/sl_dist:.2f}<{_final_rr_floor},{entry_type})"); return

        # SR推奨情報
        sr_map = sig.get("sr_entry_map", {})
        rec = sr_map.get("recommended", {})
        ema_conf = rec.get("ema_confidence", confidence) if rec else confidence
        sr_basis = rec.get("sr_basis", 0) if rec else 0

        regime = sig.get("regime", {})
        # v9.0: HMM regime data をトレード記録に付与（Phase 2分析用）
        if isinstance(regime, dict):
            _hmm_r = sig.get("_hmm_regime")
            _hmm_p = sig.get("_hmm_proba")
            if _hmm_r:
                regime = dict(regime)  # コピーして元sigを汚さない
                regime["hmm_regime"] = _hmm_r
                regime["hmm_proba"] = _hmm_p
                regime["hmm_agree"] = sig.get("_hmm_agree", None)
        layer1_dir = layer_status.get("layer1", {}).get("direction", "neutral")

        # シナリオ崩壊撤退レベル（1H Zoneシグナルに付随）
        _invalidation = sig.get("invalidation")
        _reasons_with_inv = sig.get("reasons", [])
        if _invalidation is not None:
            _reasons_with_inv = list(_reasons_with_inv) + [f"__INV__:{_invalidation:.3f}"]
        if _shadow_bypass_gates:
            # rule:R3 2026-09-23: shadow bypass の cause を row に永続 (DB logs は 8000 行で
            # 刈り込まれ、`[SHADOW] <gate> bypass:` が 24h で消える)。選択条件には使わない。
            _reasons_with_inv = list(_reasons_with_inv) + [
                f"{_SHADOW_BYPASS_REASON_TAG} {_g}" for _g in _shadow_bypass_gates
            ]

        # ══════════════════════════════════════════════════════════════
        # ── 高摩擦ペア指値強制: 成行エントリー禁止 (RT摩擦>3pip) ──
        # ══════════════════════════════════════════════════════════════
        _base_mode_limit = _get_base_mode(mode)
        if _base_mode_limit == "scalp" and instrument in self._LIMIT_ONLY_SCALP:
            # v6.1: Strict Friction Guard — 指値失効後クールダウン中はブロック
            _fg_cd_key = f"{instrument}_{signal}"
            _fg_cd_ts = self._limit_expired_cd.get(_fg_cd_key)
            if _fg_cd_ts:
                _fg_age = (datetime.now(timezone.utc) - _fg_cd_ts).total_seconds()
                if _fg_age < self._LIMIT_EXPIRE_CD_SEC:
                    _block(f"friction_guard_cd({instrument},{_fg_age:.0f}s/{self._LIMIT_EXPIRE_CD_SEC}s)")
                    return
                else:
                    self._limit_expired_cd.pop(_fg_cd_key, None)

            _has_limit = any(isinstance(_r, str) and "__LIMIT_ENTRY__" in _r for _r in reasons)
            if not _has_limit:
                _block(f"limit_only({instrument},{entry_type})")
                return

        # ══════════════════════════════════════════════════════════════
        # ── Friction Minimizer: 指値遅延エントリー (Confluence Scalp v2) ──
        # confluence_scalp が __LIMIT_ENTRY__ マーカーを含む場合:
        #   現在価格が指値より不利 → pending_limits に保存して即時エントリー見送り
        #   現在価格が指値以下(BUY)/以上(SELL) → そのままエントリー (自然な良フィル)
        # ══════════════════════════════════════════════════════════════
        if entry_type == "confluence_scalp":
            _limit_price_entry = None
            for _r in reasons:
                if isinstance(_r, str) and _r.startswith("__LIMIT_ENTRY__:"):
                    try:
                        _limit_price_entry = float(_r.split(":")[1])
                    except Exception:
                        pass
                    break
            if _limit_price_entry is not None:
                _should_defer = False
                if signal == "BUY" and current_price > _limit_price_entry:
                    _should_defer = True
                elif signal == "SELL" and current_price < _limit_price_entry:
                    _should_defer = True
                if _should_defer:
                    _lm_key = f"{instrument}_{signal}_{entry_type}"
                    if _lm_key not in self._pending_limits:
                        self._pending_limits[_lm_key] = {
                            "signal": signal,
                            "limit_price": _limit_price_entry,
                            "sig": dict(sig),  # copy
                            "created": datetime.now(timezone.utc),
                            "mode": mode,
                            "sl": sl,
                            "tp": tp,
                            "instrument": instrument,
                        }
                        self._add_log(
                            f"📍 Limit Deferred: {signal} {instrument} "
                            f"limit={_limit_price_entry:.5f} "
                            f"(current={current_price:.5f}, waiting)"
                        )
                        # ── 🔗 OANDA: 指値設置ログ ──
                        self._add_log(
                            f"🔗 OANDA: [LIMIT_PLACED] {signal} {instrument} "
                            f"limit={_limit_price_entry:.5f} | "
                            f"SL={sl:.5f} TP={tp:.5f} (5min expiry)"
                        )
                    return  # 指値待ち → 即時エントリーしない

        # ══════════════════════════════════════════════════════════════
        # ── P0監視: スリッページ・スプレッド・COOLDOWN記録 ──
        # ══════════════════════════════════════════════════════════════
        if sig.get("slippage_signal_price_basis") == "entry_fill":
            _signal_price = current_price
        else:
            _signal_price = sig.get("entry", 0)  # シグナル関数のmid価格
        _sr_meta = sig.get("sr_meta")
        _pip_m_mon = 100 if (_is_jpy or "XAU" in instrument) else 10000
        _slippage = round((current_price - _signal_price) * _pip_m_mon, 2) if _signal_price else 0
        if signal == "SELL":
            _slippage = -_slippage  # SELL: bid<mid → 負のスリッページが正常
        # スプレッド（既にfetch済みの_ba変数を再利用）
        _spread_entry = 0.0
        try:
            if _ba:
                _spread_entry = round((_ba["ask"] - _ba["bid"]) * _pip_m_mon, 2)
        except Exception:
            pass
        # COOLDOWN経過時間 (DB記録用)
        # 2026-04-30 (rule:R3): 同 mode/instrument/direction/shadow の最新 exit からの経過秒。
        _cd_elapsed = 0.0
        _cd_age_dbg = self._get_cooldown_age(
            mode, instrument, signal, is_shadow=_is_shadow,
        )
        if _cd_age_dbg is not None:
            _cd_elapsed = round(_cd_age_dbg, 1)

        # ══════════════════════════════════════════════════════════════
        # ── Layer 0: spread_gate.should_block (audit 2026-05-01 P0-3) ──
        # modules/spread_gate.py を Live のシグナル経路に配線する。
        # 監査 (Pillar 4.1) で「定義されているが呼ばれていない」と判定された
        # ハードゲート。hour_mult / quoted spread / adjusted_rt の 3 軸を
        # 最低限チェックする(df_1m=None なので volume/ATR ratio は skip)。
        #
        # 適用範囲:
        #   - Scalp 系のみ (friction_for(mode="Scalp") に基づく閾値設計)。
        #   - ELITE_LIVE / PAIR_PROMOTED は spread_sl_gate と同じ理屈で免除。
        # 失敗時は保守的に「通過」させる (gate を blocker にしない)。
        # ══════════════════════════════════════════════════════════════
        if _base_mode == "scalp" and signal in ("BUY", "SELL"):
            _is_elite_live = self._is_elite_live(entry_type, instrument)
            _is_pair_promoted = (entry_type, instrument) in self._PAIR_PROMOTED
            if not (_is_elite_live or _is_pair_promoted):
                try:
                    from modules.spread_gate import should_block as _sg_should_block
                    _hour_utc = datetime.now(timezone.utc).hour
                    _sg_blocked, _sg_info = _sg_should_block(instrument, _hour_utc, df_1m=None)
                    if _sg_blocked:
                        _block(f"spread_gate({_sg_info.get('reason', 'unknown')})")
                        return
                except Exception:
                    pass  # gate 自身の障害で trading を止めない (保守)

        # ══════════════════════════════════════════════════════════════
        # ── v7.0: Spread/SL Gate — Fast Exit 根本対策 ──
        # スプレッドがSL距離の35%超 → エッジ不足で即死リスク
        # 本番データ: Fast Exit(<2min) N=11 PnL=-30.7pip の主因
        # v7.2: XAU専用閾値 45% — ATRベースSLが広く設計上4.2%程度だが安全網として緩和
        #
        # 2026-04-27 M1 修正 (rule:R3, lesson-master-integration-2026-04-27):
        #   ELITE_LIVE 3戦略は post-patch (2026-04-24) で fire=0 状態。
        #   原因仮説 #1: spread_sl_gate (35% threshold) が SL_dist 1-3pip regime
        #   で過剰 block。BT EV+0.58〜+1.06 の堅い edge を持つ ELITE_LIVE は
        #   spread/SL >35% でも数学的に正 EV (Wilson Half計算で正当化可)。
        #   ELITE_LIVE 戦略は本 gate を免除する (rule:R3 構造バグ修正)。
        # ══════════════════════════════════════════════════════════════
        _sl_dist_pips = abs(current_price - sl) * _pip_m_mon
        if _sl_dist_pips > 0 and _spread_entry > 0:
            _spread_sl_ratio = _spread_entry / _sl_dist_pips
            _ssl_threshold = 0.45 if "XAU" in instrument else 0.35
            # M1 (2026-04-27): ELITE_LIVE は spread_sl_gate 免除
            _is_elite_live = self._is_elite_live(entry_type, instrument)
            _is_pair_promoted = (entry_type, instrument) in self._PAIR_PROMOTED
            if _spread_sl_ratio > _ssl_threshold and not (_is_elite_live or _is_pair_promoted):
                _block(f"spread_sl_gate({_spread_entry:.1f}/{_sl_dist_pips:.1f}pip={_spread_sl_ratio:.0%}>{_ssl_threshold:.0%})")
                return
            elif _spread_sl_ratio > _ssl_threshold and (_is_elite_live or _is_pair_promoted):
                # ELITE_LIVE / PAIR_PROMOTED 通過時はログのみ
                self._add_log(
                    f"[LIVE_TIER_BYPASS] {entry_type} {instrument} spread_sl_ratio="
                    f"{_spread_sl_ratio:.0%}>{_ssl_threshold:.0%} → 通過"
                )

        _dow_regime = self._compute_dow_regime(instrument, _entry_time)
        _confluence = self._compute_confluence_tag(instrument, signal, _entry_time)

        # ══════════════════════════════════════════════════════
        # ── v9.4 PRIME gate (binding: prereg-6-prime-strategies-2026-04-21)
        # PRIME A/B live-lock must be decided before downstream shadow gates.
        # Tier C (engulfing_bb_TOKYO_EARLY) remains Shadow-only.
        # ══════════════════════════════════════════════════════
        _prime_match = classify_prime(entry_type, instrument, sig, _entry_time)
        _prime_lot_mult = 0.0
        _prime_tier = None
        if _prime_match:
            _prime_tier = _prime_match["tier"]
            _prime_lot_mult = _prime_match["lot_multiplier"]
            self._add_log(f"🎯 {prime_fingerprint(_prime_match)}")

        _prime_live_lock = bool(_prime_match and _prime_match.get("tier") in ("A", "B"))
        if _prime_live_lock and _os.environ.get("PRIME_OVERRIDE_ENABLED", "1") != "1":
            _prime_live_lock = False
            self._add_log("[PRIME] override disabled via env (PRIME_OVERRIDE_ENABLED=0)")

        _edge_cell_id = ""
        _edge_cell_lot = 0
        _edge_cell_force_live = False
        _edge_cell_mtf_shadow = bool(_is_shadow and _mtf_gate_action == "downgraded")
        try:
            _edge_cell = edge_cell_promote.match(
                strategy=entry_type,
                symbol=instrument,
                entry_time=_entry_time,
                direction=signal,
                v2_regime=_v2_regime or "",
                mtf_gate_action=_mtf_gate_action or "",
            )
            if _edge_cell is not None:
                # Tag by match eligibility, NOT by lot>0: DISABLED_CELLS rows
                # (lot=0, e.g. E8) must keep per-cell attribution so the
                # watchdog (is_shadow=0 only) stays sighted and shadow N keeps
                # accumulating for re-promotion judgement (fable5 audit
                # 2026-07-02 P1-4). Only the force-live override is lot-gated.
                _edge_cell_id = _edge_cell.cell_id
                _edge_cell_lot = edge_cell_promote.get_cell_lot(_edge_cell.cell_id, self._db)
                if _edge_cell_lot > 0:
                    _edge_cell_force_live = True
        except Exception as _edge_exc:
            self._add_log(f"[EDGE_CELL] match failed: {_edge_exc}")

        # rule:R3 2026-09-26: entry 時 SL/TP 構築の分岐 (SR/ATR 選択・clamp・C0c バッファ・
        # MTF TP bonus・range TP) と宣言/実発注の距離を row に永続 — 宣言 SL/TP との乖離を
        # fill 毎に復元するための provenance (record-only、選択子には触れない)。
        _reasons_with_inv = list(_reasons_with_inv or []) + [
            _format_sltp_construct_marker(
                _sltp_trace, current_price=current_price, sl=sl, tp=tp,
                pip_mult=(100 if _is_jpy_or_xau else 10000),
            )
        ]
        # rule:R3 2026-09-24: emit したプロセス (import=master / forked=worker)
        # を row に永続 — 二重エンジンの solo emission 帰属 (record-only)。
        _reasons_with_inv = list(_reasons_with_inv or []) + [self._emit_proc_marker()]

        # rule:R3 2026-11-03 (PR #363 Codex P2): shadow 総数上限 (max_open + 8) を
        # **最終 shadow 判定の後**に再チェック。max_open 節は live 上限を live 建玉数で
        # 判定するため、live 上限未満で節を通過した候補が下流 gate (session_hours /
        # regime / alpha_scan / spread_guard / velocity …) で shadow 化すると、旧実装が
        # 総数 ≥ max_open+8 で block していた経路を素通りしてしまう。ここで塞ぐ
        # (live 行は対象外 = live は shadow 建玉数で削らない)。
        if _is_shadow and _n_open >= _shadow_max:
            _block(f"max_open_shadow_cap({_n_open}/{_shadow_max})"); return

        trade_id = self._db.open_trade(
            direction=signal,
            entry_price=current_price,
            sl=sl, tp=tp,
            entry_type=entry_type,
            confidence=confidence,
            tf=tf,
            reasons=_reasons_with_inv,
            regime=regime,
            layer1_dir=layer1_dir,
            score=sig.get("score", 0),
            ema_conf=ema_conf,
            sr_basis=sr_basis,
            mode=mode,
            instrument=instrument,
            signal_price=_signal_price,
            spread_at_entry=_spread_entry,
            slippage_pips=_slippage,
            cooldown_elapsed=_cd_elapsed,
            is_shadow=_is_shadow,
            enforce_oanda_live_invariant=True,
            dow_regime=_dow_regime,
            v2_regime=_v2_regime,
            edge_cell_id=_edge_cell_id,
            confluence_score=_confluence.get("score"),
            confluence_details=_confluence.get("details"),
            # v9.3: MTF regime monitor (cache した payload を使う — 二重 fetch 回避)
            mtf_regime=(self._mtf_cache.get(instrument, (None, {}))[1] or {}).get("regime", ""),
            mtf_d1_label=int((self._mtf_cache.get(instrument, (None, {}))[1] or {}).get("d1", 3)),
            mtf_h4_label=int((self._mtf_cache.get(instrument, (None, {}))[1] or {}).get("h4", 3)),
            mtf_vol_state=str((self._mtf_cache.get(instrument, (None, {}))[1] or {}).get("vol", "")),
            # v9.3 Phase D: A/B gate routing
            gate_group=_gate_group,
            mtf_alignment=_mtf_alignment,
            mtf_gate_action=_mtf_gate_action,
        )

        # ── weekend_gap_fade: per-weekend latch を送信前に永続化 (pre-reg §2.5) ──
        # row 作成直後 / OANDA 送信前に set — restart しても同一週末の再発火なし。
        # 執行契約(B) AMENDMENT 2026-09-10: 放棄 row は ABANDONED_HALT /
        # ABANDONED_DRIFT を latch 状態として永続化 (§4.2/§4.3)。
        if _wg_entry and _wg_weekend_key:
            self._weekend_gap_latch_set(
                instrument, _wg_weekend_key,
                state=(_wg_abandon if _wg_abandon
                       else ("SKIPPED_SPREAD" if _wg_spread_skipped
                             else "EXECUTED")),
                trade_id=trade_id or "",
                spread_pips=_spread_entry,
            )

        # ── v9.x (2026-04-22): Alpha158 factor snapshot (post-insert UPDATE) ──
        # 15m 検証済み factor のみ。他 TF は early return で error dict を返すため skip.
        # 失敗時は silently skip — trading path blocker にしない.
        # Parameterized query (CWE-89 safe).
        if trade_id and tf == "15m":
            try:
                from tools.alpha_factor_snapshot import snapshot_at
                _snap = snapshot_at(instrument, tf="15m")
                if _snap and "error" not in _snap:
                    if _prime_match:
                        _snap = dict(_snap)
                        _snap["prime"] = {
                            "name": _prime_match["name"],
                            "tier": _prime_tier,
                            "lot_mult": _prime_lot_mult,
                        }
                    _snap_json = json.dumps(_snap, default=str)
                    with self._db._safe_conn() as _conn:
                        _cols = {
                            r[1] for r in _conn.execute("PRAGMA table_info(demo_trades)").fetchall()
                        }
                        if "alpha_snapshot" in _cols:
                            _conn.execute(
                                "UPDATE demo_trades SET alpha_snapshot = ? WHERE trade_id = ?",
                                (_snap_json, trade_id),
                            )
                            _conn.commit()
            except Exception as _snap_err:
                print(f"[alpha_snapshot] skip tid={trade_id}: {_snap_err}", flush=True)

        # ── 建値ガード用: ATR保存 ──
        # XAU uses same pip scale as JPY (100), fallback ATR must match
        # ATR=0/NaN防御: 最低3pipフロア (TS即死防止, v5.6監査)
        _is_jpy_or_xau_atr = _is_jpy or "XAU" in instrument
        _atr_raw = sig.get("atr", 0.07 if _is_jpy_or_xau_atr else 0.00070)
        _atr_floor = 0.03 if _is_jpy_or_xau_atr else 0.00030
        if not _atr_raw or _atr_raw != _atr_raw:  # 0, None, NaN
            _atr_raw = 0.07 if _is_jpy_or_xau_atr else 0.00070
        self._entry_atr[trade_id] = max(_atr_raw, _atr_floor)
        # v6.4: ADX保存 (Profit Extender 50%TP判定用)
        self._entry_adx[trade_id] = sig.get("adx", 0)
        # v6.5: DD Phase Tagging — エントリー時のDD状態を記録 (データ打ち切り回避)
        self._dd_phase_at_entry[trade_id] = self._defensive_mode
        # NOTE: ExposureManager への登録は shadow safety-net (L4252/4272/Q4 gate) を
        # 通過した後の最終 _is_shadow 値で行う必要があるため、後続ブロックで実施する。

        # ══════════════════════════════════════════════════════
        # ── 動的ロットサイジング v6.2: 3-Factor Model ──────
        # Factor 1: Risk    = SL距離正規化 (0.5 - 1.5)
        # Factor 2: Edge    = ATR/Spread品質 (0.5 - 1.5)
        # Factor 3: Boost   = 戦略ブースト × N制限 × DD防御
        # ══════════════════════════════════════════════════════
        _cfg_lot = MODE_CONFIG.get(mode, {})
        _base_sl_pips = _cfg_lot.get("base_sl_pips", 3.5)
        _is_jpy_or_xau_lot = _is_jpy or "XAU" in instrument
        _pip_m_d1 = 100 if _is_jpy_or_xau_lot else 10000
        _actual_sl_pips = sl_dist * _pip_m_d1

        # ── Factor 1: Risk (SL距離連動 — リスク額正規化) ──
        _risk_factor = min(_base_sl_pips / max(_actual_sl_pips, 0.5), 1.5)
        _risk_factor = max(_risk_factor, 0.5)

        # ── Factor 2: Edge (ATR/Spread比 — エッジ品質) ──
        _atr_val = sig.get("atr", 0.07 if _is_jpy_or_xau_lot else 0.00070)
        _atr_pips = _atr_val * _pip_m_d1
        _spread_pips = _spread_entry if _spread_entry > 0 else 0.4
        _edge_ratio = _atr_pips / max(_spread_pips, 0.1)

        if _edge_ratio >= 15:
            _edge_factor = 1.5
        elif _edge_ratio >= 10:
            _edge_factor = 1.3
        elif _edge_ratio >= 6:
            _edge_factor = 1.0
        elif _edge_ratio >= 3:
            _edge_factor = 0.7
        else:
            _edge_factor = 0.5

        # ── Factor 3: Boost (戦略 × N制限 × DD防御) ──
        _strat_boost = self._PAIR_LOT_BOOST.get(
            (entry_type, instrument),
            self._STRATEGY_LOT_BOOST.get(entry_type, 1.0)
        )
        _n_trades = self._strategy_n_cache.get(entry_type, 0)
        _n_cap = 1.0
        for _n_threshold, _n_max in self._N_LOT_TIERS:
            if _n_trades >= _n_threshold:
                _n_cap = _n_max
                break
        _strat_boost = min(_strat_boost, _n_cap)
        # v9.1: Kelly dynamic adjustment — data-driven lot sizing
        _kelly_dynamic_applied = False
        _static_boost = _strat_boost  # preserve original for logging
        if _n_trades >= 20:
            _strat_kelly = self._get_strategy_kelly(entry_type, instrument)
            if _strat_kelly is not None and _strat_kelly > 0:
                _kelly_half = _strat_kelly / 2.0
                _kelly_lot = min(_kelly_half, _strat_boost)
                if abs(_kelly_lot - _strat_boost) > 0.01:
                    self._add_log(
                        f"[KELLY] {entry_type} dynamic adj: "
                        f"static={_strat_boost:.2f}x → kelly_half={_kelly_half:.3f} "
                        f"→ {_kelly_lot:.3f}x (N={_n_trades})"
                    )
                    _kelly_dynamic_applied = True
                _strat_boost = _kelly_lot
        # v7.0: graduated DD lot multiplier (replaces binary 0.5)
        _eq_mult = self._dd_lot_mult
        # A2 (2026-04-28 aggressive-edge-deployment): aggregate-Kelly upward
        # boost (1.0..3.0). Composes with DD multiplier so DD guard remains
        # the floor. Final OANDA_LOT_RATIO_CAP (default 3.0) still bounds it.
        _agg_boost = self._get_agg_kelly_lot_boost()
        _boost_factor = _strat_boost * _eq_mult * _agg_boost

        # ── Combined lot ratio ──
        _lot_ratio = _risk_factor * _edge_factor * _boost_factor

        # ── v7.0: Kelly cap -- half-Kelly from learning engine stats ──
        _kelly_cap_applied = False
        _kelly = self._get_strategy_kelly(entry_type, instrument)
        if _kelly is not None and _kelly > 0:
            # Normalize Kelly fraction to lot_ratio scale:
            # half-Kelly fraction (e.g. 0.05) / base_lot_ratio (0.1) = max lot_ratio
            _kelly_lot_cap = _kelly * 0.5 / 0.1
            if _lot_ratio > _kelly_lot_cap:
                _lot_ratio = _kelly_lot_cap
                _kelly_cap_applied = True

        # ── Sentinel判定 v6.2: PAIR_PROMOTED/PAIR_LOT_BOOST はバイパス ──
        _is_sentinel = False
        _sentinel_reason = ""
        _base_mode_lot = _get_base_mode(mode)
        _pair_key = (entry_type, instrument)
        _is_pair_boosted = (_pair_key in self._PAIR_LOT_BOOST or
                            _pair_key in self._PAIR_PROMOTED)

        # v6.2 Safety: N<10の未検証戦略は原則Sentinel (PAIR指定免除)
        if _n_trades < 10 and not _is_pair_boosted:
            _is_sentinel = True
            _lot_ratio = 0.1
            _sentinel_reason = f"N={_n_trades}<10"
        elif _base_mode_lot == "scalp" and entry_type in self._SCALP_SENTINEL and not _is_pair_boosted:
            _is_sentinel = True
            _lot_ratio = 0.1
            _sentinel_reason = "SCALP_SEN"
        elif entry_type in self._UNIVERSAL_SENTINEL and not _is_pair_boosted:
            _is_sentinel = True
            _lot_ratio = 0.1
            _sentinel_reason = "UNI_SEN"

        # v9.0: lot上限をenv OANDA_LOT_RATIO_CAP で設定可能 (デフォルト3.0)
        # ロードマップPhase 3 Kelly Half (3.0lot) に対応
        _lot_cap = float(_os.environ.get("OANDA_LOT_RATIO_CAP", "3.0"))
        _min_lot_ratio = self._lot_floor_ratio_for(
            entry_type=entry_type,
            instrument=instrument,
            configured_pair_boost=self._PAIR_LOT_BOOST.get(_pair_key),
            is_sentinel=_is_sentinel,
        )
        _lot_ratio = max(_min_lot_ratio, min(_lot_ratio, _lot_cap))

        # ── v9.4 PRIME lot cap ──
        # Pre-registered trial lot: Tier A = 0.3x, Tier B = 0.1x。
        # min() で上書き — PRIME は small-lot 検証フェーズであり scaling ではない。
        # 既存 Kelly cap / N<10 Safety / DD defensive は PRIME cap 前後とも有効。
        if _prime_tier in ("A", "B"):
            _prime_capped = min(_lot_ratio, _prime_lot_mult)
            if _prime_capped < _lot_ratio:
                self._add_log(
                    f"[PRIME] lot cap: {_lot_ratio:.3f} → {_prime_capped:.3f}x "
                    f"(tier {_prime_tier} {_prime_match['name']})"
                )
            _lot_ratio = _prime_capped
            _sentinel_reason = f"PRIME-{_prime_tier}"

        _base_units = int(_os.environ.get("OANDA_UNITS", "10000"))
        _adjusted_units = int(_base_units * _lot_ratio)
        if entry_type in PRICE_SHOCK_REV_TIER1_TYPES:
            _lot_ratio = PRICE_SHOCK_REV_MIN_UNITS / max(_base_units, 1)
            _adjusted_units = PRICE_SHOCK_REV_MIN_UNITS
            _sentinel_reason = "PRICE_SHOCK_REV_MIN_LOT"
        if entry_type == "usdjpy_carry_dip_accumulator":
            # Rule-1 LIVE 意図的例外 (2026-06-08): N<30 単一レジーム=sanity 止まりのエッジ。
            # cascade に関係なく実資金リスクを MIN lot に固定 (price_shock と同じ 1000u)。
            # NOTE: TP-skip を持つ PRICE_SHOCK_REV_TIER1_TYPES には入れない (本戦略は TP 使用)。
            _lot_ratio = PRICE_SHOCK_REV_MIN_UNITS / max(_base_units, 1)
            _adjusted_units = PRICE_SHOCK_REV_MIN_UNITS
            _sentinel_reason = "USDJPY_CARRY_DIP_MIN_LOT"
        if entry_type == "sweep_reversion_eurgbp_late":
            # Rule-1 LIVE 意図的例外 (2026-06-12): 12y grid survivor だが live 実証は N=0。
            # cascade に関係なく実資金リスクを MIN lot (1000u) に固定 (carry dip と同型)。
            _lot_ratio = PRICE_SHOCK_REV_MIN_UNITS / max(_base_units, 1)
            _adjusted_units = PRICE_SHOCK_REV_MIN_UNITS
            _sentinel_reason = "SWEEP_REVERSION_EURGBP_MIN_LOT"
        if entry_type == "vix_carry_unwind":
            # Rule-2 LIVE 意図的固定 (2026-06-15, user 決裁): vix は Overlap pilot
            # (_PAIR_PROMOTED + session_filter={"Overlap"}, 5/21 1.0x 例外) のみで
            # LIVE 発火させる。5/21 の "1.0x" は FLAT (6/2) 導入前の判断で 5000u を
            # 意図したものではなく、FLAT が黙って 5000u に膨らませていた。Live 累計
            # N=5 (Rule1 N>=30 未達) のため cascade/FLAT に関係なく MIN lot (1000u)
            # に固定。5000u 昇格は Live N>=30 ∧ EV>0 で別途 pre-reg。
            # 併せて London×squeeze の GRAIL 経路を撤去 (下記 _GRAIL_CANDIDATES) —
            # 5/13 pilot が負けセルとして demote した London を GRAIL が黙って
            # 延命していた構造矛盾の解消 (carry dip / sweep と同型の fixed-lot 契約)。
            _lot_ratio = PRICE_SHOCK_REV_MIN_UNITS / max(_base_units, 1)
            _adjusted_units = PRICE_SHOCK_REV_MIN_UNITS
            _sentinel_reason = "VIX_CARRY_MIN_LOT"
        if entry_type == "hull_donchian_fade":
            # Rule-1 LIVE 意図的例外 (2026-06-12): holdout confirm 済みだが live 実証 N=0。
            # cascade に関係なく実資金リスクを固定 lot に強制 (carry dip / sweep と同型)。
            # 2026-06-12 user 指示で 1000u → 5000u 統一 (EUR_USD ≈ $0.5/pip)。
            _HULL_DONCHIAN_FADE_UNITS = 5000
            _lot_ratio = _HULL_DONCHIAN_FADE_UNITS / max(_base_units, 1)
            _adjusted_units = _HULL_DONCHIAN_FADE_UNITS
            _sentinel_reason = "HULL_DONCHIAN_FADE_FIXED_LOT_5000"
        if entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE:
            # Rule-1 pre-reg LOCK (2026-07-24, user 承認 option b): 固定 1000u
            # sentinel (price_shock と同型)。lot 3-factor / Kelly / DD lever /
            # agg-Kelly boost の一切を上書きし、cascade に関係なく MIN lot 固定
            # (pre-reg §3.1)。lot 増額は G3 通過後の別 R1 のみ。
            _lot_ratio = WEEKEND_GAP_FADE_UNITS / max(_base_units, 1)
            _adjusted_units = WEEKEND_GAP_FADE_UNITS
            _sentinel_reason = "WEEKEND_GAP_FADE_MIN_LOT"
        if entry_type in self._KALMAN_D7_LIVE_OVERRIDE:
            # Rule-1 LOCK (2026-09-01 pre-reg、user 承認同日): 05-28 決裁の
            # live 化 (SUCCESS = OANDA fill >=1) が bypass set 非所属 + FLAT 5000u の
            # 二重不適格で 96 日 fill ゼロだった carve-out。cascade
            # (_PAIR_LOT_BOOST 0.5 → floor 0.3 → FLAT 5000u) に関係なく MIN lot
            # (1000u) に固定 (carry dip と同型)。lot 増額は Live N>=30 の別 R1 のみ。
            # knowledge-base/wiki/decisions/kalman-d7-minlot-carveout-prereg-2026-09-01.md
            _lot_ratio = KALMAN_D7_MIN_UNITS / max(_base_units, 1)
            _adjusted_units = KALMAN_D7_MIN_UNITS
            _sentinel_reason = "KALMAN_D7_MIN_LOT"
        if _is_sentinel:
            # v7.6: XAU専用Sentinel単位数 — 1unit=1troy oz≈$4800
            # FX 0.01lot=1000u相当をXAUに適用すると 1000oz×$4800=$4.8M → margin拒絶
            # XAU Sentinel=1unit(1oz), FX Sentinel=1000u(0.01lot)
            _adjusted_units = 1 if _is_xau_inst else 1000
        # XAU: 1unit単位で注文可能、1000u丸め不要
        # FX: 最小1000u, 1000u単位丸め
        if _is_xau_inst:
            _adjusted_units = max(1, _adjusted_units)
        else:
            _adjusted_units = max(1000, (_adjusted_units // 1000) * 1000)

        # ── Flat-unit override (2026-06-02, rule:R2 lot↓ & σ↓) ──
        # 高WR/低PnL の原因解析 (Live N=148, avgU loss/win = 1.62x bias) を受け
        # LIVE FX fill を env で一律サイズ化。保護機構は温存:
        #   - XAU (1oz)        : bypass
        #   - Sentinel (N<10)  : bypass (validation lot 維持)
        #   - PRICE_SHOCK_REV  : bypass (専用 min lot)
        #   - PRIME-A/B        : bypass (small-lot 検証)
        # ロールバック: env を unset するのみで元の lot_ratio cascade に復帰
        _flat_units_env = _os.environ.get("OANDA_FORCE_FLAT_UNITS", "").strip()
        if (
            _flat_units_env
            and not _is_xau_inst
            and not _is_sentinel
            and entry_type not in PRICE_SHOCK_REV_TIER1_TYPES
            # 2026-06-12 rule:R3: Rule-1 意図的例外 2戦略は MIN lot 1000u 契約 (pre-reg LOCK)。
            # Live N<10 の間は Sentinel bypass で偶然保護されるが、N>=10 到達後に
            # FLAT が 1000u→5000u (5倍リスク) へ静かに上書きするため明示 bypass 必須
            and entry_type != "usdjpy_carry_dip_accumulator"
            and entry_type != "sweep_reversion_eurgbp_late"
            # 2026-06-15 rule:R2 (user 決裁): vix_carry_unwind も MIN lot 1000u 契約。
            # FLAT が 1000u→5000u に膨らませる挙動を遮断 (Overlap pilot を 1000u 固定)
            and entry_type != "vix_carry_unwind"
            # 2026-07-24: weekend_gap_fade は固定 1000u 契約 (pre-reg §3.1) — flat 上書き不可
            and entry_type != WEEKEND_GAP_FADE_ENTRY_TYPE
            # 2026-06-12 Codex review I-4: hull_donchian_fade は MIN lot 1000u 契約 — flat 上書き不可
            and entry_type != "hull_donchian_fade"
            # 2026-09-01 LOCK: kalman_d7 ×3 は MIN lot 1000u 契約 — flat 上書き不可
            # (FLAT 5000u が bypass 上限 1000u を超え carve-out を無効化していた)
            and entry_type not in self._KALMAN_D7_LIVE_OVERRIDE
            and _prime_tier not in ("A", "B")
        ):
            try:
                _flat_target = int(_flat_units_env)
                if _flat_target >= 1000 and _flat_target % 1000 == 0:
                    if _flat_target != _adjusted_units:
                        self._add_log(
                            f"[FLAT_UNITS] {entry_type} {instrument} "
                            f"{_adjusted_units}u → {_flat_target}u "
                            f"(OANDA_FORCE_FLAT_UNITS, original lot_ratio={_lot_ratio:.3f})"
                        )
                    _adjusted_units = _flat_target
                    _sentinel_reason = (
                        f"{_sentinel_reason}|FLAT" if _sentinel_reason else "FLAT"
                    )
            except (ValueError, TypeError):
                pass  # invalid env value → silently keep original

        # ── v7.0 LOT内訳ログ (透明化 + Kelly cap) ──
        _lot_breakdown = (
            f"📐 {_risk_factor:.2f}R×{_edge_factor:.1f}E×{_boost_factor:.2f}B"
            f"{'(K)' if _kelly_cap_applied else ''}"
            f"={'SEN' if _is_sentinel else f'{_lot_ratio:.2f}'}"
            f" → {_adjusted_units}u"
            f" [N={_n_trades} edge={_edge_ratio:.0f}"
            f"{f' DD{self._dd_lot_mult:.0%}' if self._defensive_mode else ''}"
            f"{f' {_sentinel_reason}' if _sentinel_reason else ''}]"
        )

        # ── OANDA連携: 昇格済み戦略のみミラーリング + 実行監査 + 🔗ラベルログ ──
        _shadow_at_open = _is_shadow  # v9.x: DB書込み時点の値を保存 (persistence fix)
        # rule:R3 2026-09-23: 「row 書込み時の live 意図」の**不変** snapshot。
        # `_shadow_at_open` は persistence-fix の差分検出用で、emergency trip /
        # GRAIL・C1・PRIME の live 復活 / `_apply_force_demoted_final_gate` が書き換える
        # 可変値 — promo cause の帰属条件には使わない (PR #293 review P2 4078373240:
        # C1 が fib_reversal を live 復活 → FD 最終ゲートが shadow へ戻し
        # `_shadow_at_open=True` を書くと `[PROMO_BLOCK] force_demoted` が落ちた)。
        _live_intent_at_open = not _is_shadow
        # ── P-V4 (2026-07-02): session filter 窓外 block の観測性 ──
        # _is_promoted_ex が「deciding factor」の cause タグを返すので、
        # mode_off / pair_demoted 等の上流 block を session filter に誤帰属
        # させない。判定はここで 1 回だけ (audit 時点の再評価は UTC hour 跨ぎで
        # 食い違い得るため)。counter 増分するがトレード自体は shadow として
        # 継続する (他の _block 呼び出しと違い drop ではなく downgrade)。
        _is_promoted, _promo_block_cause = self._is_promoted_ex(entry_type, instrument)
        _session_gate_blocked = _promo_block_cause == "session_filter"
        if _session_gate_blocked:
            _block("session_filter_live_downgrade", terminal=False)
        _diag_live_intent = (
            entry_type in self._SILENT_DROP_DIAG_TYPES
            and (
                _is_promoted
                or (entry_type, instrument) in self._PAIR_PROMOTED
                or self._kalman_d7_live_eligible(entry_type, instrument)
            )
        )
        if _edge_cell_force_live and _is_shadow:
            _is_shadow = False
            _shadow_reason_label = (
                "MTF_DOWNGRADE" if _edge_cell_mtf_shadow else "OTHER_UPSTREAM"
            )
            self._add_log(
                f"[EDGE_CELL] {_edge_cell_id} shadow→live force override "
                f"(was shadow due to: {_shadow_reason_label})"
            )
        # ── v7.0: Shadow Tracking — OANDAには絶対に送信しない ──
        if _is_shadow:
            if _diag_live_intent:
                self._add_log(
                    f"[SENTINEL_BLOCK_DIAG] {entry_type} candidate built but "
                    f"shadow-downgraded before OANDA promotion "
                    f"(mode={mode}, instrument={instrument})"
                )
            _is_promoted = False

        # ── v2.1 Emergency Trip (2026-04-24): vwap_mean_reversion OANDA 送信停止 ──
        # Live post-cutoff 16d: N=10 WR=40% PnL=-47.7pip (-4.77p/trade).
        # BT 365d (EV=+1.025/+0.672) との乖離が持続. Shadow は継続 (DB記録/統計).
        # Kill-switch: env var VWAP_MR_OANDA_TRIP (default=1); "0" で解除.
        # 解除条件: v2 sublimation logic が Shadow で N≥20 正 EV を実証.
        _VWAP_MR_OANDA_TRIP = _os.environ.get("VWAP_MR_OANDA_TRIP", "1") == "1"
        if _VWAP_MR_OANDA_TRIP and entry_type == "vwap_mean_reversion" and not _prime_live_lock:
            if not _is_shadow:
                _is_shadow = True
                _is_promoted = False
                _shadow_at_open = True
                self._add_log(
                    "[EMERGENCY_TRIP] vwap_mean_reversion OANDA 送信停止 "
                    "(Live N=10 WR=40% -47.7pip). Shadow 継続."
                )

        # ── v2.1.1 Emergency Trip (2026-04-25): bb_rsi_reversion OANDA 送信停止 ──
        # TP-hit deep-mining: USD_JPY × RANGE 全 session 統合 N=217 TP=70 SL=111.
        # AvgWin=+4.24p / AvgLoss=-3.94p (W:L=1.08), TP距離4.92p / SL距離4.27p (RR=1.17).
        # Break-even WR=48.1% required, 実測 32.3% → 構造的 EV負 (-0.58p/trade, PF=0.75).
        # Live OANDA の 60% (76 TP-hit) を占有 → 単一戦略集中リスク.
        # Kill-switch: env var BB_RSI_OANDA_TRIP (default=1); "0" で解除.
        # 解除条件: RR 1.5 拡張版が BT 365日で EV+ 実証 (pre-reg 別途).
        _BB_RSI_OANDA_TRIP = _os.environ.get("BB_RSI_OANDA_TRIP", "1") == "1"
        if _BB_RSI_OANDA_TRIP and entry_type == "bb_rsi_reversion" and not _prime_live_lock:
            if not _is_shadow:
                _is_shadow = True
                _is_promoted = False
                _shadow_at_open = True
                self._add_log(
                    "[EMERGENCY_TRIP] bb_rsi_reversion OANDA 送信停止 "
                    "(USD_JPY×RANGE N=217 EV=-0.58 PF=0.75 RR=1.17). Shadow 継続."
                )

        # ── 2026-09-10 (rule:R3) bb_squeeze v2 live hold — 配線修復に伴う shadow 限定 ──
        # e2-silent-cells-triage-2026-09-10 §2: SQUEEZE_REDESIGN_V2 の v2 評価器は
        # live 呼び出し規約 (bar_time=None) で 127 日間 構造的 None だった。同日の
        # 修復 (strategies/scalp/squeeze.py) で候補が再び流れるが、
        # bb_squeeze_breakout×EUR_USD は _PAIR_PROMOTED 在籍 (2026-05-07 登録、
        # 根拠 shadow N=14 EV=+0.01) かつ spread_gate / spread_sl_gate 免除のため、
        # 修復だけだと「一度も行使されたことのない live 送信経路」が突然開く。
        # v2 wave の設計意図は shadow 実測 (INSUFFICIENT_BT_EVIDENCE →
        # RECOMMEND_SHADOW、.ai/tasks 20260505-1947) であり、live 化は fresh
        # shadow N での R1 手続き未了 — よって v2 有効時は winner 経路も shadow に
        # 落とし、live 送信挙動を修復前 (= ゼロ) と同一に保つ。
        # Kill-switch: SQUEEZE_V2_LIVE_HOLD (default=1); R1 決裁後に "0" で解除。
        # SQUEEZE_REDESIGN_V2 が無効 (v1 評価器) の場合は適用しない (挙動不変 scope)。
        # 述語は _squeeze_v2_live_hold_active (R2 demote gate と共有、2026-12-05)。
        if (_squeeze_v2_live_hold_active(entry_type)
                and not _prime_live_lock):
            if not _is_shadow:
                _is_shadow = True
                _is_promoted = False
                _shadow_at_open = True
                self._add_log(
                    "[SQUEEZE_V2_LIVE_HOLD] bb_squeeze_breakout v2 winner → shadow 強制 "
                    "(配線修復 2026-09-10 rule:R3 — live 化は fresh shadow N の R1 決裁後)"
                )

        # ══════════════════════════════════════════════════════
        # v10 Q4 GATE (transition safety net during confidence_v2 rollout)
        # ══════════════════════════════════════════════════════
        # Binding pre-registration: confidence-q4-full-quant-2026-04-22.md §7
        # Rule: Kelly<0 AND Wilson_hi<BEV AND N>=15 for 4 strategies at conf>69.
        # Force Shadow regardless of PRIME/ELITE/tier status. This is the last-
        # chance defense in case confidence_v2 adjustment does not fully
        # eliminate the Q4 paradox in the first few weeks of live rollout.
        # Effect estimate: +572.7 pip/month recovery.
        # Planned removal: ~2026-06-03 after confidence_v2 validation.
        _q4_conf_val = float(sig.get("confidence", 0) or 0)
        # v2.1 fix (2026-04-24): ELITE_LIVE は Q4 gate からも免除
        #   — Q4 rule (Kelly<0 AND Wilson_hi<BEV AND N>=15) は 4 戦略の
        #   confidence_v2 transition を目的とした net で、DT幹の ELITE は
        #   別 pre-reg で BT STRONG 確認済み. 混在で LIVE が封じ込まれていた.
        if (not self._is_elite_live(entry_type, instrument)
                and not _prime_live_lock
                and _q4_should_shadow(entry_type, _q4_conf_val)):
            if not _is_shadow:
                _q4_reason = _q4_gate_reason(entry_type, _q4_conf_val) or "Q4_GATE"
                self._add_log(f"🛡️ {_q4_reason}")
            _is_shadow = True
            _is_promoted = False
        # ── v8.9: FORCE_DEMOTED/PAIR_DEMOTED がフィルターを全通過した場合も
        #    is_shadow=True にする。OANDAに送信されないトレードはshadowとしてマーク
        #    → エクイティ曲線から除外、統計から除外される
        # PRIME A/B fast-path (pre-reg override)
        if _prime_live_lock:
            if _is_shadow:
                self._add_log(
                    f"[PRIME] WARN: _is_shadow=True under PRIME lock — "
                    f"reverting (tier {_prime_tier} {_prime_match['name']})"
                )
            _is_shadow = False
            _is_promoted = True
            _shadow_at_open = False
            self._add_log(
                f"[PRIME] Live promote: {entry_type} {instrument} "
                f"→ LIVE (tier {_prime_tier}, lot {_prime_lot_mult:.2f}x)"
            )
        # ── v8.9: existing fallback; non-promoted/non-shadow trades are shadow.
        # 2026-05-20 Kalman D7 LIVE override: env enabled な kalman entries は fallback を bypass
        _kalman_live_pre = (self._kalman_d7_live_eligible(entry_type, instrument)
                            or self._usdjpy_carry_dip_live_eligible(entry_type, instrument)
                            or self._sweep_reversion_eurgbp_live_eligible(entry_type, instrument)
                            or self._hull_donchian_fade_live_eligible(entry_type, instrument))
        if not _is_promoted and not _is_shadow and not _kalman_live_pre:
            _is_shadow = True
        elif _kalman_live_pre and not _is_shadow:
            _is_promoted = True  # env LIVE override: 強制 promote
        # ── v9.0 Phase 0: Three-tier SHADOW gate ──
        # Non-ELITE, non-SENTINEL strategies are forced to shadow when _SHADOW_MODE is active.
        # This runs ON TOP of existing logic: even if _is_promoted=True, shadow overrides it
        # unless the strategy is elite or has a PAIR_PROMOTED entry for this instrument.
        # v9.4: PRIME A/B も Phase0 gate から免除 (binding pre-reg)
        # 2026-05-20 Kalman D7 LIVE override: bypass Phase0 SHADOW gate
        _kalman_live = (self._kalman_d7_live_eligible(entry_type, instrument)
                        or self._usdjpy_carry_dip_live_eligible(entry_type, instrument)
                        or self._sweep_reversion_eurgbp_live_eligible(entry_type, instrument)
                        or self._hull_donchian_fade_live_eligible(entry_type, instrument))
        if (self._SHADOW_MODE
                and _is_promoted
                and not _is_shadow
                and not self._is_elite_live(entry_type, instrument)
                and (entry_type, instrument) not in self._PAIR_PROMOTED
                and not _prime_live_lock
                and not _kalman_live):
            _is_shadow = True
            _is_promoted = False
            self._add_log(
                f"[SHADOW] Phase0 tier gate: {entry_type} {instrument} "
                f"→ shadow (not in ELITE_LIVE/PAIR_PROMOTED/PRIME)"
            )
        elif _kalman_live and not _is_shadow:
            # 明示 LIVE 化: _is_promoted を True に強制 (line 5180 fallback の shadow 化を防ぐ)
            _is_promoted = True
            self._add_log(
                f"[KALMAN_D7_LIVE] {entry_type} {instrument} → LIVE (env override, 0.1× lot)"
            )

        # ── v2.1.1 Grail Sentinel Bypass (2026-04-25) ──
        # TP-hit deep-mining 抽出の 4 grail cluster (Wlo>15%, EV>+9p, PF>3) を
        # Sentinel(0.01lot)で先行投入. フィルタ合致時のみ shadow gate 全段を
        # bypass し OANDA 送信. 0.01lot = 1000u 強制で実弾リスク最小化.
        # Pre-reg: knowledge-base/wiki/analyses/tp-hit-deep-mining-grail-2026-04-25.md
        # Kill-switch: env var GRAIL_SENTINEL_ENABLED (default=1); "0" で解除.
        _GRAIL_ENABLED = _os.environ.get("GRAIL_SENTINEL_ENABLED", "1") == "1"
        if _GRAIL_ENABLED and entry_type in self._GRAIL_CANDIDATES:
            try:
                _hour_utc = datetime.now(timezone.utc).hour
                _is_grail = self._check_grail_filter(entry_type, instrument, _hour_utc)
            except Exception as _ge:
                _is_grail = False
                self._add_log(f"[GRAIL] filter check failed ({_ge}) — bypass skipped")
            if _is_grail:
                _is_shadow = False
                _is_promoted = True
                _shadow_at_open = False
                # Force Sentinel lot: 0.01lot = 1000u (FX). XAU は別系統 (除外済).
                _adjusted_units = 1000
                self._add_log(
                    f"[GRAIL] {entry_type} {instrument} hour={_hour_utc} "
                    f"→ LIVE Sentinel (0.01lot=1000u) — pre-reg cluster match"
                )

        # ── 2026-04-27: C1-PROMOTE Bypass (rule:R1) ──
        # Q1' Cell Edge Audit で Bonferroni-significant な fib_reversal × Tokyo
        # × q0 × scalp (N=24 WR=87.5% Wlo=69.0% p_bonf=0.0007) を Live 投入。
        # Pre-reg: knowledge-base/wiki/decisions/pre-reg-cell-promotion-2026-04-27.md
        # Kill-switch: env var C1_PROMOTE_ENABLED (default=1); "0" で解除。
        # LOCK 期間: 2026-04-27 〜 2026-05-11。Live N≥30 で再評価。
        #
        # 2026-04-27 evening 修正 (lesson-cell-audit-bt-required-2026-04-27):
        #   既存 BT cache 確認で fib_reversal × USD_JPY × scalp aggregate が
        #   180d EV=-0.308 (N=66, WR=53.0%) と判明。Tokyo q0 cell の優位性は
        #   subset outlier 可能性が残存 → Recovery Path SENTINEL 整合の
        #   0.01 lot (1000u) に縮小。Live N で OOS 検証を継続。
        _C1_ENABLED = _os.environ.get("C1_PROMOTE_ENABLED", "1") == "1"
        if (_C1_ENABLED and not _is_promoted
                and entry_type in self._C1_PROMOTE_CANDIDATES):
            try:
                _hour_utc = datetime.now(timezone.utc).hour
                _is_c1 = self._check_c1_promote_filter(
                    entry_type, instrument, mode, _hour_utc, _spread_entry
                )
            except Exception as _c1e:
                _is_c1 = False
                self._add_log(f"[C1-PROMOTE] filter check failed ({_c1e}) — bypass skipped")
            if _is_c1:
                _is_shadow = False
                _is_promoted = True
                _shadow_at_open = False
                # Force C1 lot: 0.01lot = 1000u (FX, USD_JPY only) —
                # Recovery Path SENTINEL 整合 (downsized 0.05→0.01 evening 2026-04-27).
                _adjusted_units = 1000
                self._add_log(
                    f"[C1-PROMOTE] {entry_type} {instrument} hour={_hour_utc} "
                    f"spread={_spread_entry:.2f} → LIVE 0.01lot SENTINEL (1000u) — "
                    f"Q1' Bonferroni p=0.0007 / 180d BT aggregate EV=-0.308 cautious"
                )

        _is_shadow, _is_promoted, _shadow_at_open = self._apply_force_demoted_final_gate(
            entry_type=entry_type,
            instrument=instrument,
            is_shadow=_is_shadow,
            is_promoted=_is_promoted,
            shadow_at_open=_shadow_at_open,
        )

        if _edge_cell_force_live:
            # P0-1 (fable5 audit, user 決裁 2026-07-03, rule:R2): pre-reg LOCK の
            # 固定 lot にも DD defensive multiplier を適用する。固定サイズの統計的
            # 純度より口座防御を優先し、min 1000u floor でクリーン N 蓄積は継続。
            # ref: knowledge-base/wiki/decisions/fable5-phase-a-p0-fixes-2026-07-03.md
            _edge_cell_units = max(
                1000, int(_edge_cell_lot * float(self._dd_lot_mult or 1.0))
            )
            if _is_shadow:
                self._add_log(
                    f"[EDGE_CELL] {_edge_cell_id} force-live override: "
                    f"{entry_type} {instrument} -> LIVE {_edge_cell_units}u"
                )
            _is_shadow = False
            _is_promoted = True
            _adjusted_units = _edge_cell_units

        # ══════════════════════════════════════════════════════════════
        # ── SHADOW-ONLY MODE GATE (2026-07-10, user 承認 D2) ──
        # MODE_CONFIG shadow_only=True のモード (daytrade_audjpy 等) は
        # ここで必ず shadow 化する。配置根拠:「資格」ではなく「実状態」の
        # 最終段 — PRIME live-lock / GRAIL / C1-PROMOTE / Kalman D7 /
        # edge-cell force-live の全 promote-raising override より後、
        # OANDA 送信判定 (_is_promoted) より前。これ以降に _is_promoted を
        # True に戻す経路は存在しない (SHIELD/agg-Kelly/MC-ruin は降格のみ)
        # ため、N<10 sentinel minlot・_SHIELD_EUR_DT_WHITELIST bypass を
        # 含む全経路で OANDA 発注ゼロを構造的に保証する。
        # resend 経路は _resend_promote_gate_block_reason 側で同判定。
        # ══════════════════════════════════════════════════════════════
        if _mode_is_shadow_only(mode):
            if _is_promoted or not _is_shadow:
                self._add_log(
                    f"[SHADOW_ONLY_MODE] {mode}: {entry_type} {instrument} "
                    "→ shadow 強制 (mode-level structural guard, OANDA 送信なし)"
                )
            _is_shadow = True
            _is_promoted = False

        # ── v9.x: Shadow persistence fix ──
        # Bug: open_trade()はL3890の_is_shadowで書込み。その後の安全ネット
        # (L4049: not promoted→shadow, L4055: Phase0 gate)でis_shadowが変更されても
        # DBに反映されず統計が汚染される。変更があった場合のみUPDATEを発行。
        if _is_shadow != _shadow_at_open:
            self._db.update_shadow_status(trade_id, _is_shadow)
            self._add_log(
                f"[SHADOW_FIX] Persisted is_shadow={_is_shadow} for {trade_id} "
                f"(was {_shadow_at_open} at open_trade)"
            )

        # v6.5/v9.x: Exposure tracking — safety-net escalation 後の最終 _is_shadow で登録。
        # Shadow は登録のみ、集計から除外 (OANDA未送信のため実弾リスクなし)。
        # 早期登録すると Q4 gate / Phase0 gate / FORCE_DEMOTED 経由で Shadow 化された
        # トレードが LIVE として計上されてしまい、後続の LIVE を exposure cap で block する。
        # weekend_gap_fade は固定 1000u sentinel (pre-reg §3.1) — env 10000u の
        # まま登録すると §2.4 の 3 ペア同時執行 (broad-USD gap) で legs 1-2 が
        # USD 20k を占有し leg 3 の check_new_trade が 20k cap に誤衝突する
        # (= pre-reg が禁じる selective non-execution)。incoming-check 側
        # (_exp_units_est) と同じ実ユニットを登録する (review fix 2026-07-25)。
        self._exposure_mgr.add_position(trade_id, instrument, signal,
                                        _edge_cell_units if _edge_cell_force_live
                                        else (WEEKEND_GAP_FADE_UNITS if _wg_entry
                                              else int(_os.environ.get("OANDA_UNITS", "10000"))),
                                        is_shadow=bool(_is_shadow))

        # ── v6.4 SHIELD: EUR_USD DT/1H OANDA遮断 (scalp継続) ──
        # v7.0: ホワイトリスト戦略はSHIELD免除 (MR系高EV, N<10 Safety で自動Sentinel)
        if _is_promoted and mode in self._OANDA_MODE_BLOCKED:
            if entry_type in self._SHIELD_EUR_DT_WHITELIST:
                self._add_log(
                    f"[SHIELD] EUR DT whitelist bypass: {entry_type} mode={mode} "
                    f"(N<10→Sentinel自動適用)"
                )
            elif _edge_cell_force_live:
                # Edge cell pre-reg LOCK 2026-05-26: cell-specific force-live
                # overrides the broad mode kill-switch while preserving it for
                # non-edge-cell strategies.
                self._add_log(
                    f"[SHIELD] EDGE_CELL bypass: {_edge_cell_id} {entry_type} "
                    f"mode={mode} → keep _is_promoted=True for force-live"
                )
            elif self._sweep_reversion_eurgbp_live_eligible(entry_type, instrument):
                # 2026-06-12 rule:R1 意図的例外: daytrade_eurgbp は mode ごと OANDA 遮断だが、
                # sweep_reversion_eurgbp_late のみ env 有効時に bypass (MIN lot 1000u 固定済)。
                self._add_log(
                    f"[SHIELD] SWEEP_REVERSION_EURGBP bypass: {entry_type} "
                    f"mode={mode} → keep _is_promoted=True (env LIVE override)"
                )
            else:
                self._add_log(f"[SHIELD] OANDA blocked: mode={mode}")
                _is_promoted = False
        _bridge_active = self._oanda.active
        _mode_allowed = self._oanda.is_mode_allowed(mode)
        _strat_mode = self._oanda.get_strategy_mode(entry_type)

        # ── ロットタグ生成（OANDA送信ログ用）──
        _lot_tag = ""
        if _is_sentinel:
            _lot_tag = "(🔬SEN)"
        elif self._defensive_mode:
            _lot_tag = f"(🛡️DD{self._dd_lot_mult:.0%} {_strat_boost}x)"
        elif _strat_boost > 1.0:
            _lot_tag = f"(🚀{_strat_boost}x)"

        # ── SENTINEL判定: コントロールパネルの "sentinel" モードなら0.01lot固定 ──
        if _strat_mode == "sentinel":
            # v7.6: XAU=1unit(1oz), FX=1000u(0.01lot) — 同上
            _adjusted_units = 1 if _is_xau_inst else 1000
            _lot_tag = "(🔬SEN/CMD)"
        if _edge_cell_force_live:
            _adjusted_units = _edge_cell_units
            _lot_tag = f"(EDGE-{_edge_cell_id})"
            if _edge_cell_units != _edge_cell_lot:
                _lot_tag = f"(EDGE-{_edge_cell_id} 🛡️DD{self._dd_lot_mult:.0%})"
                self._add_log(
                    f"[EDGE_CELL] {_edge_cell_id} DD defensive sizing: "
                    f"pre-reg {_edge_cell_lot}u × {self._dd_lot_mult:.2f} "
                    f"→ {_edge_cell_units}u (floor 1000u)"
                )

        # ── v6.4 SHIELD: OANDA lot hard cap ──
        if _adjusted_units > self._OANDA_LOT_CAP:
            self._add_log(
                f"[SHIELD] Lot capped {_adjusted_units}u → {self._OANDA_LOT_CAP}u"
            )
            _adjusted_units = self._OANDA_LOT_CAP

        # ── Edge cell SIZE lever — Candidate.lot_multiplier (added 2026-06-08) ──
        # Applied AFTER Kelly/PRIME/N-cap/DD/sentinel clamping so strategy intent
        # can BOOST a cell that was N-capped to defensive. Multiplier of 0 = skip.
        # See docs/superpowers/specs/2026-06-08-session-time-bias-bb-rsi-edge-cell-redesign-design.md
        # Reads from sig dict key "lot_multiplier" (set by strategy via Candidate).
        # Skipped for sentinel (1000u validation lot) and edge_cell force-live paths
        # to avoid double-application. Hard cap re-applied after.
        _adjusted_units_after = self._resolve_units_with_multiplier(
            _adjusted_units, sig, _is_sentinel, _edge_cell_force_live, _is_xau_inst
        )
        if _adjusted_units_after != _adjusted_units:
            self._add_log(
                f"[LOT_MULT] {entry_type} {instrument}: "
                f"{_adjusted_units} → {_adjusted_units_after} "
                f"(mult={sig.get('lot_multiplier', 1.0):.2f})"
            )
        _adjusted_units = _adjusted_units_after

        if _is_promoted:
            # ── v9.0 SHIELD: Aggregate Kelly Gate ──
            # aggregate Kelly < 0 のとき SENTINEL以外のOANDA転送をブロック
            # (P1 fix 2026-07-02: _get_aggregate_kelly は raw 値を返すようになり
            #  本 gate が初めて実効化。1000u 固定契約戦略は min-lot bypass — 下記)
            if _strat_mode != "sentinel" and not _is_sentinel and not _edge_cell_force_live:
                _agg_kelly = self._get_aggregate_kelly()
                if _agg_kelly is not None and _agg_kelly < 0:
                    if self._agg_kelly_gate_minlot_bypass(
                            entry_type, _adjusted_units, _is_xau_inst):
                        self._add_log(
                            f"[SHIELD] Aggregate Kelly gate BYPASS (min-lot pre-reg "
                            f"contract {_adjusted_units}u): {_agg_kelly:.3f} < 0 but "
                            f"{entry_type} {instrument} kept live"
                        )
                    else:
                        self._add_log(
                            f"[SHIELD] Aggregate Kelly gate: {_agg_kelly:.3f} < 0 → "
                            f"OANDA blocked for {entry_type} {instrument} (SENTINEL still allowed)"
                        )
                        self._add_oanda_audit(
                            trade_id=trade_id, entry_type=entry_type,
                            is_live=False, bridge_status="blocked",
                            block_reason=f"agg_kelly={_agg_kelly:.3f}<0",
                            direction=signal, instrument=instrument,
                            units=_adjusted_units,
                            sr_meta=_sr_meta,
                        )
                        _is_promoted = False  # fall through to non-OANDA path
            elif _edge_cell_force_live:
                self._add_log(
                    f"[SHIELD] EDGE_CELL Kelly bypass: {_edge_cell_id} {entry_type} "
                    f"(per-cell Kelly Half pre-reg LOCK)"
                )

            # ── v9.1 SHIELD: Monte Carlo Ruin Gate ──
            # ruin_probability > 70% のとき SENTINEL以外のOANDA転送をブロック
            if _is_promoted and _strat_mode != "sentinel" and not _is_sentinel:
                _ruin_prob = self._get_ruin_probability()
                if _ruin_prob is not None and _ruin_prob > 0.7:
                    self._add_log(
                        f"[SHIELD] MC ruin gate: {_ruin_prob:.1%} > 70% → "
                        f"OANDA blocked for {entry_type} {instrument}"
                    )
                    self._add_oanda_audit(
                        trade_id=trade_id, entry_type=entry_type,
                        is_live=False, bridge_status="blocked",
                        block_reason=f"mc_ruin={_ruin_prob:.3f}>0.7",
                        direction=signal, instrument=instrument,
                        units=_adjusted_units,
                        sr_meta=_sr_meta,
                    )
                    _is_promoted = False  # fall through to non-OANDA path

        # v9.x: SHIELD / Kelly / MC ruin gate で _is_promoted=False に落ちた trade を
        # Shadow として確定させる。未送信 (oanda_trade_id=NULL) かつ is_shadow=0 のまま
        # DB に残ると、5 分以内の Render 再起動で _resend_pending_oanda_trades() が
        # gate を迂回して resend してしまうため。
        if not _is_promoted and not _is_shadow and not _prime_live_lock:
            _is_shadow = True
            self._db.update_shadow_status(trade_id, True)
            # ExposureManager の状態も同期 (既に登録済みのレコードを Shadow に更新)
            self._exposure_mgr.set_shadow_status(trade_id, True)
            self._add_log(
                f"[SHADOW_FIX] Post-gate escalation: {entry_type} {instrument} "
                f"→ shadow (OANDA gate blocked, excluded from resend, "
                f"cause={_promo_block_cause or 'post_gate'})"
            )

        # rule:R3 2026-09-23 (pre-send-guard-observability-r3): promotion gate の block
        # cause (`_is_promoted_ex` 戻り値、上 7542 で 1 回だけ評価) を **event 時点**で
        # row reasons `[PROMO_BLOCK] <cause>` + audit `shadow_tracking(promo_block:<cause>)`
        # に永続する。転記時に現在の strategy mode を読むと mode 変更後に誤帰属する
        # (Codex P2 4075642847)。条件 = 「row 書込み時は live 意図 (_live_intent_at_open、
        # 不変 snapshot) → 送信判定までに shadow 化 ∧ 非 promoted」= v8.9 fallback (無ログ) /
        # post-gate escalation / SHIELD / live 復活後の FD・PAIR 最終ゲート経由の全 flip を
        # 1 箇所で拾う (可変の _shadow_at_open は使わない — review P2 4078373240)。除外: 上流 bypass で最初から
        # shadow の row ([SHADOW_BYPASS] 側で帰属) / shadow_only mode (構造的 shadow、
        # promo cause は moot) / cause 空 (SHIELD・VWAP trip・Kelly・MC ruin — Kelly・MC は
        # 自前の `blocked` audit 行を持つ) は従来どおり素の shadow_tracking。
        _post_gate_promo_cause = ""
        if (_is_shadow and _live_intent_at_open and not _is_promoted
                and _promo_block_cause and not _mode_is_shadow_only(mode)):
            _post_gate_promo_cause = _promo_block_cause
            self._persist_promo_block_marker(trade_id, _promo_block_cause)
            # v8.9 fallback (7680) は無ログで shadow 化するため、event 時点の一次ソース
            # としてここで 1 行残す (Render/DB logs; 永続面は reasons marker + audit)。
            self._add_log(
                f"[PROMO_BLOCK] {entry_type} {instrument} trade={trade_id} → shadow "
                f"(cause={_promo_block_cause}, persisted to reasons + oanda_audit)"
            )

        _ldn_live_send = bool(_is_promoted and not _is_shadow and _bridge_active and _mode_allowed)
        _ldn_units, _ldn_lever_applied = (
            self._resolve_ldn_morning_size_lever(
                _adjusted_units,
                _edge_cell_id,
                _entry_time,
                is_shadow=False,
            )
            if _ldn_live_send
            else (_adjusted_units, False)
        )
        if _ldn_lever_applied:
            self._add_log(
                f"[LDN_MORNING_SIZE] {_edge_cell_id} {entry_type} {instrument} "
                f"hour={_entry_time.astimezone(timezone.utc).hour:02d} "
                f"{_adjusted_units}u -> {_ldn_units}u (0.5x LIVE-only)"
            )
            _adjusted_units = _ldn_units
            _lot_tag = f"{_lot_tag}(LDN0.5x)" if _lot_tag else "(LDN0.5x)"
            self._db.append_trade_reason(trade_id, LDN_MORNING_SIZE_LEVER_REASON)

        # T5 pre-reg (JPYキャップ撤退) SIZE lever — LDN lever と同じ最後段・LIVE-only
        _jpy_cap_units, _jpy_cap_lever_applied = (
            self._resolve_jpy_cap_exit_size_lever(
                _adjusted_units,
                entry_type,
                is_shadow=False,
            )
            if _ldn_live_send
            else (_adjusted_units, False)
        )
        if _jpy_cap_lever_applied:
            self._add_log(
                f"[JPY_CAP_EXIT_SIZE] {entry_type} {instrument} "
                f"{_adjusted_units}u -> {_jpy_cap_units}u "
                f"(0.5x LIVE-only, pre-reg T5 発動 2026-06-18)"
            )
            _adjusted_units = _jpy_cap_units
            _lot_tag = f"{_lot_tag}(JPYCAP0.5x)" if _lot_tag else "(JPYCAP0.5x)"
            self._db.append_trade_reason(trade_id, JPY_CAP_EXIT_SIZE_LEVER_REASON)

        if _is_promoted:
            if _bridge_active and _mode_allowed:
                # ── v6.4 SHIELD: Quick-Harvest TP (OANDA専用) ──
                # v6.5: RANGE MR は BB_mid TP で既に短縮済み → 二重Harvest禁止
                #        ×0.70 重ね掛け → 実効RR≈0.56 → 損益分岐WR=64% (無理ゲー)
                _tp_oanda = tp
                _broker_tp_basis = (
                    "exempt" if (entry_type, instrument) in self._QUICK_HARVEST_EXEMPT
                    else "passthrough")
                _broker_tp_mult = 1.0
                if ((entry_type, instrument) not in self._QUICK_HARVEST_EXEMPT
                        and not _is_range_mr
                        and _signal_price and _signal_price > 0
                        and abs(tp - _signal_price) > 0):
                    _tp_oanda = _signal_price + (tp - _signal_price) * self._QUICK_HARVEST_MULT
                    _broker_tp_basis = "qh"
                    _broker_tp_mult = self._QUICK_HARVEST_MULT
                    self._add_log(
                        f"[SHIELD] Quick-Harvest TP: {tp:.{_price_dec}f} → "
                        f"{_tp_oanda:.{_price_dec}f} (×{self._QUICK_HARVEST_MULT})"
                    )
                elif _is_range_mr:
                    _broker_tp_basis = "range_mr"
                    self._add_log(
                        f"[RANGE_EXIT] Quick-Harvest bypassed — "
                        f"BB_mid TP preserved ×1.0 | TP={tp:.{_price_dec}f}"
                    )
                if entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE:
                    # pre-reg §2.3: TP なし — OANDA 注文には takeProfit を付けない
                    # (demo row の TP は 500p sentinel、monitor 側も TP-hit skip)。
                    # _QUICK_HARVEST_EXEMPT にも登録済みで ×0.85 短縮は非適用。
                    _tp_oanda = None
                    _broker_tp_basis = "wg_none"
                # rule:R3 2026-09-26: broker へ送る TP の構築 (C0b) を row に永続
                # (record-only、送信可否・TP 値には無関係。demo 行 tp 列は宣言 TP のまま)。
                try:
                    self._db.append_trade_reason(
                        trade_id,
                        _format_broker_tp_marker(
                            _broker_tp_basis, _broker_tp_mult,
                            broker_tp=_tp_oanda, entry_price=current_price,
                            pip_mult=(100 if _is_jpy_or_xau else 10000),
                        ),
                    )
                except Exception as _btp_exc:
                    self._add_log(f"[BROKER_TP] marker append failed: {_btp_exc}")
                # ── 実弾実行パス ──
                # Pass entry_type so the bridge can stamp a strategy-name
                # 'sent' audit row when it owns that write. skip_sent_audit=True
                # tells the bridge NOT to write its own 'sent' row — the
                # caller-side `_add_oanda_audit` below writes the 'sent' row
                # with full sr_meta intact (single source of truth).
                # The bridge gate verdict (return value) decides whether the
                # 'sent' row may be written at all: bridge-internal gates
                # (daily-loss halt etc.) write their own 'blocked' row and
                # return False (2026-07-02 gate-asymmetry fix, rule:R3).
                _send_accepted = self._oanda.open_trade(
                    demo_trade_id=trade_id,
                    direction=signal,
                    sl=sl, tp=_tp_oanda,
                    mode=mode,
                    instrument=instrument,
                    callback=lambda did, oid: self._db.set_oanda_trade_id(did, oid),
                    units=_adjusted_units,
                    log_callback=self._add_log,
                    lot_label=_lot_tag,
                    signal_price=_signal_price,
                    entry_type=entry_type,
                    skip_sent_audit=True,
                    # weekend_gap_fade: 成行 1 回のみ・リトライなし (pre-reg §2.2)
                    # + 実 fill slippage を demo row に永続化 (G1 gate 入力)
                    max_attempts=(1 if entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE
                                  else 3),
                    record_fill_slippage=(
                        entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE),
                    # 執行契約(B) §4.4 (AMENDMENT 2026-09-10): tradeable 確認後
                    # の FOK が MARKET_HALTED cancel で返った場合 (解除直後 race)
                    # のみ 30s 後に 1 回だけ再送 (最大計 2 送信、FOK 維持)。
                    # 他の cancel/エラー reason は従来どおり再送禁止。
                    halt_race_resend=(
                        entry_type == WEEKEND_GAP_FADE_ENTRY_TYPE),
                )
                if _send_accepted:
                    _lot_disp_sent = (f"{_adjusted_units}oz" if _is_xau_inst
                                      else f"{_adjusted_units}u({_adjusted_units/10000:.2f}lot)")
                    self._add_log(
                        f"🔗 OANDA: [SENT] {signal} {instrument} "
                        f"{_lot_disp_sent} {_lot_tag} "
                        f"SL={sl:.{_price_dec}f} "
                        f"TP={self._fmt_tp_for_sent_log(_tp_oanda, _price_dec)}"
                    )
                    self._add_oanda_audit(
                        trade_id=trade_id, entry_type=entry_type,
                        is_live=True, bridge_status="sent",
                        block_reason="",
                        direction=signal, instrument=instrument,
                        units=_adjusted_units,
                        sr_meta=_sr_meta,
                    )
                    # v9.4: PRIME trade tag for 2026-05-15 re-evaluation
                    if _prime_match:
                        self._add_log(
                            f"🏷️ PRIME_TAG: {_prime_match['name']} "
                            f"tier={_prime_tier} trade={trade_id}"
                        )
                else:
                    # Bridge refused transmission (daily-loss halt / inactive /
                    # mode excluded / bad instrument). The bridge owns the
                    # 'blocked' audit row for its own gates — never write a
                    # 'sent' row here. Escalate to shadow so the un-sent trade
                    # (oanda_trade_id=NULL) neither contaminates clean-live
                    # aggregates (FLAG_DRIFT) nor gets picked up by
                    # _resend_pending_oanda_trades() after a restart.
                    _is_shadow = True
                    self._db.update_shadow_status(trade_id, True)
                    self._exposure_mgr.set_shadow_status(trade_id, True)
                    self._add_log(
                        f"[SHADOW_FIX] Bridge refused transmission: {entry_type} "
                        f"{instrument} trade={trade_id} → shadow "
                        f"(no 'sent' audit, excluded from clean-live and resend)"
                    )
            else:
                # ── Bridge非アクティブまたはモード除外 ──
                _br = "bridge_inactive" if not _bridge_active else f"mode_{mode}_not_allowed"
                self._add_log(
                    f"🔗 OANDA: [BLOCKED] {signal} {instrument} — "
                    f"Reason: {_br}"
                )
                self._add_oanda_audit(
                    trade_id=trade_id, entry_type=entry_type,
                    is_live=False, bridge_status="blocked",
                    block_reason=_br,
                    direction=signal, instrument=instrument,
                    units=_adjusted_units,
                    sr_meta=_sr_meta,
                )
                # rule:R3 2026-09-23: 上の bridge 拒否経路と対称に shadow 化する。DB row は
                # write-time invariant (demo_db.open_trade, 48025ebd3) で既に is_shadow=1
                # だが、in-memory _is_shadow / ExposureManager は live のままで、実弾なしの
                # exposure 計上 + marker ログ無し (転記時に (c2) を識別できない) だった。
                _is_shadow = True
                self._db.update_shadow_status(trade_id, True)
                self._exposure_mgr.set_shadow_status(trade_id, True)
                self._add_log(
                    f"[SHADOW_FIX] Pre-send guard: {entry_type} {instrument} "
                    f"trade={trade_id} → shadow ({_br}, no 'sent' audit, "
                    f"excluded from clean-live and resend)"
                )
        else:
            # ── OANDA未連携: 理由を詳細記録 + 🔗ラベル ──
            _promo = self._promoted_types.get(entry_type, {})
            _promo_n = _promo.get("n", 0)
            _promo_status = _promo.get("status", "pending")
            _block_reason = ""
            if _is_shadow:
                # P-V4 (2026-07-02): session filter 窓外 block は原因を明示。
                # "(" 以降は _block_counts の切り詰め規約と同じで、prefix
                # "shadow_tracking" は既存 grep/tool 互換 (drift guard は
                # startswith 対応済み)。
                # weekend_gap_fade: cap skip / R2 stop は原因を機械可読で永続
                # (pre-reg §2.2: block_cause=weekend_gap_spread_cap + 実測値保存)
                # 優先順位: wg 固有 cause > legacy `session_filter_out` (P-V4 契約、
                # promo_block:session_filter の alias — promo_block_cause_from_audit
                # が正規化する) > `promo_block:<cause>` (R3 2026-09-23) > 素の値。
                _block_reason = _resolve_shadow_audit_block_reason(
                    _is_shadow,
                    (_wg_shadow_cause if (_wg_entry and _wg_shadow_cause)
                     else ("shadow_tracking(session_filter_out)"
                           if _session_gate_blocked
                           else (f"shadow_tracking(promo_block:{_post_gate_promo_cause})"
                                 if _post_gate_promo_cause
                                 else SHADOW_TRACKING_BLOCK_REASON))),
                )
            elif _strat_mode == "off":
                _block_reason = "手動停止"
            elif mode in self._OANDA_MODE_BLOCKED:
                _block_reason = f"shield_mode_blocked({mode})"
            elif (entry_type, instrument) in self._PAIR_DEMOTED:
                _block_reason = f"pair_demoted({instrument})"
            elif self._is_force_demoted_entry(entry_type):
                _block_reason = "force_demoted"
            elif _promo_status == "demoted":
                _block_reason = f"auto_demoted(N={_promo_n},EV={_promo.get('ev', 0):+.2f})"
            else:
                _block_reason = f"pending(N={_promo_n}/30)"

            self._add_oanda_audit(
                trade_id=trade_id, entry_type=entry_type,
                is_live=False, bridge_status="skipped",
                block_reason=_block_reason,
                direction=signal, instrument=instrument,
                units=_adjusted_units,
                sr_meta=_sr_meta,
            )
            if _diag_live_intent:
                self._add_log(
                    f"[SENTINEL_BLOCK_DIAG] {entry_type} OANDA skipped after "
                    f"candidate build: {_block_reason} "
                    f"(mode={mode}, instrument={instrument}, shadow={_is_shadow})"
                )
            self._add_log(
                f"🔗 OANDA: [SKIP] {entry_type} — Reason: {_block_reason}"
            )

        # エントリー理由の要約（✅マーク付きの理由を抽出）
        _confirmed_reasons = [r for r in reasons if "✅" in r]
        _reason_summary = " / ".join(_confirmed_reasons[:3]) if _confirmed_reasons else entry_type

        from modules.demo_db import pip_multiplier as _pm
        _pip_m = _pm(instrument)
        rr_actual = round(tp_dist / sl_dist, 1) if sl_dist > 0 else 0
        self._add_log(
            f"{cfg['icon']} 📥 IN [{cfg['label']}]: {signal} @ {current_price:.{_price_dec}f} | "
            f"SL {sl:.{_price_dec}f}({sl_dist*_pip_m:.1f}p) TP {tp:.{_price_dec}f}({tp_dist*_pip_m:.1f}p) RR1:{rr_actual} | "
            f"Type: {entry_type} | Conf: {confidence}% | "
            f"理由: {_reason_summary} | ID: {trade_id} | "
            f"📊 slip={_slippage:+.2f}p spread={_spread_entry:.1f}p {_lot_breakdown} CD={_cd_elapsed:.0f}s"
        )

    def _generate_close_analysis(self, trade: dict, close_reason: str,
                                  pnl_pips: float, outcome: str) -> str:
        """Generate concise win/loss analysis text for trade close."""
        parts = []
        entry_type = trade.get("entry_type", "")
        direction = trade.get("direction", "")
        instrument = trade.get("instrument", "USD_JPY")
        spread_entry = trade.get("spread_at_entry", 0) or 0
        sl = trade.get("sl", 0) or 0
        entry_price = trade.get("entry_price", 0) or 0

        _reasons_raw = trade.get("reasons", [])
        if isinstance(_reasons_raw, str):
            try:
                _reasons_raw = json.loads(_reasons_raw)
            except Exception:
                _reasons_raw = []
        _clean = [r.replace("✅ ", "").replace("✅", "")
                  for r in _reasons_raw
                  if isinstance(r, str) and not r.startswith("__")]

        _smc = entry_type in {"turtle_soup", "trendline_sweep",
                               "inducement_ob", "post_news_vol"}

        if outcome == "WIN":
            if close_reason == "TP_HIT":
                parts.append("TP到達")
            elif close_reason == "SIGNAL_REVERSE":
                parts.append("反転利確")
            elif close_reason == "TIME_DECAY_EXIT":
                parts.append("時間利確")
            else:
                parts.append(close_reason)
            if _smc:
                parts.append("SMC完全反発")
            if _clean:
                parts.append(",".join(_clean[:3]))
        elif outcome == "LOSS":
            if close_reason == "SL_HIT":
                _pip_m = 100 if ("JPY" in instrument or "XAU" in instrument) else 10000
                _sl_dist = abs(entry_price - sl) * _pip_m if sl and entry_price else 999
                if spread_entry > 0 and _sl_dist > 0 and spread_entry / _sl_dist > 0.3:
                    parts.append(f"spread負け({spread_entry:.1f}p)")
                else:
                    parts.append("逆行SL")
            elif close_reason == "SIGNAL_REVERSE":
                parts.append("反転損切")
            elif close_reason == "TIME_DECAY_EXIT":
                parts.append("時間減衰")
            elif close_reason == "SCENARIO_INVALID":
                parts.append("シナリオ崩壊")
            elif close_reason == "WEEKEND_CLOSE":
                parts.append("週末CL")
            elif close_reason == "MAX_HOLD_TIME":
                parts.append("MAX保持")
            else:
                parts.append(close_reason)
            if _clean:
                parts.append(",".join(_clean[:2]))
        else:
            parts.append(f"BE({close_reason})")

        return " | ".join(parts)

    # ── SR決済ノイズフィルター閾値 (2026-04-07) ──
    _SR_SCORE_THRESHOLD = 2.0   # 逆転シグナルスコア最低閾値
    _SR_ADX_MIN = 20            # ADX>20のトレンド相場のみSR許可

    def _check_signal_reverse(self, trade: dict, current_price: float,
                               new_signal: str, new_conf: int, mode: str,
                               sig: dict = None):
        """シグナル反転によるクローズ判定（SL/TPは _sltp_loop が処理）
        v2: Score閾値(>=2.0) + ADXフィルター(>20) + 詳細ログ
        """
        if sig is None:
            sig = {}
        # weekend_gap_fade: SIGNAL_REVERSE 対象外 (pre-reg §2.3 凍結 — exit は
        # +4h horizon と disaster SL のみ。他戦略の逆方向シグナルで切らない)。
        if trade.get("entry_type", "") == WEEKEND_GAP_FADE_ENTRY_TYPE:
            return
        # price_shock_rev ×5: SIGNAL_REVERSE 対象外 — LOCK 済み estimand は
        # horizon-exit or 2×ATR catastrophic SL のみ (preserve-exit-overlay-
        # 2026-07-28 §5(b)+§6。第 4 の逸脱経路、id=10730 で実射確認)。
        if trade.get("entry_type", "") in PRICE_SHOCK_REV_TIER1_TYPES:
            return
        cfg = MODE_CONFIG.get(mode, {})
        direction = trade["direction"]
        trade_id = trade["trade_id"]
        _instrument_sr = cfg.get("instrument", "USD_JPY")
        _price_fmt = ".3f" if "JPY" in _instrument_sr else ".5f"

        # 最低保持時間チェック（scalp:3分, daytrade:10分, swing:1時間）
        _base_mode_sr = _get_base_mode(mode)
        # scalp: 180→300s (461t監査: <5m SIGNAL_REVERSE 72件PnL≈0のノイズ循環を断切)
        min_hold_sec = {"scalp": 300, "daytrade": 600, "daytrade_1h": 1800, "swing": 3600}.get(_base_mode_sr, 300)
        try:
            entry_time = datetime.fromisoformat(trade["entry_time"])
            if entry_time.tzinfo is None:
                entry_time = entry_time.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - entry_time).total_seconds()
            if age < min_hold_sec:
                return  # 最低保持時間未達 → SIGNAL_REVERSE しない
        except Exception:
            pass

        # ── v6.8: DT含み益保護 — 含み益 > ATR×0.3 のWINトレードをSR切断から保護 ──
        # 本番データ: DT SIGNAL_REVERSE WIN N=4 avg +2.5pip → TP_HIT想定 +15.3pip = 51.4pip逃し
        # MFEトラッカーを参照して含み益を推定
        _base_mode_sr2 = _get_base_mode(mode)
        if _base_mode_sr2 in ("daytrade", "daytrade_1h"):
            _entry_price_sr = trade.get("entry_price", 0) or 0
            _mt_sr = self._mafe_tracker.get(trade_id)
            if _mt_sr and _entry_price_sr > 0:
                if direction == "BUY":
                    _current_favorable = current_price - _entry_price_sr
                else:
                    _current_favorable = _entry_price_sr - current_price
                # ATR推定: entry_atrがあれば使用、なければMAFEから推定
                _sr_atr = self._entry_atr.get(trade_id, 0)
                _profit_threshold = _sr_atr * 0.3 if _sr_atr > 0 else 0.0003  # fallback: 3pip
                if _current_favorable > _profit_threshold:
                    self._add_log(
                        f"[HOLD] DT含み益保護: {direction} {trade_id[:8]} "
                        f"profit={_current_favorable:.5f} > threshold={_profit_threshold:.5f} "
                        f"→ SIGNAL_REVERSE無効化"
                    )
                    return  # 含み益トレードを保護 — TP/SLに委ねる

        # ── v8.2: Scalp MFE-SRガード — 含み益>ATR×0.5 でSR無効化 ──
        # 監査レポート: SR+Quick-Harvest=76.6pip/期間の利益漏出
        # scalp TP=ATR×2.2 に対し MFE>ATR×0.5 = 23%進捗 → この水準で切るとRR≈0.5
        # DT(ATR×0.3)より高い閾値: scalpは素早く利確するためTP/SLに委ねる余地が大きい
        if _base_mode_sr2 == "scalp":
            _entry_price_sr_s = trade.get("entry_price", 0) or 0
            if _entry_price_sr_s > 0:
                if direction == "BUY":
                    _current_fav_s = current_price - _entry_price_sr_s
                else:
                    _current_fav_s = _entry_price_sr_s - current_price
                _sr_atr_s = self._entry_atr.get(trade_id, 0)
                _is_jpy_or_xau_s = "JPY" in _instrument_sr or "XAU" in _instrument_sr
                _profit_thr_s = _sr_atr_s * 0.5 if _sr_atr_s > 0 else (0.025 if _is_jpy_or_xau_s else 0.00025)
                if _current_fav_s > _profit_thr_s:
                    self._add_log(
                        f"[HOLD] Scalp MFEガード: {direction} {trade_id[:8]} "
                        f"profit={_current_fav_s:.5f} > ATR×0.5={_profit_thr_s:.5f} "
                        f"→ SIGNAL_REVERSE無効化"
                    )
                    return  # 含み益トレードを保護 — TP/SLに委ねる

        close_reason = None

        # ── SR判定: 方向反転 + confidence閾値 ──
        reverse_threshold = max(self._params["confidence_threshold"] + 10, 50)
        _is_reverse = False
        if (direction == "BUY" and new_signal == "SELL" and
                new_conf >= reverse_threshold):
            _is_reverse = True
        elif (direction == "SELL" and new_signal == "BUY" and
              new_conf >= reverse_threshold):
            _is_reverse = True

        if not _is_reverse:
            return  # 方向反転なし or confidence不足 → スキップ

        # ── SR ノイズフィルター (2026-04-07) ──
        _sig_score = abs(sig.get("score", 0))
        _sig_adx = sig.get("indicators", {}).get("adx", 0)
        _layer1 = sig.get("layer_status", {}).get("layer1", {})
        _l1_dir = _layer1.get("direction", "neutral")
        # Trend Mismatch: 反転方向がLayer1トレンドと一致するか
        _trend_mismatch = False
        if _l1_dir == "bull" and new_signal == "SELL":
            _trend_mismatch = True
        elif _l1_dir == "bear" and new_signal == "BUY":
            _trend_mismatch = True

        _sr_detail = (
            f"[SR] Score: {sig.get('score', 0):+.2f} | "
            f"ADX: {_sig_adx:.1f} | "
            f"Conf: {new_conf} | "
            f"Trend_Mismatch: {_trend_mismatch} | "
            f"L1: {_l1_dir} | "
            f"Type: {sig.get('entry_type', '?')}"
        )

        # ── フィルター1: スコア閾値 (ペア別感度: USD_JPY=1.5, 他=2.0) ──
        # 弱い逆転シグナルではSR発動しない（ノイズ防止）
        _sr_threshold = self._PAIR_SR_THRESHOLD.get(_instrument_sr, self._SR_SCORE_THRESHOLD)
        if _sig_score < _sr_threshold:
            # スコア不足はtick毎に発生する正常状態 → ログ出力しない（ログ汚染防止）
            return

        # ── フィルター2: ADXレンジ制限 (ADX > 20) ──
        # レンジ相場(ADX<=20)ではSR禁止 → SL/TPに委ねる（往復ビンタ防止）
        if _sig_adx <= self._SR_ADX_MIN:
            self._add_log(
                f"   🚫 SR抑制（レンジ相場）: {direction}→{new_signal} {_sr_detail}"
            )
            return

        close_reason = "SIGNAL_REVERSE"

        if close_reason:
            # ── 決済価格もbid/ask反映 ──
            # BUYポジ決済=売り(bid), SELLポジ決済=買い(ask)
            _close_price = current_price
            try:
                from modules.data import fetch_oanda_bid_ask
                _inst_sr = cfg.get("instrument", "USD_JPY")
                _ba_sr = fetch_oanda_bid_ask(_inst_sr)
                if _ba_sr:
                    _close_price = _ba_sr["bid"] if direction == "BUY" else _ba_sr["ask"]
            except Exception:
                pass

            # ── MAFE計算 (SIGNAL_REVERSE決済パス) ──
            # 2026-05-01 audit P0-5: pop+cleanup must be atomic
            _mafe_adverse_sr = 0.0
            _mafe_favorable_sr = 0.0
            _is_jpy_or_xau_sr = "JPY" in _instrument_sr or "XAU" in _instrument_sr
            _pip_m_sr = 100 if _is_jpy_or_xau_sr else 10000
            entry_price_sr = trade.get("entry_price", 0)
            with self._tracker_lock:
                _mt_sr = self._mafe_tracker.pop(trade_id, None)
                self._entry_atr.pop(trade_id, None)
                self._entry_adx.pop(trade_id, None)
            self._pyramided_trades.discard(trade_id)
            self._dd_phase_at_entry.pop(trade_id, None)
            if _mt_sr and entry_price_sr:
                if direction == "BUY":
                    _mafe_adverse_sr = round((entry_price_sr - _mt_sr["min_low"]) * _pip_m_sr, 1)
                    _mafe_favorable_sr = round((_mt_sr["max_high"] - entry_price_sr) * _pip_m_sr, 1)
                else:
                    _mafe_adverse_sr = round((_mt_sr["max_high"] - entry_price_sr) * _pip_m_sr, 1)
                    _mafe_favorable_sr = round((entry_price_sr - _mt_sr["min_low"]) * _pip_m_sr, 1)
                _mafe_adverse_sr = max(_mafe_adverse_sr, 0.0)
                _mafe_favorable_sr = max(_mafe_favorable_sr, 0.0)

            # v6.3: spread_at_exit をSR決済パスにも追加
            _spread_exit_sr = 0.0
            if _ba_sr:
                try:
                    _spread_exit_sr = round((_ba_sr["ask"] - _ba_sr["bid"]) * _pip_m_sr, 2)
                except Exception:
                    pass
            result = self._db.close_trade(trade_id, _close_price, close_reason,
                                          spread_at_exit=_spread_exit_sr,
                                          mafe_adverse_pips=_mafe_adverse_sr,
                                          mafe_favorable_pips=_mafe_favorable_sr)
            # 2026-10-21 (PR #346 Codex P1): 確認済み SL の写しは DB close が返ってから捨てる
            # (_check_sltp_realtime の close 経路と同じ順序)
            if hasattr(self, "_live_sl_sent"):
                self._live_sl_sent.pop(trade_id, None)
            if "error" in result:
                return  # 別スレッドで既にクローズ済み → スキップ

            # ── ExposureManager: ポジション除去 (ゴースト防止) ──
            self._exposure_mgr.remove_position(trade_id)

            # ── 決済分析生成・保存 ──
            try:
                _ca = self._generate_close_analysis(
                    trade, close_reason,
                    result.get("pnl_pips", 0), result.get("outcome", ""))
                self._db.update_close_analysis(trade_id, _ca)
            except Exception:
                pass

            # ── OANDA連携: ポジションクローズ ──
            self._oanda.close_trade(trade_id, reason=close_reason)

            pnl = result.get("pnl_pips", 0)
            outcome = result.get("outcome", "?")
            icon = "✅" if outcome == "WIN" else "❌"

            self._add_log(
                f"{cfg.get('icon','')} 📤 OUT [{cfg.get('label','?')}]: {icon} {outcome} | "
                f"{direction} @ {trade['entry_price']:{_price_fmt}} → {_close_price:{_price_fmt}} | "
                f"PnL: {pnl:+.1f} pips | "
                f"Reason: {close_reason} | ID: {trade_id}"
            )
            # ── SR詳細ログ: スコア・ADX・トレンド整合性 ──
            self._add_log(f"   {_sr_detail}")

            # ── クールダウン記録（WINは除外）──
            # 2026-04-30 (rule:R3): key を (mode, instrument, direction, is_shadow)
            # に拡張。pair/方向/shadow が独立カウントされる。
            if outcome != "WIN":
                _ck_sr = self._cooldown_key(
                    mode, trade.get("instrument", ""), direction,
                    bool(trade.get("is_shadow", False)),
                )
                self._last_exit[_ck_sr] = {
                    "price": trade["entry_price"],
                    "exit_price": _close_price,
                    "time": datetime.now(timezone.utc),
                    "direction": direction,
                    "reason": close_reason,
                    "outcome": outcome,
                }
                # ── 全方向連敗ウィンドウに記録 ──
                self._total_losses_window.append(
                    (datetime.now(timezone.utc), mode, pnl))
                _cutoff = datetime.now(timezone.utc) - timedelta(hours=4)
                self._total_losses_window = [
                    t for t in self._total_losses_window if t[0] > _cutoff]

            # ── 連敗カウンター更新（SIGNAL_REVERSE分）──
            if mode not in self._consec_losses:
                self._consec_losses[mode] = {}
            if outcome == "WIN":
                self._consec_losses[mode][direction] = 0
            else:
                self._consec_losses[mode][direction] = \
                    self._consec_losses[mode].get(direction, 0) + 1

            self._trade_count_since_learn += 1
            if self._trade_count_since_learn >= self._params["learn_every_n"]:
                self._trigger_learning(current_mode=mode)

    # Minimum seconds between learning evaluations (prevents duplicate
    # adjustments when multiple trades close in the same SLTP-checker tick)
    _LEARNING_DEDUP_SEC = 60

    def _trigger_learning(self, current_mode: str = None):
        self._trade_count_since_learn = 0

        # ── Idempotency guard: skip if learning ran within dedup window ──
        _now = time.time()
        if _now - self._last_learning_ts < self._LEARNING_DEDUP_SEC:
            return
        self._last_learning_ts = _now

        # モード別に学習分析を実行
        modes_to_learn = [current_mode] if current_mode else list(MODE_CONFIG.keys())
        for mode in modes_to_learn:
            try:
                cfg = MODE_CONFIG.get(mode, {})
                label = cfg.get("label", mode)
                result = self._engine.evaluate(self._params, mode=mode)
                adjustments = result.get("adjustments", [])
                insights = result.get("insights", [])

                if adjustments:
                    self._apply_adjustments(adjustments)
                    self._add_log(f"🧠 [{label}] 学習完了: {len(adjustments)}件の調整を適用")
                    for ins in insights[:3]:
                        self._add_log(f"   {ins}")
                else:
                    wr = result['data'].get('overall_wr', 0)
                    sample = result['data'].get('sample', 0)
                    self._add_log(f"🧠 [{label}] 学習完了: 調整なし (WR {wr}%, {sample}件)")
            except Exception as e:
                self._add_log(f"⚠️ [{mode}] 学習エラー: {e}")

        # 学習完了後に戦略昇格を再評価
        self._evaluate_promotions()

    # BT/本番コスト補正: 1トレードあたり1.0pipのコストを考慮 (legacy fallback)
    # Phase 3.2 (2026-04-27): pair-specific friction を friction_model_v2 から取得
    # by_type_pair の N で重み付け平均し、戦略毎の expected friction を算出。
    # EV > expected_friction であれば、コスト差引後もEV正
    _BT_COST_PER_TRADE = 1.0  # pips (legacy flat fallback)

    # Phase 3.3 (2026-04-27): Bonferroni-adjusted Wilson lower bound gate.
    # k=52 strategies × multi-window → use z=3.29 (α=0.05/52 ≈ 0.001)
    # gate: wilson_bf_lower(wins, n) > breakeven_wr (≈ 0.294 for Trend Following)
    _BREAKEVEN_WR = 0.294
    _WILSON_BF_Z = 3.29

    @staticmethod
    def _wilson_bf_lower(wins: int, n: int, z: float = 3.29) -> float:
        """Wilson score lower bound with Bonferroni z. Used by promotion gate."""
        import math as _m
        if n <= 0:
            return 0.0
        p = wins / n
        den = 1 + z * z / n
        centre = p + z * z / (2 * n)
        spread = z * _m.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
        return max(0.0, (centre - spread) / den)

    @staticmethod
    def _strategy_friction_pips(entry_type: str,
                                 by_type_pair: dict,
                                 mode: str = "DT") -> float:
        """Weighted-average friction (pip) across pairs the strategy fired on.

        Falls back to _BT_COST_PER_TRADE (1.0pip) if friction model has no data.
        """
        try:
            from modules.friction_model_v2 import friction_for
        except Exception:
            return DemoTrader._BT_COST_PER_TRADE
        weighted_sum = 0.0
        total_n = 0
        for _key, _stats in by_type_pair.items():
            if (_stats.get("entry_type") or "") != entry_type:
                continue
            inst = _stats.get("instrument") or ""
            n = int(_stats.get("n", 0))
            if n <= 0 or not inst:
                continue
            try:
                f = friction_for(inst, mode=mode)
                if f.get("unsupported"):
                    continue
                weighted_sum += float(f.get("adjusted_rt_pips", 0)) * n
                total_n += n
            except Exception:
                continue
        if total_n == 0:
            return DemoTrader._BT_COST_PER_TRADE
        return weighted_sum / total_n

    @staticmethod
    def _decide_promotion_status(et, n, wr, ev, friction_pip,
                                 wilson_pass, kelly_block, old, stats):
        """Pure-function promotion-gate decision used by _evaluate_promotions.

        Returns ``(status, decision_reason, gate_meta)`` so the caller can
        persist the threshold rationale (mode / kpi_wr / kpi_ev) to
        ``algo_change_log`` for audit.

        Mode-aware promote gate (P0 wiring of STRATEGY_PROFILES):
          • Mode A (Trend Following): N>=20, WR>=kpi_wr*100, EV>=max(friction, kpi_ev)
          • Mode B (Mean Reversion):  N>=30, WR>=kpi_wr*100, EV>=max(friction, kpi_ev)
          • Mode unmapped:            legacy hardcoded thresholds (back-compat)

        Demote / recovery gates are unchanged.
        """
        from modules.learning_engine import SMC_PROTECTED
        from modules.config import (
            get_strategy_profile_mode, STRATEGY_PROFILES,
        )

        mode = get_strategy_profile_mode(et)
        meta = {"mode": mode}

        if mode in STRATEGY_PROFILES:
            profile = STRATEGY_PROFILES[mode]
            kpi_wr_pct = profile["kpi_wr"] * 100.0
            kpi_ev_pip = profile["kpi_ev"]
            ev_threshold = max(friction_pip, kpi_ev_pip)
            n_min = 20 if mode == "A" else 30
            meta.update({
                "kpi_wr_threshold": round(kpi_wr_pct, 2),
                "kpi_ev_threshold": round(kpi_ev_pip, 4),
                "n_min": n_min,
            })
            if (n >= n_min and wr >= kpi_wr_pct
                    and ev >= ev_threshold and wilson_pass
                    and not kelly_block):
                reason = (
                    f"mode_{mode}_promote: N={n}>={n_min}, "
                    f"WR={wr:.1f}>=kpi={kpi_wr_pct:.1f}, "
                    f"EV={ev:+.2f}>=thr={ev_threshold:.2f}"
                )
                return "promoted", reason, meta
        else:
            if (n >= 20 and wr >= 60.0
                    and ev >= friction_pip and wilson_pass
                    and not kelly_block):
                return ("promoted",
                        f"legacy_fast_promote: N={n} WR={wr:.1f} EV={ev:+.2f}",
                        meta)
            if (n >= 30 and ev >= friction_pip and wilson_pass
                    and not kelly_block):
                return ("promoted",
                        f"legacy_normal_promote: N={n} EV={ev:+.2f}",
                        meta)

        if n >= 20 and ev < -0.5 and et not in SMC_PROTECTED:
            return "demoted", f"auto_demote: EV={ev:+.2f}<-0.5", meta
        if (n >= 20
                and stats.get("wf_h1_avg", 0) > 0
                and stats.get("wf_h2_avg", 0) < 0
                and et not in SMC_PROTECTED):
            return "demoted", "wf_collapse_demote: H1>0,H2<0", meta
        if old == "demoted" and (
            (n >= 30 and ev > 0)
            or (
                n >= 20
                and stats.get("wf_h1_avg", 0) <= 0
                and stats.get("wf_h2_avg", 0) > 0
                and stats.get("wf_p_value") is not None
                and stats.get("wf_p_value") < 0.10
            )
        ):
            return "pending", "demoted_recovery", meta

        new_status = old if old in ("promoted", "demoted") else "pending"
        return new_status, "no_change", meta

    def _evaluate_promotions(self):
        """デモ実績に基づいて戦略をOANDA昇格/降格判定

        昇格ゲート (2026-04-28 STRATEGY_PROFILES 配線, P0#3 audit fix):
          Mode A (scalp系)  — N≥20 & WR≥kpi_wr*100 & EV≥max(friction, kpi_ev)
          Mode B (dt系)     — N≥30 & WR≥kpi_wr*100 & EV≥max(friction, kpi_ev)
          Mode 未定義       — 従来 (N≥20 WR≥60% / N≥30) 後方互換
        降格(グローバル):  N≥20 かつ EV<-0.5 → 降格
        降格(ペア別):    N≥15 かつ EV<-0.5 → ペア別降格
        復帰:           N≥30 かつ EV>0 → pending復帰 (or WF sign-flip p<0.10)
        NOTE: トレード回数は減らさない — 降格はOANDA停止のみ、Shadowは継続
        """
        from modules.learning_engine import SMC_PROTECTED
        try:
            data = self._db.get_trades_for_learning(
                min_trades=1, after_date=self._FIDELITY_CUTOFF
            )
            if not data.get("ready"):
                if self._FIDELITY_CUTOFF and self._promoted_types:
                    _reset_count = len(self._promoted_types)
                    self._promoted_types.clear()
                    # リセットすると全戦略がSentinel(0.01lot)化してしまう
                    # N cache は次回の全データ集計で自然に更新される
                    self._add_log(
                        f"🔄 [FIDELITY] 昇格ステータスリセット: "
                        f"{_reset_count}戦略 → pending (cutoff={self._FIDELITY_CUTOFF})"
                    )
                return
            by_type = data.get("by_type", {})
            # Phase 3.2: pair-specific friction を先に取得 (by_type_pair が必要)
            _by_type_pair_for_friction = data.get("by_type_pair", {})
            changes = []
            change_log_entries = []
            for et, stats in by_type.items():
                n = stats.get("n", 0)
                ev = stats.get("ev", 0)
                wr = stats.get("wr", 0)
                # v6.1: N cache更新 (Confidence-based Lot Scaling 用)
                self._strategy_n_cache[et] = n
                old = self._promoted_types.get(et, {}).get("status", "pending")
                # Phase 3.2: pair-weighted friction (fallback to 1.0pip if model unavailable)
                friction_pip = self._strategy_friction_pips(
                    et, _by_type_pair_for_friction, mode="DT"
                )
                # Phase 3.3: Wilson_BF lower bound — Bonferroni-corrected proof of edge
                _wins_int = int(round(n * wr / 100.0))
                _wL_bf = self._wilson_bf_lower(_wins_int, int(n), self._WILSON_BF_Z)
                _wilson_pass = _wL_bf > self._BREAKEVEN_WR
                # P0#3 (2026-04-27 audit): Kelly<0 promotion guard
                # Block promote if measured Kelly is negative (positive evidence of -EV).
                # None means insufficient data (<10 closed) — do not block.
                # P1-9 (2026-07-07): raw=True — clipped full_kelly is >=0 so the
                # <0 guard was structurally dead; use the unclipped value.
                _kelly_f = self._get_strategy_kelly_clean(et, raw=True)
                _kelly_block = (_kelly_f is not None and _kelly_f < 0)
                # 2026-04-28 STRATEGY_PROFILES wiring: mode-aware promote gate.
                # Demote / recovery gates remain unchanged.
                status, decision_reason, gate_meta = self._decide_promotion_status(
                    et, n, wr, ev, friction_pip,
                    _wilson_pass, _kelly_block, old, stats,
                )
                self._promoted_types[et] = {
                    "status": status, "n": n, "wr": wr, "ev": ev,
                    "friction_pip": round(friction_pip, 3),
                    "kelly_f": (round(_kelly_f, 4)
                                if _kelly_f is not None else None),
                    "wilson_bf_lower": round(_wL_bf, 4),
                    "mode": gate_meta.get("mode"),
                    "kpi_wr_threshold": gate_meta.get("kpi_wr_threshold"),
                    "kpi_ev_threshold": gate_meta.get("kpi_ev_threshold"),
                }
                if old != status:
                    changes.append(
                        f"{et}: {old}→{status} (N={n} WR={wr}% EV={ev:+.2f} fric={friction_pip:.2f}pip)"
                    )
                    change_log_entries.append({
                        "scope": "strategy", "entry_type": et,
                        "old": old, "new": status,
                        "n": int(n), "wr": float(wr), "ev": float(ev),
                        "friction_pip": round(friction_pip, 3),
                        "kelly_f": (round(_kelly_f, 4)
                                    if _kelly_f is not None else None),
                        "wilson_bf_lower": round(_wL_bf, 4),
                        "kelly_blocked": bool(_kelly_block),
                        "mode": gate_meta.get("mode"),
                        "kpi_wr_threshold": gate_meta.get("kpi_wr_threshold"),
                        "kpi_ev_threshold": gate_meta.get("kpi_ev_threshold"),
                        "decision_reason": decision_reason,
                    })

            # ── v8.9: ペア別降格 — グローバルEVが正でもペア別で負の組み合わせを検出 ──
            by_type_pair = data.get("by_type_pair", {})
            for key, stats in by_type_pair.items():
                _et = stats.get("entry_type", "")
                _inst = stats.get("instrument", "")
                _n = stats.get("n", 0)
                _ev = stats.get("ev", 0)
                _wr = stats.get("wr", 0)
                if _n >= 15 and _ev < -0.5 and _et not in SMC_PROTECTED:
                    _pair_key = (_et, _inst)
                    if _pair_key not in self._PAIR_DEMOTED and _pair_key not in self._PAIR_PROMOTED:
                        # 動的ペア降格: _runtime_pair_demoted に追加
                        if not hasattr(self, '_runtime_pair_demoted'):
                            self._runtime_pair_demoted = set()
                        if _pair_key not in self._runtime_pair_demoted:
                            self._runtime_pair_demoted.add(_pair_key)
                            changes.append(
                                f"🔻 {_et}×{_inst}: auto-PAIR_DEMOTED "
                                f"(N={_n} WR={_wr}% EV={_ev:+.2f})"
                            )
                            change_log_entries.append({
                                "scope": "pair", "entry_type": _et,
                                "instrument": _inst,
                                "old": "active", "new": "pair_demoted",
                                "n": int(_n), "wr": float(_wr),
                                "ev": float(_ev),
                            })

            if changes:
                self._add_log(f"🎯 戦略昇格更新: {', '.join(changes[:5])}")
            # P0#1 (2026-04-27 audit): persist tier transitions to algo_change_log
            # Without this, promotion/demotion history is unauditable in DB.
            for _entry in change_log_entries:
                try:
                    if _entry.get("scope") == "pair":
                        _desc = (
                            f"{_entry['entry_type']}×{_entry['instrument']}: "
                            f"{_entry['old']}→{_entry['new']} "
                            f"(N={_entry['n']} WR={_entry['wr']:.1f}% "
                            f"EV={_entry['ev']:+.2f})"
                        )
                    else:
                        _mode_tag = (
                            f" mode={_entry['mode']}"
                            if _entry.get("mode") else ""
                        )
                        _reason_tag = (
                            f" reason={_entry['decision_reason']}"
                            if _entry.get("decision_reason") else ""
                        )
                        _desc = (
                            f"{_entry['entry_type']}: "
                            f"{_entry['old']}→{_entry['new']} "
                            f"(N={_entry['n']} WR={_entry['wr']:.1f}% "
                            f"EV={_entry['ev']:+.2f} "
                            f"fric={_entry['friction_pip']:.2f}pip "
                            f"kelly={_entry.get('kelly_f')} "
                            f"wilson_bf={_entry['wilson_bf_lower']:.3f}"
                            f"{_mode_tag}{_reason_tag})"
                        )
                    self._db.save_algo_change(
                        change_type="tier_transition",
                        description=_desc,
                        params_before={"status": _entry["old"]},
                        params_after={k: v for k, v in _entry.items()
                                      if k != "old"},
                        triggered_by="evaluate_promotions",
                    )
                except Exception as _e:
                    print(f"[Promotion] algo_change_log write failed: {_e}",
                          flush=True)
            # ── v6.2: N cache DB永続化 (deploy survive) ──
            try:
                self._db.set_system_kv("strategy_n_cache", json.dumps(self._strategy_n_cache))
            except Exception:
                pass
            # ── v6.3: Rolling EV Monitor (直近20トレードの滑走EV) ──
            self._check_rolling_ev(by_type)
        except Exception as e:
            print(f"[Promotion] error: {e}", flush=True)

    @staticmethod
    def _binomial_two_sided_p(wins: int, n: int, p0: float = 0.5) -> float:
        """Two-sided binomial test p-value vs null p0 (normal approx).

        Mirrors tools/cell_edge_audit.binomial_two_sided_pvalue so the
        shadow promotion gate uses the exact same statistic as the
        offline cell-edge auditor.
        """
        import math as _m
        n = int(n)
        if n <= 0:
            return 1.0
        mean = n * p0
        var = n * p0 * (1 - p0)
        if var <= 0:
            return 1.0
        z = (int(wins) - mean) / _m.sqrt(var)
        p = 2.0 * (1.0 - 0.5 * (1.0 + _m.erf(abs(z) / _m.sqrt(2.0))))
        return max(0.0, min(1.0, p))

    @classmethod
    def _shadow_promotion_decision(cls, n: int, wins: int,
                                    num_tests: int = 1,
                                    kelly_f=None,
                                    ev=None,
                                    friction_pip=None) -> dict:
        """Pure decision function for shadow-data promotion.

        Applies cell_edge_audit.py v2 gates:
          - N >= 20
          - wilson_bf_lower(wins, n, z=3.29) > 0.50
          - bonferroni p (raw_p × num_tests) < 0.05
          - kelly_f >= 0 when measurable (None = insufficient data, no block)
          - ev > friction_pip when both supplied (else gate skipped)
        """
        n = int(n)
        wins = int(wins)
        num_tests = max(1, int(num_tests))
        wilson_bf = cls._wilson_bf_lower(wins, n, cls._WILSON_BF_Z)
        p_raw = cls._binomial_two_sided_p(wins, n, 0.5)
        p_bonf = min(1.0, p_raw * num_tests)

        n_pass = n >= 20
        wilson_pass = wilson_bf > 0.50
        bonf_pass = p_bonf < 0.05
        kelly_blocked = (kelly_f is not None and float(kelly_f) < 0)
        if ev is not None and friction_pip is not None:
            ev_pass = float(ev) > float(friction_pip)
        else:
            ev_pass = True

        promoted = (n_pass and wilson_pass and bonf_pass
                    and not kelly_blocked and ev_pass)

        return {
            "promoted": bool(promoted),
            "passes": {
                "n": bool(n_pass),
                "wilson": bool(wilson_pass),
                "bonferroni": bool(bonf_pass),
                "ev": bool(ev_pass),
            },
            "wilson_bf_lower": float(wilson_bf),
            "p_value_raw": float(p_raw),
            "p_bonferroni": float(p_bonf),
            "num_tests": num_tests,
            "kelly_blocked": bool(kelly_blocked),
            "kelly_f": (None if kelly_f is None else float(kelly_f)),
        }

    def _evaluate_shadow_promotions(self, changes: list,
                                     change_log_entries: list,
                                     skip_set):
        """Shadow-data promotion gate (lesson-sentinel-n-measurement-bug fix).

        ``get_trades_for_learning`` filters ``is_shadow=1`` trades, so
        Sentinel / FORCE_DEMOTED strategies could never accumulate the N
        needed to promote. This path reads
        ``get_shadow_trades_for_evaluation`` and applies cell_edge_audit
        v2 criteria. Promotion candidates land in ``_promoted_types``
        with ``source='shadow_eval'`` and in ``algo_change_log`` with
        ``change_type='shadow_promotion_candidate'``. The actual
        tier-master transition stays in
        ``tools/auto_force_demoted_recovery.py``.

        Lot-sizing inputs (``_strategy_n_cache``) are deliberately
        untouched — see lesson-shadow-contamination.
        """
        skip_set = skip_set or set()
        try:
            data = self._db.get_shadow_trades_for_evaluation(
                min_trades=1,
                after_date=(self._FIDELITY_CUTOFF or None),
            )
        except Exception as e:
            print(f"[ShadowPromotion] DB error: {e}", flush=True)
            return
        if not data.get("ready"):
            return
        by_type = data.get("by_type", {}) or {}
        by_type_pair = data.get("by_type_pair", {}) or {}
        num_tests = max(1, len(by_type))

        for et, stats in by_type.items():
            if et in skip_set:
                continue
            existing = self._promoted_types.get(et)
            if existing is not None and existing.get("source") != "shadow_eval":
                # Live-derived (no source) or foreign origin — never overwrite.
                continue

            n = int(stats.get("n", 0))
            wr = float(stats.get("wr", 0.0))
            ev = float(stats.get("ev", 0.0))
            wins = int(round(n * wr / 100.0))

            try:
                friction_pip = self._strategy_friction_pips(
                    et, by_type_pair, mode="DT"
                )
            except Exception:
                friction_pip = self._BT_COST_PER_TRADE

            # P1-9 (2026-07-07): shadow promotion's Kelly<0 guard needs the
            # UNCLIPPED value (clipped full_kelly is >=0 → kelly_blocked was
            # structurally dead). Call _get_strategy_kelly_clean(raw=True)
            # directly rather than the lot-sizing delegate _get_strategy_kelly.
            kelly_f = None
            kelly_fn = getattr(self, "_get_strategy_kelly_clean", None)
            if callable(kelly_fn):
                try:
                    kelly_f = kelly_fn(et, raw=True)
                except Exception:
                    kelly_f = None

            decision = self._shadow_promotion_decision(
                n=n, wins=wins, num_tests=num_tests,
                kelly_f=kelly_f, ev=ev, friction_pip=friction_pip,
            )
            status = "promoted" if decision["promoted"] else "pending"

            self._promoted_types[et] = {
                "status": status,
                "source": "shadow_eval",
                "n": n, "wr": wr, "ev": ev, "wins": wins,
                "friction_pip": round(friction_pip, 3),
                "kelly_f": (round(kelly_f, 4)
                            if kelly_f is not None else None),
                "wilson_bf_lower": round(decision["wilson_bf_lower"], 4),
                "p_value_raw": round(decision["p_value_raw"], 6),
                "p_bonferroni": round(decision["p_bonferroni"], 6),
                "num_tests": num_tests,
                "passes": decision["passes"],
                "kelly_blocked": decision["kelly_blocked"],
            }

            if decision["promoted"]:
                changes.append(
                    f"🟢 {et}[shadow]: pending→promoted "
                    f"(N={n} WR={wr:.1f}% EV={ev:+.2f} "
                    f"wilson_bf={decision['wilson_bf_lower']:.3f} "
                    f"p_bonf={decision['p_bonferroni']:.4f})"
                )
                entry_log = {
                    "scope": "strategy_shadow", "entry_type": et,
                    "old": "pending", "new": status,
                    "n": n, "wr": wr, "ev": ev,
                    "friction_pip": round(friction_pip, 3),
                    "wilson_bf_lower": round(decision["wilson_bf_lower"], 4),
                    "p_bonferroni": round(decision["p_bonferroni"], 6),
                    "num_tests": num_tests,
                }
                change_log_entries.append(entry_log)
                try:
                    self._db.save_algo_change(
                        change_type="shadow_promotion_candidate",
                        description=(
                            f"{et}[shadow]: pending→{status} "
                            f"(N={n} WR={wr:.1f}% EV={ev:+.2f} "
                            f"wilson_bf={decision['wilson_bf_lower']:.3f} "
                            f"p_bonf={decision['p_bonferroni']:.4f})"
                        ),
                        params_before={"status": "pending",
                                        "source": "shadow_eval"},
                        params_after=entry_log,
                        triggered_by="evaluate_shadow_promotions",
                    )
                except Exception as e:
                    print(f"[ShadowPromotion] algo_change_log write failed: {e}",
                          flush=True)

    def _check_rolling_ev(self, by_type: dict):
        """v6.3: 各戦略の直近20トレードのRolling EVを計算し、
        急激なEV低下をアラートする環境適応型モニター。
        """
        try:
            _rolling_alerts = []
            for et, stats in by_type.items():
                n = stats.get("n", 0)
                if n < 10:
                    continue  # N不足は無視
                ev = stats.get("ev", 0)
                # Rolling EV = 直近の全体EVを使用 (DBから直近20件取得は高コストなため全体EVで代替)
                _prev_ev = getattr(self, '_rolling_ev_cache', {}).get(et, None)
                if _prev_ev is not None and ev < -0.3 and ev < _prev_ev - 0.2:
                    _rolling_alerts.append(
                        f"{et}: EV={ev:+.2f}(prev={_prev_ev:+.2f}, drop={ev-_prev_ev:+.2f})"
                    )
                if not hasattr(self, '_rolling_ev_cache'):
                    self._rolling_ev_cache = {}
                self._rolling_ev_cache[et] = ev
            if _rolling_alerts:
                self._add_log(f"⚠️ [v6.3 Rolling EV] 急落検出: {', '.join(_rolling_alerts[:3])}")
                # v6.5: EV急落を外部アラート
                for _ra in _rolling_alerts[:2]:
                    _ra_parts = _ra.split(":")
                    _ra_name = _ra_parts[0].strip() if _ra_parts else "unknown"
                    _prev = self._rolling_ev_cache.get(_ra_name, 0)
                    _cur = by_type.get(_ra_name, {}).get("ev", 0)
                    self._alert_mgr.alert_ev_drop(_ra_name, _prev, _cur)
        except Exception:
            pass

    def _get_strategy_status_cached(self) -> list:
        """キャッシュ付き戦略ステータス（60秒TTL）。
        Engine instantiationが重いため毎秒呼び出しを回避。"""
        _now = time.time()
        _cache = getattr(self, '_strategy_status_cache', None)
        _cache_ts = getattr(self, '_strategy_status_cache_ts', 0)
        if _cache is not None and (_now - _cache_ts) < 60:
            return _cache
        result = self._get_strategy_status()
        self._strategy_status_cache = result
        self._strategy_status_cache_ts = _now
        return result

    def _get_strategy_status(self) -> list:
        """全戦略の稼働状況・SMC保護状態・昇格状態を返す。
        フロントエンドの戦略ダッシュボード表示用。
        """
        from modules.learning_engine import SMC_PROTECTED
        from strategies.daytrade import DaytradeEngine
        from strategies.scalp import ScalperEngine

        status_list = []

        # DayTrade strategies
        try:
            dt_engine = DaytradeEngine()
            for s in dt_engine.strategies:
                promo = self._promoted_types.get(s.name, {})
                blacklisted = (s.name in self._params.get("entry_type_blacklist", []))
                status_list.append({
                    "name": s.name,
                    "category": "daytrade",
                    "enabled": s.enabled,
                    "smc_protected": s.name in SMC_PROTECTED,
                    "promotion": promo.get("status", "pending"),
                    "promo_n": promo.get("n", 0),
                    "promo_wr": promo.get("wr", 0),
                    "promo_ev": promo.get("ev", 0),
                    "blacklisted": blacklisted,
                })
        except Exception as e:
            print(f"[StrategyStatus] DT error: {e}", flush=True)

        # Scalp strategies
        try:
            sc_engine = ScalperEngine()
            for s in sc_engine.strategies:
                promo = self._promoted_types.get(s.name, {})
                blacklisted = (s.name in self._params.get("entry_type_blacklist", []))
                status_list.append({
                    "name": s.name,
                    "category": "scalp",
                    "enabled": s.enabled,
                    "smc_protected": s.name in SMC_PROTECTED,
                    "promotion": promo.get("status", "pending"),
                    "promo_n": promo.get("n", 0),
                    "promo_wr": promo.get("wr", 0),
                    "promo_ev": promo.get("ev", 0),
                    "blacklisted": blacklisted,
                })
        except Exception as e:
            print(f"[StrategyStatus] Scalp error: {e}", flush=True)

        # 1H strategies (HourlyEngine)
        try:
            from strategies.hourly import HourlyEngine
            h_engine = HourlyEngine()
            for s in h_engine.strategies:
                promo = self._promoted_types.get(s.name, {})
                status_list.append({
                    "name": s.name,
                    "category": "1h",
                    "enabled": s.enabled,
                    "smc_protected": s.name in SMC_PROTECTED,
                    "promotion": promo.get("status", "pending"),
                    "promo_n": promo.get("n", 0),
                    "promo_wr": promo.get("wr", 0),
                    "promo_ev": promo.get("ev", 0),
                    "blacklisted": False,
                })
        except Exception as e:
            print(f"[StrategyStatus] 1H error: {e}", flush=True)

        # v9.x M3 (2026-04-28, P1.1): Inline strategies — app.py 内に直接実装され
        # engine 経由でない戦略を可視化。これらは strategies/ 配下にファイルが
        # 無く DaytradeEngine/ScalperEngine の registry にも入らないが、
        # entry_type として本番DB に書き込まれ、tier-master の pair_promoted や
        # learning engine の対象になる。本番監視で漏れていた問題を解消。
        # P1.1 audit: vwap_mean_reversion 7d LIVE=8 (本番LIVEの18%) が見えていなかった。
        _INLINE_STRATEGIES = [
            ("vwap_mean_reversion", "daytrade_inline"),
            # 以下は legacy/レガシー命名で本番に残存する entry_type。pair_promoted / 自動学習
            # 対象として追跡が必要。 raw/audits/low_firing_root_cause_2026-04-28.md
            # の P1 補足調査参照。
            ("streak_reversal", "scalp_inline"),
            ("dual_sr_bounce", "daytrade_inline"),
            ("ny_close_reversal", "daytrade_inline"),  # 2026-07-31 GRAIL 撤去済 (rule:R2)、shadow のみ継続
        ]
        try:
            for inline_name, inline_cat in _INLINE_STRATEGIES:
                promo = self._promoted_types.get(inline_name, {})
                blacklisted = (inline_name in self._params.get("entry_type_blacklist", []))
                status_list.append({
                    "name": inline_name,
                    "category": inline_cat,
                    "enabled": True,  # inline 戦略は常に enabled (発火条件で制御)
                    "smc_protected": inline_name in SMC_PROTECTED,
                    "promotion": promo.get("status", "pending"),
                    "promo_n": promo.get("n", 0),
                    "promo_wr": promo.get("wr", 0),
                    "promo_ev": promo.get("ev", 0),
                    "blacklisted": blacklisted,
                })
        except Exception as e:
            print(f"[StrategyStatus] Inline error: {e}", flush=True)

        return status_list

    # 本番EV負 → OANDA停止（デモ継続）の強制降格リスト
    # Phase1: sr_fib_confluence, ema_cross, inducement_ob (2026-04-05)
    # Phase2: ema_ribbon_ride(EV=-2.75), h1_fib_reversal(EV=-4.18), pivot_breakout(EV=-8.56) (2026-04-07, 448t監査)
    # Phase3: ema_pullback(WR=19%, EV=-0.77, EMA系3戦略全滅) (2026-04-07, 461t構造分析)
    # Phase4 (v6.8 Quant Audit — 556t本番データ): N≥30で負PF確定の4戦略を停止
    # bb_rsi_reversion のみ正PF(1.13) → 他全てOANDA停止、Demo Sentinel継続
    _FORCE_DEMOTED = {
        "ema_cross", "inducement_ob",
        "ema_ribbon_ride",
        "ema_pullback",
        "lin_reg_channel",
        # v9.1: h1_fib_reversal, pivot_breakout, dual_sr_bounce削除 — 戦略ファイル自体が存在しない死コード
        # REMOVED v9.0: trendline_sweep — ELITE_LIVEとの矛盾解消。BT 365d GBP EV=+0.60, EUR EV=+0.93
        "fib_reversal",      # v6.8: N=117 WR=39.6% PnL=-18.0 PF<1 → OANDA停止
        #   ↑ v8.2 復活パス: Post-cut N=20 WR=55.0% +35.6pip (v6.3改善効果確認)
        #   N≥30 & WR≥50% 到達時 → FORCE_DEMOTED削除 → SCALP_SENTINEL (自動Sentinel)
        #   N≥50 & WR≥52% & PF>1.1 → PAIR_PROMOTED候補として再審査
        "macdh_reversal",    # v6.8: N=86 WR=34.7% PnL=-40.6 PF<1 → OANDA停止
        "sr_break_retest",   # v7.0: N=2 EV=-21.4 PnL=-42.8 → 1件で全利益消失クラス
        "engulfing_bb",      # v8.0: 本番N=7 WR=14.3% PnL=-$353.5 — 壊滅的、即時停止
        # REMOVED 2026-04-21: bb_squeeze_breakout → PAIR_PROMOTED×USD_JPY昇格
        # 365d BT USD_JPY 5m: N=42 WR=76.2% EV=+0.426。他ペアは PAIR_DEMOTED で保護
        "sr_channel_reversal",  # v8.9: Post-cut N=17 WR=11.8% 即死率87.5% — BEV下回り確定(p=0.009)
        # v8.9: EV分解で確定的負EV — UNIVERSAL_SENTINEL→FORCE_DEMOTED格上げ
        "stoch_trend_pullback",  # Post-cut N=19 WR=31.6% EV=-0.97 PnL=-18.5 全ペアで負
        # REMOVED 2026-05-07 volume emergency: dt_bb_rsi_mr×USD_JPY PAIR_PROMOTED
        # under EV/PF shadow exception; R2 live N>=10 EV<0 auto-demote guard applies.
        "orb_trap",              # v9.1: 365d BT全ペア負EV (JPY=-0.854, EUR=-0.488, GBP=-0.258)
        # v9.1: Alpha探索戦略BT結果 (2026-04-17)
        "intraday_seasonality",  # BT 365d: JPY EV=-0.109 / EUR EV=-0.144 / GBP EV=+0.037 (微弱) — 計算コスト大で費用対効果なし
        "atr_regime_break",      # BT 365d: 全3ペアN≈0 — surge_mult×quiet_pctl条件が過剰制限、実戦不適
        # v9.2: SELL bias 法医学 (2026-04-17) — regime cross-tab で全regimeでWR 11-15%、仕様(トレンドフォロー)と挙動が矛盾
        #   Live 9日: up_trend×BUY N=20 WR=15% / uncertain×BUY N=9 WR=11% → 全regimeで敗北
        #   詳細: wiki/analyses/sell-bias-forensics-2026-04-17.md
        "ema_trend_scalp",
        # v9.6 (2026-04-22): H-2026-04-22-004 BT 全ペア緩和版でPF<1/EV_fric<0確定
        # EUR_USD 1h N=262 PF=0.64 / GBP_USD 1h N=208 PF=0.57 → UNIVERSAL_SENTINEL→FORCE_DEMOTED
        # 根拠: wiki/analyses/pre-registration-2026-04-22.md
        # REMOVED 2026-04-23: ema200_trend_reversal → PAIR_PROMOTED×USD_JPY
        # Shadow post-cutoff 条件分析: USD_JPY N=13 WR=61.5% EV=+5.39p PF=4.76
        # Bootstrap 95% CI [+1.12, +11.78] 完全正値域, Overlap session N=7 WR=100% コアエッジ
        # 詳細: wiki/analyses/shadow-subcell-analysis-2026-04-23.md
        # v10 (2026-04-27, rule:R2): post_news_vol — Shadow N=6 全敗 (USD_JPY -68.2p,
        # GBP_USD -2.4p, EUR_USD 0t), net_edge_audit -50pt vs benchmark.
        # 旧 BT 4/14 era EV=+1.762 N=26 は post-cutoff で完全崩壊. PAIR_PROMOTED×GBP/EUR
        # と矛盾するため、本ブロックを優先 (FORCE_DEMOTED は PAIR_PROMOTED より優先評価).
        # 詳細: reports/deployment-wave-analysis-2026-04-27.md §4
        "post_news_vol",
        # 2026-05-18 (rule:R2): trend_rebound C audit verdict THESIS_INVALID.
        # 21d shadow N=60 WR=33.3% EV=-1.29p PF=0.66 WF=0/3 (Walk-Forward 全 fold EV+ 0).
        # 直近 emit 6 日無 (engine 内 dead)。設計が時間軸 reproducibility ゼロ、redesign 不可。
        # Ref: knowledge-base/wiki/sessions/prime-v2-shadow-audit-2026-05-18.md §trend_rebound
        "trend_rebound",
        # ──────────────────────────────────────────────────────────────
        # 2026-05-01 audit P0-8 phase 1 (Pillar 6.2):
        # Render Live で deeply-negative EV を蓄積している戦略を一斉に
        # SHADOW へ降格。負け続けの aggregate Kelly 引き下げを止め、
        # vol_momentum_scalp 1 戦略への集中リスクを是正する第一波。
        # 第二波 (bb_squeeze_breakout / streak_reversal /
        # wick_imbalance_reversion / doji_breakout) は Live N≥20 まで
        # 観測継続。ELITE_LIVE の session_time_bias は同コミットで
        # _UNIVERSAL_SENTINEL に格下げ (pre-reg LOCK 破棄、wiki/decisions
        # 更新は別 PR)。
        # 紐付け: ~/.claude/plans/ok-spawn-ok-kind-metcalfe.md
        "vwap_mean_reversion",          # Live N=10 WR=40% PnL=-47.7p (IS→OOS 95.3% degrade)
        # REMOVED 2026-05-27 (rule:R1-EXCEPTION user judgment):
        # donchian × NZD pair revival, NZD 2pair PROMOTED + 他6pair DEMOTED, 1.0x lot.
        # 詳細: knowledge-base/wiki/decisions/donchian-nzd-live-exception-2026-05-27.md
        # "donchian_momentum_breakout",
        "v_reversal",                   # Live N=3 WR=0% PnL=-10.1p
        # REMOVED 2026-05-18 Live activation v2: Price-Shock Rev 5 strategies
        # moved to pair-level Live MIN lot with watchdog auto-demote.
        # 2026-05-18 (rule:R2): M5 ob_retest demote
        # TV Pine BT USDJPY M5 N=733 WR=38.74% EV<0
        # Filter A/B sweep で Bonferroni m=3 全 null (|z|<0.30).
        # Shadow N=36 WR 47.2% は M5 long-run mean からの 1.04σ noise.
        # OB 思想は ob_retest_h1 (R1 pre-reg) へ移行。
        # 詳細: knowledge-base/wiki/decisions/pre-reg-ob-retest-h1-2026-05-18.md
        "ob_retest",
        # REMOVED 2026-05-07 volume emergency: trend_rebound×USD_JPY PAIR_PROMOTED
        # under EV/PF shadow exception; R2 live N>=10 EV<0 auto-demote guard applies.
    }

    # ── Elite Track: 摩擦モデルv2 BT + v5.95統合BT監査 ──
    # 摩擦込みEV > 0.25 AND N >= 20 → ロットブースト
    _STRATEGY_LOT_BOOST = {
        # === Elite Track (Phase A-D BT verified + v5.95 統合監査) ===
        "gbp_deep_pullback": 1.3,          # 本番N<10 → 1.3x暫定 (N≥15で2.0x復帰)
        "turtle_soup": 1.5,                # GBP: EV=1.039, WR=79.3%, N=29
        # REMOVED v9.1: orb_trap — 365d BT全ペア負EV (JPY=-0.854, EUR=-0.488, GBP=-0.258)
        # "orb_trap": 1.5,
        "htf_false_breakout": 1.5,         # EUR: EV=0.614 / GBP: EV=0.034 (14d)
        # REMOVED: trendline_sweep → FORCE_DEMOTED (本番WR=0% N=2 -29.8pip)
        "london_ny_swing": 1.5,            # EUR: EV=2.251, WR=100%, N=2
        # REMOVED: fib_reversal → FORCE_DEMOTED (本番N=117 WR=39.6% PnL=-18.0, BT乖離)
        # === Legacy ===
        # REMOVED: sr_break_retest → FORCE_DEMOTED (N=2 EV=-21.4), lot boost死コード
        "mtf_reversal_confluence": 1.3,    # EV +1.49 (448t監査)
        # REMOVED v9.0: bb_rsi_reversion — Live N=267 edge=-3.3%, 負EV確定。ブーストは損失拡大
        "vol_momentum_scalp": 1.0,        # v8.2: 2.0x→1.0x 摩擦後EV境界的(+1.61-2.14=≈0), N=11でデータ蓄積優先
        "vix_carry_unwind": 1.5,          # v2.1: 180日BT N=103 EV=+0.521 (N倍増、EV2.5倍改善)
        # REMOVED v9.0: ema_trend_scalp — Live N=39 WR=23.1% edge=-35.3%, demoted済み
        # v8.6: 学術リサーチ新エッジ — BT正EV確認済み
        # 2026-05-29 (rule:R2 cell forensic): 1.3x → 1.0x.
        # Shadow cell decomposition (post-2026-05-19 strategy backfill) showed BT
        # aggregate basis is misleading — EUR_USD edge concentrates in London cell
        # (N=58 Wlo=0.327 EV=+1.44 PF=1.41) while EUR_USD Overlap/NY and the entire
        # GBP_USD pair are toxic. 1.3x lot boost was cell-blind and amplified the
        # losing cells. Pair-level filter remains: GBP_USD already PAIR_DEMOTED
        # (2026-05-03 R2 LOCK), EUR_USD now cell-conditional via
        # _PAIR_SESSION_FILTER → {"London"}. Boost reinstatement awaits Live
        # N≥30 + Wilson_lo>0.40 confirmation on the London cell only.
        # 詳細: knowledge-base/wiki/decisions/session-time-bias-cell-forensic-2026-05-29.md
        "session_time_bias": 1.0,          # was 1.3 (v8.6); cell-conditional via _PAIR_SESSION_FILTER
        # v9.1: london_fix_reversal 1.3→1.0 — 365d BT GBP EV=-0.239, EUR EV=-0.103
        "london_fix_reversal": 1.0,
        # REMOVED: stoch_trend_pullback → _UNIVERSAL_SENTINEL降格 (全ペアEVマイナス)
        # REMOVED 2026-05-01 audit P0-8: vwap_mean_reversion → FORCE_DEMOTED
        # after live degradation; remove strategy-wide boost to avoid
        # FORCE_DEMOTED/LOT_BOOST tier conflicts.
        # v9.x (2026-04-23): T3 Tokyo Range Breakout Minimum Live — Kelly 0.25x 相当
        # WFA STABLE_EDGE (USD_JPY OOS N=51 WR=74.5% mean=+17.6p) 確認済だが初見 live のため trial 0.5x
        # N>=15 & EV_cost>-0.5p & WR>=52% 確認後、1.0 (full Kelly Half) または 1.5 (Elite) に昇格検討
        "tokyo_range_breakout_up": 0.5,
    }

    # ── Scalp Sentinel: 摩擦込みEV<0 → 最小ロットでデータ収集のみ ──
    # v6.3: bb_rsi_reversion はUSD_JPYのみPAIR_PROMOTED (Sentinel bypass)
    _SCALP_SENTINEL = {
        "bb_rsi_reversion",       # v6.3: USD_JPY PAIR_PROMOTED (Sentinel bypass), 他ペアは維持
        # REMOVED: fib_reversal → FORCE_DEMOTED (重複削除、PAIR_PROMOTED×JPYで復活パスあり)
        # REMOVED: macdh_reversal → FORCE_DEMOTED (重複削除)
        # v8.0: vol_momentum_scalp → _STRATEGY_LOT_BOOST 2.0x昇格 (Kelly H=23.5%, WR=72.7%, Edge=+0.50)
        "vol_surge_detector",     # v6.3: 発火率改善(閾値緩和), Sentinel継続
        # REMOVED: ema_ribbon_ride → FORCE_DEMOTED (重複削除)
        # v8.2: bb_squeeze_breakout → FORCE_DEMOTED (BT EV=-0.799, 構造的赤字)
        # 2026-04-29: MTF cascade scalp 4 戦略を Pre-reg LOCK Sentinel として登録
        "mtf_trend_follow_scalp",         # 教科書 MTF 15m→5m→1m 順張り (rule:R1)
        "mtf_counter_trend_scalp",        # 教科書 MTF 15m→5m→1m 逆張り (rule:R1)
        # 2026-04-30: 別軸 regime cascade (commit 83a9e10 v2.3 Rule 1 PASS)
        "mtf_regime_trend_cascade_scalp",  # spread_gate最上位 + H1 macro gate + ema_pullback継承
        "mtf_regime_range_cascade_scalp",  # enabled=False (実測で edge なし、UI 表示用に登録)
        # 2026-04-30: MA-Generic Family v1 — ema_trend_scalp 置換実験 (rule:R1)
        # USD_JPY 限定。WF 3-fold + Bonferroni + Wilson95下限>0.1 + Kelly>0.1 + N≥30 で
        # Shadow→LIVE 昇格判定。詳細: knowledge-base/wiki/strategies/ma_generic_family_v1.md
        #
        # 2026-06-05 (rule:R3): ma_mr_hybrid (v1a) / bb_rsi_ema_aligned (v1d) を
        # 本 set から除外。両戦略は strategies/scalp/__init__.py で REDESIGN_PENDING
        # としてエンジン登録から外れており (v1a 閾値厳しすぎ N=66 不足 /
        # v1d EMA200 整合が MR エッジ破壊)、SCALP_SENTINEL に残っていても fire しない
        # 「見かけ上の Shadow=0」を生むため。再設計完了後に再投入する。
        "ma_trend_perfect",                # v1b: H1+M15 大循環 + M5 EMA21 再ブレイク
        "ma_regime_switch",                # v1c: Trend/Range レジーム切替
    }

    # ══════════════════════════════════════════════════════════════
    # ── ペア別戦略ライフサイクル管理 (v5.95 統合BT監査 2026-04-07) ──
    # ══════════════════════════════════════════════════════════════

    # ペア別降格: 特定ペアでのみEVマイナスの組み合わせを狙い撃ちで実弾除外
    _PAIR_DEMOTED = {
        # 2026-10-10 (rule:R2, registry ps-carveout-regate-post-172 pool
        # condition N>=10 ∧ EV<-0.5p): price_shock_rev ×5 carve-out (Track C
        # D-c-1, 2026-07-28) を降格。clean live since 08-11: N=11 EV=-6.08p
        # WR=36.4% Wilson_lo=0.152 (eur_gbp N=9 EV=-1.06 / aud_jpy N=2
        # EV=-28.7 / 他 3 セル live N=0)。BT 主張 Wilson_lo>=0.58 は live で
        # 不成立。shadow 蓄積は継続 (原則 3)、再 live 化は R1 (user 決裁)。
        ("price_shock_rev_eur_gbp_h1_long", "EUR_GBP"),
        ("price_shock_rev_eur_aud_h1_long", "EUR_AUD"),
        ("price_shock_rev_usd_cad_h1_long", "USD_CAD"),
        ("price_shock_rev_nzd_jpy_h1_long", "NZD_JPY"),
        ("price_shock_rev_aud_jpy_h1_long", "AUD_JPY"),
        ("bb_rsi_reversion", "EUR_USD"),    # WR=20% EV=-1.500 (14d BT)
        ("macdh_reversal", "GBP_USD"),      # WR=40% EV=-0.818 (14d BT)
        ("ema_cross", "USD_JPY"),           # 本番N=41 WR=34.1% -67.4pip
        ("bb_rsi_reversion", "GBP_USD"),    # v7.0: BT 7d WR=33.3% -32.1pip (PF=0.48)
        ("bb_rsi_reversion", "EUR_JPY"),    # v7.0: BT 7d WR=50.0% -21.9pip (PF=0.41)
        ("vol_surge_detector", "EUR_JPY"),  # v7.0: BT 7d WR=25.0% -36.5pip
        # v8.6: BT負EVペアの明示的降格
        ("london_fix_reversal", "USD_JPY"),  # v8.6: BT WR=28.6% EV=-0.752 — Fix効果がJPYで弱い
        ("xs_momentum", "USD_JPY"),          # v8.6: BT EV=-0.129 — 単一ペアモメンタムはJPYで機能せず
        # 2026-05-29 (rule:R2 cell forensic): xs_momentum × EUR/GBP demote.
        # Post-backfill Shadow cell decomposition: aggregate EV<0 across all
        # pair × direction cells (Wilson_lo never crosses 0.30). current cohort
        # (post 2026-05-21) catastrophic: Shadow N=91 WR=14.3% EV=-5.15.
        # Removed from _PAIR_PROMOTED in same commit (was lines ~7030-7034).
        # 詳細: knowledge-base/wiki/decisions/xs-momentum-pair-demote-2026-05-29.md
        ("xs_momentum", "EUR_USD"),
        ("xs_momentum", "GBP_USD"),
        ("post_news_vol", "USD_JPY"),        # v8.8: 120d BT WR=0% EV=-3.706 — JPYで壊滅的
        # REMOVED 2026-04-23: ema200_trend_reversal×USD_JPY → PAIR_PROMOTED
        # Shadow post-cutoff N=13 WR=61.5% EV=+5.39p (v8.8時点BTと反転)
        # ("ema200_trend_reversal", "USD_JPY"),
        # v8.9: EV分解で確定的負EV
        # REMOVED 2026-04-28 (aggressive-edge-deployment plan A1): bb_rsi_reversion×USD_JPY
        #   Live N=20 (last 30d) WR=65.0% EV=+2.88pip 両方向+EV (BUY 55.6%/SELL 72.7%)
        #   Wilson_BF lower=0.310 > BEV 0.294 → Bonferroni-corrected で survive
        #   shadow N=14 WR=14.3% は反証だが BUY 3件のみ (SELL=0) で検出力22%、overrule 可
        #   詳細: knowledge-base/wiki/decisions/live-shadow-divergence-2026-04-27.md
        # ("bb_rsi_reversion", "USD_JPY"),    # Post-cut N=76 WR=38.2% EV=-0.28 Kelly=-5.5% — Tier1→降格
        # v8.9: alpha scan 2026-04-14 — Kelly<0確定セルのペア降格
        # v9.5 (2026-04-20): USD_JPY 再追加 — Live N=19 WR=26.3% EV=-0.92 PnL=-17.5pip
        #   v8.9解除 "再蓄積" は v9.2 FORCE_DEMOTE で無効化。documentation marker。
        #   詳細: wiki/analyses/ema-tr-live-breakdown-2026-04-20.md
        ("ema_trend_scalp", "USD_JPY"),
        ("ema_trend_scalp", "EUR_USD"),     # N=8 WR=25.0% EV=-0.94 Kelly=-16.3%
        ("engulfing_bb", "EUR_USD"),        # N=9 WR=11.1% EV=-1.42 Kelly=-28.4%
        # v8.9: alpha scan #2 2026-04-14 — 追加毒性セル
        ("dt_bb_rsi_mr", "EUR_USD"),         # N=8 WR=25.0% EV=-2.83 Kelly=-50.0%
        ("bb_rsi_reversion", "EUR_USD"),     # N=21 WR=33.3% EV=-0.76 Kelly=-20.2%
        ("stoch_trend_pullback", "USD_JPY"), # N=23 WR=30.4% EV=-0.69 Kelly=-15.1%
        # v8.9: レジーム別分析 2026-04-14 — 全条件負けの確定毒性セル
        ("engulfing_bb", "USD_JPY"),         # N=14 WR=28.6% Kelly=-14.7% — RANGE SELL 0/5全敗, 全レジームEV<0
        # v8.9: vol_surge×JPY 全期間N=28 EV=-0.34 Kelly=-10.4% — 初回降格
        # 2026-04-21 撤回: 365d BT N=50 WR=68% PF=1.811 Wilson下限54.2% EV=+0.242
        # WF 3バケット全正 (+0.28/+0.86/+0.14), shadow post-cut N=19 EV=+1.70
        # SCALP_SENTINEL へ復帰 (最小ロット LIVE で N 蓄積) → Live N≥30 で PAIR_PROMOTED 審査
        # REMOVED: ("vol_surge_detector", "USD_JPY"),
        # 2026-04-21: bb_squeeze_breakout FORCE_DEMOTED解除 → USD_JPY PAIR_PROMOTED
        # 他ペアは shadow EV マイナスのため PAIR_DEMOTED で保護
        # REMOVED 2026-05-07 volume emergency: bb_squeeze_breakout×EUR_USD
        # shadow 30d EV≈flat positive; PAIR_PROMOTED with R2 N>=10 EV<0 guard.
        ("bb_squeeze_breakout", "GBP_USD"),   # shadow post-cut N=4 (不十分)
        ("bb_squeeze_breakout", "EUR_JPY"),   # 未評価 → 保護
        ("bb_squeeze_breakout", "GBP_JPY"),   # 未評価 → 保護
        ("bb_squeeze_breakout", "EUR_GBP"),   # 未評価 → 保護
        # 2026-05-03 R2 14-cell TRUE_LIVE stop LOCK (rule:R2):
        # Live bleeding cells moved to PAIR_DEMOTED, including the two
        # formerly PAIR_PROMOTED conflicts below. Ref:
        # r2-strategy-instrument-counterfactual-2026-05-03.
        ("bb_rsi_reversion", "USD_JPY"),
        ("bb_squeeze_breakout", "USD_JPY"),
        # REMOVED 2026-06-01 (rule:R2 cell forensic, supersedes 2026-05-03 R2 LOCK):
        # session_time_bias × GBP_USD moved to _PAIR_PROMOTED + _PAIR_SESSION_FILTER
        # {"London"} (vix_carry Overlap pilot 同型)。Shadow cell:
        #   London   N=45 WR=37.8% Wlo=0.251 EV=+0.98 PF=1.19 ✅ edge cell
        #   Asia     N=47 WR=4.3%  Wlo=0.012 EV=-6.10 🔴 toxic (filter で除外)
        #   Overlap  N=53 WR=24.5% Wlo=0.149 EV=-2.86 🔴 (filter で除外)
        #   NY       N=15 WR=6.7%  Wlo=0.012 EV=-7.03 🔴 (filter で除外)
        # 2026-05-03 R2 LOCK は aggregate ベースで Asia/NY/Overlap 毒に駆動された
        # 妥当な demote だったが、cell-conditional ロジック (EUR_USD London と同じ)
        # で London edge を rescue 可能。Symmetric treatment vs EUR_USD London.
        # 詳細: knowledge-base/wiki/decisions/session-time-bias-cell-forensic-2026-05-29.md
        # ("session_time_bias", "GBP_USD"),
        ("sr_channel_reversal", "EUR_USD"),
        ("sr_channel_reversal", "USD_JPY"),
        # REMOVED 2026-05-07 volume emergency: trend_rebound×USD_JPY
        # PAIR_PROMOTED under shadow EV/PF exception.
        ("v_reversal", "USD_JPY"),
        # REMOVED 2026-05-07 volume emergency: vix_carry_unwind×USD_JPY
        # PAIR_PROMOTED under shadow EV/PF exception.
        ("vol_surge_detector", "USD_JPY"),
        ("vwap_mean_reversion", "GBP_USD"),
        # 2026-05-04 R2 Tier 1 extension (rule:R2):
        # gbp_deep_pullback × GBP_USD demoted from ELITE_LIVE per
        # r2-tier1-hour-bucket-extension-2026-05-03 (TRUE_LIVE N=3 EV=-4.43p).
        # Brings counterfactual aggregate raw Kelly -0.0028 → +0.0094
        # (Gate 0 ACCEPT). MC60d 0.0090 → 0.0030.
        ("gbp_deep_pullback", "GBP_USD"),
        # 2026-05-11 clean-live audit (rule:R2):
        # 2429e08 (FLAG-DRIFT) + b76be87 (FORCE-DEMOTED leak) backfill 後の
        # production /api/strategies/status clean Live で per-cell Wilson_BF/
        # Kelly 監査 (.ai/runs/20260511-164419-... + Claude in-place rerun):
        # - vix_carry_unwind×USD_JPY: N=11 WR=54.5% PnL=-23.7 EV=-2.15
        #   Wilson_BF_lo=0.190 < BEV (asymmetric loss, R2 N>=10 EV<0 satisfied)
        # - streak_reversal×USD_JPY: N=4 WR=50.0% PnL=-27.5 EV=-6.88
        #   Wilson_BF_lo=0.084, c52d8e3 r2-15cell-LOCK Gate 0 蘇生組の早期撤回
        #   (5/4-5/19 review-gate で 5/11 demote、N=4 + Kelly<0 + WR<BEV 三条件揃)
        # 2026-05-13 (rule:R2 pilot): vix_carry_unwind×USD_JPY 全セル demote から
        # Overlap-only cell-conditional re-promote へ移行。Cell-decomposed Live
        # 解析で Overlap (12-16 UTC) N=3 EV=+5.93 (3/3 wins) — 5/11 aggregate
        # demote は London 0/2 + Asia 5 が駆動、Overlap は clean. 365d BT cell
        # N=22 EV=+1.30 と direction-of-evidence 収束.
        # → _PAIR_PROMOTED + _PAIR_SESSION_FILTER + _PAIR_LOT_BOOST=0.05 へ移動.
        # 詳細: knowledge-base/wiki/decisions/vix-overlap-pilot-prereg-2026-05-13.md
        # 2026-08-03 (rule:R2, user 決裁「進めて」): Overlap pilot 早期 demote で復帰。
        # 07-07 継続裁定の根拠 (shadow 正 EV) が崩壊 — shadow 月次 04:+537p →
        # 05〜07 累計 -216p/n=139 (April regime の遺産)。live 累計 N=26 PnL=-46.9p
        # PF=0.66 (月次 3/4 負、07-30 に -30.1p SL_HIT)。checkpoint (live SELL
        # N>=20 or 08-31) を待たず quant-eval-2026-07-31 の証拠悪化で執行。
        # 再昇格は R1 (365d cell BT + Bonferroni + pre-reg LOCK + user 承認)。
        # 詳細: knowledge-base/wiki/decisions/vix-pilot-early-demote-2026-08-03.md
        ("vix_carry_unwind", "USD_JPY"),
        ("streak_reversal", "USD_JPY"),
        # 2026-05-27 (rule:R2 + R1-EXCEPTION pair): donchian × NZD revival に伴い
        # 漏れ出る他 pair を個別遮断 (Shadow 蓄積継続)。Shadow EV<-3p or N<5:
        # AUD_JPY -12.18p / USD_CAD -9.05p / EUR_USD -13.10p / USD_JPY/AUD_USD N=3 /
        # EUR_AUD N=9 弱プラスだが N<10。NZD_JPY/NZD_USD のみ _PAIR_PROMOTED。
        ("donchian_momentum_breakout", "AUD_JPY"),
        ("donchian_momentum_breakout", "USD_CAD"),
        ("donchian_momentum_breakout", "EUR_USD"),
        ("donchian_momentum_breakout", "USD_JPY"),
        ("donchian_momentum_breakout", "AUD_USD"),
        ("donchian_momentum_breakout", "EUR_AUD"),
        # 2026-07-07 (rule:R2 v2.3 WS1 T1): 30d clean live N=12 WR=41.7% EV=-3.91 -46.9pip、
        # Wilson_lo 19.3% < BEV 37.9%。昇格根拠 365d BT (N=40 WR=70% EV=+0.123) を live が反証。
        # live 発火は全期間 100% BUY = BUY セル閉鎖と等価。Shadow 継続 (原則3)。
        # 再昇格は R1 のみ。詳細: analyses/payoff-asymmetry-diagnosis-2026-07-07.md §7
        ("wick_imbalance_reversion", "GBP_USD"),
        # 2026-07-15 (rule:R2 pre-reg 執行): trendline_sweep 全セル shadow-first demote。
        # Pre-reg trendline_sweep_gbpusd_pairscope_2026-07-13 (status=resolved,
        # reviewer=SATISFIED)。12y MASSIVE per-cell WF (本番 trigger 無変更):
        #   EUR_USD N=3036 WR=43.8% netEV=-0.483 grossEV=+0.945 WF=1/4 p=0.881
        #   GBP_USD N=4884 WR=41.1% netEV=-3.121 grossEV=-0.095 WF=0/4 (両 leg gross 負)
        #   EUR_GBP N=2829 WR=41.5% netEV=-1.449 grossEV=+0.788 WF=0/4
        # BH-FDR (q=0.10, m_eff=4) 生存ゼロ = 全ゲート FAIL。forward LIVE も
        # GBP_USD netEV=-2.35p RR=0.15 で corroborate。同一コミットで
        # _ELITE_LIVE から除去 (all-pairs bypass 廃止、空集合化)。
        # demote 先の選択根拠: FORCE_DEMOTED (strategy-level) ではなく
        # gbp_deep_pullback 2026-05-04 precedent と同じ _PAIR_DEMOTED。
        # どちらも emit 自体は止めず shadow (is_shadow=1) で記録継続するが、
        # per-cell demote は pre-reg の cell 単位 verdict と 1:1 対応し、
        # 再LIVE化審査 (R1) も cell 単位で判定できる。再LIVE化条件 =
        # forward shadow N>=20 AND Wilson_lo>=0.40 (FDR) AND
        # WR>=BE-WR@realized-payoff。
        # 残余ペア (XAU_USD 等) は非 ELITE 化により Phase0 SHADOW gate
        # (_SHADOW_MODE default true) が遮断。TRENDLINE_SWEEP_REDESIGN_V2=1
        # env の EUR_USD/GBP_USD live 復活パス (_is_elite_live 特例) も本 3 セルが
        # 先勝ちで無効化 (_resolve_tier / _is_promoted_ex / _is_live_tier_exempt /
        # _apply_force_demoted_final_gate 全経路で PAIR_DEMOTED 優先)。
        # HTF_MIXED_LIVE_STOP_CELLS の trendline_sweep×GBP_USD mixed cell stop
        # (strategies/daytrade/__init__.py, PR #58) は部分停止として残置 —
        # 本 demote が superset だが矛盾なし (削除しない)。
        ("trendline_sweep", "EUR_USD"),
        ("trendline_sweep", "GBP_USD"),
        ("trendline_sweep", "EUR_GBP"),
    }

    # ペア別復活: グローバルFORCE_DEMOTEDだが特定ペアではEV+の戦略を復活
    # v6.8: sr_fib_confluence PAIR_PROMOTED全削除 (本番N=40 WR=28.9% -92.8pip, BT乖離確定)
    _PAIR_PROMOTED = {
        # 2026-05-18 Price-Shock Rev Live activation v2 (rule:R1):
        # BT Wilson_lo>=0.58 for all 5 families, Bonf-passing cells=9-28/family,
        # 12.3y MASSIVE + BH-FDR m=3744. Live starts at 1000u MIN lot only;
        # lot ramp remains commander-approved after Live N>=30 pre-reg gates.
        # REMOVED 2026-10-10 (rule:R2, registry ps-carveout-regate-post-172):
        # pooled clean live (prefix price_shock_rev, since 2026-08-11,
        # oanda_trade_id != '' ∧ dedup_violation != 1, CLOSED) N=11 EV=-6.08p
        # WR=36.4% Wilson_lo=0.152 → pre-registered R2 condition (N>=10 ∧
        # EV<-0.5p) met → ps ×5 を _PAIR_DEMOTED へ (shadow 蓄積は継続、
        # 再 live 化は R1 = user 決裁)。knowledge-base/wiki/decisions/
        # ps-carveout-pool-r2-demote-2026-10-10.md
        # REMOVED: bb_rsi_reversion×USD_JPY → PAIR_DEMOTED (v8.9: Post-cut N=76 WR=38.2% EV=-0.28 Kelly=-5.5%)
        # REMOVED v9.1: orb_trap PAIR_PROMOTED削除 — 365d BT全ペア負EV (JPY=-0.854, EUR=-0.488, GBP=-0.258)
        # 旧BT(60d): WR=79%/71%/64% → 365d: WR=42%/37%/56% — 劇的悪化、FORCE_DEMOTED
        # REMOVED 2026-04-17: session_time_bias は _ELITE_LIVE 所属のため PAIR_PROMOTED の3行は冗長。
        # 365d BT 全3ペア正EV (JPY=+0.58/EUR=+0.22/GBP=+0.11, Breedon & Ranaldo 2013) で
        # ELITE_LIVE 昇格済み — 全ペア自動通過するため PAIR_PROMOTED 指定は不要。
        # REMOVED v9.1: london_fix_reversal×GBP — 365d BT EV=-0.239 WR=47.4% (旧60d BT WR=75% → 崩壊)
        # ("london_fix_reversal", "GBP_USD"),
        # REMOVED v9.1: ema_pullback×JPY — ema_pullbackはFORCE_DEMOTED、PAIR_PROMOTED無効(死コード)
        # (was: Post-cut N=14 WR=42.9% EV=+1.09)
        # REMOVED 2026-05-29 (rule:R2 cell forensic):
        # xs_momentum × GBP_USD / EUR_USD entries demoted to _PAIR_DEMOTED.
        # Post-backfill Shadow cell forensic:
        #   GBP_USD Shadow: N=81 EV=-1.40 PF=0.79 (BUY EV=-2.25 / SELL EV=+0.21)
        #   EUR_USD Shadow: N=85 EV=-4.41 PF=0.37 (BUY EV=-3.41 / SELL EV=-5.47)
        #   current cohort (post 2026-05-21): Shadow N=91 WR=14.3% EV=-5.15 ← 崩壊
        # No Wilson_lo>0.30 cell remains. Live N=7 EV=+0.56 was noise (pre-H1gate
        # single +22p win drove the mean). Pair-level demote since no winning cell
        # survives Bonferroni m=6.
        # 詳細: knowledge-base/wiki/decisions/xs-momentum-pair-demote-2026-05-29.md
        # ("xs_momentum", "GBP_USD"),
        # ("xs_momentum", "EUR_USD"),
        # 2026-05-13: xs_momentum_rsi variant — H1 RSI direction filter (BUY rsi_h1>=60 / SELL rsi_h1<=40)
        # TV Strategy Tester Phase 2 Config 3 (USD_JPY 15m, friction=0):
        #   N=290 WR=46.55% PF=1.199 Net=+31.92 vs Baseline N=501 WR=43.51% PF=1.04 Net=+11.83
        # Live promote (user override, Bonferroni 未到達): 月利100% 目標のため即時開始。
        # _enabled_symbols=("USDJPY",) で他ペアは戦略本体側でブロック。
        # 詳細: knowledge-base/wiki/decisions/xs-momentum-rsi-live-promote-override-2026-05-13.md
        ("xs_momentum_rsi", "USD_JPY"),
        # 2026-05-07 P0 volume emergency:
        # Shadow 30d EV>0 / PF>=1.0 / N>=10 cells promoted to preserve
        # OANDA GOLD API tier. Wilson pre-reg is explicitly relaxed; R2
        # volume_live_promotion_watchdog demotes any cell at Live N>=10 EV<0.
        # REMOVED 2026-05-11 clean-live audit (rule:R2):
        # vix_carry_unwind×USD_JPY post-FLAG-DRIFT+FORCE-DEMOTED backfill
        # production /api/strategies/status: N=11 WR=54.5% PnL=-23.7p
        # EV=-2.15 Wilson_BF_lo=0.190 < BEV~0.5 — Bonferroni-corrected
        # asymmetric loss confirmed. R2 volume_live_promotion_watchdog rule
        # satisfied (Live N>=10, EV<0). → _PAIR_DEMOTED.
        # 2026-05-13 (rule:R2 pilot): re-promote cell-conditional (Overlap only).
        # Cell-decomposed Live: Overlap N=3 EV=+5.93 (3/3); London 0/2 + Asia 5
        # が aggregate demote 駆動. 365d BT cell N=22 EV=+1.30.
        # Gate: _PAIR_SESSION_FILTER={"Overlap"}, lot=0.05x (defensive min).
        # Demote: Cell-Live N>=10 AND (EV<0 OR Wilson_LB<34.4%) → auto re-demote.
        # 詳細: knowledge-base/wiki/decisions/vix-overlap-pilot-prereg-2026-05-13.md
        # REMOVED 2026-08-03 (rule:R2, user 決裁): Overlap pilot 早期 demote →
        # _PAIR_DEMOTED へ復帰。live N=26 -46.9p PF=0.66 + shadow エッジ減衰
        # (05-07 累計 -216p)。詳細:
        # knowledge-base/wiki/decisions/vix-pilot-early-demote-2026-08-03.md
        # ("vix_carry_unwind", "USD_JPY"),     # was: Overlap-only pilot
        ("mqe_gbpusd_fix", "GBP_USD"),         # shadow N=87 EV=+1.81 PF=1.30
        # REMOVED 2026-06-12 (rule:R2) Edge Factor Audit #5: promotion basis
        # (shadow N=39 EV=+1.35) overturned at N=132 → EV=-1.66. LIVE GBP_USD
        # breakeven (N=19 EV=-0.07), SELL side bleeding (N=7 -2.77). Full demote
        # + SHADOW_RETIRED_STRATEGIES. BUY-major (N=12 +1.51) preserved as a
        # documented redesign hypothesis only.
        # ("sr_fib_confluence", "GBP_USD"),    # shadow N=39 EV=+1.35 PF=1.29
        # REMOVED 2026-07-02 (rule:R2) LIVE residual-path closure:
        # ("session_time_bias", "EUR_USD") — strategy REJECTED all pairs by
        # 12y MASSIVE BT (2026-06-11, audit-index) and edge cells E2/E8
        # stage=0, yet PAIR_PROMOTED kept a live path open: 30d clean live
        # N=18 WR=33.3% PnL=-63.6pip (#1 strategy drag, risk dashboard
        # 2026-07-02). PAIR_PROMOTED overrides _UNIVERSAL_SENTINEL shadow
        # eligibility (L3950-3957) and is regime-gate exempt, so the tier
        # entry itself was the leak. Shadow accumulation continues via
        # _UNIVERSAL_SENTINEL (principle 3). Re-promote condition: R1 only
        # (12y BT pass + Bonferroni + pre-reg LOCK).
        # ("session_time_bias", "EUR_USD"),    # (was: shadow N=23 EV=+0.63 PF=1.15, cell-conditional {"London"})
        # REMOVED 2026-06-07 (rule:R2) Claude session emergency loss containment:
        # ("session_time_bias", "GBP_USD") — 2026-06-04 11:31 UTC live fire SL -7.9p
        # confirms cell still active despite E8 disable. Original promote 2026-06-01
        # rested on Wlo=0.251 (<<Bonferroni-correct 0.55, fails H1 Gate 0.40).
        # 7d LIVE: 5 fills all SELL, WR=0% direction-net, contributing -1,090 JPY
        # to MR-in-trend bleed alongside EUR_USD cells. See memory:
        # [project_edge_cell_stage3_recovery_phase2_2026_06_07].
        # Re-promote requires Shadow N>=30 + Bonferroni-corrected Wilson_lo>=0.55.
        # ("session_time_bias", "GBP_USD"),    # 2026-06-01 cell-conditional, REMOVED 2026-06-07
        # 2026-07-24 (rule:R1 pre-reg LOCK, user 承認 option b): weekend_gap_fade
        # — OOS arm B PASS (N=177/112 週末, gross+15.60p, weekend-block p<1e-4,
        # stressed-net +9.04p / 実測 RT 置換 +7.90p)。固定 1000u sentinel、
        # G1/G2 R2 auto-stop 併設。GBP_USD は永久対象外 (§2.1)。
        # decision: weekend-gap-stage2-execution-prereg-2026-07-24
        ("weekend_gap_fade", "EUR_USD"),
        ("weekend_gap_fade", "USD_JPY"),
        ("weekend_gap_fade", "AUD_USD"),
        ("vsg_jpy_reversal", "EUR_JPY"),       # shadow N=20 EV=+1.82 PF=1.30
        ("bb_squeeze_breakout", "EUR_USD"),    # shadow N=14 EV=+0.01 PF=1.00
        # REMOVED 2026-07-02 (rule:R2) live-bleeder demotion:
        # ("dt_sr_channel_reversal", "EUR_JPY") — 30d clean live N=10 WR=40%
        # -30.9pip (prod stats 2026-07-02). Promote basis was shadow N=12
        # EV=+14.28 (small-N) + BT EV=+0.178 (marginal); live falsified it.
        # Shadow continues via _UNIVERSAL_SENTINEL. Re-promote: R1 only.
        # ref: knowledge-base/wiki/decisions/live-bleeder-demotions-2026-07-02.md
        # ("dt_sr_channel_reversal", "EUR_JPY"),
        ("dt_bb_rsi_mr", "USD_JPY"),           # shadow N=10 EV=+8.51 PF=4.38
        # REMOVED v9.0: trendline_sweep → ELITE_LIVE (PAIR_PROMOTED redundant)
        # (was: EUR EV=+0.927 N=73 WR=80.8% PF=2.52 / GBP EV=+0.599 N=134 WR=73.1% PF=1.68)
        # REMOVED 2026-05-03 R2 14-cell TRUE_LIVE stop LOCK:
        # bb_squeeze_breakout×USD_JPY Live N=9 EV=-1.40 Wilson_lo=12.06%
        # Kelly raw=-0.64; moved to _PAIR_DEMOTED.
        # ("bb_squeeze_breakout", "USD_JPY"),
        # REMOVED v9.1: fib_reversal×EUR — FORCE_DEMOTED (死コード)
        # REMOVED v9.1: sr_channel_reversal×EUR — FORCE_DEMOTED (死コード)
        # REMOVED 2026-05-01 audit P0-8: vwap_mean_reversion → FORCE_DEMOTED
        # after live degradation; remove pair promotions to preserve tier
        # integrity and stop OANDA forwarding.
        # v2.1: 4/14分析対策 — SHADOW勝者をSENTINEL復活
        # REMOVED 2026-05-03 R2 14-cell TRUE_LIVE stop LOCK:
        # vix_carry_unwind×USD_JPY Live N=7 EV=-6.04 Wilson_lo=8.22%
        # Kelly raw=-0.41; moved to _PAIR_DEMOTED.
        # ("vix_carry_unwind", "USD_JPY"),
        # 対策2: post_news_vol×GBP/EUR — 4/14で+46pip(SHADOW), BT GBP EV=+1.762 N=26
        # REMOVED 2026-04-27 (rule:R2 整合性 fix): post_news_vol は L5301 で
        # FORCE_DEMOTED 登録済 (Shadow N=6 全敗、net_edge_audit -50pt)。
        # FORCE_DEMOTED ∩ PAIR_PROMOTED 重複は tier_integrity_check.py で
        # ERROR、FORCE_DEMOTED の優先評価規律に従い PAIR_PROMOTED 登録を撤回。
        # ("post_news_vol", "GBP_USD"),
        # ("post_news_vol", "EUR_USD"),
        # REMOVED v9.1: engulfing_bb×EUR — FORCE_DEMOTED (死コード)
        # REMOVED 2026-05-01 audit P0-8: vwap_mean_reversion → FORCE_DEMOTED
        # after live degradation.
        # REMOVED v9.1: bb_squeeze_breakout×GBP_JPY — FORCE_DEMOTED (死コード)
        # REMOVED v9.1: stoch_trend_pullback×GBP_JPY — FORCE_DEMOTED (死コード)
        # vol_momentum×EUR_JPY 5m: EV=+0.608 N=34 STRONG
        ("vol_momentum_scalp", "EUR_JPY"),
        # 2026-05-26 (rule:R1 EXCEPTION, user judgment Path B):
        # Pivot Detector v2.5 — EUR_USD M15 Long-Only Mean-Reversion.
        # TV in-house validation only (MASSIVE multi-pair BT 未実施):
        #   IS  (Aug 2025 - Jan 2026, 6mo): PF 2.30,  WR 76.67%, N=30, DD 0.03%
        #   OOS (Feb-May 2026, 4mo):        PF 1.544, WR 64.29%, N=28, DD 0.04%
        #   Wilson lower 95% (OOS) ≈ 0.46 (FAIL ≥0.50 strict Rule 1 threshold).
        # Pre-reg withdrawal LOCK:
        #   N=30 で WR<35% or PF<1.0 → Shadow demote (volume_live_promotion_watchdog).
        #   N=50 で PF<1.1 → Manual review.
        #   Max DD>8% account → Emergency stop.
        #   Consecutive 15 losses → Pause 24h.
        # Lot: 1000u default (no PAIR_LOT_BOOST). Single-pair start; portfolio expansion
        # gated on N>=30 Live PF>=1.3 on EUR_USD.
        # Decision doc: knowledge-base/wiki/decisions/pivot_detector_v2_5_live_exception_2026_05_26.md
        ("pivot_detector_v2_5", "EUR_USD"),
        # 2026-05-28 (rule:R1-EXCEPTION, user judgment Path B):
        # ZZ Pivot v60 + SizeReduce — EUR_USD M15 MR at Trend Extreme.
        # 3 stacked intentional exceptions: Shadow skip + Live 1.0x + manual review.
        # TV 1y OOS validation:
        #   Baseline:   PF 1.222, PnL +$57.73, WR 48.31%, N=207, MaxDD 0.22%
        #   SizeReduce: PF 1.294 (+5.9%), PnL +$65.10 (+12.8%), MaxDD 0.24%
        # WFO 3-fold: 3/3 directional wins (sign test p=0.125 NOT significant at α=0.05).
        # Wilson_lo (N=207, WR=0.483) ≈ 0.434 (FAIL ≥0.50).
        # Pre-reg withdrawal (manual review per user):
        #   N=30 で WR<35% or PF<1.0 → manual demote
        #   30d MaxDD>1% → manual emergency stop
        #   14日 consecutive PnL loss → manual pause
        # Dual entry_type for SizeReduce (no demo_trader.py core hook):
        #   zz_pivot_v60_sr (1.0x normal) / zz_pivot_v60_sr_lo (0.5x loser zone)
        # Memory: project_zz_pivot_v60_sr_live_queue_2026_05_28,
        #         feedback_size_lever_beats_skip_filter.
        # REMOVED 2026-07-02 (rule:R2) live-bleeder demotion — supersedes the
        # 2026-05-28 Path-B pre-reg withdrawal schedule (N=30 manual review)
        # under Rule 2 (損失停止は N=10 で即断可) + user 2026-07-02 直接指示:
        # 30d clean live N=11 WR=54.5% -30.5pip, mean -2.77 (prod stats
        # 2026-07-02) — 損大利小 (losses -12.1/-10.5/-8.5 vs wins ~+1.8),
        # original promote had NO MASSIVE BT (TV-only, Wilson_lo 0.434 FAIL).
        # _lo variant demoted as the same-strategy unit (0 live fills 30d).
        # Re-promote: R1 only (12y BT + Bonferroni + pre-reg LOCK).
        # ref: knowledge-base/wiki/decisions/live-bleeder-demotions-2026-07-02.md
        # ("zz_pivot_v60_sr",    "EUR_USD"),
        # ("zz_pivot_v60_sr_lo", "EUR_USD"),
        # REMOVED v9.1: bb_squeeze_breakout×EUR_JPY — FORCE_DEMOTED (死コード)
        # REMOVED v9.1: macdh_reversal×EUR_JPY/GBP_JPY — FORCE_DEMOTED (死コード)
        # v2.1 SHADOW→PROMOTE: 365日BT正EV確認済み
        # doji_breakout×GBP_USD: N=23 WR=78.3% EV=+0.724 PF=2.47 STRONG
        ("doji_breakout", "GBP_USD"),
        # doji_breakout×USD_JPY: N=21 WR=61.9% EV=+0.338 PF=1.40 STRONG
        ("doji_breakout", "USD_JPY"),
        # squeeze_release_momentum×EUR_USD: N=15 WR=66.7% EV=+0.460 PF=1.91
        ("squeeze_release_momentum", "EUR_USD"),
        # REMOVED 2026-04-21: dt_fib_reversal×GBP_USD — Audit B で 365d BT 再走したら劣化
        # 旧 BT (promotion時): N=22 WR=72.7% EV=+0.310 PF=1.63
        # 新 BT (2026-04-21, 365d 15m): N=30 WR=53.3% EV=-0.224 PnL=-6.7
        # Wilson 95% CI [35.5%, 70.4%] 下限 < BEV 37.9% → 統計的有意性なし + EV 負
        # LIVE 側は N=0 (promotion 後未発火) のため安全弁として撤回
        # UNIVERSAL_SENTINEL (shadow) へ戻す
        # ("dt_fib_reversal", "GBP_USD"),
        # REMOVED 2026-07-07 (rule:R2 v2.3 WS1 T1): wick_imbalance_reversion×GBP_USD → _PAIR_DEMOTED。
        # 30d clean live N=12 WR=41.7% EV=-3.91 -46.9pip (Wilson_lo 19.3% < BEV 37.9%)、
        # live 発火は全期間 100% BUY = BUY セル閉鎖と等価。E10 disable (07-02) 後も
        # PAIR_PROMOTED 経路の出血が継続していた。詳細: analyses/payoff-asymmetry-diagnosis-2026-07-07.md §7
        # ("wick_imbalance_reversion", "GBP_USD"),
        # 2026-04-22 Roadmap-acceleration synthesis: 二重 WF で pos_ratio=1.00 の確定stable
        # streak_reversal×USD_JPY:
        #   P2 15m 365d × 20d WF: N=466 EV=+1.362 pos=1.00 CV=0.65 ✅stable
        #   P4 5m  180d × 30d WF: N=693 EV=+0.948 pos=1.00 CV=0.62 ✅stable
        #   Bonferroni有意 BT 5streak BUY: N=586 WR=58.7% p=1.3e-5
        #   単一TF根拠を超えたクロスTF確証。Phase0 auto-Shadow → PP昇格
        #   詳細: raw/analysis/roadmap-acceleration-synthesis-2026-04-22.md
        # REMOVED 2026-05-11 clean-live audit (rule:R2):
        # streak_reversal×USD_JPY c52d8e3 r2-15cell-LOCK Gate 0 ACCEPT 蘇生組。
        # 5/4-5/11 で Live N=4 PnL=-27.5p WR=50% (BEV>=60% 未達)。
        # post-FLAG-DRIFT+FORCE-DEMOTED clean cohort で EV=-6.88
        # Wilson_BF_lo=0.084 — c52d8e3 8日 review-gate 早期撤回。
        # → _PAIR_DEMOTED.
        # ("streak_reversal", "USD_JPY"),
        # REMOVED 2026-05-01 audit P0-8: vwap_mean_reversion → FORCE_DEMOTED
        # after live degradation.
        # 2026-04-23: ema200_trend_reversal×USD_JPY PAIR_PROMOTED (FORCE_DEMOTED解除)
        # Shadow 条件分析 post-cutoff 2026-04-08:
        #   USD_JPY pair-level N=13 WR=61.5% EV=+5.39p PF=4.76 pos_ratio=0.89
        #   Bootstrap 95% EV CI [+1.12, +11.78] — 完全正値域
        #   Overlap session (12-16 UTC) N=7 WR=100% EV=+11.63p — コアエッジ特定
        #   他ペアは N<5 でデータ不足 → USD_JPY 限定で実弾昇格、Kelly Half運用
        #   ガードレール: Live N=15 で EV_cost<-0.5p → 自動 FORCE_DEMOTED 戻し
        #   詳細: wiki/analyses/shadow-subcell-analysis-2026-04-23.md
        ("ema200_trend_reversal", "USD_JPY"),
        # 2026-05-27 (rule:R1-EXCEPTION user judgment): donchian × NZD revival.
        # Shadow since 2026-04-01: NZD_JPY N=14 EV=+20.49p / NZD_USD N=16 EV=+15.52p
        # (Wlo95≈0.45, BFlo≈0.39). 1.0x lot. Watchdog auto-demote Live N>=10 EV<0.
        # Pre-reg LOCK: knowledge-base/wiki/decisions/donchian-nzd-live-exception-2026-05-27.md
        ("donchian_momentum_breakout", "NZD_JPY"),
        ("donchian_momentum_breakout", "NZD_USD"),
    }

    # Cell-conditional session filter for PAIR_PROMOTED entries.
    # When present, the (strategy, pair) is live ONLY in the listed UTC sessions.
    # Outside the allowed window, _promotion_allows_live returns False (shadow only).
    # 2026-05-13 (rule:R2 pilot): vix_carry_unwind×USD_JPY Overlap-only pilot.
    # 詳細: knowledge-base/wiki/decisions/vix-overlap-pilot-prereg-2026-05-13.md
    _PAIR_SESSION_FILTER = {
        # REMOVED 2026-08-03 (rule:R2): paired with _PAIR_PROMOTED removal above.
        # Overlap pilot 早期 demote (vix-pilot-early-demote-2026-08-03.md)。
        # filter は PAIR_PROMOTED なしでは inert だが code consistency のため撤去
        # (session_time_bias 2026-06-07/07-02 と同型)。
        # ("vix_carry_unwind", "USD_JPY"): {"Overlap"},  # 12 <= UTC hour < 16
        # 2026-05-29 (rule:R2 cell forensic):
        # session_time_bias × EUR_USD now cell-conditional. Shadow cells:
        #   London   N=58 WR=44.8% Wlo=0.327 EV=+1.44 PF=1.41 ✅ edge
        #   Overlap  N=34 WR=26.5% Wlo=0.146 EV=-1.88 PF=0.63 🔴
        #   NY       N=5  WR=20.0% Wlo=0.036 EV=-0.12 PF=0.97 (small)
        # Lot boost 1.3x → 1.0x in _STRATEGY_LOT_BOOST (cell-blind boost
        # amplified losing cells). Boost reinstatement awaits Live N≥30 on
        # the London cell with Wilson_lo>0.40 confirmation.
        # 詳細: knowledge-base/wiki/decisions/session-time-bias-cell-forensic-2026-05-29.md
        # REMOVED 2026-07-02 (rule:R2): paired with _PAIR_PROMOTED removal above.
        # 12y MASSIVE BT REJECT (2026-06-11) + 30d clean live N=18 WR=33.3%
        # -63.6pip (#1 strategy drag) — the London cell filter did not stop
        # the bleed. Filter inert without PAIR_PROMOTED but removed for
        # code consistency (same as GBP_USD 2026-06-07).
        # ("session_time_bias", "EUR_USD"): {"London"},  # REMOVED 2026-07-02
        # REMOVED 2026-06-07 (rule:R2): paired with _PAIR_PROMOTED removal above.
        # GBP_USD London Live confirmed losing (06-04 11:31 -7.9p SL during disable window).
        # Original promote Wlo=0.251 < Bonferroni 0.55. session filter inert without
        # PAIR_PROMOTED but kept removed for code consistency.
        # ("session_time_bias", "GBP_USD"): {"London"},  # REMOVED 2026-06-07
    }
    _SESSION_BOUNDS_UTC = (
        ("Asia",    0,  7),
        ("London",  7, 12),
        ("Overlap",12, 16),
        ("NY",     16, 24),
    )

    # ペア別ロットブースト: PAIR_LOT_BOOST > _STRATEGY_LOT_BOOST (優先)
    # v8.9: Kelly Half適用 — alpha scan正EVセルにロットブースト
    _PAIR_LOT_BOOST = {
        # REMOVED v9.1: fib_reversal×JPY, ema_pullback×JPY/EUR — FORCE_DEMOTED (死コード)
        ("vol_surge_detector", "EUR_USD"): 1.8,   # N=7 EV=+1.20 Kelly=32.7% → Half=16.4% (N小→控えめ)
        # REMOVED 2026-05-01 audit P0-8: vwap_mean_reversion → FORCE_DEMOTED
        # after live degradation; pair boost removed.
        # REMOVED 2026-05-03 R2 14-cell TRUE_LIVE stop LOCK:
        # bb_squeeze_breakout×USD_JPY moved to _PAIR_DEMOTED, so no pair-level
        # live lot override remains.
        # ("bb_squeeze_breakout", "USD_JPY"): 0.01,
        # 2026-05-21 (rule:R1-EXCEPTION): user judgment, Kalman D7 型 intentional exception.
        # 0.05x → 1.0x (20倍). Rule 1 (Live N≥30 + Bonferroni + Pre-reg LOCK) は未充足:
        #   - Live N=12 (<30), Wilson_lo=0.208 (BF_lo=0.165, gate 0.40 未満),
        #     WF h2=-2.58 degradation 兆候あり, unique_days=13 (independence 疑義).
        # 動機: PAIR_PROMOTED で実エッジ判定済み (30d Shadow avg+7.0pip / 30d Live WR=70%
        #       N=10 PnL=+37.3) + session_filter Overlap (UTC12-16) 維持 + watchdog 既存
        #       (tools/volume_live_promotion_watchdog.py, Live N≥10 EV<0 で自動 demote).
        # 旧 0.05x pre-reg: knowledge-base/wiki/decisions/vix-overlap-pilot-prereg-2026-05-13.md
        # 新 1.0x pre-reg:  knowledge-base/wiki/decisions/vix-1x-intentional-exception-2026-05-21.md
        # REMOVED 2026-08-03 (rule:R2): paired with _PAIR_PROMOTED removal —
        # Overlap pilot 早期 demote (vix-pilot-early-demote-2026-08-03.md)。
        # boost は PAIR_PROMOTED なしでは inert だが code consistency のため撤去。
        # ("vix_carry_unwind", "USD_JPY"): 1.0,
        # 2026-05-28 (rule:R1-EXCEPTION): user judgment, Kalman D7 trio mid-tier sizing.
        # 0.1x (UNIVERSAL_SENTINEL default) → 0.5x. Live N=0 (8 日 silent drop 修正後).
        # 3 variant 同時発火: 1 PO-UP transition で v17/v18f/v18e 全部発注 → 合計 1.5× exposure.
        # Rule 1 (Live N≥30 + Bonferroni + Pre-reg LOCK) は未充足、BT 10.5mo PF=3.866/2.087/1.181 のみ。
        # 動機: shadow-first 例外として LIVE 投入決定済 (project_kalman_d7_regime_bound_live_2026_05_20.md)、
        #       29ec95cb で silent drop 修正済、KALMAN_D7_LIVE_ENABLE=1 投入済 (2026-05-28 17:46 JST)。
        #       0.1x trial サイズは過小と user 判断、vix_carry 1.0x との中間 sizing で開始。
        # Pre-reg: knowledge-base/wiki/decisions/pre-reg-kalman-d7-shadow-fire-recovery-2026-05-28.md
        # Watchdog: regime-bound (USDJPY uptrend continuation), user-monitored manual review.
        ("kalman_d7_po_dn_flip", "USD_JPY"): 0.5,
        ("kalman_d7_ema75_break", "USD_JPY"): 0.5,
        ("kalman_d7_trail_atr",  "USD_JPY"): 0.5,
        # 2026-05-28 (rule:R1-EXCEPTION): ZZ Pivot v60 + SizeReduce — EUR_USD M15
        # User judgment, 3 stacked intentional exceptions (Shadow skip + Live 1.0x + manual review).
        # TV 1y OOS: baseline PF 1.222 → SizeReduce PF 1.294 (+5.9%) / PnL +12.8% / WFO 3/3 directional wins.
        # Dual entry_type for SizeReduce (loser zone half-lot, no demo_trader.py modification needed):
        #   zz_pivot_v60_sr:    1.0x  (normal zone — RSI≥30 ∩ MACD≥0 ∩ ATR_ratio<1.6)
        #   zz_pivot_v60_sr_lo: 0.5x  (loser zone — RSI<30 ∩ MACD<0  OR  ATR_ratio≥1.6)
        # Rule 1 状態: Wilson_lo 0.434 FAIL, WFO sign test p=0.125 not significant, Kelly/Bonferroni 未.
        # 動機: User explicit override per memory feedback_size_lever_beats_skip_filter (SIZE lever > SKIP filter).
        # Pre-reg withdrawal (manual review): N=30 WR<35% or PF<1.0 demote / MaxDD>1% / 14日連敗.
        # Memory: project_zz_pivot_v60_sr_live_queue_2026_05_28.
        # REMOVED 2026-07-02 (rule:R2): paired with _PAIR_PROMOTED removal
        # (inert without promotion, removed for code consistency).
        # ("zz_pivot_v60_sr",    "EUR_USD"): 1.0,
        # ("zz_pivot_v60_sr_lo", "EUR_USD"): 0.5,
        # 2026-05-27 (rule:R1-EXCEPTION): donchian × NZD pair revival, 1.0x full size.
        # User judgment (vix_carry 1.0x / Kalman D7 0.5x 前例と同系)。
        # Rule 1 未充足項目: N<30, BFlo<0.50, 365d BT 未実施 → discretionary edge override.
        # Watchdog: Live N≥10 EV<0 で自動 demote (volume_live_promotion_watchdog.py).
        # Pre-reg LOCK: knowledge-base/wiki/decisions/donchian-nzd-live-exception-2026-05-27.md
        ("donchian_momentum_breakout", "NZD_JPY"): 1.0,
        ("donchian_momentum_breakout", "NZD_USD"): 1.0,
    }

    @staticmethod
    def _lot_floor_ratio_for(entry_type: str,
                             instrument: str,
                             configured_pair_boost,
                             is_sentinel: bool) -> float:
        """Return the minimum lot ratio after strategy/pair sizing.

        Pair-specific trial boosts below the standard 0.3x floor are deliberate
        risk controls. They must remain below the normal live minimum, otherwise
        a documented 0.1x trial silently becomes 0.3x exposure.
        """
        if is_sentinel:
            return 0.1
        if configured_pair_boost is not None and configured_pair_boost < 0.3:
            return max(float(configured_pair_boost), 0.01)
        if entry_type in PRICE_SHOCK_REV_TIER1_TYPES:
            return PRICE_SHOCK_REV_MIN_UNITS / max(int(_os.environ.get("OANDA_UNITS", "10000")), 1)
        return 0.3

    def _apply_candidate_lot_multiplier(self, base_lot: int, candidate) -> int:
        """Honor Candidate.lot_multiplier for edge cell SIZE lever.

        Added 2026-06-08 (docs/superpowers/specs/2026-06-08-session-time-bias-bb-rsi-
        edge-cell-redesign-design.md).
        Negative values clamped to 0 (= skip). Returns int (OANDA units).

        Accepts either a Candidate object (lot_multiplier attribute) or a sig dict
        (lot_multiplier key), or None (returns base_lot unchanged).
        """
        if candidate is None:
            return int(base_lot)
        # Support both Candidate objects and sig dicts
        if isinstance(candidate, dict):
            mult = candidate.get("lot_multiplier", 1.0)
        else:
            mult = getattr(candidate, "lot_multiplier", 1.0)
        try:
            mult = float(mult)
        except (TypeError, ValueError):
            mult = 1.0
        if mult < 0:
            return 0
        return int(base_lot * mult)

    def _resolve_units_with_multiplier(
        self,
        base_units: int,
        sig: dict,
        is_sentinel: bool,
        edge_cell_force_live: bool,
        is_xau_inst: bool,
    ) -> int:
        """Apply Candidate.lot_multiplier from sig dict, respecting all guards.

        This method encapsulates the entire lot_multiplier hook that lives inside
        _tick_entry, making it unit-testable in isolation.

        Guards (returns base_units unchanged):
        - is_sentinel: sentinel 1000u validation lot must not be multiplied
        - edge_cell_force_live: pre-registered edge-cell lot must not be multiplied
        - sig.get("lot_multiplier") == 1.0 (no-op multiplier)

        Post-multiplication corrections:
        - _OANDA_LOT_CAP hard cap re-applied
        - FX: 1000u rounding floor (XAU exempt)
        """
        if is_sentinel or edge_cell_force_live:
            return base_units
        if sig.get("lot_multiplier", 1.0) == 1.0:
            return base_units
        result = self._apply_candidate_lot_multiplier(base_units, sig)
        # Re-apply hard cap after multiplier
        result = min(result, self._OANDA_LOT_CAP)
        # FX: minimum 1000u, 1000u rounding (preserve XAU 1-unit granularity)
        if not is_xau_inst and result > 0:
            result = max(1000, (result // 1000) * 1000)
        return result

    @staticmethod
    def _ldn_morning_size_lever_enabled() -> bool:
        return _os.environ.get("LDN_MORNING_SIZE_LEVER", "1").strip() != "0"

    def _resolve_ldn_morning_size_lever(
        self,
        base_units: int,
        edge_cell_id: str,
        entry_time: datetime,
        is_shadow: bool,
    ) -> tuple[int, bool]:
        """Apply the LDN morning LIVE-only size lever.

        Derivation order in _tick_entry:
          normal lot chain (_PAIR_LOT_BOOST / strategy boost / N cap / DD /
          aggregate Kelly / Kelly cap / PRIME cap) -> special fixed lots ->
          sentinel/FX rounding -> OANDA_FORCE_FLAT_UNITS -> hard cap ->
          Candidate.lot_multiplier -> final OANDA gates -> this 0.5x lever.

        This is deliberately last and LIVE-only, so it cannot double-apply with
        the existing cell-stage lot override and cannot alter shadow records.
        """
        if is_shadow:
            return int(base_units), False
        if not self._ldn_morning_size_lever_enabled():
            return int(base_units), False
        if edge_cell_id not in LDN_MORNING_SIZE_LEVER_CELLS:
            return int(base_units), False
        try:
            hour_utc = entry_time.astimezone(timezone.utc).hour
        except Exception:
            return int(base_units), False
        if hour_utc not in LDN_MORNING_SIZE_LEVER_HOURS_UTC:
            return int(base_units), False
        return max(1, int(base_units * 0.5)), True

    def _resolve_jpy_cap_exit_size_lever(
        self,
        base_units: int,
        entry_type: str,
        is_shadow: bool,
    ) -> tuple[int, bool]:
        """Apply the JPY-cap-exit LIVE-only size lever (pre-reg T5, 発動 2026-06-18).

        _resolve_ldn_morning_size_lever と同型: lot チェーンの最後段・LIVE-only。
        Shadow 記録は変更しない (原則3)。cell-stage lot override とは軸が異なる
        (strategy 単位の regime lever) ため二重適用にならない。LDN lever と両方
        該当した場合は合成 (0.25x) — 独立な pre-reg 2 本が同時成立している状態
        であり、意図通り。

        Floor 1000u (FX 検証ロット規約): vix Overlap pilot 等の「1000u 固定契約」
        pre-reg (vix-carry-grail-removal-overlap-1000u-2026-06-15) と衝突する場合、
        より特定的な固定ロット契約を優先する。1000u は agg-Kelly gate bypass の
        正当性根拠 (validation lot) なので、それ未満への減額は契約違反になる。
        floor により変化しない場合は applied=False (減額していないのにタグを
        付けない)。
        """
        if is_shadow:
            return int(base_units), False
        if not JPY_CAP_EXIT_SIZE_LEVER_ACTIVE:
            return int(base_units), False
        if entry_type not in JPY_CAP_EXIT_SIZE_LEVER_STRATEGIES:
            return int(base_units), False
        halved = max(1000, int(base_units * 0.5))
        if halved >= int(base_units):
            return int(base_units), False
        return halved, True

    @staticmethod
    def _price_shock_rev_min_units(entry_type: str, instrument: str) -> int | None:
        if (entry_type, instrument) in PRICE_SHOCK_REV_TIER1_PAIRS:
            return PRICE_SHOCK_REV_MIN_UNITS
        return None

    @staticmethod
    def _price_shock_rev_demotion_state_path() -> Path:
        return Path(
            _os.environ.get(
                "PRICE_SHOCK_REV_DEMOTION_STATE",
                "data/price_shock_rev_auto_demotions.json",
            )
        )

    # ── price_shock_rev live watchdog: in-process evaluation (rule:R3, 2026-10-08) ──
    # Registry `ps-watchdog-demotion-state-unreachable` (PR #306 Codex P1): the Render
    # cron wrote the DEMOTE state file on its *own* filesystem, so the file read
    # above never existed in the web service — a DEMOTE verdict could not reach
    # `_is_promoted_ex`. The trading process now evaluates the identical predicate
    # (modules/price_shock_rev_watchdog_core.py = the cron's own functions) from
    # its SQLite every PRICE_SHOCK_REV_INPROCESS_TTL_SEC and keeps the result at
    # class level so the classmethod readers (`_is_force_demoted_entry` callers at
    # the final gate / resend gate) see the same set. The state file stays as a
    # secondary source (manual override / local dev). Population is the 05-18
    # declaration (is_shadow=0 ∧ CLOSED per cell) — unchanged.
    PRICE_SHOCK_REV_INPROCESS_TTL_SEC = 600
    # Latched DEMOTE set is persisted here (system_kv, JSON list of [entry_type,
    # instrument]) so a Render restart cannot clear it (Codex P1 4214808052):
    # the predicate is evaluated on an aggregate that a later profitable close can
    # flip back to HOLD, so the in-process set must only grow (like the old
    # write_state() accumulation) until an explicit operator reset.
    PRICE_SHOCK_REV_DEMOTION_KV_KEY = "price_shock_rev_auto_demotions_v1"
    _PS_REV_INPROCESS_DEMOTIONS: set[tuple[str, str]] = set()
    _PS_REV_INPROCESS_REFRESHED_AT: float = 0.0
    _PS_REV_INPROCESS_LAST_ERROR: str = ""
    # Fail-closed latch state (Codex P1 4214970031): until this process has read
    # the persisted latch successfully at least once, a refresh failure (system_kv
    # unreadable / malformed JSON / DB locked) must NOT be read as "no demotions"
    # — all watched cells stay blocked and the refresh retries after
    # PRICE_SHOCK_REV_INPROCESS_RETRY_SEC. After a successful load, a transient
    # failure keeps the known (latched) set and retries.
    PRICE_SHOCK_REV_INPROCESS_RETRY_SEC = 30
    _PS_REV_LATCH_LOADED: bool = False
    _PS_REV_FAIL_CLOSED: bool = False
    # A latch write that failed (SQLite lock / disk) is NOT persisted: keep the
    # in-memory block, remember the pending write and retry it on the next refresh
    # (Codex P1 4215037466) — otherwise a restart after the aggregate recovered
    # to HOLD would silently resume live orders.
    _PS_REV_PERSIST_PENDING: bool = False
    # One lock for the whole read → evaluate → union → persist → publish sequence:
    # the worker runs 8 threads, so two strategy runners can pass the TTL check
    # together and a stale union could overwrite the other thread's larger set
    # (Codex P1 4215106664). RLock so a nested call (e.g. from _add_log) cannot
    # deadlock.
    _PS_REV_REFRESH_LOCK = threading.RLock()

    def _refresh_price_shock_rev_in_process_demotions(self, force: bool = False) -> set[tuple[str, str]]:
        """Re-evaluate the watchdog predicate from this process's DB (TTL-cached).

        Never raises: a DB failure keeps the previous set (fail-closed for a cell
        that was already DEMOTE, no new block for the others) and records the error
        for the status payload. The whole sequence runs under
        ``_PS_REV_REFRESH_LOCK`` (TTL check included, so a thread that waited on
        the lock re-checks the TTL and does not redo the work).
        """
        with type(self)._PS_REV_REFRESH_LOCK:
            return self._refresh_price_shock_rev_in_process_demotions_locked(force=force)

    def _refresh_price_shock_rev_in_process_demotions_locked(self, force: bool = False) -> set[tuple[str, str]]:
        cls = type(self)
        now = time.time()
        if not force and (now - cls._PS_REV_INPROCESS_REFRESHED_AT) < cls.PRICE_SHOCK_REV_INPROCESS_TTL_SEC:
            return cls._PS_REV_INPROCESS_DEMOTIONS
        db = getattr(self, "_db", None)
        if db is None or not hasattr(db, "_safe_conn"):
            return cls._PS_REV_INPROCESS_DEMOTIONS
        try:
            from modules.price_shock_rev_watchdog_core import WATCHED_CELLS, demoted_cells
            types = sorted({et for et, _inst in WATCHED_CELLS})
            placeholders = ",".join("?" for _ in types)
            with db._safe_conn() as conn:
                rows = conn.execute(
                    "SELECT entry_type, instrument, is_shadow, status, pnl_pips "
                    "FROM demo_trades WHERE status='CLOSED' "
                    f"AND entry_type IN ({placeholders})",
                    types,
                ).fetchall()
            before = set(cls._PS_REV_INPROCESS_DEMOTIONS)
            fresh = demoted_cells(dict(r) for r in rows)
            fresh = {cell for cell in fresh if cell in PRICE_SHOCK_REV_TIER1_PAIRS}
            # Publish the successfully evaluated predicate into the in-memory latch
            # BEFORE anything below can fail: a cell that newly crossed DEMOTE must
            # block the next order even if the system_kv read/write fails
            # (Codex P1 4215165224). The in-memory set only grows.
            if fresh - cls._PS_REV_INPROCESS_DEMOTIONS:
                cls._PS_REV_INPROCESS_DEMOTIONS = set(cls._PS_REV_INPROCESS_DEMOTIONS) | fresh
                cls._PS_REV_PERSIST_PENDING = True  # until the write below succeeds
            persisted = self._load_persisted_price_shock_rev_demotions()
            if persisted is None:
                raise RuntimeError("persisted latch unreadable (system_kv)")
            # LATCH: never shrink. A cell demoted at N=10 stays demoted even if a
            # later profitable close lifts the aggregate above the predicate
            # (Codex P1 4214808052). Release = explicit operator reset only.
            latched = set(cls._PS_REV_INPROCESS_DEMOTIONS) | persisted | fresh
            if latched != before:
                try:
                    self._add_log(
                        "[PS_WATCHDOG] in-process DEMOTE set latched: "
                        f"{sorted(before)} -> {sorted(latched)} "
                        f"(fresh={sorted(fresh)}, persisted={sorted(persisted)})"
                    )
                except Exception:
                    pass
            # in-memory block first: it must hold even if the write below fails
            cls._PS_REV_INPROCESS_DEMOTIONS = latched
            cls._PS_REV_LATCH_LOADED = True
            if (latched - persisted) or cls._PS_REV_PERSIST_PENDING:
                if not self._persist_price_shock_rev_demotions(latched):
                    cls._PS_REV_PERSIST_PENDING = True
                    raise RuntimeError(
                        f"latch write failed, retry pending: {cls._PS_REV_INPROCESS_LAST_ERROR}"
                    )
                cls._PS_REV_PERSIST_PENDING = False
            cls._PS_REV_INPROCESS_LAST_ERROR = ""
            if cls._PS_REV_FAIL_CLOSED:
                try:
                    self._add_log("[PS_WATCHDOG] latch readable again — fail-closed block released")
                except Exception:
                    pass
            cls._PS_REV_FAIL_CLOSED = False
            cls._PS_REV_INPROCESS_REFRESHED_AT = now
        except Exception as exc:  # DB locked / kv unreadable / schema drift
            cls._PS_REV_INPROCESS_LAST_ERROR = f"{type(exc).__name__}: {exc}"[:200]
            if not cls._PS_REV_LATCH_LOADED:
                # Never loaded in this process: an unreadable latch is NOT an empty
                # latch. Block every watched cell until it can be read.
                if not cls._PS_REV_FAIL_CLOSED:
                    try:
                        self._add_log(
                            "[PS_WATCHDOG] persisted latch unreadable before first load — "
                            f"fail-closed: all price_shock_rev cells blocked ({cls._PS_REV_INPROCESS_LAST_ERROR})"
                        )
                    except Exception:
                        pass
                cls._PS_REV_FAIL_CLOSED = True
            # keep the last known (latched) set; retry soon instead of waiting a full TTL
            cls._PS_REV_INPROCESS_REFRESHED_AT = (
                now - cls.PRICE_SHOCK_REV_INPROCESS_TTL_SEC + cls.PRICE_SHOCK_REV_INPROCESS_RETRY_SEC
            )
        return cls._PS_REV_INPROCESS_DEMOTIONS

    def _load_persisted_price_shock_rev_demotions(self) -> set[tuple[str, str]] | None:
        """Persisted latch, or **None when it cannot be read** (kv error / malformed
        JSON / not a list). None is a failure the caller must treat as fail-closed —
        never as an empty latch (Codex P1 4214970031)."""
        db = getattr(self, "_db", None)
        if db is None or not hasattr(db, "get_system_kv"):
            return None
        try:
            raw = db.get_system_kv(type(self).PRICE_SHOCK_REV_DEMOTION_KV_KEY, "[]")
            rows = json.loads(raw or "[]")
        except Exception:
            return None
        if not isinstance(rows, list):
            return None
        out: set[tuple[str, str]] = set()
        for row in rows:
            if isinstance(row, (list, tuple)) and len(row) == 2:
                cell = (str(row[0]), str(row[1]))
                if cell in PRICE_SHOCK_REV_TIER1_PAIRS:
                    out.add(cell)
        return out

    def _persist_price_shock_rev_demotions(self, cells: set[tuple[str, str]]) -> bool:
        """Write the latch. Returns False (and records last_error) on failure —
        the caller keeps the in-memory block and retries (Codex P1 4215037466)."""
        db = getattr(self, "_db", None)
        if db is None or not hasattr(db, "set_system_kv"):
            type(self)._PS_REV_INPROCESS_LAST_ERROR = "persist: no db"
            return False
        try:
            db.set_system_kv(
                type(self).PRICE_SHOCK_REV_DEMOTION_KV_KEY,
                json.dumps(sorted(list(c) for c in cells)),
            )
            return True
        except Exception as exc:
            type(self)._PS_REV_INPROCESS_LAST_ERROR = f"persist: {type(exc).__name__}: {exc}"[:200]
            return False

    def _reset_price_shock_rev_in_process_demotions(self) -> None:
        """Operator-only release of the latch (R1: re-live of a demoted cell needs
        its own decision). Not called anywhere automatically."""
        cls = type(self)
        with cls._PS_REV_REFRESH_LOCK:
            cls._PS_REV_INPROCESS_DEMOTIONS = set()
            cls._PS_REV_INPROCESS_REFRESHED_AT = 0.0
            self._persist_price_shock_rev_demotions(set())
            cls._PS_REV_LATCH_LOADED = False
            cls._PS_REV_FAIL_CLOSED = False
            cls._PS_REV_PERSIST_PENDING = False

    @classmethod
    def _read_price_shock_rev_auto_demotions(cls) -> set[tuple[str, str]]:
        """Union of the in-process verdict (binding on Render) and the state file
        (secondary: manual override / local dev / legacy cron output)."""
        demotions: set[tuple[str, str]] = set(cls._PS_REV_INPROCESS_DEMOTIONS)
        path = cls._price_shock_rev_demotion_state_path()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return demotions
        except Exception:
            return demotions
        rows = payload.get("demotions", []) if isinstance(payload, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            entry_type = str(row.get("entry_type") or "")
            instrument = str(row.get("instrument") or "")
            if (entry_type, instrument) in PRICE_SHOCK_REV_TIER1_PAIRS:
                demotions.add((entry_type, instrument))
        return demotions

    @classmethod
    def _is_price_shock_rev_auto_demoted(cls, entry_type: str, instrument: str = "") -> bool:
        if entry_type not in PRICE_SHOCK_REV_TIER1_TYPES:
            return False
        if cls._PS_REV_FAIL_CLOSED:
            # persisted latch unreadable before first successful load → block
            return True
        demotions = cls._read_price_shock_rev_auto_demotions()
        return (entry_type, instrument) in demotions or (entry_type, "") in demotions

    @classmethod
    def _is_force_demoted_entry(cls, entry_type: str, instrument: str = "") -> bool:
        return entry_type in cls._FORCE_DEMOTED or cls._is_price_shock_rev_auto_demoted(
            entry_type, instrument
        )

    def _is_pair_demoted_entry(self, entry_type: str, instrument: str = "") -> bool:
        """Return True when the concrete strategy-pair tier is PAIR_DEMOTED."""
        if not instrument:
            return False
        pair_key = (entry_type, instrument)
        if pair_key in self._PAIR_DEMOTED:
            return True
        runtime_pair_demoted = getattr(self, "_runtime_pair_demoted", set())
        return pair_key in runtime_pair_demoted

    # 全モードSentinel: scalp以外にも適用される戦略Sentinel
    _UNIVERSAL_SENTINEL = {
        # REMOVED: stoch_trend_pullback → FORCE_DEMOTED (v8.9: Post-cut N=19 WR=31.6% EV=-0.97)
        "squeeze_release_momentum",    # SRM v3: BT N=24 WR=66.7% OOS未確定 → Sentinel蓄積 (2026-04-08)
        "eurgbp_daily_mr",             # EUR/GBP Daily MR: 日足レンジ極値フェード — BT未実施, Sentinel蓄積
        # REMOVED: dt_bb_rsi_mr → FORCE_DEMOTED (v8.9: Post-cut N=7 WR=14.3% EV=-4.09)
        # v8.0: ema_trend_scalp → _STRATEGY_LOT_BOOST 1.5x昇格 (当日最高PnL +$179.6, WR=44.4%)
        # REMOVED v2.1: gold_trend_momentum — XAU全停止中、BT不能。復活時に再評価
        "liquidity_sweep",             # v8.2: Liquidity Sweep: ウィック構造ストップ狩りリバーサル (Osler 2003) — Sentinel蓄積
        # v8.5: 学術文献リサーチ6新エッジ
        # 2026-05-01 audit P0-8 phase 1 — DO NOT REMOVE this line until Live
        # N≥20 + WR>50% + Wilson lower > Bonferroni-BEV met. ELITE_LIVE → SENTINEL
        # demote: Live N=9 WR=22.2% PnL=-43.4p; QUICK_HARVEST_EXEMPT removed.
        "session_time_bias",
        # REMOVED: london_fix_reversal → PAIR_PROMOTED済み、同上 (v8.9)
        "gotobi_fix",                  # 五十日仲値Fix (Bessho 2023)
        "vix_carry_unwind",            # VIXキャリー巻戻し (Brunnermeier 2009)
        # REMOVED: xs_momentum → PAIR_PROMOTED済み(GBP/EUR)、SENTINEL矛盾のためshadow化が発生していた (v8.9)
        # REMOVED v2.1: hmm_regime_filter — 戦略ではなくユーティリティモジュール（evaluate()常にNone）
        # v8.8: 生データアルファマイニング
        "vol_spike_mr",                # Vol Spike MR: JPY PF=1.92 (BT最高PF)
        "doji_breakout",               # Doji Breakout: 3連続doji→breakout follow
        # v7.0: 全disabled戦略をSentinel再有効化 — デモデータ蓄積優先 (4原則#4)
        # REMOVED 2026-05-01 audit P0-8: v_reversal → FORCE_DEMOTED
        # (Live N=3 WR=0% PnL=-10.1p)
        # REMOVED: ema_pullback → FORCE_DEMOTED (重複削除、PAIR_PROMOTED×JPYで復活済み)
        # REMOVED 2026-05-01 audit P0-8: trend_rebound → FORCE_DEMOTED
        # (Live N=17 WR=23.5% PnL=-26.0p)
        # REMOVED: sr_channel_reversal → FORCE_DEMOTED (重複削除)
        # v8.0: engulfing_bb → FORCE_DEMOTED昇格 (WR=14.3% -$353.5)
        # REMOVED v2.1: three_bar_reversal — 180日N=6、構造的にN蓄積不能（4条件同時必須）
        "london_close_reversal",       # ロンドンクローズ反転 — EV≈0, Sentinel再検証
        "london_close_reversal_v2",    # LCR v2 H-2026-04-22-005: UTC 20:30-21:00 push+RSI極値 (BT 5m EUR_USD/GBP_JPY Sentinel合格)
        "dt_fib_reversal",             # DT Fib反発 — 未検証, Sentinel蓄積
        "dt_sr_channel_reversal",      # DT SR/チャネル反発 — 未検証, Sentinel蓄積
        "sr_weighted_bounce",          # SR Weighted Bounce v1: heavy wall + composite weight gate (Shadow-only 2026-05-13)
        "sr_weighted_break",           # SR Weighted Break v1: heavy wall breakout retest (Shadow-only 2026-05-13, break family pair)
        "macd_rsi_pullback",           # MACD hist_dir + H1 RSI 60/40 trend-pullback (USD_JPY 1H, TV 3.5y N=196 WR=39.29% PF=1.161 +EV, SCALP_SENTINEL shadow-first 2026-05-14, Live N>=30 で gate 再判定)
        "price_shock_reversion",       # Price-Shock Reversion Phase B-1 shadow candidates: AUD/NZD + USD_CAD/USD_CHF surface slots
        # REMOVED 2026-04-22: ema200_trend_reversal → _FORCE_DEMOTED (H-2026-04-22-004 全ペア負EV)
        "post_news_vol",               # ニュース後ボラ — WR=42.4%, Sentinel再検証
        # 2026-04-28 Phase 8 Track A 3-way interaction discovery (Sentinel override)
        "pd_eurjpy_h20_bbpb3_sell",    # EUR_JPY hour=20 bbpb=3 SELL (training Wilson_lo=0.521, holdout EV=+2.14p, override)
        # 2026-05-20 Kalman D7 3-spec (USDJPY M15)
        "kalman_d7_po_dn_flip",
        "kalman_d7_ema75_break",
        "kalman_d7_trail_atr",
        # 2026-07-24 weekend_gap_fade (rule:R1 pre-reg LOCK): 標準登録 idiom。
        # 3 ペアは _PAIR_PROMOTED が本 sentinel より優先 (tier=PAIR_PROMOTED,
        # vix_carry_unwind と同型の併存) — allowlist 外ペアは構造上発火しない。
        "weekend_gap_fade",
    }

    # ══════════════════════════════════════════════════════════════
    # ── v9.0 Phase 0: Three-tier strategy management ──
    # LIVE: vol_momentum_scalp (via _STRATEGY_LOT_BOOST, not in any sentinel/demoted set)
    # SENTINEL: orb_trap, session_time_bias, london_fix_reversal, ema_pullback×JPY (via _PAIR_PROMOTED)
    # SHADOW: everything else — demo trades recorded but OANDA forwarding blocked, is_shadow=1
    # ══════════════════════════════════════════════════════════════

    # v2.1: Elite strategies — NEVER shadowed by _SHADOW_MODE
    # DT幹: BT 365日 STRONG確認済み
    # Scalp枝: _PAIR_PROMOTEDでSENTINEL通過（SHADOWされない）
    #
    # 2026-05-01 audit P0-8 phase 1 — DO NOT add session_time_bias back
    # without explicit re-promotion (Live WR 22.2%, PnL -43.4p, demoted
    # to _UNIVERSAL_SENTINEL with QUICK_HARVEST_EXEMPT removed).
    # 2026-05-04 R2 Tier 1 extension (rule:R2): gbp_deep_pullback removed.
    # GBP_USD TRUE_LIVE N=3 EV=-4.43p (Kelly raw=-0.96), promoted to PAIR_DEMOTED.
    # Ref: r2-tier1-hour-bucket-extension-2026-05-03.
    # "gbp_deep_pullback",     # DT: GBP EV=+1.06 (BT) — Live で逆方向劣化
    #
    # 2026-07-15 (rule:R2): trendline_sweep removed — 最後の member 除去で空集合化。
    # Pre-reg trendline_sweep_gbpusd_pairscope_2026-07-13 (status=resolved,
    # reviewer=SATISFIED) の terminal action 執行: 12y MASSIVE per-cell WF
    # (本番 trigger 無変更) で全3セル FAIL — netEV: EUR_USD -0.483 (N=3036,
    # WF 1/4) / GBP_USD -3.121 (N=4884, grossEV=-0.095 = 摩擦以前に負) /
    # EUR_GBP -1.449 (N=2829)。BH-FDR (q=0.10, m_eff=4) 生存ゼロ。
    # ELITE_LIVE 根拠の 365d favorable BT (GBP +0.60 / EUR +0.93) は反証された。
    # 全セル shadow-first demote → _PAIR_DEMOTED 3 cells (gbp_deep_pullback
    # 2026-05-04 と同型)。再LIVE化条件 (R1) = forward shadow N>=20
    # AND Wilson_lo>=0.40 (FDR) AND WR>=BE-WR@realized-payoff。
    # "trendline_sweep",     # was DT: GBP EV=+0.60, EUR EV=+0.93 (12y WF で反証)
    #
    # NOTE: 空集合は set() リテラルで維持すること — `{}` は dict になり
    # post-commit-verify.sh の `_ELITE_LIVE & _FORCE_DEMOTED` (set 演算) が
    # TypeError で fail する。tools/sync_kb_index.py 等の regex parser は
    # no-match → 空集合として整合。
    _ELITE_LIVE = set()

    # v2.1.1 (2026-04-25): Grail Sentinel candidates — TP-hit deep-mining 抽出
    # Source: knowledge-base/wiki/analyses/tp-hit-deep-mining-grail-2026-04-25.md
    # Shadow に眠る Wlo>15%, EV>+9p, PF>3 の高純度クラスタを Sentinel(0.01lot)で先行投入.
    # フィルタは _check_grail_filter() で評価, 合致時のみ is_shadow=False で OANDA 送信.
    _GRAIL_CANDIDATES = {
        "ema200_trend_reversal",  # USD_JPY × NY × RANGE: N=8 Wlo=40.9% EV=+9.40 PF=19.80
        "vol_surge_detector",     # USD_JPY × London × TREND_BEAR: N=7 Wlo=25% EV=+9.51 PF=6.05
        # REMOVED 2026-06-15 (rule:R2, user 決裁): vix_carry_unwind × London×squeeze。
        # この GRAIL 経路 (hour 7-11) は 5/13 Overlap pilot が「London 0/2 = 負けセル」
        # として明示 demote した局面を黙って延命していた (session_filter={"Overlap"} を
        # bypass)。Live London 実証は損 (2026-06-15: +1.3/+1.6/-9.0p)。vix は
        # _PAIR_PROMOTED の Overlap pilot のみで発火させる (1000u 固定、上記 fixed-lot)。
        # "vix_carry_unwind",     # was: USD_JPY × London × TREND_BEAR N=4 Wlo=15%
        # REMOVED 2026-07-31 (rule:R2): ny_close_reversal × NY後半。登録根拠は
        # N=4 (Wlo=51%) の TP-hit deep-mining クラスタだったが、post-cutoff live
        # 実績は 0W/4L −9.7p (07-06/07-08/07-15 含む)、shadow も GBP_USD −41p /
        # USD_JPY −4p と両ペア負。quant-eval-2026-07-31 の 3 バケット全数調査で
        # 7 月 live 出血経路の一角と特定 (詳細:
        # knowledge-base/wiki/decisions/grail19-ny-close-removal-2026-07-31.md)。
        # shadow emit は継続 (原則3) — 再 live 化は R1 (forward shadow N≥30 +
        # Bonferroni + pre-reg LOCK)。
        # "ny_close_reversal",    # was: USD_JPY × NY × RANGE N=4 Wlo=51% EV=+2.15
    }

    # ── 2026-04-27: C1-PROMOTE candidates (Q1' Cell Edge Audit, rule:R1) ──
    # Pre-reg: knowledge-base/wiki/decisions/pre-reg-cell-promotion-2026-04-27.md
    # Bonferroni-significant cell を Live 0.05 lot (5000u) で先行投入。
    # 0.05 lot = Kelly Quarter (0.204) のさらに 1/4 で初動最保守。
    # フィルタは _check_c1_promote_filter() で評価。
    _C1_PROMOTE_CANDIDATES = {
        "fib_reversal",   # USD_JPY × Tokyo × q0 × scalp: N=24 WR=87.5% Wlo=69.0% p_bonf=0.0007
    }

    # Master switch: when True, non-ELITE non-SENTINEL strategies get is_shadow=True
    # Override via environment variable SHADOW_MODE (default: "true")
    _SHADOW_MODE = _os.environ.get("SHADOW_MODE", "true").lower() in ("true", "1", "yes")

    # 2026-05-20 Kalman D7 regime-bound LIVE override (rule:R1 例外)
    # Memory: project_kalman_d7_regime_bound_live_2026_05_20
    # BT 10.5mo USDJPY M15: v17 PF=3.866 / v18f PF=2.087 / v18e PF=1.181
    # Risk: regime-bound (USDJPY uptrend期間限定), post-hoc selection, 3 spec correlated
    # 設定: env KALMAN_D7_LIVE_ENABLE=1 で LIVE 発火, default=0 (Shadow)
    # ロット: UNIVERSAL_SENTINEL 維持で 0.1× lot 自動制限
    _KALMAN_D7_LIVE_OVERRIDE = frozenset({
        "kalman_d7_po_dn_flip",
        "kalman_d7_ema75_break",
        "kalman_d7_trail_atr",
    })
    # 2026-07-03 (rule:R3, P-S3): 診断 (ログのみ) と live gate bypass を分離。
    # 旧構造は _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS が本集合から派生していたため、
    # 診断対象を増やすと hedge/max_open 等の live gate bypass まで黙って付与
    # される罠があった。06-12 世代の LIVE 意図的例外 3 戦略 (sweep/hull/carry_dip)
    # は SENTINEL_BLOCK_DIAG ログの対象にのみ追加 — live gate 挙動は不変。
    # (sweep の zero-fire が 20 日間観測不能だった網羅漏れの是正。
    #  詳細: analyses/zero-fire-diagnosis-carrydip-vix-2026-07-02 §3.4)
    _SILENT_DROP_DIAG_TYPES = _KALMAN_D7_LIVE_OVERRIDE | frozenset({
        "zz_pivot_v60_sr",
        "zz_pivot_v60_sr_lo",
        # 06-12 世代 LIVE 意図的例外 (診断のみ、count-gate bypass ではない):
        "sweep_reversion_eurgbp_late",
        "hull_donchian_fade",
        "usdjpy_carry_dip_accumulator",
        # 2026-07-24 weekend_gap_fade: 診断ログ対象 (silent-drop 観測性)。
        # gate bypass ではない — block された箇所が [SENTINEL_BLOCK_DIAG] に出る。
        "weekend_gap_fade",
    })

    # 2026-06-02 (rule:R3): Count-gate bypass for LIVE intentional exceptions.
    # User judgment 2026-06-02 (post zero-fire audit): bypass max_per_mode_pair
    # / max_open / recent_emit / hedge gates for the small set of strategies
    # user explicitly declared LIVE 1.0x / 0.5x intentional exceptions.
    # Rationale: these strategies have rare fire rate (<= ~1/day per pair),
    # so count limits rarely block them — but when they do (e.g. session_time_
    # bias already filled the daytrade_eur slot, or holds an opposite-direction
    # trade on the same instrument), the user-declared LIVE intent is silently
    # negated and we observe the zero-fire pattern that triggered this audit.
    #
    # Tradeoffs explicitly accepted by user:
    #   - hedge bypass: same-instrument opposite-direction trades allowed
    #     (spread double-consumption on the rare bar where ZZ Pivot SELL fires
    #     while session_time_bias BUY is open, or vice versa).
    #   - max_open bypass: global open-trade safety cap of 8 can be exceeded.
    #   - recent_emit bypass: same entry_type can re-fire within 60s.
    #   - max_per_mode_pair bypass: daytrade_eur × EUR_USD can hold ZZ Pivot
    #     simultaneously with session_time_bias.
    # All bypasses emit [LIVE_EXCEPTION_BYPASS] log lines for audit.
    #
    # Subset of LIVE_PROMOTE_LOSERS (strategies/daytrade/__init__.py:287) —
    # excludes xs_momentum_rsi / macd_rsi_pullback which remain shadow-first
    # by design intent (not user-declared LIVE intentional exceptions).
    # Memory: project_kalman_d7_regime_bound_live_2026_05_20,
    # project_zz_pivot_v60_sr_live_queue_2026_05_28,
    # project_pivot_detector_v2_5_live_exception_2026_05_26.
    #
    # 2026-07-03 (rule:R3, P-S3): _SILENT_DROP_DIAG_TYPES からの派生をやめ、
    # user 決裁済みメンバーの明示列挙に変更。診断セット (ログのみ) への追加が
    # live gate bypass に黙って波及しないようにする。メンバーシップは
    # 2026-07-02 時点と同一 (挙動変更なし)。追加は user 決裁 + pre-reg 必須。
    # Pin: tests/test_htf_block_shadow_rescue.py::TestSilentDropDiagSeparationPin
    _COUNT_GATE_BYPASS_LIVE_EXCEPTIONS = frozenset({
        # Kalman D7 3-spec (2026-05-20 user 決裁, 0.5x)
        "kalman_d7_po_dn_flip",
        "kalman_d7_ema75_break",
        "kalman_d7_trail_atr",
        # ZZ Pivot v60 (2026-05-28 user 決裁, 1.0x/0.5x)
        "zz_pivot_v60_sr",
        "zz_pivot_v60_sr_lo",
        # pivot detector (2026-05-26 user 決裁)
        "pivot_detector_v2_5",
    })

    _KALMAN_D7_LIVE_ENABLE = _os.environ.get("KALMAN_D7_LIVE_ENABLE", "0") == "1"
    _KALMAN_D7_LIVE_INSTRUMENT = "USD_JPY"
    # 2026-10-30 (rule:R2, registry t9-kalman-d7-live-n10-ev-check): pre-reg
    # LOCK 2026-09-01 §R2「LIVE N>=10 到達で EV<0 → live 停止」が成立 —
    # clean live (prefix kalman_d7, USD_JPY, since 2026-08-09, oanda_trade_id
    # 非空 ∧ dedup_violation != 1, CLOSED) N=12 / demo Σ -20.5p EV -1.71p /
    # broker realized Σ -¥363 ≈ -3.0p (両基準とも負 = estimand 不変)。LOCK の
    # 撤退経路は env KALMAN_D7_LIVE_ENABLE=0 だが Render env は autopilot から
    # 変更不可 (classifier) のため code pin で同じ gate を閉じる。shadow 蓄積は
    # 継続 (原則 3)。再 live 化 = R1 (user 決裁) で本 pin を False に戻す PR。
    # knowledge-base/wiki/decisions/kalman-d7-r2-live-stop-2026-10-30.md
    _KALMAN_D7_R2_LIVE_STOP = True

    @classmethod
    def _kalman_d7_live_eligible(cls, entry_type: str, instrument: str = "") -> bool:
        """Return True if Kalman D7 LIVE override applies — bypass SHADOW_MODE gate.

        2026-10-30 R2 live stop: ``_KALMAN_D7_R2_LIVE_STOP`` が True の間は env に
        関係なく False (= LOCK 09-01 の「env 0 で即時撤退」と同じ経路を code で固定)。
        """
        if cls._KALMAN_D7_R2_LIVE_STOP:
            return False
        if not cls._KALMAN_D7_LIVE_ENABLE:
            return False
        if entry_type not in cls._KALMAN_D7_LIVE_OVERRIDE:
            return False
        if instrument and instrument != cls._KALMAN_D7_LIVE_INSTRUMENT:
            return False
        return True

    # 2026-06-08 USDJPY Carry Dip-Accumulator LIVE override (rule:R1 意図的例外)。
    # Kalman D7 と同型: env flag が立つ時だけ、この1戦略に限り SHADOW_MODE/Phase0 gate を bypass。
    # グローバル SHADOW_MODE は触らない (全戦略 live 化の暴発防止)。MIN lot(1000u) 固定済。
    _USDJPY_CARRY_DIP_LIVE_ENABLE = _os.environ.get("USDJPY_CARRY_DIP_LIVE_ENABLE", "0") == "1"
    _USDJPY_CARRY_DIP_LIVE_INSTRUMENT = "USD_JPY"

    @classmethod
    def _usdjpy_carry_dip_live_eligible(cls, entry_type: str, instrument: str = "") -> bool:
        """True if the USDJPY Carry Dip-Accumulator LIVE env override applies."""
        if not cls._USDJPY_CARRY_DIP_LIVE_ENABLE:
            return False
        if entry_type != "usdjpy_carry_dip_accumulator":
            return False
        if instrument and instrument != cls._USDJPY_CARRY_DIP_LIVE_INSTRUMENT:
            return False
        return True

    # 2026-06-12 Hull x Donchian FADE LIVE override (rule:R1 意図的例外, user判断)。
    # carry_dip / sweep_reversion と同型: env flag が立つ時だけ、この1戦略×EUR_USD に限り
    # SHADOW_MODE/Phase0 gate を bypass。グローバル SHADOW_MODE は触らない。MIN lot 1000u 固定済。
    # Pre-reg 撤退: LiveN>=10 EV<0 / N>=30 WR<55% or PF<1.0 → demote。
    # 2026-07-06 T8 R2 STOP (code pin): 初週 pre-reg ゲート④抵触 (同一M15バー内30秒毎再emit)。
    # env では再武装可能なため code で固定 (lesson: KV disable は pin にならない)。
    # 復帰 = forensic 完了 + 再 LOCK の PR のみ。decisions/t8-week1-gate-breach-2026-07-06.md
    _HULL_DONCHIAN_FADE_LIVE_ENABLE = False  # was: env HULL_DONCHIAN_FADE_LIVE_ENABLE
    _HULL_DONCHIAN_FADE_LIVE_INSTRUMENT = "EUR_USD"

    @classmethod
    def _hull_donchian_fade_live_eligible(cls, entry_type: str, instrument: str = "") -> bool:
        """True if the Hull x Donchian FADE LIVE env override applies."""
        if not cls._HULL_DONCHIAN_FADE_LIVE_ENABLE:
            return False
        if entry_type != "hull_donchian_fade":
            return False
        if instrument and instrument != cls._HULL_DONCHIAN_FADE_LIVE_INSTRUMENT:
            return False
        return True

    # 2026-06-12 Sweep-Reversion EUR_GBP LATE LIVE override (rule:R1 意図的例外, user判断)。
    # carry dip と同型: env flag が立つ時だけ、この1戦略・EUR_GBP 限定で
    # SHADOW_MODE/Phase0/_OANDA_MODE_BLOCKED(daytrade_eurgbp) を bypass。
    # 12y grid 唯一の Bonferroni 生存 cell (N=543 t=4.46)。MIN lot 1000u 固定済。
    # pre-reg LOCK: knowledge-base/wiki/decisions/sweep-reversion-eurgbp-late-live-2026-06-12.md
    # 2026-07-06 T8 R2 STOP (code pin): 初週 pre-reg ゲート①抵触 (24日 live fill 0、
    # HTF hard gate が emit を 100% silent drop)。復帰 = P-S1(a) HTF exemption の R1 user
    # 決裁 or retire 判断後の PR のみ。decisions/t8-week1-gate-breach-2026-07-06.md
    _SWEEP_REVERSION_EURGBP_LIVE_ENABLE = False  # was: env SWEEP_REVERSION_EURGBP_LIVE_ENABLE
    _SWEEP_REVERSION_EURGBP_INSTRUMENT = "EUR_GBP"

    @classmethod
    def _sweep_reversion_eurgbp_live_eligible(cls, entry_type: str, instrument: str = "") -> bool:
        """True if the Sweep-Reversion EUR_GBP LATE LIVE env override applies."""
        if not cls._SWEEP_REVERSION_EURGBP_LIVE_ENABLE:
            return False
        if entry_type != "sweep_reversion_eurgbp_late":
            return False
        if instrument and instrument != cls._SWEEP_REVERSION_EURGBP_INSTRUMENT:
            return False
        return True

    _TRENDLINE_SWEEP_REDESIGN_V2_LIVE_PAIRS = frozenset({"EUR_USD", "GBP_USD"})
    _TRENDLINE_SWEEP_REDESIGN_V2_SHADOW_PAIRS = frozenset({"EUR_GBP", "XAU_USD"})

    @staticmethod
    def _trendline_sweep_redesign_v2_enabled() -> bool:
        return _os.environ.get("TRENDLINE_SWEEP_REDESIGN_V2") == "1"

    def _is_trendline_sweep_v2_shadow_pair(self, entry_type: str, instrument: str) -> bool:
        return (
            self._trendline_sweep_redesign_v2_enabled()
            and entry_type == "trendline_sweep"
            and instrument in self._TRENDLINE_SWEEP_REDESIGN_V2_SHADOW_PAIRS
        )

    def _is_elite_live(self, entry_type: str, instrument: str = "") -> bool:
        if entry_type == "trendline_sweep" and self._trendline_sweep_redesign_v2_enabled():
            return instrument in self._TRENDLINE_SWEEP_REDESIGN_V2_LIVE_PAIRS
        return entry_type in self._ELITE_LIVE

    def _resolve_tier(self, entry_type: str, instrument: str = "", mode: str = "") -> str:
        """Resolve the static tier used by write-path shadow safeguards."""
        if self._is_pair_demoted_entry(entry_type, instrument):
            return "PAIR_DEMOTED"
        if instrument and (entry_type, instrument) in self._PAIR_PROMOTED:
            return "PAIR_PROMOTED"
        # 2026-05-20 Kalman D7 regime-bound LIVE override (rule:R1 例外)
        # env KALMAN_D7_LIVE_ENABLE=1 で UNIVERSAL_SENTINEL より優先して PAIR_PROMOTED 相当に
        if self._kalman_d7_live_eligible(entry_type, instrument):
            return "KALMAN_D7_LIVE"
        # 2026-06-08 USDJPY Carry Dip-Accumulator LIVE override (rule:R1 例外)。
        # env で有効時のみ PHASE0_SHADOW を回避し live 判定 (OANDA fill 確認で確定)。
        if self._usdjpy_carry_dip_live_eligible(entry_type, instrument):
            return "USDJPY_CARRY_DIP_LIVE"
        # 2026-06-12 Hull x Donchian FADE LIVE override (rule:R1 例外)。
        if self._hull_donchian_fade_live_eligible(entry_type, instrument):
            return "HULL_DONCHIAN_FADE_LIVE"
        # 2026-06-12 Sweep-Reversion EUR_GBP LATE LIVE override (rule:R1 例外)。
        if self._sweep_reversion_eurgbp_live_eligible(entry_type, instrument):
            return "SWEEP_REVERSION_EURGBP_LIVE"
        if self._is_elite_live(entry_type, instrument):
            return "ELITE_LIVE"
        if self._is_force_demoted_entry(entry_type):
            return "FORCE_DEMOTED"
        if _get_base_mode(mode) == "scalp" and entry_type in self._SCALP_SENTINEL:
            return "SCALP_SENTINEL"
        if entry_type in self._UNIVERSAL_SENTINEL:
            return "UNIVERSAL_SENTINEL"
        if self._SHADOW_MODE:
            return "PHASE0_SHADOW"
        return "LIVE_CANDIDATE"

    def _resolve_is_shadow_for_write(self, entry_type: str, instrument: str = "",
                                     mode: str = "", *,
                                     bridge_status: str = "",
                                     oanda_trade_id: str = "") -> bool:
        """Return the only safe persisted is_shadow value for a trade row.

        A row is live only after OANDA fill confirmation. Any unsent, skipped,
        blocked, or still-sent row remains shadow to prevent FLAG_DRIFT metrics.
        """
        # SHADOW-ONLY MODE (2026-07-10 user 承認 D2): mode 単位の構造 shadow
        # ガード。fill 有無に関係なく shadow で永続化する (fail-closed —
        # 送信ガード最終段 + resend gate が発注ゼロを保証するため、fill 付き
        # row はそもそも到達不能)。
        if _mode_is_shadow_only(mode):
            return True
        tier = self._resolve_tier(entry_type, instrument, mode)
        if tier in {
            "SCALP_SENTINEL",
            "PAIR_DEMOTED",
            "FORCE_DEMOTED",
            "UNIVERSAL_SENTINEL",
            "PHASE0_SHADOW",
        }:
            return True
        # KALMAN_D7_LIVE: PAIR_PROMOTED 相当 — OANDA fill 確認のみで LIVE 判定
        return not (bridge_status == "filled" and bool(oanda_trade_id))

    # ペア別SR感度: SAR高ペアに早逃げ余地
    _PAIR_SR_THRESHOLD = {
        "USD_JPY": 1.5,   # SAR=3.58 → 閾値緩和 (他ペア: デフォルト2.0)
    }

    # 高摩擦ペア指値強制: scalp成行エントリー禁止 (RT摩擦>3pip)
    _LIMIT_ONLY_SCALP = {"GBP_USD"}   # SAR=0.80 → 指値のみ許可

    # v6.1: Confidence-based Lot Scaling — サンプル数N段階制御
    # N不足の戦略への過剰集中を自動抑制 (過適合リスク管理)
    _N_LOT_TIERS = [
        (30, 2.5),   # N>=30: Proven Elite — フルブースト許可
        (10, 1.5),   # N>=10: Elite Candidate — 1.5x上限
        (0,  1.0),   # N<10:  Standard — ブースト無効 (1.0x上限)
    ]

    # v6.1: EUR/USD Profit Extender — ADX閾値ペア別
    _PE_ADX_THRESHOLD = {
        "EUR_USD": 25,  # EUR緩やかトレンド → 閾値緩和 (default 30)
    }
    _PE_DT_ELIGIBLE = {"london_ny_swing"}  # DT利確延伸対象 (v9.1: orb_trap削除 — FORCE_DEMOTED)

    # v6.1: Strict Friction Guard — 指値失効後の追っかけブロック秒数
    _LIMIT_EXPIRE_CD_SEC = 180  # 3分間同方向再エントリー禁止

    # ══════════════════════════════════════════════════════════════
    # ── v6.4 SHIELD + 非対称攻撃 ──────────────────────────────
    # ══════════════════════════════════════════════════════════════
    # 2026-08-12 (rule:R3 zero-fire forensic): gbp_asia_flash_crash gate の
    # rowless hard block から shadow 退避 (is_shadow=1、OANDA 送信なし) に切り替える
    # cell 集合。HTF_BLOCK_SHADOW_RESCUE (strategies/daytrade/__init__.py) と同一の
    # 原則3設計 — 12.4y Bonferroni 生存 cell (N=543 WR=59.7% +6.22p t=4.46) の
    # P-S1(a) トリガ分母 (unique N>=10) が silent 枯渇するのを防ぐ。live 送信の
    # 例外化は P-S1(a) Option B (user 決裁) のみ — 本集合は記録専用で live に影響しない。
    # 詳細: knowledge-base/wiki/analyses/sweep-zero-fire-forensic-2026-08-12.md
    _GBP_ASIA_SHADOW_RESCUE_CELLS = frozenset({
        ("sweep_reversion_eurgbp_late", "EUR_GBP"),
    })

    _OANDA_LOT_CAP = 10000          # 絶対上限 (19000u災害防止)
    _OANDA_MODE_BLOCKED = frozenset({
        "daytrade_eur",              # EUR_USD DT 15m: OANDA WR=29.2%
        "daytrade_1h_eur",           # EUR_USD 1H: 未検証
        "daytrade_eurgbp",           # EUR_GBP DT: OANDA遮断
        "scalp_5m",                  # v6.8: Sentinel A/Bテスト (N≥50後に判断)
    })
    # v7.0: EUR DT SHIELD ホワイトリスト — MR系高EV戦略はモード遮断を免除
    # 根拠: orb_trap EUR BT 42t WR=71.4% EV=+0.482, htf_fbk EUR BT 32t WR=65.6% EV=+0.507
    # 安全: N<10 Safety で自動 Sentinel (0.01lot), auto_demotion + Kelly Cap 健在
    # v9.1: orb_trap/dt_bb_rsi_mr削除 — FORCE_DEMOTED (365d BT全ペア負EV)
    _SHIELD_EUR_DT_WHITELIST = frozenset({
        "htf_false_breakout",        # 1H SR False Breakout Fade (MR, MTFフィルター)
        # 2026-05-31 (rule:R3): zz_pivot_v60_sr LIVE intentional exception silent block fix.
        # PAIR_PROMOTED 登録のみでは _OANDA_MODE_BLOCKED("daytrade_eur") を bypass できない。
        # Memory: project_kalman_d7_silent_drop_recovery_2026_05_28 と同種の "5 gate silent drop"。
        # 実測 1 trade / 70h (2026-05-28 12:08:46 UTC EUR_USD SELL det=E) → SHADOW_FIX
        # escalation で OANDA SKIP され bridge_status="skipped"、user 期待の LIVE 動作なし.
        # MR 戦略の dual entry_type を両方 whitelist で bypass.
        "zz_pivot_v60_sr",           # ZZ Pivot v60 SR normal zone (1.0x lot)
        "zz_pivot_v60_sr_lo",        # ZZ Pivot v60 SR loser zone (0.5x lot)
        # 2026-06-12 (rule:R1): hull_donchian_fade LIVE 意図的例外。daytrade_eur は
        # _OANDA_MODE_BLOCKED のため whitelist 不在だと silent drop (ZZ v60 事故 2026-05-31 と同型)。
        "hull_donchian_fade",        # Hull x Donchian FADE EUR_USD M15 (MIN lot 1000u, env gate)
        # 2026-07-24 weekend_gap_fade: daytrade_eur (EUR_USD 15m) は
        # _OANDA_MODE_BLOCKED のため whitelist 不在だと EUR_USD leg が silent
        # drop (ZZ v60 事故 2026-05-31 と同型)。pre-reg LOCK の 3 ペア執行契約。
        "weekend_gap_fade",
    })
    _QUICK_HARVEST_MULT = 0.85      # v6.8: 0.70→0.85 (DT WIN 7件の19.2pip利益漏出修復)
    _QUICK_HARVEST_EXEMPT = frozenset({
        # 2026-06-12 hull_donchian_fade: TP=Donchian basis は凍結契約 (holdout 忠実度BT)。
        # ×0.85 短縮は TP 意味論を改変するため免除。
        ("hull_donchian_fade", "EUR_USD"),
        # 2026-07-24 weekend_gap_fade: TP なし (pre-reg §2.3) — OANDA には
        # takeProfit を付けない (送信直前で _tp_oanda=None)。QH の TP 短縮対象外。
        ("weekend_gap_fade", "EUR_USD"),
        ("weekend_gap_fade", "USD_JPY"),
        ("weekend_gap_fade", "AUD_USD"),
        # 2026-05-04 R2 Tier 1 extension (rule:R2): gbp_deep_pullback × GBP_USD
        # exemption removed. tier downgrade ELITE_LIVE→PAIR_DEMOTED で
        # quick-harvest TP 短縮を適用する側に戻す。
        # ("gbp_deep_pullback", "GBP_USD"),   # 高WR戦略は全TP許可 — Live で N=3 EV=-4.43p
        # 2026-05-01 audit P0-8 phase 1 — session_time_bias を ELITE_LIVE→
        # SENTINEL 降格に伴い QH_EXEMPT を解除。Live で WR 22.2% / -43.4p
        # なので quick-harvest TP 短縮を「適用する」側に戻して被弾を抑える。
        # ("session_time_bias", "USD_JPY"),
        # ("session_time_bias", "EUR_USD"),
        # ("session_time_bias", "GBP_USD"),
        # REMOVED 2026-05-03 R2 14-cell TRUE_LIVE stop LOCK:
        # vix_carry_unwind×USD_JPY moved to _PAIR_DEMOTED, so Quick-Harvest
        # exemption must not survive as a live override.
        # ("vix_carry_unwind", "USD_JPY"),
    })
    # v9.1 Clean Slate: v9.1デプロイ(08:00 UTC)以前のデータはshadow永続化バグ+FORCE_DEMOTED OANDA漏出で汚染
    # 07:59以前の8件がshadow+OANDA IDの遷移期間トレード → Kelly計算を汚染(-0.148)
    _FIDELITY_CUTOFF = "2026-04-16T08:00:00+00:00"
    # v6.4: 50% TP到達時のTP延伸対象 (トレンドフォロー戦略のみ)
    # v9.1: FORCE_DEMOTED戦略を除去 (orb_trap, sr_fib_confluence, sr_break_retest, ema_cross)
    _PE_50PCT_ELIGIBLE = frozenset({
        "vol_momentum_scalp", "confluence_scalp",
        "london_ny_swing",
        "htf_false_breakout",
        "gbp_deep_pullback", "turtle_soup",
        "trendline_sweep",
        "adx_trend_continuation",
        "squeeze_release_momentum",
        # v8.9: 新戦略追加
        "session_time_bias",         # セッションドリフト — トレンド継続時のTP延伸が有効
        "vol_spike_mr",              # スパイク回帰 — 回帰幅が大きい場合のTP延伸
        "london_fix_reversal",       # Fix後リバーサル — Fix効果の持続時に延伸
        "vix_carry_unwind",          # キャリー巻戻し — イベント駆動で大幅延伸が有効
        "xs_momentum",               # モメンタム — トレンド継続時の利益最大化
    })

    def _edge_cell_eligible_at_pre_block(
        self,
        *,
        entry_type: str,
        instrument: str,
        direction: str,
        entry_time: datetime,
        v2_regime: str = "",
        mtf_gate_action: str = "",
    ) -> tuple[bool, str]:
        """Return whether a pre-blocked signal matches an active EdgeCell."""
        try:
            cell = edge_cell_promote.match(
                strategy=entry_type,
                symbol=instrument,
                entry_time=entry_time,
                direction=direction,
                v2_regime=v2_regime or "",
                mtf_gate_action=mtf_gate_action or "",
            )
            if cell is None:
                return False, ""
            lot = edge_cell_promote.get_cell_lot(cell.cell_id, self._db)
            return lot > 0, cell.cell_id
        except Exception:
            return False, ""

    def _promotion_allows_live(self, entry_type: str, instrument: str = "") -> bool:
        """_PAIR_SESSION_FILTER の pre-reg LOCK 窓ゲート (P-V3, 2026-07-02).

        _PAIR_SESSION_FILTER 未登録の (strategy, pair) は常に True。
        登録済みなら現 UTC session が許可窓内のときだけ True。

        pre-reg 文書 (vix-overlap-pilot-prereg-2026-05-13) はこの名前で仕様を
        書いたが実装は _is_promoted 内にインライン化されていた。2026-07-02
        zero-fire 診断で「mode=live/sentinel の手動昇格が filter より先に
        return して LOCK が黙って外れる」構造を確認し、method として抽出のうえ
        手動昇格経路にも適用 (詳細: analyses/zero-fire-diagnosis-carrydip-vix-2026-07-02)。
        """
        _sess_filter = self._PAIR_SESSION_FILTER.get((entry_type, instrument))
        if _sess_filter is None:
            return True
        # module-level datetime (not a local import) so test fixtures
        # patching demo_trader.datetime control this clock
        _hour_utc = datetime.now(timezone.utc).hour
        _curr_sess = next(
            (name for name, lo, hi in self._SESSION_BOUNDS_UTC if lo <= _hour_utc < hi),
            None,
        )
        return _curr_sess in _sess_filter

    def _is_promoted(self, entry_type: str, instrument: str = "") -> bool:
        """戦略がOANDA実行可能か判定 (v6.2: ペア別ライフサイクル + N<10安全策)

        優先順位 (2026-07-09 rule:R3 — 全経路で FORCE_DEMOTED > PAIR_PROMOTED に統一):
        1. Bridge戦略モード: "off"でブロック、"live"/"sentinel"で手動昇格
           (ただし _PAIR_SESSION_FILTER の pre-reg LOCK 窓は手動昇格でも外れない)
        2. _PAIR_DEMOTED: 特定ペアでのみ降格（ピンポイント敗兵淘汰）
        3. _FORCE_DEMOTED: グローバル降格（手動モードでのみ昇格可能）。
           _PAIR_PROMOTED では解除されない — FD∩PP は禁止構成
           (tier_integrity_check.py check#1 ERROR +
           tests/test_pair_promoted_force_demoted_precedence.py)。
           ペア限定復活の正規手順 = FORCE_DEMOTED から戦略を外して
           PAIR_PROMOTED + 負けペアを PAIR_DEMOTED に登録
           (bb_squeeze 2026-04-21 / donchian 2026-05-27 前例)
        4. _PAIR_PROMOTED: 特定ペアで Live 昇格 (Phase0 SHADOW / SENTINEL
           shadow 化の免除)
        5. 自動降格判定: demoted ステータスでブロック
        6. デフォルト: OANDA送信許可（ただしN<10はSentinel lotで保護 → ロット計算側で実施）
        """
        return self._is_promoted_ex(entry_type, instrument)[0]

    def _is_promoted_ex(self, entry_type: str, instrument: str = ""):
        """(allowed, block_cause) を返す _is_promoted の内部実体。

        block_cause は「どの gate が deciding factor だったか」の機械可読タグ
        (P-V4, 2026-07-02)。session filter 起因の shadow 化を audit で誤帰属
        させないため、呼び出し側は cause == "session_filter" で判定する
        (単に not allowed ∧ 窓外 で判定すると mode_off / pair_demoted 等の
        上流 block を session filter のせいにしてしまう)。
        """
        _mode = self._oanda.get_strategy_mode(entry_type)

        # ── 明示的にOFFなら強制ブロック ──
        if _mode == "off":
            return False, "mode_off"  # 手動停止

        # watchdog verdict is evaluated in-process (TTL-cached) — the cron's
        # state file never reaches this process on Render (rule:R3 2026-10-08).
        if entry_type in PRICE_SHOCK_REV_TIER1_TYPES:
            self._refresh_price_shock_rev_in_process_demotions()
        if self._is_price_shock_rev_auto_demoted(entry_type, instrument):
            return False, "price_shock_rev_auto_demoted"

        # V2 audit scope: keep EUR_GBP/XAU_USD as shadow-only evidence cells.
        if self._is_trendline_sweep_v2_shadow_pair(entry_type, instrument):
            return False, "tls_v2_shadow_pair"

        # ── LIVE/SENTINELの明示指定: 手動昇格パス ──
        if _mode in ("live", "sentinel"):
            # 全降格を上書き。ただし session filter (pre-reg LOCK) だけは
            # 手動昇格でも尊重する — operator の mode 操作 1 回で Overlap-only
            # 等の窓制約が黙って外れる罠を封鎖 (P-V3, 2026-07-02)。
            if not self._promotion_allows_live(entry_type, instrument):
                return False, "session_filter"
            return True, ""

        # ── ペア別降格: 特定ペアでのみEVマイナスの組み合わせ ──
        if self._is_pair_demoted_entry(entry_type, instrument):
            return False, "pair_demoted"  # ペア限定降格 (静的 + watchdog runtime)

        # ── _FORCE_DEMOTED: 明示的モード指定がない場合はブロック ──
        # 2026-07-09 (rule:R3): PAIR_PROMOTED より先に評価する (FD 先勝ち)。
        # 旧順序 (PP 先勝ち =「PP がグローバル FD を解除」) は 2026-04-27 以前の
        # 設計残滓で、シグナル経路の _is_live_tier_exempt (9b16ebb5 fail-closed) /
        # _apply_force_demoted_final_gate / _resend_promote_gate_block_reason と
        # 逆だった。FD∩PP は禁止構成 (tier_integrity_check.py check#1 ERROR +
        # tests/test_pair_promoted_force_demoted_precedence.py) のため本並べ替えは
        # 到達可能入力で挙動不変。仮に交差が生まれても全経路が同じ向き
        # (fail-closed) に落ち、audit の block_cause 帰属も正しくなる。
        if self._is_force_demoted_entry(entry_type):
            return False, "force_demoted"  # デモ継続・OANDA停止

        # ── ペア別昇格: FD に居ない戦略の特定ペア Live 昇格 ──
        if instrument and (entry_type, instrument) in self._PAIR_PROMOTED:
            # 2026-05-13 (rule:R2 pilot): cell-conditional session filter.
            # _PAIR_SESSION_FILTER に登録された (strategy, pair) は指定 UTC
            # session 内でのみ Live emit。それ以外は False を返し shadow に
            # 落ちる (PAIR_PROMOTED の通過権限を session で狭める).
            # 詳細: knowledge-base/wiki/decisions/vix-overlap-pilot-prereg-2026-05-13.md
            if not self._promotion_allows_live(entry_type, instrument):
                return False, "session_filter"  # outside allowed window
            return True, ""  # ペア限定昇格

        # ── 自動降格判定で demoted になった戦略もブロック ──
        info = self._promoted_types.get(entry_type)
        if info and info.get("status") == "demoted":
            return False, "auto_demoted"

        # ── Cell-aware routing (EDGE.md, 2026-04-26) ──
        # (strategy, cell3d) で BLOCK 認定された場合のみブロック.
        # _get_current_cell3d は本 phase では stub (None 返却) で、
        # cell3d runtime 計算は別 task. 空 manifest または cell3d 未取得時は
        # 既存挙動を一切変えない.
        try:
            cell3d = self._get_current_cell3d(instrument)
        except Exception:
            cell3d = None
        if cell3d:
            try:
                from modules.cell_routing import get_routing
                if get_routing(entry_type, instrument, cell3d) == "BLOCK":
                    return False, "cell_routing_block"
                # KELLY_HALF/FULL は lot 計算側で適用 (本 phase では未配線)
            except Exception:
                pass  # fail-open

        # v6.2: OANDA送信は許可。N<10の未検証戦略はSentinel lotで保護
        # (ロット計算側の _is_sentinel 判定で 0.01lot 化される)
        return True, ""

    def _get_current_cell3d(self, instrument: str):
        """Return current v6 cell3d "{regime}__{vol}__{session}" or None.

        Stub. Wired up in a future task (Phase D-bridge plan).
        See: knowledge-base/wiki/manifests/SPEC.md
        """
        return None

    def _apply_adjustments(self, adjustments: list):
        """学習エンジンの調整を適用。
        NOTE: sl_adjust/tp_adjust/session_blacklist は廃止済み (2026-04-05 audit)
              SMC戦略はSMC_PROTECTEDで保護されブラックリスト化不可。
        """
        for adj in adjustments:
            p = adj["param"]
            if p == "confidence_threshold":
                self._params["confidence_threshold"] = int(adj["new"])
            elif p == "entry_type_blacklist_add":
                et = adj["reason"].split(":")[0].strip()
                if et not in self._params["entry_type_blacklist"]:
                    self._params["entry_type_blacklist"].append(et)
            elif p == "entry_type_blacklist_remove":
                et = adj["reason"].split(":")[0].strip()
                if et in self._params["entry_type_blacklist"]:
                    self._params["entry_type_blacklist"].remove(et)

    def _get_aggregate_kelly(self) -> float:
        """Compute aggregate Kelly criterion across all clean post-cutoff trades.
        Returns UNCLIPPED full_kelly float (negative-capable) or None if
        insufficient data.
        Used as a safety gate to block OANDA forwarding when aggregate edge is
        negative — kelly_criterion's `full_kelly` is clipped to max(0,·) for
        lot sizing, which made the `< 0` gate structurally unfireable
        (P1 fix 2026-07-02, rule:R3). Reads `full_kelly_raw` instead.
        Cached for 60 seconds to avoid repeated DB queries.
        """
        now = time.time()
        if hasattr(self, '_agg_kelly_cache') and (now - self._agg_kelly_cache_ts) < 60:
            return self._agg_kelly_cache
        try:
            from modules.stats_utils import kelly_criterion
            closed = self._db.get_all_closed()
            cutoff = self._FIDELITY_CUTOFF
            trades = [t for t in closed
                      if t.get("status") == "CLOSED"
                      and not t.get("is_shadow")
                      and "XAU" not in (t.get("instrument", "") or "")
                      and (t.get("exit_time") or "") >= cutoff]
            if len(trades) < 20:
                self._agg_kelly_cache = None
                self._agg_kelly_cache_ts = now
                return None
            pnls = [float(t.get("pnl_pips", 0) or 0) for t in trades]
            wins = [p for p in pnls if p > 0]
            losses = [p for p in pnls if p < 0]
            if not wins or not losses:
                self._agg_kelly_cache = None
                self._agg_kelly_cache_ts = now
                return None
            wr = len(wins) / len(pnls)
            avg_win = sum(wins) / len(wins)
            avg_loss = abs(sum(losses) / len(losses))
            result = kelly_criterion(wr, avg_win, avg_loss)
            k = result.get("full_kelly_raw", 0.0)
            self._agg_kelly_cache = k
            self._agg_kelly_cache_ts = now
            return k
        except Exception:
            return None

    # ── Aggregate Kelly Gate: 1000u 固定契約 pre-reg bypass (2026-07-02 user 決裁) ──
    # gate が既に許可している sentinel 1000u と同一リスク水準の「検証 fill」のみ免除。
    # allowlist (eligible) と実効 units (effective) の両方が成立して初めて bypass —
    # 将来 lot が 5000u 等へ昇格したら bypass は自動失効する (eligible vs effective 教訓)。
    # hull_donchian_fade は 5000u 契約 (5x リスク) のため意図的に対象外。
    # 詳細: knowledge-base/wiki/decisions/agg-kelly-gate-raw-fix-minlot-bypass-2026-07-02.md
    _AGG_KELLY_GATE_MINLOT_BYPASS_TYPES = frozenset({
        "vix_carry_unwind",              # Overlap pilot 1000u 固定 (2026-06-15)
        "usdjpy_carry_dip_accumulator",  # MIN lot 1000u 契約 (2026-06-12)
        "sweep_reversion_eurgbp_late",   # MIN lot 1000u 契約 (2026-06-12)
        # 2026-07-24: weekend_gap_fade — 固定 1000u pre-reg 契約 (§3.1)。
        # agg-Kelly は恒久負 (固定 cutoff 累積, 2026-07-10 決裁) のため min-lot
        # bypass 不在だと live 発火が構造的に不能になる。
        "weekend_gap_fade",
        # 2026-07-28: price_shock_rev ×5 — Track C D-c-1 (user 承認、
        # track-c-capital-plumbing-decision-packet-2026-07-28)。全席 1000u 固定契約。
        # 07-28「7席再武装」決裁の実効化 — carve-out 欠落により code 上無効化されていた
        # (track-c-plumbing-audit-2026-07-28 発見1)。donchian×NZD ×2 は D-c-2 選択肢(ii)
        # 採択で意図的に対象外 (365d BT FAIL → gate block のまま shadow N 蓄積)。
        # REMOVED 2026-10-10 (rule:R2): price_shock_rev ×5 は _PAIR_DEMOTED へ
        # 降格 (registry ps-carveout-regate-post-172 pool N=11 EV=-6.08p)。
        # eligible vs effective 教訓: live 不適格のセルを bypass に残さない。
        # 再 live 化 (R1) 時は _PAIR_PROMOTED と同じ PR で本 set にも戻す。
        # 2026-09-01 LOCK (user 承認同日): kalman_d7 ×3 — 05-28 決裁の live 化
        # (SUCCESS = OANDA fill >=1) が本 set 非所属 + FLAT 5000u の二重不適格で
        # 96 日 fill ゼロだった carve-out。MIN lot 1000u 契約 (KALMAN_D7_MIN_LOT)
        # とセット。instrument 制限 (USD_JPY) は _kalman_d7_live_eligible が担保。
        # knowledge-base/wiki/decisions/kalman-d7-minlot-carveout-prereg-2026-09-01.md
        "kalman_d7_po_dn_flip",
        "kalman_d7_ema75_break",
        "kalman_d7_trail_atr",
    })
    _AGG_KELLY_GATE_MINLOT_MAX_UNITS = 1000

    # ── 2026-09-02 (rule:R1、user 承認 2026-09-02「どちらも進めて」): 静的 hour
    # block class exemption。hourblock-recal-and-ema200-verdict-2026-09-02 Study 1
    # の推奨経路 —「個別撤去ではなく live 資格セル (min-lot carve-out 契約群) の
    # class exemption 1 本」。根拠は edge claim ではない: 6/6 block で相対毒性が
    # 再現せず (parity)、class の per-cell リスクは 1000u 固定契約 + 各 binding R2
    # registry で有界のため、hour-of-day は追加の防御情報を持たない。ブロック帯
    # +EV 主張 (B7/B8 live 層) は別件 pre-reg
    # (alpha-scan-b7-b8-livecell-recheck、期日 2026-11-30) に凍結済みで、本免除は
    # それを先取りしない。
    # class の定義は _AGG_KELLY_GATE_MINLOT_BYPASS_TYPES と同一実体 (alias) —
    # 「免除クラス = min-lot 契約群」という性質そのものを SSOT にする (第 2 の
    # リストを作ると片方だけ更新されて drift する)。identity は
    # tests/test_hourblock_class_exemption.py が pin。demoted tier (静的 +
    # runtime) は _tick_entry 側で免除から除外 (fail-closed)。
    # R2 rollback: registry `hourblock-class-exempt-r2-rollback`
    # ([HOURBLOCK_CLASS_EXEMPT] marker 付き live N>=10 ∧ pooled EV<0 → 免除撤去)。
    # pre-reg: knowledge-base/wiki/decisions/hourblock-class-exemption-prereg-2026-09-02.md
    _STATIC_HOURBLOCK_CLASS_EXEMPT = _AGG_KELLY_GATE_MINLOT_BYPASS_TYPES

    def _agg_kelly_gate_minlot_bypass(self, entry_type: str, units: int,
                                      is_xau: bool) -> bool:
        return (
            entry_type in self._AGG_KELLY_GATE_MINLOT_BYPASS_TYPES
            and not is_xau
            and 0 < abs(units) <= self._AGG_KELLY_GATE_MINLOT_MAX_UNITS
        )

    def _rate_mid(self, pair: str):
        """price_history から最新 mid を返す (Track C D-b: JPY 換算用)。"""
        _ph = self._price_history.get(pair, [])
        return _ph[-1][1] if _ph else None

    def _get_strategy_kelly(self, entry_type: str, instrument: str) -> float:
        """
        Query learning engine stats for the strategy's Kelly fraction.
        Returns full_kelly value or None if insufficient data.
        v7.0: Used for Kelly-based lot cap in 3-Factor Model.

        P1-1 (fable5 audit, 2026-07-03 rule:R3): _get_strategy_kelly_clean へ
        委譲 — FIDELITY_CUTOFF / XAU / is_shadow フィルタを実弾サイジング経路
        (dynamic boost :5701 / half-Kelly cap :5726 / shadow promotion :7235)
        に適用する。旧実装は all-time 無フィルタで、T10 KILL 済み
        bb_rsi_reversion に pre-cutoff データ由来の Kelly 0.134 が推奨される
        汚染を本番 API で実測確認済み。instrument 引数は呼び出し互換のため
        残置 (旧実装でもフィルタに未使用だった)。
        """
        return self._get_strategy_kelly_clean(entry_type)

    def _get_strategy_kelly_clean(self, entry_type: str, raw: bool = False):
        """Per-strategy Kelly using the same filter as _get_aggregate_kelly.

        Mirrors aggregate Kelly's trade base (CLOSED, is_shadow==0, XAU
        excluded, exit_time >= FIDELITY_CUTOFF) but scoped to a single
        entry_type. Returns full_kelly float, or None if N<10 or one side
        of the win/loss split is empty.

        P1-9 (fable5 audit, 2026-07-07 rule:R3): kelly_criterion's `full_kelly`
        is clipped to max(0,·) for lot sizing. Negative-edge detection
        (shadow/strategy promotion Kelly<0 guards) needs the UNCLIPPED value,
        so callers doing `< 0` checks must pass raw=True. Lot-sizing callers
        (dynamic boost / half-Kelly cap via _get_strategy_kelly) keep the
        clipped default and are unaffected. Mirrors _get_aggregate_kelly's
        full_kelly_raw read (P1-1, 2026-07-02).
        """
        try:
            from modules.stats_utils import kelly_criterion
            closed = self._db.get_all_closed()
            cutoff = self._FIDELITY_CUTOFF
            trades = [t for t in closed
                      if t.get("entry_type") == entry_type
                      and t.get("status") == "CLOSED"
                      and not t.get("is_shadow")
                      and "XAU" not in (t.get("instrument", "") or "")
                      and (t.get("exit_time") or "") >= cutoff]
            if len(trades) < 10:
                return None
            pnls = [float(t.get("pnl_pips", 0) or 0) for t in trades]
            wins = [p for p in pnls if p > 0]
            losses = [p for p in pnls if p < 0]
            if not wins or not losses:
                return None
            wr = len(wins) / len(pnls)
            avg_win = sum(wins) / len(wins)
            avg_loss = abs(sum(losses) / len(losses))
            result = kelly_criterion(wr, avg_win, avg_loss)
            if raw:
                return result.get("full_kelly_raw", result.get("full_kelly", 0.0))
            return result.get("full_kelly", 0.0)
        except Exception:
            return None

    # A2 (2026-04-28 aggressive-edge-deployment): aggregate-Kelly conditional
    # lot boost. The DD-driven _dd_lot_mult caps lot at 1.0x and only acts as a
    # downward defense. To progress toward Kelly Half (3.0lot), an upward
    # multiplier gated by aggregate-Kelly evidence is needed.
    #
    # Stages (all require DD<5%; if DD>=5% boost forced to 1.0):
    #   - agg_kelly < 0  OR insufficient data        -> 1.0 (no boost)
    #   - 0 <= agg_kelly < 0.02 AND N>=30            -> 1.5
    #   - 0.02 <= agg_kelly < 0.05 AND N>=50         -> 2.0
    #   - agg_kelly >= 0.05 AND N>=100               -> 3.0 (Kelly Half full)
    # Cached 60s alongside _get_aggregate_kelly's cache to avoid drift.
    _AGG_BOOST_DD_CEIL = 0.05  # DD>=5%: defensive only, no boost

    def _get_agg_kelly_lot_boost(self) -> float:
        """Aggregate-Kelly conditional upward lot boost (>=1.0).

        Returns 1.0 when no positive-evidence boost is justified.
        Returns up to 3.0 (Kelly Half full) when aggregate Kelly is strong
        AND post-cutoff clean N is large AND DD is below the boost ceiling.

        DD ceiling check uses self._dd_lot_mult (1.0 means DD<2%, 0.8 means
        DD>=2%, 0.6 means DD>=4%, 0.4 means DD>=6%, etc.). We require
        _dd_lot_mult >= 0.8 (i.e. DD < 4%) for the strongest stages and
        _dd_lot_mult > 0.6 (i.e. DD < 4%) as the minimum.
        """
        try:
            dd_mult = float(getattr(self, "_dd_lot_mult", 1.0) or 1.0)
            if dd_mult <= 0.6:
                return 1.0
            kelly = self._get_aggregate_kelly()
            if kelly is None or kelly <= 0:
                return 1.0
            closed = self._db.get_all_closed()
            cutoff = self._FIDELITY_CUTOFF
            n = sum(1 for t in closed
                    if t.get("status") == "CLOSED"
                    and not t.get("is_shadow")
                    and "XAU" not in (t.get("instrument", "") or "")
                    and (t.get("exit_time") or "") >= cutoff)
            if n < 30:
                return 1.0
            if kelly >= 0.05 and n >= 100 and dd_mult >= 1.0:
                return 3.0
            if kelly >= 0.02 and n >= 50 and dd_mult >= 0.8:
                return 2.0
            return 1.5
        except Exception:
            return 1.0

    # MC Ruin gate: minimum sample size for a ~95% CI on ruin probability.
    # Audit 2026-05-01 Pillar 4.3 raised this from 10 (statistically loose) to 20.
    _MIN_RUIN_TRADES = 20
    # Cache TTL for the ruin computation. Tightened from 300s to 180s
    # (audit 2026-05-01 Pillar 4.6) to shorten the emergency-halt response window.
    _RUIN_CACHE_TTL_S = 180

    def _get_ruin_probability(self) -> float:
        """Compute Monte Carlo ruin probability from post-cutoff clean trades.
        Returns ruin probability (0.0-1.0) or None if insufficient data.
        Cached for _RUIN_CACHE_TTL_S seconds (MC simulation is expensive).
        """
        now = time.time()
        if hasattr(self, '_ruin_prob_cache') and (now - self._ruin_prob_cache_ts) < self._RUIN_CACHE_TTL_S:
            return self._ruin_prob_cache
        try:
            from modules.risk_analytics import monte_carlo_ruin
            closed = self._db.get_all_closed()
            cutoff = self._FIDELITY_CUTOFF
            trades = [t for t in closed
                      if t.get("status") == "CLOSED"
                      and not t.get("is_shadow")
                      and "XAU" not in (t.get("instrument", "") or "")
                      and (t.get("exit_time") or "") >= cutoff]
            pnl_list = [float(t.get("pnl_pips", 0) or 0) for t in trades]
            if len(pnl_list) < self._MIN_RUIN_TRADES:
                self._ruin_prob_cache = None
                self._ruin_prob_cache_ts = now
                return None
            # Track C D-b: pip 建て MC の資本を実 NAV の pip 換算に整合
            # (旧 1000.0 ハードコードは DD 分母と同じ artifact 一族)。
            _ruin_capital_pips = max(
                self._EQ_BASE_CAPITAL_JPY / max(self._JPY_PER_PIP_AVG, 1.0),
                1000.0,
            )
            result = monte_carlo_ruin(
                pnl_list,
                initial_capital=_ruin_capital_pips,
                n_simulations=5000,
                n_trades_forward=300,
            )
            rp = result.get("ruin_probability", 0.0)
            self._ruin_prob_cache = rp
            self._ruin_prob_cache_ts = now
            return rp
        except Exception:
            return None

    def _add_log(self, msg: str):
        now = datetime.now(timezone.utc)
        ts = now.strftime("%H:%M:%S")
        try:
            self._db.add_log(ts, msg)
        except Exception:
            pass
        print(f"[DemoTrader] {msg}")

    def _compute_dow_regime(self, instrument: str, entry_time) -> str:
        """Best-effort Dow-regime observation tag; never blocks entry."""
        try:
            import pandas as pd
            from lib.regime_classifier import classify_regime

            return classify_regime(instrument, pd.Timestamp(entry_time))
        except Exception as exc:
            self._add_log(f"[regime-tag] classify_regime failed: {exc}")
            return None

    def _compute_v2_regime(self, instrument: str, entry_time=None) -> str:
        """Best-effort v2 M15 binary regime observation tag; never blocks entry."""
        try:
            from modules.htf_data_source import compute_mtf_features
            from modules.regime_classifier import (
                REGIME_MODERATE_TREND,
                REGIME_NO_GO,
                classify_15m,
            )

            payload = compute_mtf_features(instrument) or {}
            features = payload.get("m15")
            if not features:
                return None
            regime = classify_15m(features)
            if regime in (REGIME_MODERATE_TREND, REGIME_NO_GO):
                return regime
            return None
        except Exception as exc:
            self._add_log(f"[regime-tag/v2] classify_15m failed: {exc}")
            return None

    def _compute_confluence_tag(self, instrument: str, direction: str, entry_time) -> dict:
        """Best-effort cross-pair confluence observation tag; never blocks entry."""
        try:
            from tools.cross_pair_confluence import compute_confluence

            result = compute_confluence(instrument, direction, entry_time)
            return {"score": result.score, "details": result.details_json()}
        except Exception as exc:
            self._add_log(f"[confluence-tag] compute_confluence failed: {exc}")
            return {"score": "NULL", "details": ""}

    # ══════════════════════════════════════════════════════════════
    # v9.2: Regime Guardrail (独立 labeler)
    # ══════════════════════════════════════════════════════════════
    def _get_independent_regime(self, instrument: str) -> str:
        """Fetch OANDA M30 candles and classify latest bar regime.

        Returns one of: 'up_trend', 'down_trend', 'range', 'uncertain'.
        Errors (API fail / no candles) → 'uncertain' で fail-safe。
        5 分 TTL でキャッシュし、entry 毎の API 連打を防止。

        Labeler は research/edge_discovery/regime_labeler.py と同一。
        本番 sig['regime'] とは独立で、SELL bias 法医学で使った規定と一致。
        """
        now = datetime.now(timezone.utc)
        cached = self._regime_cache.get(instrument)
        if cached is not None:
            fetched_at, regime = cached
            age_sec = (now - fetched_at).total_seconds()
            if age_sec < self._regime_cache_ttl_sec:
                return regime
        # Cache miss / expired — fetch + label
        try:
            from research.edge_discovery.regime_labeler import fetch_and_label
            labeled = fetch_and_label(
                instrument=instrument,
                granularity="M30",
                count=200,
                client=self._oanda._client,
            )
            if labeled is None or labeled.empty:
                regime = "uncertain"
            else:
                regime = str(labeled.iloc[-1]["regime"])
            self._regime_cache[instrument] = (now, regime)
            return regime
        except Exception as e:
            # Silent fail-safe: 分類不能時は最も無害な 'uncertain'
            # ただし uncertain は SELL guardrail 対象なので、敢えて通す方向に
            # 寄せる: 'range' を返して guardrail を事実上スキップ。
            self._add_log(f"[REGIME_GUARDRAIL] labeler failed for {instrument}: {e} (fail-open)")
            return "range"  # fail-open: guardrail スキップして既存経路へ

    # ══════════════════════════════════════════════════════════════
    # v2.1.1: Grail Sentinel filter (2026-04-25)
    # ══════════════════════════════════════════════════════════════
    def _check_grail_filter(self, entry_type, instrument, hour_utc):
        """Returns True if this trade matches a pre-registered Grail cluster.

        Grail clusters were extracted from TP-hit deep-mining (N>=4, Wlo>15%,
        EV>+5p, PF>2). Filter is intentionally narrow (USD_JPY only, hour-bounded,
        MTF squeeze + range_tight) to avoid curve-fit. Pre-reg:
        knowledge-base/wiki/analyses/tp-hit-deep-mining-grail-2026-04-25.md
        """
        if entry_type not in self._GRAIL_CANDIDATES:
            return False
        if instrument != "USD_JPY":  # 全 grail が USD_JPY 専用 (観測値)
            return False
        try:
            mtf = self._get_mtf_regime(instrument)
            mtf_regime = mtf.get("regime") or "uncertain"
            mtf_vol = mtf.get("vol") or ""
            h4 = int(mtf.get("h4", 3) or 3)
            d1 = int(mtf.get("d1", 3) or 3)
        except Exception:
            return False

        # Grail #5 (top): ema200_trend_reversal × NY × RANGE
        # 観測 N=8 TP=6 Wlo=40.9% EV=+9.40 PF=19.80 H4∈{-1,0} D1=0
        if (entry_type == "ema200_trend_reversal"
                and 13 <= hour_utc < 22
                and mtf_regime == "range_tight"
                and mtf_vol == "squeeze"
                and h4 in (-1, 0)
                and d1 == 0):
            return True
        # Grail #4: vol_surge_detector × London × TREND_BEAR (squeeze→breakout)
        # 観測 N=7 TP=4 Wlo=25.0% EV=+9.51 PF=6.05 D1=0 hour∈{11,12} 集中
        if (entry_type == "vol_surge_detector"
                and 11 <= hour_utc <= 12
                and mtf_regime == "range_tight"
                and mtf_vol == "squeeze"
                and d1 == 0):
            return True
        # Grail #2 (REMOVED 2026-06-15 rule:R2): vix_carry_unwind × London×squeeze。
        # _GRAIL_CANDIDATES から除外済 — entry_type not in 判定 (L8914) で既に
        # 到達不能だが、5/13 Overlap pilot の demote した負けセルを延命する経路を
        # 残さないため filter からも撤去。vix は Overlap pilot (1000u) のみ。
        #   was: hour 7-11 ∧ range_tight ∧ squeeze → True (観測 N=4 Wlo=15%)
        # Grail #19 (REMOVED 2026-07-31 rule:R2): ny_close_reversal × NY後半。
        # _GRAIL_CANDIDATES から除外済 — entry_type not in 判定で既に到達不能
        # だが、Grail #2 撤去 (2026-06-15) と同様に負けセルを延命する経路を
        # 残さないため filter からも撤去。live 0W/4L −9.7p + shadow 両ペア負。
        #   was: 17 <= hour_utc < 22 → True (観測 N=4 Wlo=51%)
        return False

    def _check_c1_promote_filter(self, entry_type, instrument, mode,
                                 hour_utc, spread_pips):
        """C1-PROMOTE filter (rule:R1, 2026-04-27).

        Pre-reg LOCK: pre-reg-cell-promotion-2026-04-27.md.
        Bonferroni-significant cells のみ Live 0.05 lot で先行投入。

        C1 #1: fib_reversal × USD_JPY × Tokyo × q0 × scalp(1m)
            観測 N=24 (all Shadow) WR=87.5% Wlo=69.0% EV=+10.82pip
            PF=14.60 Bonferroni p=0.0007 Kelly Half=0.408.
            Conditions:
              - instrument == USD_JPY
              - mode == "scalp" (1m only, NOT scalp_5m)
              - Tokyo session (UTC hour 0-7)
              - spread quartile q0 (USD_JPY q0 cut <= 0.8 pip)
        """
        if entry_type not in self._C1_PROMOTE_CANDIDATES:
            return False
        # C1 #1: fib_reversal × Tokyo × q0 × Scalp (USD_JPY only)
        if entry_type == "fib_reversal":
            if instrument != "USD_JPY":
                return False
            if mode != "scalp":  # scalp_5m / scalp_5m_eur 等は除外 (1m only)
                return False
            if not (0 <= hour_utc < 7):  # Tokyo session
                return False
            # q0 = spread <= USD_JPY q0 cut (0.8 pip from _SPREAD_QUARTILE_CUTS)
            if spread_pips is None or spread_pips > 0.8:
                return False
            return True
        return False

    # ══════════════════════════════════════════════════════════════
    # v9.3: MTF Regime Engine (D1 dominant × H4 confirm)
    # ══════════════════════════════════════════════════════════════
    def _get_mtf_regime(self, instrument: str) -> dict:
        """Fetch D1 + H4 candles, compute MTF 7-class regime.

        Returns dict: {'regime': str, 'd1': int, 'h4': int, 'vol': str}
          regime ∈ {trend_up_strong, trend_up_weak, trend_down_weak,
                     trend_down_strong, range_tight, range_wide, uncertain}

        30 分 TTL — H4 粒度の更新頻度に合わせる.
        API fail → 'uncertain' で fail-safe (monitor のみなので block しない).
        """
        now = datetime.now(timezone.utc)
        cached = self._mtf_cache.get(instrument)
        if cached is not None:
            fetched_at, payload = cached
            if (now - fetched_at).total_seconds() < self._mtf_cache_ttl_sec:
                return payload
        try:
            from research.edge_discovery.mtf_regime_engine import (
                fetch_mtf_data, label_d1, label_h4, vol_state_d1,
                compose_regime, MTFConfig,
            )
            # Small fetches: 1 chunk each is enough (~208 D1 = 9 months)
            data = fetch_mtf_data(instrument, base_granularity="H1",
                                   base_chunks=1, h4_chunks=1, d1_chunks=1,
                                   count_per_chunk=500,
                                   client=self._oanda._client)
            d1 = data["d1"]; h4 = data["h4"]
            if d1.empty or h4.empty:
                payload = {"regime": "uncertain", "d1": 3, "h4": 3, "vol": "unknown"}
            else:
                cfg = MTFConfig()
                d1_lab = int(label_d1(d1, cfg).iloc[-2])  # -2: prior completed bar (no look-ahead)
                h4_lab = int(label_h4(h4, cfg).iloc[-2])
                vs = str(vol_state_d1(d1, cfg).iloc[-2])
                reg = compose_regime(d1_lab, h4_lab, vs, cfg)
                payload = {"regime": reg, "d1": d1_lab, "h4": h4_lab, "vol": vs}
            self._mtf_cache[instrument] = (now, payload)
            return payload
        except Exception as e:
            self._add_log(f"[MTF_MONITOR] engine failed for {instrument}: {e} (fail-safe uncertain)")
            payload = {"regime": "uncertain", "d1": 3, "h4": 3, "vol": "unknown"}
            self._mtf_cache[instrument] = (now, payload)
            return payload
