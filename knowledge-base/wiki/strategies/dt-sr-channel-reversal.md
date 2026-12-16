# DT SR Channel Reversal

## Overview
- **Entry Type**: `dt_sr_channel_reversal`
- **Category**: MR (Mean Reversion)
- **Timeframe**: DT 15m
- **Status**: UNIVERSAL_SENTINEL (未検証, Sentinel蓄積)
- **Active Pairs**: Sentinel on all pairs

## BT Performance (365d, 15m)
| Pair | N | WR | EV | PF | PnL |
|---|---|---|---|---|---|
| EUR_JPY | 362 | 63.8% | +0.178 | 1.39 | +64.6p |

## Live Performance (post-cutoff)
| Strategy | Pair | N | W | L | WR | PnL |
|---|---|---|---|---|---|---|
| dt_sr_channel | USD_JPY | 9 | 3 | 6 | 33% | -37.6p |
| dt_sr_channel | GBP_USD | 6 | 1 | 5 | 17% | -27.5p |

## Signal Logic
Support/resistance channel reversal for daytrade timeframe. Identifies horizontal SR zones and channel boundaries, entering reversal trades when price reaches channel extremes with confirmation. DT-tuned version of sr_channel_reversal.

## Current Configuration
- Lot Boost: default (1.0x)
- PAIR_DEMOTED: none
- PAIR_PROMOTED: none

## Related
- [[index]] — Tier classification
- [[roadmap-v2.1]] — Portfolio strategy

## 2026-07-02 LIVE demote (rule:R2)
`(dt_sr_channel_reversal, EUR_JPY)` を `_PAIR_PROMOTED` から除去。30d clean live N=10 WR=40% -30.9pip (Wlo=16.8 BFlo=9.5, 本番実測 2026-07-02)。昇格根拠 (shadow N=12 EV=+14.28 small-N / BT EV=+0.178 marginal) を live が反証。Shadow 継続。再昇格は R1 のみ。詳細: [[live-bleeder-demotions-2026-07-02]]

## 2026-11-06 shadow 記録 (wiki-daily 03:18Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変)
- 11-05T02:02Z〜11-06T03:18Z の shadow 決済 94 本 −318.8 pip のうち **本戦略 20 本 −199.9 (2W / 18L、WR 10%) = 窓損失の 62.7%**。BUY 17 / SELL 3、EUR_USD 7 (−34.3) / GBP_JPY 6 (−86.6) / EUR_JPY 3 (−53.9) / GBP_USD 2 / EUR_GBP 1 / USD_JPY 1、close_reason `SL_HIT` 18 / `SIGNAL_REVERSE` 2。USD_JPY が 13:09Z 158.45 → 翌 00:00Z 157.484 (−97p) と下げた NY→Tokyo で JPY クロスの逆張り BUY が順に SL (記述級、outcome 判定には使わない)
- 10-22 以降の 700 行窓で shadow 決済 80 本 −228.6 (30W)、日次クラスタ最大 = 11-05 の 19 本 (次点 11-02 12 / 10-23 11)
- R2 alert 11-05 23:15Z: **CRITICAL 2 cell** = EUR_JPY (N 33 / EV −2.52 / WR 42.4% / PF 0.59) + GBP_JPY (N 36 / EV −8.30 / WR 16.7% / PF 0.16)、いずれも `DT_SR_CHANNEL_REDESIGN_V2_SHADOW_PROMOTE` (shadow、live 非接触)。読み手は R2 alert / autopilot、本 run は記録のみ。詳細 [[2026-11-06]] 発見 3

