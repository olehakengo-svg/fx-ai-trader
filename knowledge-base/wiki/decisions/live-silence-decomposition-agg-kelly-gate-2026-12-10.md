# LIVE 無約定 9 日の分解 — 5000u live-eligible 候補 27 件は全て Aggregate Kelly gate (−0.223、設計) で遮断、1000u bypass セルは供給 0 (2026-12-10、readout)

**Date**: 2026-12-10 (autopilot、水曜 London 前 07:0xZ)
**Rule**: 記録 (readout) + R3 同族修理 1 件 (§4)。gate の変更・bypass 追加・lot 変更は**行わない** (Rule 1 = user 決裁点、§3.3)
**問い**: 最終 LIVE 約定 2026-11-30 20:02:41Z 以降の無約定 (12-10 07:03Z で市場オープン換算 **179.0h**、SSOT 閾値 120h、12-09 index が記した較正 max 176h を超過) は「供給枯渇」か「送信口故障」か。12-09 session log はこの切り分けを wiki-daily 執行 QA に委ねていた ([[2026-12-09-session]] 未解決 2 行目)。

## 1. 一次値 (全て 2026-12-10 07:02〜07:05Z の本番 API、窓 = 2026-11-30T00:00Z 以降)

| 出所 | 値 |
|---|---|
| `/api/demo/status` | engine_pid 98 / import 42、tick ok (stalest 41.6s)、main_loop / watchdog alive、open live 0 / shadow 2、`freshness_ui.live_fill_row` = **stale 179.0h** (last 2026-11-30 20:02:41)、candidate_row / trade_row ok (0.0h) |
| `/api/oanda/heartbeat` (status 内) | CONNECTED、latency 101ms、NAV ¥269,889.40、open_trade_count 0、error null |
| `/api/demo/trades?limit=4000` (窓 09-17〜12-10) | 11-30 以降の demo 行 **402 本、全て is_shadow=1 ∧ oanda_trade_id 空** |
| `/api/oanda/audit?limit=3000` (窓 10-06〜12-10、total 21,529) | 11-30 以降 **521 entry** (§2 で分解) |

## 2. 分解 — audit 521 entry の block_reason

| block_reason | 件数 | 意味 |
|---|---|---|
| `shadow_tracking` | 395 | 非 live-eligible セル (UNIVERSAL_SENTINEL 等) の shadow 記録 = 設計 |
| `shadow_tracking(promo_block:pair_demoted)` | 43 | `_PAIR_DEMOTED` = 設計 (R2 降格) |
| `shadow_tracking(shadow_emit_no_lot)` | 35 | units 0 の shadow emit = 設計 ([[pre-send-guard-observability-r3-2026-09-23]]) |
| `shadow_tracking(promo_block:auto_demoted)` | 12 | learner 自動降格 = 設計 |
| `shadow_tracking(promo_block:force_demoted)` | 7 | `_FORCE_DEMOTED` = 設計 |
| **`agg_kelly=-0.223<0`** | **27** | **live-eligible (`_PAIR_PROMOTED`) 候補が送信直前の Aggregate Kelly gate で遮断** |
| `sent` / `filled` | 2 | `usdjpy_carry_dip_accumulator`×USD_JPY 11-30 20:02Z (最終 LIVE 約定そのもの、min-lot bypass 経由) |

27 件の内訳 (全て units 5000 = bypass 対象外): `xs_momentum_rsi`×USD_JPY **16** / `vsg_jpy_reversal`×EUR_JPY 3 / `doji_breakout`×GBP_USD 2 + ×USD_JPY 1 / `dt_bb_rsi_mr`×USD_JPY 2 / `donchian_momentum_breakout`×NZD_USD 2 + ×NZD_JPY 1。gate 値は **11-24 18:06Z から 12-09 14:08Z まで −0.223 で bit-identical** (16 日、計 27 entry) — 母集団が固定 cutoff 2026-04-08 以降の clean live 累積 (N ≈ 625、[[live-frequency-and-oanda-status-survival-2026-09-01]] §「崩落は市場でなく構造」) で、窓内に非 bypass の live 決済が無いため動かない。軌跡: −0.325 (10-06) → −0.283 (10-12) → −0.244 (10-20) → −0.231 (11-09) → −0.215 (11-19) → −0.223 (11-24〜)。

**1000u min-lot bypass セル** (`_AGG_KELLY_GATE_MINLOT_BYPASS_TYPES`: carry_dip / weekend_gap_fade / vix_carry_unwind (R2 demote 08-03) / sweep_reversion_eurgbp_late (T8 stop)) の窓内候補: **carry_dip 0 本** (11-30 の fill が最後)、weekend_gap_fade 0 本 (12-06 週末 event の demo 行なし)。= bypass 側は候補そのものが無い。

## 3. 解釈

### 3.1 「送信口故障」は除外
live-eligible 候補は 27 件とも audit に理由付きで残り (= 送信直前まで到達して gate が記録)、唯一の bypass 候補 (11-30 carry_dip) は `sent → filled` で実口座に着地した。OANDA heartbeat は CONNECTED / error null。送信口は生きている。

