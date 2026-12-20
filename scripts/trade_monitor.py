#!/usr/bin/env python3
"""
FX AI Trader — トレード監視スクリプト

使用方法:
  python3 scripts/trade_monitor.py

環境変数:
  DISCORD_WEBHOOK_URL   — Discord送信先（必須）
  ANTHROPIC_API_KEY     — Claude API キー（問題時の診断に使用）

動作:
  問題なし → Discord送信なし（静粛）
  問題あり → Discord にアラート + LLMによる原因診断
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STATUS_URL = "https://fx-ai-trader.onrender.com/api/demo/status"
LOGS_URL   = "https://fx-ai-trader.onrender.com/api/demo/logs?limit=200"
TRADES_URL = "https://fx-ai-trader.onrender.com/api/demo/trades?limit=100"
FACTORS_URL = "https://fx-ai-trader.onrender.com/api/demo/factors"

# 直近Ntime間トレード0件で警告
# ⚠️ estimand: /api/demo/trades は shadow 行込み。この検出器は「行が書けて
# いるか」であり、LIVE 無発火の検出器ではない (2026-12-09 rule:R3 で relabel)。
NO_TRADE_WARN_HOURS = 4

# ── 行鮮度 SSOT の relay (2026-12-09 rule:R3) ──
# /api/demo/status の freshness_ui (modules/freshness_policy.classify_freshness)
# は engine_tick / candidate_row / trade_row (shadow込) / live_fill_row の 4 系列を
# 市場オープン時間で判定済み (閾値 15分 / 6h / 24h / 120h は SSOT 側)。本 tool は
# 2026-08-29 の SSOT 化以降もこれを読んでおらず、live_fill_row が stale
# (2026-12-09 08:09Z: 最終 LIVE 約定 11-30 20:02Z、市場オープン換算 156.1h > 120h)
# でも shadow 行が 4h 以内にあれば「✅ 異常なし」を 3 run 連続で print した。
# freshness_policy の docstring が警告する「畳むと 133 市場オープン時間の LIVE
# ゼロが正常に見える」をこの tool が再演していた。詳細:
# knowledge-base/wiki/decisions/trade-monitor-live-fill-blindness-2026-12-09.md
#
# 規律: level は SSOT の判定をそのまま relay し、この tool で閾値を発明しない。
# freshness_ui が無い / 空 / error も沈黙させない (unknown は「値が無い」)。
# SSOT relay の issue には FRESHNESS_SSOT_TAG を付け、LLM 診断 (raw status を
# LLM に流す型、lesson-raw-json-to-llm) に渡さない — 鳴る理由は決定論的に
# 本文へ印字済みで、捏造の余地を与えない。
FRESHNESS_SSOT_TAG = "[SSOT:freshness_ui]"
ALERT_FRESHNESS_LEVELS = frozenset({"stale", "unknown"})

# ── OANDA heartbeat SSOT の relay (2026-12-14 rule:R3) ──
# /api/demo/status.oanda.heartbeat (modules/oanda_bridge.OandaBridge.run_heartbeat、
# SLTP-Checker から 60 秒毎に GET /v3/accounts/{id}) は status ∈ {ok / error /
# inactive / unknown} と last_check / nav_at (最後に OK だった時刻 = NAV 採取時刻) /
# error 文字列 / recent_errors を持つ。本 tool は 2026-12-14 まで `status.oanda` を
# 一度も読んでいなかった: 2026-12-12 15:26Z に OANDA REST が全 endpoint
# (account / summary / openTrades / pricing / candles) で HTTP 401
# "Insufficient authorization to perform request." を返し始め (最終 OK 15:38:29Z)、
# 以降 heartbeat が 60 秒毎に ERROR を刻み続けても、唯一の接続系検出器は
# main_loop_alive / watchdog_alive / emergency_killed だけで、LIVE 転送口が
# 物理的に死んだことを鳴らす経路が無かった (shadow 行は Massive/yfinance
# fallback で流れ続けるので trade_row も ok)。
# 詳細: knowledge-base/wiki/decisions/trade-monitor-oanda-heartbeat-blindness-2026-12-14.md
#
# 規律 (check_row_freshness と同型): SSOT の status をそのまま relay し、閾値を
# この tool で発明しない (error は 1 回でも鳴らす — 復旧は user 専権 = トークン
# 再発行で、autopilot が「何回連続なら本物」を決める立場にない)。最終 OK からの
# 経過は壁時計で併記し「壁時計」と明示する (市場オープン換算は SSOT に無い)。
# 401 型は決定論的に文字列一致で注記する — LLM 診断に推測させない。
OANDA_SSOT_TAG = "[SSOT:oanda.heartbeat]"
SSOT_TAG_PREFIX = "[SSOT:"
OANDA_AUTH_ERROR_MARKER = "Insufficient authorization"
# heartbeat が _add_log で /api/demo/logs に残す行の接頭辞 (modules/demo_trader.py
# SLTP-Checker: "💓 OANDA Heartbeat ERROR: …")。check_oanda_heartbeat が鳴った run では
# check_logs がこの行を「ログにエラー検出」として LLM 診断に raw で流し、原因推測
# (12-14 04:58Z run: practice/live トークン混在 等) が KB に commit された = 12-08 の
# 「診断を捏造して KB に commit」の再演。SSOT relay が被覆した行は check_logs から外す
# (relay が鳴らない run では従来どおり fallback として残す)。
OANDA_HEARTBEAT_LOG_MARKER = "OANDA Heartbeat"

# ── engine SSOT 4 本の読み手 (2026-12-20 rule:R3) ──
# 12-14 の棚卸し (trade-monitor-oanda-heartbeat-blindness-2026-12-14 §4) で
# /api/demo/status の top-level に「読み手の無い SSOT」が残っていた:
#   sltp_checker_active            — SLTP-Checker thread の生存 (heartbeat 60 s /
#                                    broker SL/TP 同期 / trailing はこの thread が回す)
#   status_volume_keeper           — SVK telemetry (OANDA Gold 存続条件 $500k/月 の
#                                    RT 積み上げ; enabled/running/last_error/behind_pace/month)
#   price_shock_rev_auto_demotions — in-process DEMOTE latch (fail_closed = 永続 latch
#                                    が初回 load 前に読めず全 price_shock_rev cell を block、
#                                    persist_pending = latch 書込み未完 = 再起動で消える)
#   strategy_status                — 全戦略の enabled / blacklisted / promotion
# (`oanda.storm_guard` は 10-19 から anomaly_watcher.check_storm_guard + daily_report
#  表が読んでいる = 12-14 §4 の「未読」は誤記、本 tool では重複させない。
#  status_volume_keeper は tools/nav_floor_projection.py が telemetry として読むが
#  alert 経路は無かった。)
# 規律 (check_oanda_heartbeat と同型): engine が既に判定した bool / 文字列を relay
# する。閾値・経過時間の上限はこの tool で発明しない。読めない (不在 / 壊れ / 空 /
# {"error": …}) は沈黙させず state 名を印字する。全て `[SSOT:` タグで LLM 診断から除外。
# 静的 config (strategy enabled=False、SVK enabled=False) は alert にしない —
# blacklist は runtime param 変更 (entry_type_blacklist_add) でだけ増える runtime 状態。
# 詳細: knowledge-base/wiki/decisions/trade-monitor-engine-ssot-readers-2026-12-20.md
SLTP_SSOT_TAG = "[SSOT:sltp_checker_active]"
SVK_SSOT_TAG = "[SSOT:status_volume_keeper]"
PS_REV_SSOT_TAG = "[SSOT:price_shock_rev_auto_demotions]"
STRATEGY_STATUS_SSOT_TAG = "[SSOT:strategy_status]"

# ── block_counts 異常検出 (2026-12-08 rule:R3 で再定義) ──
# 旧定義「status.block_counts の値 > 200」は恒真だった: 計数器は再起動以来の
# per-tick 累積 (app.py /api/demo/block-counts docstring: ~30s poll、最大 ~52x
# per-bar inflation、deploy でリセット) で、設計どおり毎 tick 再評価される gate
# (R2 demote registry / 同一 bar dedup / rnb の WAIT tick 計数 ...) は数時間で
# 必ず 200 を超える。通算 693 alert 中 453 本、11〜12 月は 65 本中 61 本が
# これらの設計 gate だけで鳴り、LLM 診断が毎回「原因」を捏造して KB に
# commit されていた。詳細: knowledge-base/wiki/decisions/
# trade-monitor-block-counts-vacuous-2026-12-08.md
#
# 新定義 (estimand を宣言する): 「設計 gate 以外の reason の block events が、
# ある mode の完了 tick 数の ≥ BLOCK_STUCK_RATIO 倍 (events/tick) に再起動以来
# 達している」= gate が stuck している疑い。分母は status.tick_counts[mode]。
# ⚠️ 分子は block **events** で distinct tick ではない (PR #408 Codex P2 2 巡目):
# 1 tick が primary + live_promote_emit を順に評価すると同 reason が複数回
# 加算され得るため、events/tick は「block された tick の割合」の**上限値**。
# distinct-tick 計数は engine 側 (_record_entry_block) の計装が要る = 本 tool
# の外。上限値である旨を alert 本文に明記し、読み手 (registry
# trade-monitor-block-counts-postfix-readout) で誤発火率を観測する。
BLOCK_STUCK_RATIO = 0.8
BLOCK_MIN_TICKS = 100
# 旧閾値は fallback (tick_counts 不在) でも使わない — 互換のため名前だけ残す。
BLOCK_ANOMALY_THRESHOLD = 200

# 設計どおり毎 tick 再評価される gate (= count ∝ uptime、異常ではない)。
# 根拠は decisions/trade-monitor-block-counts-vacuous-2026-12-08.md §3 の表。
# ここに載せる = 「大きくて当然」の宣言であり、gate 自体の是非 (hedge_block の
# shadow→live 抑制 = user 決裁待ち 等) はここでは扱わない。
STRUCTURAL_BLOCK_REASONS = frozenset({
    "r2_shadow_demoted_cell",   # R2 registry (modules/shadow_demote_registry.py)
    "order_bar_dedup",          # 同一 bar の重複 signal (bar 終了まで毎 tick)
    "no_signal",                # rnb lane の WAIT tick 計数 (block ではない)
    "direction_filter",         # rnb WAIT path (100% WAIT、MEMORY rnb_block_counter)
    "hedge_block",              # R2/H2 設計 (shadow 建玉も数える、user 決裁待ち)
    "score_gate",               # 方向 misalign の毎 tick 再評価
    "conf<30",                  # confidence floor の毎 tick 再評価
    "max_open",                 # 建玉上限 (建玉が閉じるまで毎 tick)
})
BLOCK_COUNTS_URL = "https://fx-ai-trader.onrender.com/api/demo/block-counts"


def fetch_json(url: str, timeout: int = 15) -> dict:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "FX-Monitor/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        return {"_fetch_error": str(e)}


def is_market_open() -> bool:
    """Forexマーケット開場中か（UTC月曜00:00〜金曜22:00）。"""
    now = datetime.now(timezone.utc)
    # 日曜（weekday=6）と土曜（weekday=5）の大半は閉場
    if now.weekday() == 6:
        return False
    if now.weekday() == 5 and now.hour >= 22:
        return False
    return True


def check_system_health(status: dict) -> list[str]:
    issues = []

    if status.get("_fetch_error"):
        issues.append(f"🚨 STATUS API取得失敗: {status['_fetch_error']}")
        return issues

    if not status.get("main_loop_alive", True):
        issues.append("🚨 **main_loop_alive = False** — メインループ停止")

    if not status.get("watchdog_alive", True):
        issues.append("🚨 **watchdog_alive = False** — ウォッチドッグ停止")

    if status.get("emergency_killed"):
        issues.append("🚨 **emergency_killed = True** — 緊急停止中")

    restarts = status.get("main_loop_restarts", 0)
    if restarts >= 3:
        issues.append(f"⚠️ main_loop_restarts = {restarts}（本日{restarts}回再起動）")

    return issues


def check_trade_activity(status: dict, trades: dict) -> list[str]:
    issues = []
    if not is_market_open():
        return []

    # 直近N時間のトレード数を確認
    cutoff = datetime.now(timezone.utc) - timedelta(hours=NO_TRADE_WARN_HOURS)
    trade_list = trades.get("trades", [])
    recent = [
        t for t in trade_list
        if t.get("entry_time", "") >= cutoff.isoformat()
    ]

    if not recent:
        # 全モードのlast_signalもWAITなら警告
        modes = status.get("modes", {})
        all_wait = all(
            m.get("last_signal", "WAIT") == "WAIT"
            for m in modes.values()
            if m.get("running")
        )
        # ⚠️ shadow 行込み (demo_trades 全体)。LIVE 無発火は check_row_freshness
        # の「LIVE 約定」行が答える — ここで live を語らない。
        if all_wait:
            issues.append(
                f"⚠️ **直近{NO_TRADE_WARN_HOURS}時間トレード行0件 (shadow込)** かつ全モードWAIT — "
                "発火条件を満たしていないか、フィルターで全遮断の可能性 "
                "(live 無発火の検出器ではない)"
            )
        else:
            issues.append(
                f"⚠️ **直近{NO_TRADE_WARN_HOURS}時間トレード行0件 (shadow込)** "
                "（一部モードはシグナルあり — 遮断フィルター確認推奨、"
                "live 無発火の検出器ではない）"
            )

    return issues


def check_row_freshness(status: dict) -> list[str]:
    """行鮮度 SSOT (status.freshness_ui) を relay する (2026-12-09 rule:R3).

    level ∈ ALERT_FRESHNESS_LEVELS (stale / unknown) の family だけ issue にする。
    ok は何もしない、idle (行なし = 初期状態) は SSOT が「異常ではない」と判定
    済みなので鳴らさない。freshness_ui 自体が無い / 空 / error は **沈黙させない**
    (閾値はこの tool で発明しない = 版ずれ or classify_freshness 失敗を疑え)。
    返す文字列には FRESHNESS_SSOT_TAG を含め、split_llm_issues で LLM 診断から
    除外できるようにする。
    """
    if status.get("_fetch_error"):
        return []
    ui = status.get("freshness_ui")
    families = ui.get("families") if isinstance(ui, dict) else None
    if not families:
        err = ui.get("error") if isinstance(ui, dict) else None
        state = "不在" if ui is None else ("壊れている" if not isinstance(ui, dict) else "空")
        return [
            f"⚠️ **鮮度 SSOT が読めない** {FRESHNESS_SSOT_TAG} — "
            f"status.freshness_ui が{state}"
            + (f" (error: {str(err)[:120]})" if err else "")
            + " — 閾値をこの tool で発明しない (版ずれ / classify_freshness 失敗を疑う)"
        ]
    issues: list[str] = []
    for fam in families:
        if not isinstance(fam, dict):
            continue
        level = fam.get("level")
        if level not in ALERT_FRESHNESS_LEVELS:
            continue
        label = fam.get("label") or fam.get("key") or "?"
        if level == "stale":
            hours = fam.get("market_open_hours")
            if isinstance(hours, (int, float)):
                age = f"市場オープン換算 {hours:.1f}h"
            else:
                age = f"経過 {fam.get('age_text', '—')}"
            detail = fam.get("detail")
            if detail and detail in age:
                detail = None  # market_open 系列の detail は age と同文 → 重複させない
            issues.append(
                f"🔴 **{label} stale** {FRESHNESS_SSOT_TAG} — "
                f"最終 {fam.get('last_at', '—')}、{age} > 閾値 {fam.get('threshold_text', '—')}"
                + (f" ({detail})" if detail else "")
            )
        else:
            issues.append(
                f"⚠️ **{label} 鮮度 unknown** {FRESHNESS_SSOT_TAG} — "
                f"{fam.get('detail') or '値なし'}"
            )
    return issues


def _hours_since(iso: str | None, now: datetime) -> float | None:
    """ISO8601 (tz 付き/なし) → 現在までの壁時計時間 [h]。解釈できなければ None."""
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return round((now - t).total_seconds() / 3600.0, 1)


def check_oanda_heartbeat(status: dict, now: datetime | None = None) -> list[str]:
    """OANDA heartbeat SSOT (status.oanda.heartbeat) を relay する (2026-12-14 rule:R3).

    status ∈ {ok} は何もしない。error / inactive / unknown は鳴らす。
    status.oanda / heartbeat 自体が無い・壊れている場合も **沈黙させない**
    (閾値はこの tool で発明しない = 版ずれ or bridge 未初期化を疑え)。
    返す文字列には OANDA_SSOT_TAG を含め、split_llm_issues で LLM 診断から除外する。
    401 ("Insufficient authorization") は文字列一致で「トークン/entitlement 失効 =
    user 専権」と決定論的に注記する。
    """
    if status.get("_fetch_error"):
        return []
    now = now or datetime.now(timezone.utc)
    oanda = status.get("oanda")
    if not isinstance(oanda, dict) or not oanda:
        state = "不在" if oanda is None else ("壊れている" if not isinstance(oanda, dict) else "空")
        return [
            f"⚠️ **OANDA SSOT が読めない** {OANDA_SSOT_TAG} — status.oanda が{state}"
            " — 閾値をこの tool で発明しない (版ずれ / bridge 未初期化を疑う)"
        ]
    hb = oanda.get("heartbeat")
    if not isinstance(hb, dict) or not hb:
        state = "不在" if hb is None else ("壊れている" if not isinstance(hb, dict) else "空")
        return [
            f"⚠️ **OANDA heartbeat SSOT が読めない** {OANDA_SSOT_TAG} — "
            f"status.oanda.heartbeat が{state}"
        ]
    st = str(hb.get("status") or "unknown")
    if st == "ok":
        return []
    if st == "inactive":
        return [
            f"⚠️ **OANDA bridge INACTIVE** {OANDA_SSOT_TAG} — "
            f"enabled={oanda.get('enabled')} configured={oanda.get('configured')} "
            f"({str(hb.get('error') or '—')[:120]}) — LIVE 転送なし"
        ]
    last_ok = hb.get("nav_at")
    age_h = _hours_since(last_ok, now)
    age_txt = f"最終 OK {last_ok or '—'}" + (
        f" (壁時計 {age_h:.1f}h 前)" if age_h is not None else ""
    )
    if st == "error":
        err = str(hb.get("error") or "unknown")[:160]
        n_recent = len(oanda.get("recent_errors") or [])
        hint = ""
        if OANDA_AUTH_ERROR_MARKER in err:
            hint = (
                " — HTTP 401 型 = トークン/entitlement 失効 (OANDA FAQ 1730: API 停止 → "
                "トークン再発行は user 専権、autopilot は復旧不可。全 endpoint が 401 なら "
                "LIVE 送信・SL/TP 同期・SVK・価格 fallback 以外が物理停止)"
            )
        return [
            f"🔴 **OANDA heartbeat ERROR** {OANDA_SSOT_TAG} — {age_txt}、"
            f"last_check {hb.get('last_check') or '—'}、error: {err}、"
            f"recent_errors {n_recent} 件{hint}"
        ]
    return [
        f"⚠️ **OANDA heartbeat unknown** {OANDA_SSOT_TAG} — 初回 check 前 "
        f"(再起動直後なら次 run で ok に戻る)、last_check {hb.get('last_check') or '—'}、{age_txt}"
    ]


def _ssot_state(value, expect: type) -> str | None:
    """None なら読めた。読めないなら state 名 (不在 / 壊れている / 空)。"""
    if value is None:
        return "不在"
    if not isinstance(value, expect):
        return "壊れている"
    if expect in (dict, list) and not value:
        return "空"
    return None


def check_engine_ssots(status: dict, now: datetime | None = None) -> list[str]:
    """engine SSOT 4 本 (sltp_checker_active / status_volume_keeper /
    price_shock_rev_auto_demotions / strategy_status) を relay する (2026-12-20 rule:R3).

    engine 側が既に判定した bool / 文字列だけを読む。閾値を発明しない。
    読めない SSOT は沈黙させず state 名を印字する。返す文字列は全て `[SSOT:` タグ付き
    (split_llm_issues で LLM 診断から除外)。
    """
    if status.get("_fetch_error"):
        return []
    now = now or datetime.now(timezone.utc)
    issues: list[str] = []

    # (1) SLTP-Checker thread — heartbeat / broker SL-TP 同期 / trailing の担い手
    sltp = status.get("sltp_checker_active")
    if sltp is None or not isinstance(sltp, bool):
        issues.append(
            f"⚠️ **SLTP checker SSOT が読めない** {SLTP_SSOT_TAG} — "
            f"status.sltp_checker_active が{'不在' if sltp is None else '壊れている'}"
        )
    elif not sltp:
        issues.append(
            f"🔴 **SLTP-Checker thread 停止** {SLTP_SSOT_TAG} — sltp_checker_active=false: "
            "OANDA heartbeat (60 s) / broker SL-TP 同期 / trailing がこの thread で回る = "
            "open live があれば SL 更新が止まる (engine 再起動 = Render deploy で復帰、"
            "復帰しなければ /healthz の self-healing を疑う)"
        )

    # (2) status_volume_keeper (SVK) — OANDA Gold 存続条件の RT 積み上げ
    svk = status.get("status_volume_keeper")
    st = _ssot_state(svk, dict)
    if st is not None:
        issues.append(
            f"⚠️ **SVK SSOT が読めない** {SVK_SSOT_TAG} — status.status_volume_keeper が{st}"
        )
    elif svk.get("error"):
        issues.append(
            f"⚠️ **SVK telemetry error** {SVK_SSOT_TAG} — get_worker_status 失敗: "
            f"{str(svk.get('error'))[:160]}"
        )
    else:
        month = svk.get("month")
        rt = svk.get("rt_count")
        vol = svk.get("volume_usd")
        tgt = svk.get("target_usd")
        ctx = (f"month={month} rt_count={rt} volume_usd={vol} target_usd={tgt} "
               f"last_rt_at={svk.get('last_rt_at') or '—'} "
               f"last_skip={svk.get('last_skip_reason') or '—'}@{svk.get('last_skip_at') or '—'} "
               f"open_trade_ids={svk.get('open_trade_ids') or []}")
        if svk.get("enabled") and not svk.get("running"):
            issues.append(
                f"🔴 **SVK thread 停止** {SVK_SSOT_TAG} — enabled=true running=false "
                f"({ctx}) — RT が積み上がらない = 月次 $500k 条件 (OANDA Gold) に直結"
            )
        if svk.get("last_error"):
            issues.append(
                f"⚠️ **SVK last_error** {SVK_SSOT_TAG} — {str(svk.get('last_error'))[:160]} "
                f"({ctx}) — open_failed/no_fill/close_failed は broker 応答の relay "
                "(OANDA 401 中は open_failed が恒常化する = 送信口の死亡と同根)"
            )
        if svk.get("behind_pace"):
            issues.append(
                f"⚠️ **SVK behind_pace** {SVK_SSOT_TAG} — engine 判定 (volume < 期待 ×0.6、"
                f"day ≥ 10) ({ctx})"
            )
        cur_month = now.strftime("%Y-%m")
        if month and month != cur_month:
            issues.append(
                f"⚠️ **SVK month 未繰越** {SVK_SSOT_TAG} — state.month={month} ≠ 今 {cur_month} "
                f"(cycle が月初から回っていない疑い; {ctx})"
            )

    # (3) price_shock_rev in-process DEMOTE latch
    ps = status.get("price_shock_rev_auto_demotions")
    st = _ssot_state(ps, dict)
    if st is not None:
        issues.append(
            f"⚠️ **price_shock_rev latch SSOT が読めない** {PS_REV_SSOT_TAG} — "
            f"status.price_shock_rev_auto_demotions が{st}"
        )
    else:
        err = str(ps.get("last_error") or "")[:160]
        eff = ps.get("effective") or []
        ctx = (f"effective={eff} in_process={ps.get('in_process') or []} "
               f"persisted={ps.get('persisted')} latch_loaded={ps.get('latch_loaded')} "
               f"refreshed_at={ps.get('refreshed_at') or '—'}")
        if ps.get("fail_closed"):
            issues.append(
                f"🔴 **price_shock_rev latch fail-closed** {PS_REV_SSOT_TAG} — 永続 latch が"
                f"初回 load 前に読めず全 price_shock_rev cell を block 中 (last_error: {err or '—'}; "
                f"{ctx}) — DB locked / kv 不読 / schema drift を疑う (engine 側 R3)"
            )
        elif err:
            issues.append(
                f"⚠️ **price_shock_rev latch last_error** {PS_REV_SSOT_TAG} — {err} "
                f"(latch は最終既知値で継続; {ctx})"
            )
        if ps.get("persist_pending"):
            issues.append(
                f"⚠️ **price_shock_rev latch 永続化未完** {PS_REV_SSOT_TAG} — persist_pending=true: "
                f"in-memory DEMOTE は効いているが state file 書込みが失敗中 = 再起動で消える "
                f"({ctx})"
            )

    # (4) strategy_status — runtime blacklist (entry_type_blacklist_add) の relay
    ss = status.get("strategy_status")
    st = _ssot_state(ss, list)
    if st is not None:
        issues.append(
            f"⚠️ **strategy_status SSOT が読めない** {STRATEGY_STATUS_SSOT_TAG} — "
            f"status.strategy_status が{st} (空 = DT/scalp 両 engine の構築失敗 = "
            "[StrategyStatus] error を Render log で確認)"
        )
    else:
        rows = [r for r in ss if isinstance(r, dict)]
        if len(rows) != len(ss):
            issues.append(
                f"⚠️ **strategy_status に壊れた行** {STRATEGY_STATUS_SSOT_TAG} — "
                f"{len(ss) - len(rows)} / {len(ss)} 行が dict でない"
            )
        black = sorted(str(r.get("name")) for r in rows if r.get("blacklisted"))
        if black:
            issues.append(
                f"⚠️ **entry_type blacklist 有効** {STRATEGY_STATUS_SSOT_TAG} — "
                f"{len(black)} 件: {', '.join(black[:12])}"
                f"{' …' if len(black) > 12 else ''} (runtime param entry_type_blacklist、"
                "SMC_PROTECTED は対象外; 誰が・いつ入れたかは Render log / params 履歴で確認)"
            )
    return issues


def split_llm_issues(issues: list[str]) -> list[str]:
    """LLM 診断に渡す issue だけ残す — SSOT relay (決定論的に理由が印字済み) は除く.

    対象タグ = `[SSOT:` 接頭辞を持つ全て (freshness_ui / oanda.heartbeat / 今後の追加)。
    """
    return [i for i in issues if SSOT_TAG_PREFIX not in i]


# ── 戦略パフォーマンス通知の UTC 日 1 回上限 (2026-12-09 rule:R3) ──
# v8.9 の perf 通知は「異常なし run だけ」送る設計だが、12-08 の検出器修理で
# 異常なし run が常態になり、同じ 16 行 (11-16 以降 1 行も変わっていない) が
# run 毎 (平日 2〜3 run/日) に Discord へ流れるようになった。送った内容は
# raw/trade-logs/<date>-perf.md に残し (workflow が commit する)、同 UTC 日に
# ファイルがあれば送らない。内容そのものの estimand は本修理の外。
#
# ── perf 通知の母集団 (2026-12-11 rule:R3) ──
# 「静的 16 行」の正体: /api/demo/factors の default date_from は Fidelity Cutoff
# (2026-04-08) で、8 ヶ月の全期間累積を毎 run 読んでいた (lesson-all-time-vs-
# post-cutoff-confusion の再演。/api/demo/stats は 2026-04-22 に同 lesson で
# default を max(cutoff, now−30d) にしている)。累積セルは 1 日では動かないので
# 通知も動かない = 検出器として情報量ゼロ。加えて (i) Pattern 5 は
# include_shadow=1 (live+shadow の pool) を「Shadow復帰候補」と読み、12-11 実測
# では LIVE セル carry_dip×USD_JPY (clean live N=36) が「PROMOTE検討」として
# 鳴っていた — 設計 (analyses/auto-improvement-pipeline.md: is_shadow=1 のみ、
# 実装先 alpha_scan.py) から逸脱した分類バグ。shadow セルの verdict は
# r2-alert-scheduled.yml (R2 demote gate) が担い、昇格は Rule 1 手続きなので
# 本 tool から Pattern 5 を外す。(ii) Pattern 1/4 (MFE) は
# /api/demo/trades?limit=100 = 単一エンジン化 (10-04) 以降 shadow 58 行/日の
# 直近 ~2 日分で、is_shadow=0 ∧ LOSS は構造的にほぼ 0 行 = 死んだ検出器。
# (iii) except: pass で取得失敗が「通知 0 件」に折り畳まれていた (12-06 同族)。
#
# 修理: 母集団 = roadmap v2.3 KPI と同じ 30d rolling (date_from を全 fetch に
# 渡す、window は PERF_WINDOW_DAYS で宣言)、Pattern 1/4 は date_from 付き
# closed 行から is_shadow=0 ∧ oanda_trade_id 非空 で数える、Pattern 5 削除、
# 取得失敗は stdout に印字して空を返す。閾値 (EV / Kelly / N / 率) は不変。
# ⚠️ 限界: factors endpoint は dedup_violation を除外しない (KPI 定義との差、
# 要 app.py = 本修理の外)。12-11 実測: 30d clean live = carry_dip×USD_JPY 3 行
# のみ → 修理後の通知は 0 件 (= 窓内に報告する実績が無い、が正しい答え)。
PERF_WINDOW_DAYS = 30
PERF_TRADES_LIMIT = 5000  # 30d の shadow 込み closed 行 (~58/日 × 30 ≈ 1,750) を切らない


def perf_window_from(now: datetime | None = None) -> str:
    """perf 通知の母集団の開始日 (YYYY-MM-DD、UTC、now − PERF_WINDOW_DAYS)."""
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=PERF_WINDOW_DAYS)).strftime("%Y-%m-%d")


def perf_notes_path(kb_dir: Path | None = None, now: datetime | None = None) -> Path:
    kb_dir = kb_dir or (ROOT / "knowledge-base" / "raw" / "trade-logs")
    now = now or datetime.now(timezone.utc)
    return kb_dir / f"{now.strftime('%Y-%m-%d')}-perf.md"


def perf_notes_sent_today(kb_dir: Path | None = None, now: datetime | None = None) -> bool:
    return perf_notes_path(kb_dir, now).exists()


def record_perf_notes(notes: list[str], kb_dir: Path | None = None,
                      now: datetime | None = None) -> Path:
    now = now or datetime.now(timezone.utc)
    path = perf_notes_path(kb_dir, now)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f"- {n}" for n in notes)
    path.write_text(
        f"# Trade Monitor 戦略パフォーマンス通知: {now.strftime('%Y-%m-%d')}\n\n"
        f"送信 {now.strftime('%H:%M UTC')} (UTC 日 1 回上限、{len(notes)} 件)\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def _perf_fetch(url: str) -> dict:
    """perf 用 fetch — fetch_json は例外を {"_fetch_error": …} に畳むので、
    ここで取り出して raise する (PR #414 Codex P2: 畳んだままだと失敗が
    「空の窓」に見える)。"""
    d = fetch_json(url)
    if not isinstance(d, dict):
        raise RuntimeError(f"non-dict payload from {url}")
    if d.get("_fetch_error"):
        raise RuntimeError(f"{d['_fetch_error']} ({url})")
    return d


def check_strategy_performance(now: datetime | None = None) -> list[str]:
    """v8.9: 自動改善パイプライン — 人間の指摘なしで問題を検知。
    auto-improvement-pipeline.md の設計に基づく実装。

    Pattern 1: TPが遠すぎて利確できない (MFE到達率)
    Pattern 2: 特定時間帯で全敗
    Pattern 3: Quick Harvest適用済みなのにWR<30%
    Pattern 4: MFE=0即死 (エントリー方向の問題)
    + 好調/毒性の基本検知

    2026-12-11 (rule:R3): 母集団 = 直近 PERF_WINDOW_DAYS 日 (date_from) の
    LIVE 行。Pattern 5 (Shadow復帰候補) は pool を shadow と誤読していたため
    削除 (設計上の実装先は alpha_scan.py、verdict は R2 alert 系列)。
    取得失敗は黙らず stdout に印字する。
    """
    notifications = []
    date_from = perf_window_from(now)
    try:
        # ── 基本: 戦略×ペア別EV追跡 (LIVE のみ、30d rolling) ──
        d = _perf_fetch(f"{FACTORS_URL}?factors=strategy,instrument&min_n=5"
                       f"&date_from={date_from}")
        cells = d.get("cells", [])
        print(f"perf: window_from={date_from} live_n={d.get('total_n', '?')} "
              f"cells(min_n=5)={len(cells)}")
        for c in cells:
            strat, inst = c.get("strategy", "?"), c.get("instrument", "?")
            n, wr, ev, kelly, pnl = (c.get("n", 0), c.get("wr", 0),
                                      c.get("ev", 0), c.get("kelly", 0), c.get("pnl", 0))
            if n >= 10 and ev > 1.0 and kelly > 20:
                notifications.append(
                    f"🟢 **{strat}×{inst} 好調** — N={n} WR={wr:.1f}% "
                    f"EV={ev:+.2f} Kelly={kelly:+.1f}% PnL={pnl:+.1f}pip"
                )
            if n >= 15 and ev < -1.5:
                notifications.append(
                    f"🔴 **{strat}×{inst} 毒性** — N={n} WR={wr:.1f}% "
                    f"EV={ev:+.2f} PnL={pnl:+.1f}pip → ブロック検討"
                )
            # Pattern 3: QH適用済み(非exempt)なのにWR<30% → 方向が根本的に間違い
            if n >= 10 and wr < 30:
                notifications.append(
                    f"⚠️ **{strat}×{inst} WR壊滅** — N={n} WR={wr:.1f}% "
                    f"→ SL/TP/方向の根本見直し or FORCE_DEMOTED検討"
                )

        # ── Pattern 2: 時間帯×戦略で全敗検知 (LIVE のみ、30d rolling) ──
        d2 = _perf_fetch(f"{FACTORS_URL}?factors=strategy,hour&min_n=5"
                        f"&date_from={date_from}")
        for c in d2.get("cells", []):
            strat, hour = c.get("strategy", "?"), c.get("hour", "?")
            n, ev, pnl = c.get("n", 0), c.get("ev", 0), c.get("pnl", 0)
            if n >= 5 and ev > 1.5:
                notifications.append(
                    f"⏰ **{strat} H{hour} 好調** — N={n} EV={ev:+.2f} PnL={pnl:+.1f}pip"
                )
            if n >= 5 and ev < -2.0:
                notifications.append(
                    f"🕐 **{strat} H{hour} 時間帯毒性** — N={n} EV={ev:+.2f} "
                    f"PnL={pnl:+.1f}pip → 時間帯ブロック検討"
                )

        # ── Pattern 1 & 4: MFE分析 (30d の closed 行、LIVE = is_shadow=0 ∧ oanda_trade_id 非空) ──
        trades_d = _perf_fetch(f"{TRADES_URL.split('?')[0]}?status=closed"
                              f"&date_from={date_from}&limit={PERF_TRADES_LIMIT}")
        trade_list = trades_d.get("trades", [])
        from collections import defaultdict
        strat_mfe = defaultdict(lambda: {"total_loss": 0, "mfe_zero": 0,
                                          "tp_miss": 0, "has_mfe": 0})
        for t in trade_list:
            if t.get("is_shadow", 0) or not (t.get("oanda_trade_id") or ""):
                continue
            if t.get("outcome") != "LOSS":
                continue
            et = t.get("entry_type", "?")
            mfe = t.get("mafe_favorable_pips", 0) or 0
            strat_mfe[et]["total_loss"] += 1
            if mfe == 0 or mfe < 0.5:
                strat_mfe[et]["mfe_zero"] += 1
            if mfe > 2.0:
                # Pattern 1: 利益方向に動いたのに負けた = TP遠すぎ or SL狭すぎ
                strat_mfe[et]["tp_miss"] += 1
            if mfe > 0:
                strat_mfe[et]["has_mfe"] += 1

        for et, m in strat_mfe.items():
            total = m["total_loss"]
            if total < 5:
                continue
            # Pattern 4: MFE=0即死率
            mfe0_rate = m["mfe_zero"] / total * 100
            if mfe0_rate >= 80:
                notifications.append(
                    f"💀 **{et} 即死率{mfe0_rate:.0f}%** — {m['mfe_zero']}/{total}件が"
                    f"MFE=0 → エントリー方向/タイミングの根本問題"
                )
            # Pattern 1: TP未達反転率
            if m["has_mfe"] >= 3:
                tp_miss_rate = m["tp_miss"] / total * 100
                if tp_miss_rate >= 50:
                    notifications.append(
                        f"📏 **{et} TP未達反転{tp_miss_rate:.0f}%** — {m['tp_miss']}/{total}件が"
                        f"MFE>2pipなのにLOSS → TP縮小 or QH強化を検討"
                    )

    except Exception as e:  # 取得失敗を「通知 0 件」に畳まない (2026-12-06 同族)
        print(f"⚠️ perf: 取得失敗 ({type(e).__name__}: {e}) — 通知は評価していない")
        return []
    return notifications


def check_open_positions(status: dict) -> list[str]:
    """v8.9: オープンポジションの含み益/含み損を監視 — **LIVE 建玉のみ**。

    2026-12-10 (rule:R3、[[trade-monitor-live-fill-blindness-2026-12-09]] §5 同族):
    旧実装は `status.open_trades` の shadow 行 (is_shadow=1 = OANDA 未送信、
    実口座の損益ゼロ) を含めて `unrealized_pips` を合計し、shadow の含み益で
    昇格を促す文言 (旧: PAIR_PROMOTED 追加を検討) を出していた。含み益/損の estimand は
    実口座に存在する建玉 (is_shadow=0) の合計だけ。shadow は件数のみ併記し
    判断材料にしない (昇格は Rule 1 の pre-reg 手続きで、monitor の仕事ではない)。
    open live 0 の窓では shadow が何本あっても沈黙する。
    """
    notifications = []
    open_trades = status.get("open_trades", []) or []
    live_trades = [t for t in open_trades if not t.get("is_shadow", 0)]
    shadow_count = len(open_trades) - len(live_trades)
    if not live_trades:
        return []

    total_unreal = sum(t.get("unrealized_pips", 0) or 0 for t in live_trades)

    # 大幅含み益通知 (LIVE 合計 +20pip 以上)
    if total_unreal > 20:
        top = sorted(live_trades, key=lambda x: -(x.get("unrealized_pips", 0) or 0))[:3]
        detail = " | ".join(
            f"{t.get('entry_type','?')}×{t.get('instrument','?')} {t.get('unrealized_pips',0):+.1f}pip"
            for t in top
        )
        notifications.append(
            f"💰 **LIVE 含み益+{total_unreal:.1f}pip** ({len(live_trades)} LIVE 建玉, "
            f"shadow {shadow_count} 本は集計外) | Top: {detail}"
        )

    # 大幅含み損通知 (LIVE 合計 -30pip 以下)
    if total_unreal < -30:
        notifications.append(
            f"🔴 **LIVE 含み損{total_unreal:.1f}pip** ({len(live_trades)} LIVE 建玉, "
            f"shadow {shadow_count} 本は集計外) → ポジション確認推奨"
        )

    return notifications


def _block_key_parts(key: str) -> tuple[str, str]:
    """`mode:reason(detail)` → (mode, reason)。reason は '(' / 2 つ目の ':' の前まで。

    例: `scalp:spread_gate(4.2>3.0)` → ("scalp", "spread_gate")
        `daytrade_eurjpy:unknown_type:ihs_neckbreak` → ("daytrade_eurjpy", "unknown_type")
        `rnb_usdjpy:no_signal` → ("rnb_usdjpy", "no_signal")
    """
    if ":" not in key:
        return "", key.split("(", 1)[0]
    mode, rest = key.split(":", 1)
    reason = rest.split(":", 1)[0].split("(", 1)[0]
    return mode, reason


def analyze_block_counts(status: dict, block_payload: dict | None = None) -> dict:
    """block_counts の stuck-gate 検出 (2026-12-08 rule:R3 再定義)。

    返り値:
      issues     — Discord/LLM に回す異常 (list[str])
      structural — 設計 gate で閾値級の key (報告のみ、鳴らさない) {key: count}
      source     — "block-counts" (全 key) / "status" (top-30 切り詰め) / "none"
      notes      — 読み手が折り畳んだ事実 (tick_counts 不在 等) list[str]

    旧実装 (絶対値 > 200) は per-tick 累積計数器に対して恒真だった。
    新実装は「設計 gate 以外の reason の block events が mode の tick 数の
    ≥ BLOCK_STUCK_RATIO 倍 (events/tick、distinct tick 割合の上限値)」だけを異常とし、設計 gate は structural に分けて本文に件数を残す
    (黙って捨てない)。分母 tick_counts が無ければ判定せず notes に書く。
    """
    issues: list[str] = []
    structural: dict[str, int] = {}
    notes: list[str] = []

    counts: dict = {}
    source = "none"
    if isinstance(block_payload, dict) and not block_payload.get("_fetch_error"):
        raw = block_payload.get("counts")
        if isinstance(raw, dict):
            counts = raw
            source = "block-counts"
    if source == "none":
        raw = status.get("block_counts") if isinstance(status, dict) else None
        if isinstance(raw, dict) and raw:
            counts = raw
            source = "status"
            notes.append(
                "block-counts endpoint 不読込 → status.block_counts (top-30 切り詰め) で代替"
            )
    if not counts:
        return {"issues": issues, "structural": structural, "source": source,
                "notes": notes}

    tick_counts = status.get("tick_counts") if isinstance(status, dict) else None
    if not isinstance(tick_counts, dict) or not tick_counts:
        tick_counts = {}
        notes.append("tick_counts 不在 → stuck 比率を計算せず (判定スキップ)")

    # (mode, reason) で集約してから比率を取る (PR #408 Codex P2): 計数器は
    # `unknown_type:<entry_type>` / `blocked_type:<entry_type>` / `spread_gate(4.2>3.0)`
    # のように suffix 付きで key を分けるため、key 単位の比率では同一 reason の
    # block が薄まって閾値を下回る (500+500 / 1000 ticks が 50%+50% に見える)。
    grouped: dict[tuple[str, str], dict] = {}
    for key, value in counts.items():
        if not isinstance(value, (int, float)):
            continue
        mode, reason = _block_key_parts(str(key))
        if reason in STRUCTURAL_BLOCK_REASONS:
            if value > BLOCK_ANOMALY_THRESHOLD:
                structural[str(key)] = int(value)
            continue
        g = grouped.setdefault((mode, reason), {"count": 0, "keys": []})
        g["count"] += int(value)
        g["keys"].append((str(key), int(value)))
    for (mode, reason), g in grouped.items():
        ticks = tick_counts.get(mode)
        if not isinstance(ticks, (int, float)) or ticks < BLOCK_MIN_TICKS:
            continue
        ratio = float(g["count"]) / float(ticks)
        if ratio >= BLOCK_STUCK_RATIO:
            keys = ", ".join(
                f"`{k}`={v}" for k, v in sorted(g["keys"], key=lambda kv: -kv[1])[:5]
            )
            issues.append(
                f"⚠️ **block_counts: gate stuck 疑い** — {mode}:{reason} = {g['count']} "
                f"block events / {int(ticks)} ticks = {ratio:.2f} events/tick "
                f"(再起動以来、key {len(g['keys'])}: {keys}; 設計 gate 以外の reason。"
                f"⚠️ events/tick は block された tick 割合の上限値 — 1 tick で複数 signal を"
                f"評価すると同 reason が複数回加算される)"
            )
    issues.sort()
    return {"issues": issues, "structural": structural, "source": source,
            "notes": notes}


def format_block_summary(result: dict) -> str:
    """analyze_block_counts の結果 1 行 (stdout 用、黙って折り畳まない)。"""
    structural = result.get("structural") or {}
    top = sorted(structural.items(), key=lambda kv: -kv[1])[:5]
    detail = ", ".join(f"{k}={v}" for k, v in top) if top else "-"
    notes = "; ".join(result.get("notes") or [])
    return (
        f"block_counts: source={result.get('source')} "
        f"stuck={len(result.get('issues') or [])} "
        f"structural(>{BLOCK_ANOMALY_THRESHOLD}, not alerted)={len(structural)} [{detail}]"
        + (f" notes: {notes}" if notes else "")
    )


def check_block_counts(status: dict, block_payload: dict | None = None) -> list[str]:
    result = analyze_block_counts(status, block_payload)
    print(format_block_summary(result))
    return list(result["issues"])


def check_logs(logs: dict, ssot_covered_markers: tuple[str, ...] = ()) -> list[str]:
    """/api/demo/logs の ERROR / Exception / Traceback 行を数える (LLM 診断に渡る).

    ssot_covered_markers: 同 run で SSOT relay (check_oanda_heartbeat 等) が既に
    決定論的に鳴らした事象のログ行マーカー。該当行はここで二重に数えない —
    数えると raw 行が LLM 診断に流れ、SSOT が本文に印字済みの原因を LLM が
    推測し直して KB に commit する (2026-12-14 rule:R3)。relay が鳴らない run では
    空 tuple で呼び、従来どおり fallback として全行を数える。
    """
    issues = []
    if logs.get("_fetch_error"):
        return []

    log_lines = logs.get("logs", [])
    errors = [l for l in log_lines if "ERROR" in l or "Exception" in l or "Traceback" in l]
    if ssot_covered_markers:
        errors = [l for l in errors if not any(m in l for m in ssot_covered_markers)]
    if errors:
        sample = errors[:3]
        issues.append(
            f"🚨 **ログにエラー検出** ({len(errors)}件)\n```\n"
            + "\n".join(sample[:200] for sample in sample)
            + "\n```"
        )
    return issues


def diagnose_with_llm(issues: list[str], status: dict, logs: dict) -> str:
    """問題がある場合にLLMで原因と対処を診断する。"""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return ""

    issue_text = "\n".join(f"- {i}" for i in issues)
    log_sample = json.dumps(logs.get("logs", [])[-50:], ensure_ascii=False)[:3000]
    status_sample = json.dumps(status, ensure_ascii=False, indent=2)[:2000]

    payload = json.dumps({
        "model": "claude-sonnet-4-6",
        "max_tokens": 800,
        "system": (
            "あなたはFX自動トレードシステムのシニア運用エンジニアです。"
            "検出された問題の原因を簡潔に特定し、対処方針を箇条書きで述べてください。"
            "コードは書かない。推測と確認事項を分けて述べること。"
        ),
        "messages": [{
            "role": "user",
            "content": (
                f"以下の問題が検出されました:\n{issue_text}\n\n"
                f"### ステータス\n{status_sample}\n\n"
                f"### ログ（直近）\n{log_sample}\n\n"
                "原因と対処方針を教えてください。"
            ),
        }],
    }).encode()

    try:
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=payload,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read().decode())
        return resp["content"][0]["text"]
    except Exception as e:
        return f"（診断API失敗: {e}）"


def send_discord(webhook_url: str, message: str) -> bool:
    """Discord webhook へ送る。全 chunk が届いたときだけ True (PR #410 Codex P2:
    perf 通知の UTC 日 1 回マーカーは配送成功時にだけ記録する — 失敗を
    「送った」と記録すると同日の残り run が全て skip になる)。"""
    ok = True
    chunks: list[str] = []
    buf = ""
    for line in message.splitlines(keepends=True):
        if len(buf) + len(line) > 1900:
            chunks.append(buf)
            buf = line
        else:
            buf += line
    if buf:
        chunks.append(buf)

    for chunk in chunks:
        payload = json.dumps({"content": chunk}).encode()
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "FX-AI-Trader/1.0",
            },
        )
        try:
            urllib.request.urlopen(req, timeout=10)
        except Exception as e:
            ok = False
            print(f"  ⚠️  Discord送信失敗: {e}", file=sys.stderr)
    return ok


def save_to_kb(issues: list[str], diagnosis: str) -> None:
    """アラート結果をKBに保存（障害履歴の蓄積）。"""
    kb_dir = ROOT / "knowledge-base" / "raw" / "trade-logs"
    kb_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M UTC")
    path = kb_dir / f"{date_str}-monitor.md"

    issue_block = "\n".join(f"- {i}" for i in issues)
    entry = (
        f"\n## Alert: {time_str}\n\n"
        f"### 検出された問題\n{issue_block}\n"
    )
    if diagnosis:
        entry += f"\n### 診断\n{diagnosis}\n"

    try:
        with open(path, "a", encoding="utf-8") as f:
            if f.tell() == 0:
                f.write(f"# Trade Monitor Alerts: {date_str}\n")
            f.write(entry)
        print(f"📝 KB保存: {path.relative_to(ROOT)}")
    except Exception as e:
        print(f"  ⚠️  KB保存失敗: {e}", file=sys.stderr)


def main() -> int:
    status = fetch_json(STATUS_URL)
    logs   = fetch_json(LOGS_URL)
    trades = fetch_json(TRADES_URL)
    # 2026-12-08 (rule:R3): block_counts は status の top-30 切り詰めでなく
    # 全 key を返す endpoint から読む (切り詰めは設計 gate で埋まり、下位の
    # stuck gate を隠す)。不読込時は analyze_block_counts が status に fallback。
    block_payload = fetch_json(BLOCK_COUNTS_URL)

    issues: list[str] = []
    issues += check_system_health(status)
    oanda_issues = check_oanda_heartbeat(status)  # 2026-12-14: OANDA heartbeat SSOT relay (401/ERROR/INACTIVE を鳴らす)
    issues += oanda_issues
    issues += check_engine_ssots(status)  # 2026-12-20: engine SSOT 4 本 (sltp / SVK / ps_rev latch / strategy_status) relay
    issues += check_row_freshness(status)  # 2026-12-09: 鮮度 SSOT relay (LIVE 約定 stale を含む)
    issues += check_trade_activity(status, trades)
    issues += check_open_positions(status)  # v8.9: 含み益/損監視
    issues += check_block_counts(status, block_payload)
    # SSOT relay が鳴った事象のログ行は check_logs で二重に数えない (LLM 診断への raw 流出防止)
    issues += check_logs(logs, ssot_covered_markers=(
        (OANDA_HEARTBEAT_LOG_MARKER,) if oanda_issues else ()))

    # v8.9: 戦略パフォーマンス通知（問題がなくても好調戦略は通知）
    perf_notes = check_strategy_performance()
    if perf_notes and not issues:
        # 異常なしだが戦略通知あり → Discord送信（軽量、UTC 日 1 回上限）
        webhook = os.environ.get("DISCORD_WEBHOOK_URL")
        if perf_notes_sent_today():
            print(f"📊 {len(perf_notes)}件の戦略通知 — 本日送信済み (UTC 日 1 回上限) → skip")
        elif webhook:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            perf_msg = (
                f"📊 **戦略パフォーマンス [{now}]**\n\n"
                + "\n".join(perf_notes[:10])
            )
            if send_discord(webhook, perf_msg):
                rec = record_perf_notes(perf_notes)
                try:
                    rec_txt = str(rec.relative_to(ROOT))
                except ValueError:
                    rec_txt = str(rec)
                print(f"📊 {len(perf_notes)}件の戦略通知 → Discord送信済み (記録: {rec_txt})")
            else:
                # 配送失敗はマーカーを書かない → 同日の次 run が再送する
                print(f"📊 {len(perf_notes)}件の戦略通知 → Discord送信失敗 (マーカー未記録、次 run が再送)")
        else:
            for p in perf_notes:
                print(p)

    if not issues:
        print("✅ 異常なし")
        return 0

    # 問題あり → 診断 + KB保存 + Discord送信
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    # SSOT relay の issue は理由が本文に印字済み → LLM に渡さない (捏造防止)
    llm_issues = split_llm_issues(issues)
    diagnosis = diagnose_with_llm(llm_issues, status, logs) if llm_issues else ""

    # KB保存
    save_to_kb(issues, diagnosis)

    issue_block = "\n".join(f"{i}" for i in issues)
    message = (
        f"🚨 **FX AIトレーダー 監視アラート [{now}]**\n\n"
        f"**検出された問題:**\n{issue_block}"
    )
    if diagnosis:
        message += f"\n\n**🤖 診断:**\n{diagnosis}"

    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    if webhook:
        send_discord(webhook, message)
        print(f"⚠️ {len(issues)}件の問題を検出 → Discord送信済み")
    else:
        print(message)

    return 1  # 問題あり = 非ゼロ終了


if __name__ == "__main__":
    sys.exit(main())