## 2026-12-05 R2 shadow demote — EUR_JPY / GBP_JPY セル (rule:R2、autopilot)
- `(dt_sr_channel_reversal, EUR_JPY)` と `(dt_sr_channel_reversal, GBP_JPY)` を `SHADOW_DEMOTED_CELLS` へ (batch 3、[[r2-shadow-demote-2026-12-05]])。AUD_JPY (08-05 batch 1) と合わせて 3 セル demote、EUR_GBP / EUR_USD / GBP_USD / USD_JPY は WARN/OK で emission 継続。
- GBP_JPY: 12-05 06:01 N 35 / EV −9.043 / WR 20.0% / Wilson 10.0-35.9% / PF 0.19。CRITICAL 11-18 → 11-20 (71h) + 12-02 → 12-05 (77h)、WARN 区間も EV −6.9〜−9.0。11-06 節の R2 alert 11-05 (N 36 / −8.30) から 1 ヶ月放置されていた = 系列最深セル。
- EUR_JPY: N 30 / EV −2.887 / WR 36.7% / Wilson_lo 21.9% (< BEV_WR 33.7%) / PF 0.58。CRITICAL 持続 62h (11-19→22) + 94h (11-24→28)、最後の非負 print 11-18 15:05 (+0.000) 以後単調悪化。
- live 統計 (07-02 LIVE demote 済み) は不変。再 shadow 化は R1 のみ。

## 2026-11-30 shadow 記録 (wiki-daily 12:00Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変)
- 11-26T12:33Z〜11-30T12:00Z (3.98 d) の shadow 決済 107 本 −110.4 のうち **本戦略 11 本 −63.7 (2W / 9L、WR 18%) = 窓損失の 57.7%、本窓最大の損失源**。GBP_JPY 4 (−27.1: SELL 11-27 03:06Z −16.7 / BUY +3.4 / SELL −7.0 / −6.8) / GBP_USD 3 (−20.7) / EUR_JPY 2 (−22.9: BUY 11-27 15:01Z −11.1 / SELL 11-30 07:17Z −11.8) / EUR_USD 1 (+8.5 `TP_HIT`) / EUR_GBP 1 (−1.5)。close_reason `SL_HIT` 7 / `SIGNAL_REVERSE` 3 / `TIME_DECAY_EXIT` 1。MAFE favorable 0.0〜0.9 が 4 本 (逆行即 SL)、11-27 15:01Z に 3 本同時 SL (記述級、outcome 判定には使わない)
- R2 alert (origin): 11-27 16:08Z EUR_JPY **CRITICAL N 32 / EV −1.528** → **11-30 06:12Z EUR_JPY N 27 / −2.170 で CRITICAL → WARN (N<30 窓抜け、窓抜け分で EV 悪化)**、GBP_JPY N 28 / −8.161 / WR 21.4% / PF 0.20 WARN、GBP_USD 17 / −2.024、USD_JPY 12 / −3.183、EUR_USD 22 / −0.345、EUR_GBP 11 / −0.455 = 6 cell 全て WARN。いずれも shadow、live 非接触。読み手は R2 alert / autopilot、本 run は記録のみ。親 [[sr-channel-reversal]] は id 103 で blacklist 復帰 (11-27 15:52Z)。詳細 [[2026-11-30]] Shadow 節

## 2026-12-02 shadow 記録 (wiki-daily 01:58Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変)
- 11-30T12:00Z〜12-02T01:58Z (1.58 d) の shadow 決済 104 本 −110.8 のうち **本戦略 6 本 −54.2 (1W / 5L) = 窓損失の 48.9%、2 窓連続で最大の損失源**。GBP_JPY SELL ×3 **−39.1** (12-01 05:43Z −8.1 / 09:43Z −16.9 / 10:06Z −14.1、**MAFE favorable 0.0 ×3** = 逆行即 SL) / EUR_JPY SELL ×2 −16.6 (09:47Z −9.1 / 10:21Z −7.5、174.39 → 174.71 の上昇中) / EUR_GBP SELL +1.5 (`SL_HIT` trail)。close_reason `SL_HIT` 6/6。前窓 11 本 −63.7 と合わせ 2 窓 17 本 −117.9 (記述級、outcome 判定には使わない)
- R2 alert (origin 12-02 01:12Z、6bc94b028): 11-30 06:12Z の EUR_JPY N 27 / −2.170 WARN (窓抜け) → **EUR_JPY N 30 / EV −2.900 / WR 36.7% / PF 0.55 で CRITICAL 再入り**、GBP_JPY N 28 / −8.161 WARN → **N 31 / −8.632 / WR 19.4% / PF 0.17 で CRITICAL 新入り** (本窓 3 本で N≥30)、GBP_USD 17 / −2.024 / USD_JPY 12 / −3.183 / EUR_USD 22 / −0.345 / EUR_GBP 12 / −0.292 WARN = 6 cell 全て WARN 以上、CRITICAL 2。alert は env `DT_SR_CHANNEL_REDESIGN_V2_SHADOW_PROMOTE` の除去を提案 (読み手は autopilot / R2 alert、本 run は記録のみ、live 非接触)。予測 (e'') 次 R2 で両 cell CRITICAL 継続 (N≥30 ∧ EV<0) か N<30 窓抜け。親 [[sr-channel-reversal]] は blacklist `[]` (消失 6 周期目)。詳細 [[2026-12-02]] Shadow 節