### 3.2 無約定 9 日 = 「設計 gate で 27 遮断」+「bypass セルの供給 0」の和
- **5000u セル側 (gate 側)**: 供給はある (xs_momentum_rsi×USD_JPY だけで 16 候補 / 7 営業日 ≈ 2.3/日)。遮断は 2026-07-02 raw-fix ([[agg-kelly-gate-raw-fix-minlot-bypass-2026-07-02]]) + 2026-07-10 固定 cutoff 決裁 ([[shortest-path-decision-memo-2026-07-10]] §1a) の**設計どおり**で、「恒久負」は 09-01 に既に読まれている。本 readout は新事実ではなく、12 月の窓でも同じ構造が 100% (27/27) を占めることの実測。
- **1000u bypass 側 (供給側)**: carry_dip の行 cadence = 10-01 以降 20 本 / 10 週 = 2.0 本/週 (11 月の fill だけなら 6 本/30 日 ≈ 1.4/週)。11-30 20:02Z → 12-10 07:03Z = 9.4 日 = 1.34 週の無候補は Poisson で **P(0) ≈ 0.07〜0.15** — まだ「異常」とは言えない (p > 0.05) が、12-17 まで続けば ≈ 0.02 (§5 読み手)。
- 12-09 index の記述「live-eligible 0 (blocked 0 / sent 0 = 候補そのものが無い窓 = 供給枯渇側の一次証拠)」は **12-08 20:57Z → 12-09 12:01Z の 15 時間窓に限って正しい** (audit: 12-08 20:18Z donchian×NZD_USD blocked の後、次は 12-09 14:08Z xs_momentum_rsi blocked)。10 日窓では gate 27 / 供給 0 であり、「供給枯渇」が成り立つのは bypass セルだけ。窓の幅を書かずに一般化しない ([[candidate-gap-readout-2026-09-01]] と同型)。

### 3.3 決裁点 (autopilot は執行しない)
gate を動かす選択肢 (rolling 窓化 / xs_momentum_rsi 等への bypass 追加 / 閾値変更) は全て「live 送信を増やす = 実効 lot↑・live 化」で **Rule 1 (user 決裁)**。既に [[integrated-decision-packet-d1-d12-2026-09-22]] (D2 ラダー / L1 開通 NAV) と [[path-to-win-decision-memo-2026-09-20]] (time-to-M2 ∞) が同じ構造を扱っており、本 readout はその決裁点への**入力 (12 月窓の実測)** として置く。xs_momentum_rsi×USD_JPY の窓内 shadow outcome は 16 本 5W/11L −36.3p (PAIR_PROMOTED セル = LOCK ではないため計数可、窓 1 つの値で推論しない)。

## 4. 同族 R3 — `scripts/trade_monitor.py` `check_open_positions` の shadow 混入 (本 PR で修理)
12-09 [[trade-monitor-live-fill-blindness-2026-12-09]] §5 の残課題。旧実装は `status.open_trades` の shadow 行 (OANDA 未送信、実損益 0) を含めて `unrealized_pips` を合計し、shadow の含み益 > 10p で「PAIR_PROMOTED追加を検討」と昇格を促していた (昇格は Rule 1 手続きで monitor の仕事ではない、かつ shadow の含み益は金ではない)。修理: LIVE 行 (is_shadow=0) だけを合計、shadow は「n 本は集計外」と件数のみ併記、促し文言を削除。open live 0 の現状 (shadow 2) では沈黙する。pin `tests/test_trade_monitor_open_positions.py` 7 本 (shadow-only 沈黙 / LIVE +20 発火 + shadow 件数 / shadow pips が合計に入らない両方向 / LIVE −30 発火 + 旧文言不在 / None 耐性)。live 経路非接触。

## 5. 読み手
- registry `trade-monitor-freshness-relay-postfix-readout` (12-11): merge 後 1 run 目 (48361657908、12-09 17:26Z) で (a) `🔴 **LIVE 約定 stale** [SSOT:freshness_ui] — 最終 2026-11-30 20:02:41、市場オープン換算 165.4h > 閾値 120時間` が Actions log + `raw/trade-logs/2026-12-09-monitor.md` に出た ✅ (b) `### 診断` 節なし ✅ (c) `2026-12-09-perf.md` 0 件 ✅ — **1/2 run、12-11 に 2 run 目で resolve** (12-10 07:00Z 時点で 2 run 目は未発火)。
- registry 新設 `carry-dip-supply-drought-watch` (12-17): `/api/demo/trades` の carry_dip 行 (11-30 20:02Z より後の entry_time) が 1 本以上 → 供給生存で resolve (outcome は読まない)。0 本のままなら Poisson p ≈ 0.02 で「レジーム」と結論する前に signal 経路の構造 (`_usdjpy_carry_dip_live_eligible` env / lock / dedup / regime gate) を R3 で点検。
- `live-fill-threshold-recalibration` (2027-01-21) の誤発火計数は「fill 到着中に stale」で数える ([[2026-12-03-session]]) — 本件は fill 不在中の stale なので誤発火に数えない。

## 6. 関連
[[2026-12-10-session]] / [[2026-12-09-session]] / [[trade-monitor-live-fill-blindness-2026-12-09]] / [[agg-kelly-gate-raw-fix-minlot-bypass-2026-07-02]] / [[shortest-path-decision-memo-2026-07-10]] / [[live-frequency-and-oanda-status-survival-2026-09-01]] / [[track-c-plumbing-audit-2026-07-28]] / [[integrated-decision-packet-d1-d12-2026-09-22]] / [[path-to-win-decision-memo-2026-09-20]] / [[usdjpy_carry_dip_accumulator]]