## 2026-12-04 shadow 記録 (wiki-daily 04:19Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変)
- 12-02T01:58Z〜12-04T04:19Z (2.10 d) の shadow 決済 122 本 −363.3 のうち **本戦略 9 本 −75.9 (1W / 8L) = 窓損失の 20.9%、3 窓連続で最大の損失源** (前 2 窓 11 −63.7 / 6 −54.2 と合わせ 3 窓 26 本 −193.8、記述級)。GBP_JPY SELL ×2 **−37.2** (12-03 16:02Z −16.2 / 16:05Z −21.0、**MAFE favorable 0.0 ×2** = 逆行即 SL、GBP_JPY 209.99 → 208.46 の下落日の戻り局面) + BUY −17.0 (12-03 00:39Z、`dedup_violation` 1 = `shadow_count` の控除項) / −1.3 `SIGNAL_REVERSE`、EUR_JPY SELL **+16.4 `TP_HIT`** (12-03 17:42Z、本窓唯一の勝ち) / BUY −16.3 (12-02 14:44Z) / SELL −12.2 (09:00Z)、EUR_GBP SELL −5.6 / −2.7。close_reason SL_HIT 6 / SIGNAL_REVERSE 2 / TP_HIT 1
- R2 alert (origin 12-03 06:13Z、7733a3bfe): 12-02 01:12Z の EUR_JPY N 30 / −2.900 CRITICAL → **N 29 / −3.552 / WR 34.5% / PF 0.50 WARN (窓抜け)**、GBP_JPY N 31 / −8.632 → **N 32 / EV −8.403 / WR 18.8% / PF 0.17 CRITICAL 継続**、EUR_GBP 13 / −0.700、EUR_USD 18 / −0.956、GBP_USD 15 / −3.207 WARN = 6 cell 全て WARN 以上 継続、CRITICAL 1。予測 (e'') の両分岐 (継続 / 窓抜け) が 1 cell ずつ成立。alert は env `DT_SR_CHANNEL_REDESIGN_V2_SHADOW_PROMOTE` の除去を提案 (読み手は autopilot / R2 alert、本 run は記録のみ、live 非接触)。予測 (e'''): GBP_JPY は次 R2 でも N≥30 ∧ EV<0 (本窓 4 本で N 増)、EUR_JPY は N<30 のまま WARN か本窓 3 本で再入り。親 [[sr-channel-reversal]] は id 104 で blacklist 復帰。詳細 [[2026-12-04]] Shadow 節

## 2026-12-04 11:50Z 再実行 shadow 記録 (wiki-daily、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変)

- 本窓 (04:19Z → 11:50Z) の shadow 決済 **0** (open 0)。04:19Z 節の 12-04 02:43Z EUR_GBP SELL −2.7 `SIGNAL_REVERSE` は前窓に計上済
- R2 alert (origin **12-04 07:31Z**、136dd583f): **EUR_JPY N 30 / EV −2.887 / WR 36.7% / Wilson 21.9% / PF 0.58 = CRITICAL 再入り** (12-03 06:13Z の N 29 WARN から N≥30 に復帰 = 予測 (e''') の「再入り」分岐)、**GBP_JPY N 34 / EV −9.003 / WR 17.6% / Wilson 8.3% / PF 0.15 = CRITICAL 継続** ((e''') ✅)、EUR_GBP 14 / −0.843 / PF 0.66、EUR_USD 17 / −2.194 / PF 0.29、GBP_USD 15 / −3.207 / PF 0.44 = WARN ⇒ 本戦略 5 cell 全て WARN 以上、CRITICAL 2 (12-03 の 1 から戻った)。alert は env `DT_SR_CHANNEL_REDESIGN_V2_SHADOW_PROMOTE` の除去を EUR_JPY / GBP_JPY の 2 cell で提案 (読み手は autopilot / R2 alert、本 run は記録のみ、live 非接触)。予測 (e''''): 次 R2 で GBP_JPY は CRITICAL 継続、EUR_JPY は N 30 境界上 (N≥30 ∧ EV<0 なら継続、1 本の窓抜けで WARN) = 窓境界不安定の 3 例目候補
- 詳細 [[2026-12-04]] 11:50Z 節 / [[daily-observations-2026-12]] O-2026-12-04-2

## 🔻 2026-12-07 shadow 記録 (wiki-daily 14:42Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変) — **R2 shadow demote batch 3 (autopilot 12-05、PR #401、live 12-05 06:56:15Z) で EUR_JPY + GBP_JPY の 2 cell が `SHADOW_DEMOTED_CELLS` に追加**

- batch 3 の根拠 (autopilot 12-05、凍結規則 [[r2-shadow-demote-2026-08-05]] §1 を 11-18〜12-05 の 37 alert に適用、origin-only 決裁文書 [[r2-shadow-demote-2026-12-05]]): **EUR_JPY** 持続 CRITICAL 62h + 94h、EV −0.60 → −2.89 単調、最後の非負 print 11-18 / **GBP_JPY** 持続 71h + 77h、N 35 / −9.04 / WR 20% / Wilson_hi 35.9%。開示 (autopilot 自身): GBP_JPY は 11-05 alert で N 36 / −8.30 (本カード 11-06 節) = **1 ヶ月放置**、batch 2 (08-10) 以降 4 ヶ月 batch 空白。live 転送・tier・Kelly・env 不変 (2 cell とも live セルでない)、同戦略の健全 cell (EUR_GBP / EUR_USD / GBP_USD / USD_JPY 等) は非 demote
- 本窓 (12-04 11:27Z → 12-07 16:03Z) の shadow 決済 **6 本 −50.9 (W2)**: GBP_JPY SELL ×4 = 12-04 13:30:06Z **−21.8** (13:30Z クラスタ、雇用統計 定時) / 14:00:11Z **+17.0** `SL_HIT` trail / 14:32:01Z −16.4 / 16:11:27Z −19.1 (エントリ 12:17〜14:04Z = 全て batch 3 live 前) + USD_JPY BUY 12-04 15:06Z −11.0 `SIGNAL_REVERSE` / 12-07 11:17Z +0.4。**batch 3 live 以後の EUR_JPY / GBP_JPY の shadow 行・audit 行は 0** (12-07 の本戦略 audit 行は USD_JPY 2 のみ、open は EUR_GBP SELL 15:34Z = 非 demote cell)、`block_counts` `daytrade_eurjpy:r2_shadow_demoted_cell` 228 / `daytrade_gbpjpy:…` 108 (01:27Z〜) = demote が効いている方向 (signal 不在との分離不能、記述級)
- R2 alert (origin **12-07 06:15Z**、1d7d498f7): **GBP_JPY N 29 / EV −8.969 / WR 20.7% / Wilson 9.8% / PF 0.13 = WARN (N 34 → 29 の窓抜け、CRITICAL から降格)**、**EUR_JPY N 26 / −1.954 / WR 38.5% / PF 0.67 WARN** (N 30 → 26)、EUR_GBP 12 / −1.150 / PF 0.53。12-04 節の予測 (e'''') は GBP_JPY「CRITICAL 継続」✗ / EUR_JPY「窓抜けで WARN」✅。demote 済みのため新規行は増えず、30d N は以後単調に減衰 (予測 (e''''')、5 cell 全て WARN 以上は N 減衰で解ける)
- 周辺: 状態消失 25〜28 例目 ([[storm-guard-design-2026-09-22]] 追補 7.14)、learner blacklist `[]` 7 周期目 継続 ([[sr-channel-reversal]])。詳細 [[2026-12-07]] / [[daily-observations-2026-12]] O-2026-12-07-1

## 2026-12-08 shadow 記録 (wiki-daily 20:57Z、記録のみ — shadow 簿、live 統計 N 21 / −34.2 は不変) — **R2 batch 3+4 実効 readout #2 (autopilot 12-08): EUR_JPY / GBP_JPY の 2 cell とも `[R2_SHADOW_DEMOTE] blocked` の初実弾を app log で確認**

- 実効 (autopilot 12-08 Phase 2、Render app log `"<strategy> x <PAIR>"` phrase filter、`direction=forward` で初出): `dt_sr_channel_reversal x EUR_JPY` **12-07 01:31:12Z** / `dt_sr_channel_reversal x GBP_JPY` **12-07 01:56:39Z** (batch 3 live 12-05 06:56:15Z の後、月曜 Asia の初 signal で block) = 12-07 節の「`block_counts` が効いている方向」が**実弾で確定**。執行 5 セルでは 4/5 (残り `wick`×AUD_JPY は signal なし)。[[r2-shadow-demote-2026-12-05]] §7 追記 (origin-only)
- 本窓 (12-07 16:03Z → 12-08 20:57Z) の shadow 決済 **3 本 −9.1 (W0)** = 全て非 demote cell: EUR_GBP SELL 12-07 18:55:02Z **−5.2** `SL_HIT` / EUR_GBP BUY 12-08 08:52:46Z **−3.8** `SL_HIT` / EUR_USD SELL 12-08 17:12:29Z −0.1 `SIGNAL_REVERSE`。EUR_JPY / GBP_JPY の shadow 行・audit 行は batch 3 live 以後 **0 継続** ✓ (本窓の本戦略 audit 行は EUR_GBP / EUR_USD のみ)。`block_counts` `daytrade_eurjpy:r2_shadow_demoted_cell` 299 / `daytrade_gbpjpy:…` 234 (12-08 03:50Z 再起動以降の per-tick 累積、絶対値のみ — pull 間で diff しない、PR #408 の estimand 訂正と同根)
- R2 alert (origin **12-08 17:39Z**、1f3ede845): **GBP_JPY N 29 / EV −8.969 / WR 20.7% / Wilson 9.8% / PF 0.13 WARN** / **EUR_JPY N 26 / −1.954 / WR 38.5% / PF 0.67 WARN** = 12-07 06:15Z と bit-identical (demote 済で新規行 0、30d 窓の左端が最古行に未到達 = N 据え置き)、**EUR_GBP N 13 → 14 / −1.629 / WR 28.6% / PF 0.40 WARN** (本窓 2 本で N 増 = 非 demote cell は蓄積継続)。本戦略 CRITICAL 0 継続。12-07 節の予測 (e''''')「N 減衰」は本窓では N 不変 (未到達、反証ではない) — 窓抜けは最古行 (11-08 以前) が 30d 窓を出る時点で始まる
- 周辺: 状態消失 29 例目 ([[storm-guard-design-2026-09-22]] 追補 7.15)、learner blacklist `[]` 7 周期目 継続 4.65 d ([[sr-channel-reversal]])、LIVE 途絶 `stale` 初観測 (144.9 市場 h)。詳細 [[2026-12-08]] / [[daily-observations-2026-12]] O-2026-12-08-1

### 2026-12-09 wiki-daily 12:01Z (12-08 20:57Z から 0.63 d) — 本窓 shadow **0 本** / 新規 audit 行 **0**、realized 21 / −34.2 不変、R2 **4 alert 連続 bit-identical** (demote 2 cell の N 据え置き)、batch 3+4 実効 **5/5 で読み手クローズ** (autopilot)
- shadow: 決済 0 (前窓 3 本 −9.1 の後、本窓 0.63 d は発火なし)。audit 30 窓 (12-08 17:02Z〜) の本戦略行は id 21449 (EUR_USD SELL 17:02:10Z `shadow_tracking` = 12-08 既報) のみ、本窓 新規 0。5 demote セル (`dt_sr`×EUR_JPY / ×GBP_JPY 含む) の shadow 決済 / audit 行 **0** 継続 ✓。`block_counts` `daytrade_eurjpy:r2_shadow_demoted_cell` **34** / `daytrade_gbpjpy:…` **62** (12-09 08:38Z 再起動以降の per-tick 累積、前 run の 299 / 234 は 03:50Z 起点 = 絶対値のみ、diff しない)
- R2 alert (origin **12-09 03:13Z**、0ad9f3b24): **GBP_JPY N 29 / EV −8.969 / WR 20.7% / Wilson 9.8% / PF 0.13 WARN** / **EUR_JPY N 26 / −1.954 / WR 38.5% / PF 0.67 WARN** / **EUR_GBP N 14 / −1.629 / WR 28.6% / PF 0.40 WARN** = 12-08 17:39Z と bit-identical (demote 済 2 cell は新規行 0、EUR_GBP も本窓 0 本)。本戦略 CRITICAL 0 継続。12-08 節の予測 (e'''''')「最古行の窓抜けで N 減衰」は本窓では未到達 (反証ではない)。🔑 **batch 3+4 実効 readout #3 (autopilot 12-09)**: `wick`×AUD_JPY の `[R2_SHADOW_DEMOTE] blocked` 初出 12-08 12:46:42Z ⇒ 執行 5 セル (本戦略 ×EUR_JPY 12-07 01:31:12Z / ×GBP_JPY 01:56:39Z 含む) **5/5 で初実弾確認、読み手クローズ** ([[r2-shadow-demote-2026-12-05]] §7、origin-only)
- 周辺: 状態消失 30 例目 ([[storm-guard-design-2026-09-22]] 追補 7.16)、learner blacklist `[]` 7 周期目 継続 5.28 d ([[sr-channel-reversal]])、LIVE 途絶 `stale` 2 run 連続 (160.0 市場 h)、本窓 live-eligible 0。詳細 [[2026-12-09]] / [[daily-observations-2026-12]] O-2026-12-09-1

### 2026-12-13 wiki-daily 20:20Z (12-09 12:01Z から 4.35 d、日曜) — 本窓 shadow **4 本 +17.6 (W3)** (demote 2 cell 以外)、新規 audit 行は `shadow_tracking` のみ、realized 21 / −34.2 不変、R2 **CRITICAL 3 → 2 → 0 → 1** の推移で本戦略 3 cell は WARN 据え置き (N 減衰中)
- shadow: USD_JPY BUY 12-11 00:46Z 入 → 01:09Z **+11.5 `TP_HIT`** (conf 54) / 07:57Z 入 → 07:59Z −6.4 `SL_HIT` (conf 52)、EUR_USD SELL 09:06Z 入 → 09:48Z +0.8 `SL_HIT` / 10:17Z 入 → 12:05Z **+11.7 `SL_HIT`** (conf 52) = 12-11 の USD_JPY 161.0〜161.6 レンジと EUR_USD 続落 (1.0783 → 1.0776) で順方向。demote 2 cell (`dt_sr`×EUR_JPY / ×GBP_JPY) の shadow 決済 / audit 行 **0** 継続 ✓。`block_counts` `daytrade_eurjpy:r2_shadow_demoted_cell` **59** / `daytrade_gbpjpy:…` **44** (12-11 07:50Z 再起動以降の per-tick 累積、絶対値のみ)
- R2 alert (origin): 12-09 19:57Z 119/98/19/2 → 12-10 12:59Z 118/97/21/0 → 12-11 08:53Z 119/98/21/0 → **12-14 03:14Z 116/99/16/1**。本戦略: **GBP_JPY N 22 / EV −10.559 / WR 13.6% / Wilson 4.7% / PF 0.09 WARN** (12-09 N 29 / −8.969 → 最古行の窓抜けで N 減衰、EV は悪化側 = 残った行の方が悪い) / **EUR_JPY N 19 / −3.547 / WR 31.6% / PF 0.49 WARN** (N 26 → 19) / **EUR_GBP N 10 / −2.530 / WR 20.0% / PF 0.09 WARN** (N 14 → 10、12-12 21:33Z 時点 EUR_JPY N 21 / GBP_JPY N 23)。CRITICAL 0 継続。12-09 節の予測 (e''''''') は demote 済 CRITICAL 側 (`bb_squeeze` EUR_USD N 30 → 26 が先に WARN、`wick` AUD_JPY 続いて WARN、`london_breakout` EUR_USD は EV 0 近傍で CRITICAL 再入り N 39) で ✅
- 周辺: 状態消失 31・32 例目 ([[storm-guard-design-2026-09-22]] 追補 7.17)、learner id 105 発火 → 0.71 d で消失 8 周期目 ([[sr-channel-reversal]])、LIVE 途絶 `stale` 3 run (217.0 市場 h)、🔴 OANDA API 401 (12-12 15:38Z〜、本戦略は shadow のみ = 無関係)、本窓 live-eligible 2 (`xs_momentum_rsi`、本戦略外)。詳細 [[2026-12-13]] / [[daily-observations-2026-12]] O-2026-12-13-1

### 2026-12-14 wiki-daily 20:01Z (12-13 20:20Z から 0.93 d、月曜) — 本窓 shadow **1 本 +9.1 (W1)** (USD_JPY BUY、18:38Z 決済 = demote 2 cell 以外)、新規 audit 行は `shadow_tracking` 1 (id 21672 12-14 18:02:18Z USD_JPY BUY)、realized 21 / −34.2 不変、R2 **12-14 03:14Z 116/99/16/1 から更新なし** (次の cloud R2 run 12-15 03Z 頃、GBP_JPY N 22 / EUR_JPY N 19 / EUR_GBP N 10 WARN 継続)

- 本窓の決済は USD 高継続日の USD_JPY BUY 順方向 1 本のみ (兄弟 `sr_channel_reversal` は 0 本)。12-13 窓の 4 本 +17.6 と合わせ直近 5 本 +26.7 (記述級、N 小)
- 周辺: 状態消失 33・34 例目 ([[storm-guard-design-2026-09-22]] 追補 7.18)、learner 境界 45/45 不発 ([[sr-channel-reversal]])、LIVE 途絶 `stale` 4 run (240.0 市場 h)、🔴 OANDA 401 2 日目 (本戦略は shadow のみ = 無関係)。詳細 [[2026-12-14]] / [[daily-observations-2026-12]] O-2026-12-14-1

### 2026-12-15 wiki-daily 12:01Z (12-14 20:01Z から 0.67 d、火曜) — 本窓 shadow **0 本** / 新規 audit 行 **0**、realized 21 / −34.2 不変、R2 **12-15 00:32Z 119/101/17/1** で本戦略 3 cell は **N 不変の WARN 据え置き** (GBP_JPY N 22 / −10.559 / PF 0.09、EUR_JPY N 19 / −3.547 / PF 0.49、EUR_GBP N 10 / −2.530 / PF 0.09)

- R2 alert (origin 90d42ed37): 12-14 03:14Z 116/99/16/1 → **12-15 00:32Z 119/101/17/1** (WARN +1 = `three_bar_reversal` GBP_USD N 10 新規、本戦略外)。CRITICAL = `london_breakout` EUR_USD N 39 不変。Apply Missing 0。demote 2 cell (`dt_sr`×EUR_JPY / ×GBP_JPY) の shadow 決済 / audit 行 **0** 継続 ✓ (`block_counts` `daytrade_eurjpy:r2_shadow_demoted_cell` 37 / `daytrade_gbpjpy:…` 13 = 04:03Z 起点)
- 本窓はレンジ日 (USD_JPY 161.68〜161.96 / EUR_JPY 173.72〜173.94) で本戦略の発火なし (兄弟 `sr_channel_reversal` も 0 本)。直近 5 本 +26.7 (12-13 4 本 +17.6 + 12-14 1 本 +9.1) に加算なし
- 周辺: 状態消失 35 例目 ([[storm-guard-design-2026-09-22]] 追補 7.19)、learner 境界 48/48 不発 ([[sr-channel-reversal]])、LIVE 途絶 `stale` 5 run (256.0 市場 h)、🔴 OANDA 401 3 日目 (本戦略は shadow のみ = 無関係)。🟢 本カードの 12-13 までの節は autopilot carrier (PR #419) で origin 到達、12-14 節は local のみ。詳細 [[2026-12-15]] / [[daily-observations-2026-12]] O-2026-12-15-1
