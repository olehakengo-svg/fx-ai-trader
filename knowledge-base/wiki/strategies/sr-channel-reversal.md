# SR Channel Reversal

## Overview
- **Entry Type**: `sr_channel_reversal`
- **Category**: MR (Mean Reversion)
- **Timeframe**: Scalp/DT
- **Status**: FORCE_DEMOTED + 🔴 RETIRED (2026-06-12, rule:R2 — `SHADOW_RETIRED_STRATEGIES` で Shadow 含め全ペア恒久停止) — v8.9: Post-cut N=17 WR=11.8% instant death 87.5%; v9.1 PAIR_PROMOTED 死コード削除; v9.x (2026-04-20) demo_db legacy override も削除
- **Active Pairs**: none (shadow only)

## BT Performance (365d, 15m)
BT data not available for this entry_type in comprehensive scan.

## Live Performance (post-cutoff)
| Strategy | Pair | N | W | L | WR | PnL |
|---|---|---|---|---|---|---|
| sr_channel | USD_JPY | 10 | 1 | 9 | 10% | -25.3p |

## Signal Logic
Support/resistance channel reversal. Identifies price channels bounded by SR levels and enters reversal trades when price reaches channel boundaries. Expects price to oscillate within the channel, fading moves to the extremes.

## Current Configuration
- Lot Boost: default (1.0x) — FORCE_DEMOTED globally
- PAIR_DEMOTED: none explicit (globally demoted)
- PAIR_PROMOTED: **なし** (v9.1 で EUR_USD 削除, v9.x 2026-04-20 で demo_db legacy override も削除。Historical: EUR_USD 5m EV=+0.231 N=17 WR=70.6%)

## 2026-04-20 判断履歴 (Priority 2 PAIR_PROMOTED 監査)
EUR_USD BT は 365d DT 15m で発火 0, 180d Scalp も GBP_JPY 5m (N=70 EV=+0.122) のみ正EV で
Gate1 (EV≥+0.2) 未通過。

**Live 実績 (EUR_USD, post 2026-04-07):**
- N=26 (shadow=18, live=8) WR=19.2% EV=-1.196 PnL=-31.1p — **壊滅的**

全 Gate 不通過 → demo_db legacy override 削除。参照: [[pair-promoted-candidates-2026-04-20]], [[shadow-baseline-2026-04-20]]

## Related
- [[index]] — Tier classification
- [[roadmap-v2.1]] — Portfolio strategy

## 2026-06-12 Edge Factor Audit #4 — 🔴 KILL 確定 (恒久退役)

clean N=584 の要因解析で退役確定。詳細: [[edge-factor-audit-2026-06-12-sr-channel-reversal]]

- friction 1.71p = TP 7.2p の **23.7%**、BE-WR 35.7% vs 実測 25.0%、SL_HIT 56.2% (シリーズ最悪)
- **全 8 pair×dir セル net 負け** (USD_CHF BUY +0.35 は N=12 Wilson 0.138 のノイズ)、SIZE lever 対象なし
- 敗者 MAFE favorable 中央値 0.2p — エントリーに予測力なし
- 統合先なし: SR 生存者 [[sr-anti-hunt-bounce]] は別思想 (anti-hunt)、DT 版 [[dt-sr-channel-reversal]] は net −1.07
- per-cell registry が EUR_USD/USD_JPY のみ列挙 → GBP_USD/USD_CHF 漏れ (30d N=159) を strategy-level で封鎖
- 🟠 副次: dt_sr_channel_reversal は gross +2.25 (SR family 最高) が friction 3.32p に食われ net 負け → tight-spread pair 限定の follow-up 仮説 (本 kill とは別件)

---

## 🔴 2026-09-16: learner の除外が **131 日・13 回**発行されても適用されない — かつ本戦略は現在**発火していない**

`/api/demo/learning` に **adjustment id 94 / 2026-09-15 13:18:14** (pull の **22.6 時間前**) が入った。内容は `sr_channel_reversal: WR 25.0%, EV -0.98 → 除外` で、**2026-05-07 以降 13 回目の同一再発行** (05-07 / 05-08 ×2 / 05-18 / 06-01 / 06-10 / 06-11 / 06-19 / 06-30 / 07-01 / 07-06 / 08-19 / **09-15** = **131 日間**)。

🔑 **にもかかわらず `current_params.entry_type_blacklist` は `[]`、`blacklisted: true` は 100 戦略中 0 件、本戦略は `enabled: true`。**
⇒ **「learner が stale だから反映されない」という従来の説明は本 run で消滅した。** learner は 22.6 時間前に走り、除外を発行し、それでも反映されていない ⇒ **欠陥は適用経路 (apply path) にある**。KB の当該項目を ⚪ から **🔴 に昇格**。

⚠️ **reason 文字列が 13 回すべてバイト一致** (`WR 25.0%, EV -0.98`) なのに `sample_size` は 230→180→184→185→**190** と動いている ⇒ **reason は現サンプルから再計算されていない**。この文言を本戦略の現況統計として引用してはいけない。

⚪ **現時点の実害はゼロ**: `/api/oanda/audit?limit=500` (09-09T12:16Z〜09-16T11:32Z = 7 日) で本戦略の発火は **0 件**。`promo_n` **4** / WR **50.0%** / EV **+1.73** は**その前の窓の残骸**であり、lifetime (N=34 / WR 26.5% / PnL −24.2 / Wilson BF 9.7) と**符号が逆** ⇒ N=4 では結論不可 ([[feedback_cohort_time_check]])。
⚠️ 兄弟 [[dt-sr-channel-reversal]] は `promo_n` **15** / EV **−2.95** で**依然 blacklist 候補に入らない** (不変)。直近 2 日は audit 窓で最多発火 (09-15 に 16 件 / 09-16 に 12 件) = **除外されているのは発火していない方だけ**という倒錯した状態。

詳細: [[2026-09-16]]

---

## ⚪ 2026-11-11: learner id 101 (11-09 21:23:47Z) で `entry_type_blacklist` に本戦略が**再反映**、`blacklisted: true` 1/100 — 3 周期目 (deploy で消失 → 次の調整で再適用)

`/api/demo/learning` `adjustments[0]` = **id 101 / 2026-11-09 21:23:47Z** (id 100 11-03 から 6.3 d、reason は **15 回目の byte 一致** `WR 25.0%, EV -0.98`、sample_size 190 固定 = 現況統計ではない)。11-05 02:39Z deploy (PR #365) で `[]` に消えた blacklist は 4.8 d の空白の後に `["sr_channel_reversal"]` へ戻り、`strategy_status` の `blacklisted: true` は **100 戦略中 1 (本戦略)** = 09-16 の「0/100 で learner と矛盾」は apply path の修復以降 解消された状態が 3 周期目で再確認。本戦略の発火は 10-02 以降 0 継続 (本窓 audit 182 行中 0) のため実害 0。兄弟 [[dt-sr-channel-reversal]] (promo_n 15 / EV −2.95、R2 CRITICAL EUR_JPY N 34) は依然 blacklist 対象外。観測 [[daily-observations-2026-11]] O-2026-11-11-1、詳細 [[2026-11-11]]

## ⚪ 2026-11-12: `entry_type_blacklist` が再び `[]`、`blacklisted: true` 0/100 — O-2026-11-11-1 予測 (a) 成立 (消失 4 周期目)

11-12 01:22Z `/api/demo/learning` `current_params.entry_type_blacklist` = **`[]`** (11-11 05:49Z の `["sr_channel_reversal"]` から消失)、`adjustments[0]` は id 101 のまま (id 102 未発火)。同時刻に `storm_guard` totals も全 0 = プロセス再起動 ≈11-11 09:58Z (`refreshed_at` 09:58:34Z) による in-memory 消失の 4 周期目。候補 push は PR #370 (11-11 06:30:39Z、tools/tests) のみで時刻が 3h28m ずれ、帰属未確定 (O-2026-11-12-1)。本戦略の shadow 発火は本窓 audit 66 行中 0 (10-02 以降 0 継続) で実害 0。次の再反映は `learn_every_n` 10 到達の id 102 で予測 (空白は不定: 8h49m / 4.8 d の実績) — [[2026-11-12]]

## ⚪ 2026-11-13: `entry_type_blacklist` `[]` 継続、id 102 未発火 — shadow 決済 112 本 (`learn_every_n` 10 の 11 周期分) でも調整 0 = O-2026-11-11-1 予測 (b) 反証 2 例目

11-13 15:14Z `/api/demo/learning` `current_params.entry_type_blacklist` = **`[]`** (11-12 01:22Z と同じ)、`adjustments[0]` は id 101 (11-09 21:23:47Z) のまま、`strategy_status.blacklisted` true 0/100。本窓 (1.58 d) の shadow 決済は 112 本 = `learn_every_n` 10 を 11 回跨いでいるのに learner 調整 0 ⇒ 「再適用までの空白は `learn_every_n` 到達に一致」(O-2026-11-11-1 予測 (b)) は 11-11 の不定間隔 (8h49m / 4.8 d) に続いて再度不成立 = **発火条件は shadow 決済数ではない** (live 決済数 = 本窓 0、または mode 別カウンタの可能性、記録のみ)。本窓には再起動 2 回 (11-12 04:18Z PR #372 / 11-13 06:15Z PR #374、autopilot 帰属) があったが blacklist は `[]` → `[]` で消えるものが無かった。本戦略の発火は 10-02 以降 0 継続 (本窓 audit 113 行中 0) で実害 0。次の再反映は id 102 で予測 (発火時刻の予測は保留) — [[2026-11-13]] / [[daily-observations-2026-11]] O-2026-11-13-2

## ⚪ 2026-11-18: `entry_type_blacklist` `[]` 継続、id 102 未発火 8.6 d — shadow 決済 126 本 / live 決済 0 で調整 0 = O-2026-11-13-2 予測 (a)「live 決済依存」の 1 run 目通過

11-18 11:54Z `/api/demo/learning` `current_params.entry_type_blacklist` = **`[]`** (11-12 / 11-13 と同じ)、`adjustments[0]` は id 101 (11-09 21:23:47Z) のまま (**8.6 d**)、`strategy_status.blacklisted` true 0/100。本窓 (4.86 d) の shadow 決済は **126 本** (`learn_every_n` 10 の 12.6 周期分、`shadow_count` +126 と完全一致) / live 決済 **0** で learner 調整 0 ⇒ 「発火条件 ≠ shadow 決済数」(11-13 反証 2 例目) を 3 例目として再確認し、予測 (a)「id 102 は live 決済 ≥1 の後に発火、shadow のみの窓では発火しない」は 3 run 中 1 run 目を通過 (live 0 のまま id 102 が出れば棄却)。本窓には再起動 3 回 (11-14 PR #376 / 11-16 PR #378 / 11-18 PR #380 deploy、autopilot 帰属) があったが blacklist は `[]` → `[]` で消えるものが無かった。本戦略の発火は 10-02 以降 0 継続 (本窓 audit 129 行中 0) で実害 0 — 記録のみ: scalp mode `last_signal` は 11:54:01Z に `sr_channel_reversal` SELL conf 64 @159.371 を出しているが audit 行なし (blacklist 不在でも発火せず = 上流 gate で落ちている、コード演繹は本 run では行わない)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 6 本 −24.9 (GBP_JPY 3、11-13 の +8.1 鎮静から再燃)、R2 CRITICAL EUR_JPY N 31 EV −0.390 / GBP_JPY N 31 −6.361 継続 — [[2026-11-18]] / [[daily-observations-2026-11]] O-2026-11-18-1

## ⚪ 2026-11-24: learner **id 102 発火 (11-19 20:11:25Z)** で `entry_type_blacklist` に本戦略が再反映 (4 周期目)、`blacklisted: true` 1/100 が 5.3 d 残存 — live 決済 #1347135 (11-19 03:10Z) の 17h01m 後 = O-2026-11-13-2 予測 (a) 2 run 目通過

11-24 09:54Z `/api/demo/learning` `adjustments[0]` = **id 102 / 2026-11-19 20:11:25Z** (id 101 から 10.0 d、reason は **16 回目の byte 一致** `WR 25.0%, EV -0.98`、`sample_size` 190 固定 = 現況統計ではない)、`current_params.entry_type_blacklist` = **`["sr_channel_reversal"]`**、`strategy_status.blacklisted` true **1/100**。11-13 (shadow 112 本) / 11-18 (shadow 126 本) の無調整に続き、初の live 決済 (carry_dip #1347135、11-19 03:10:22Z) の同日 20:11Z に発火 ⇒ 予測 (a)「live 決済依存」は 2 run 目を通過 (残り 1 run)。ただし 03:10〜20:11Z にも shadow 決済 ≈40 本があり、「live 決済が引き金」と「live 決済後 N 番目の shadow 決済」は分離できない。次の live 決済 #1347157 (11-24 02:04Z) の 8 h 後に id 103 は未発火 = 「live 決済の直後」でもない (記録のみ)。
blacklist は PR #382 deploy (11-19 03:15:42Z) の後に書かれ、以後 5.3 d 再起動なし (`engine_pid` 130 不変) で残存 = 消失 5 周期目は未到来。実害は依然 0 (本戦略の shadow 発火 本窓 0、10-02 以降 0 継続)、兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 12 本 **−68.1** (最多損失) でも blacklist 外 (09-16 の倒錯 不変)。詳細 [[2026-11-24]] learner 節。

## ⚪🔴 2026-11-24 22:51Z 再実行: `entry_type_blacklist` が **`[]` に戻った** (消失 **5 周期目** = 10:22Z 再起動、残存 4.59 d = 過去最長)、id 103 未発火 20.8 h

22:51Z `/api/demo/learning` `adjustments[0]` = id 102 不変 (id 103 なし)、`current_params.entry_type_blacklist` **`[]`**、`demo/status.strategy_status.blacklisted` true **0/100** (09:54Z は 1/100)。消失の契機は PR #384 deploy 失敗による前ビルド再起動 10:22:57Z (`engine_pid` 130 → 105) または PR #385 修理 deploy 10:41:23Z (105 → 133) — どちらでも O-2026-10-29-1 予測 (c)「反映は in-memory で次の deploy で消える」の **5 例目** (10-29 / 11-04 / 11-06 / 11-12 / 11-24)、残存 11-19 20:11Z → 11-24 10:22Z = **4.59 d** (11 月最長の無再起動区間と一致 = 残存期間は再起動間隔そのもの)。O-2026-11-24-1 予測 (a)「id 103 は次の live 決済の後に発火」: 本窓 shadow 決済 53 本 / live 決済 0 / 調整 0 で **3 run 目の前半を通過** (live 決済が来るまで判定保留)。#1347157 決済 (02:04Z) から 20.8 h 無発火 = 11-19 の 17h01m より長く、「live 決済後 ≈17 h」の固定遅延ではない (記録のみ)。実害 0 継続 (本戦略 shadow 発火 本窓 0)、兄弟 [[dt-sr-channel-reversal]] は本窓 shadow **17 本 −39.6** (最多本数、EUR_JPY 4 +13.3 に反転 / GBP_JPY 3 −19.8) でも blacklist 外、R2 16:57Z で EUR_JPY cell が N≥30 窓へ再入し CRITICAL 復帰。詳細 [[2026-11-24]] 22:51Z 再実行 節 learner 節 / [[daily-observations-2026-11]] O-2026-11-24-2。


## ⚪ 2026-11-26: `entry_type_blacklist` **`[]` 継続** (消失 5 周期目のまま)、id 103 未発火 **50.6 h** — shadow 決済 119 本 / live 決済 0 / 調整 0 で O-2026-11-24-1 予測 (a) **3 run 目通過** (shadow 非依存側 3/3、live 決済側は未検証)

wiki-daily 04:43Z (11-24 22:51Z から 1.24 d): `adjustments[0]` id 102 (11-19 20:11:25Z) 不変、`current_params.entry_type_blacklist` `[]`、`strategy_status.blacklisted` 0/100。本窓 shadow 決済 **66** (+ 前窓 53 = **119 本** = `learn_every_n` 10 の ≈12 周期分) で `adjustments` 0 = 予測 (a)「shadow のみの窓では発火しない」の **3 run 目 (最終) 通過**。ただし live 決済が #1347157 (11-24 02:04Z) 以後 0 本のため「live 決済の後に発火する」側は未検証のまま (id 102 は 11-19 03:10Z 決済の 17h01m 後に発火、#1347157 からは 50.6 h 無発火 = 固定遅延型ではない)。O-2026-11-24-2 予測 (e)「blacklist は id 103 まで `[]`」1 run 目 ✅。再起動は 11-25 02:41:57Z (PR #387 deploy、guard 状態消失 18 例目) に 1 回あったが blacklist は既に `[]` のため learner 側の検知信号なし。実害 0 継続 (本戦略 shadow 発火 本窓 0、realized 34 / −24.2 / WR 26.5% 不変)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow **5 本 −6.4** (W 2、前窓 17 本 −39.6 から縮小)、R2 EUR_JPY cell は N 32 → 34 / EV −1.522 → −1.303 で CRITICAL 継続。詳細 [[2026-11-26]] learner 節 / [[daily-observations-2026-11]] O-2026-11-26-1。

## ⚪ 2026-11-26 12:33Z 再実行: `entry_type_blacklist` **`[]` 継続** (消失 5 周期目のまま)、id 103 未発火 **58.5 h** — shadow 決済 150 本 / live 決済 0 / 調整 0 で O-2026-11-24-1 予測 (a) **4 run 目通過** (shadow 非依存側 4/4、live 決済側は未検証)、予測 (e) 2 run 目 ✅

wiki-daily 12:33Z (04:43Z から 7.8 h): `adjustments[0]` id 102 (11-19 20:11:25Z) 不変、`current_params.entry_type_blacklist` `[]`。本窓 shadow 決済 **31** (12:33Z まで、16:13Z までは 43) + 前 2 窓 119 = **150 本** (`learn_every_n` 10 の ≈15 周期分) で `adjustments` 0。04:58:16Z の PR #389 deploy 再起動 (19 例目) は learner が前窓から `[]` のため検知点にならず。本戦略の shadow 発火 本窓 0 (cloud monitor alert 15:54Z は `sr_channel_reversal x USD_JPY` が `r2_shadow_demoted_cell` で反復 block と記述 = R2 が発火前に止めている、realized 34 / −24.2 不変)。兄弟 `dt_sr_channel_reversal` は本窓 shadow 1 本 −5.1 (EUR_GBP)、R2 EUR_JPY cell N 34 → 33 / EV −1.303 → −1.615 (16:23Z、窓抜け 1 本で悪化) CRITICAL 継続。詳細 [[2026-11-26]] 12:33Z 再実行 節 / O-2026-11-26-2

## 🔑 2026-11-30 wiki-daily 12:00Z: `entry_type_blacklist` **`["sr_channel_reversal"]` 復帰** — id 103 発火 **11-27 15:52:44Z**、live 決済 0 の窓 ⇒ O-2026-11-24-1 予測 (a) **反証**、発火時刻は id 101 / 102 / 103 の 3/3 で `scalp` モード shadow 決済と秒一致 = (a') scalp 境界説

wiki-daily 12:00Z (11-26 12:33Z から 3.98 d、11-27〜29 run 欠落): `adjustments[0]` id 103 = 2026-11-27 15:52:44Z `entry_type_blacklist_add` (reason「WR 25.0%, EV −0.98 → 除外」、sample_size 190 / win_rate_at 39.5 / ev_at −0.27 = id 101・102 と全文字同一 = 固定 stale 分析)、`current_params.entry_type_blacklist` `["sr_channel_reversal"]`、`demo/status.strategy_status.blacklisted` 1/100。消失 5 周期目 (11-24 10:41Z → 11-27 15:52Z = **3.22 d の `[]`**) 終了。窓内 **live 決済 0** (tx 0、realized N 624 不変) で発火 ⇒ 予測 (a)「次の live 決済の後に発火し shadow のみの窓では発火しない」は**反証** (4 run の「shadow 側通過」は境界に当たらなかっただけ)。予測 (e)「id 103 まで `[]`」は ✅。

実測: demo/trades (900 行窓) で id 101 (11-09 21:23:47Z) = `scalp` `trend_rebound` USD_JPY shadow 決済 21:23:47Z、id 102 (11-19 20:11:25Z) = `scalp` `v_reversal` USD_JPY 決済 20:11:25Z、id 103 = `scalp` `v_reversal` USD_JPY 決済 15:52:44Z = **秒一致 3/3**。11-27 05:39Z 再起動 (20 例目) から id 103 まで決済 40 本、うち scalp 2 本 (13:32:40Z `trend_rebound` 不発 / 15:52:44Z 発火)。`[]` 期間 11-24 10:41Z → 11-27 05:39Z の scalp 決済 6 本は全て不発。code 読み (機構説、`modules/demo_trader.py` 4173 / 8962 → `_trigger_learning(current_mode=mode)`、`modules/learning_engine.py` 155): 全モード共通カウンタ `_trade_count_since_learn` が `learn_every_n` = 10 に達した**その決済のモード**で分析するため、本戦略 (scalp) の add は「10 の倍数番目の決済が scalp モード」のときだけ = 発火遅延が 17 h / 2.8 d 無発火 / 10 h とランダムに見えた理由。**(a') として O-2026-11-30-1 に登録** (次の消失周期で秒一致 + 10 の倍数を検証)。

実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0 (cloud monitor 11-30 04:45Z は `sr_channel_reversal` が `r2_shadow_demoted_cell` で発火前 block と記述)、realized 34 / −24.2 / WR 26.5% 不変。消失 6 周期目は次の deploy (21 例目) で起きる見込み。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow **11 本 −63.7 (W 2) = 本窓最大の損失源**、R2 EUR_JPY cell は N 33 → 27 で CRITICAL → WARN (EV −2.170、窓抜け)、GBP_JPY N 28 / −8.161 WARN。詳細 [[2026-11-30]] learner 節 / [[daily-observations-2026-11]] O-2026-11-30-1。

## 🔴 2026-12-02 wiki-daily 01:58Z: `entry_type_blacklist` **`[]` = 消失 6 周期目** (12-01 03:55:50Z 再起動 = PR #393 deploy、存命 11-27 15:52Z → 12-01 03:55Z = **3.50 d**)、id 104 未発火 — (a') scalp 境界説は **1 run 目 消極的通過**

実測 (demo/trades 900 行窓): 再起動 03:55:50Z → 12-02 01:58Z の決済 **81 本** (全モード)、`mode = scalp` の決済は **56 / 64 / 65 / 66 / 67 本目** (12-01 15:14Z `v_reversal` / 20:23Z `three_bar_reversal` / 20:25Z `mtf_trend_follow_scalp` / 20:52Z `three_bar_reversal` / 21:09Z `trend_rebound`、全て USD_JPY) = 10 の倍数に当たらず、id 104 未発火と整合 (`adjustments[0]` id 103 不変)。前周期 (11-27 05:39Z → 12-01 03:55Z) の再確認: 決済 99 本、scalp 決済は 25 本目 (13:32:40Z `trend_rebound`、不発) と 40 本目 (15:52:44Z `v_reversal` = id 103) = 「10 の倍数でない scalp 決済は不発」の対照 1 例。予測 (a') 次の発火は 90 / 100 … 本目が scalp 決済のときに限る。

実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized 34 / −24.2 / WR 26.5% 不変。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow **6 本 −54.2 (W1) = 2 窓連続で最大損失源**、R2 12-02 01:12Z で **EUR_JPY N 30 / −2.900 CRITICAL 再入り + GBP_JPY N 31 / −8.632 / PF 0.17 CRITICAL 新入り**。詳細 [[2026-12-02]] learner 節 / [[daily-observations-2026-12]] O-2026-12-02-1。

## 🟢🔑 2026-12-04 wiki-daily 04:19Z: learner **id 104 発火 (12-03 12:09:16Z)** で `entry_type_blacklist` **`["sr_channel_reversal"]` 復帰** (消失 6 周期目 終了、`[]` 2.34 d) — (a') scalp 境界説 **2 run 目 積極的通過**、code 読みで **(a'') mode 厳密一致** に精密化

実測 (demo/trades 900 行窓、全モード決済を exit_time 順): 再起動 12-03 07:11:54Z (PR #397 deploy = 状態消失 23 例目) → 12:09:16Z の決済 **20 本**、**20 本目 = `scalp` `bb_squeeze_breakout` USD_JPY `SL_HIT` −3.4 12:09:16Z = id 104 と秒一致** (4/4 連続の秒一致: 101 / 102 / 103 / 104)。10 本目 (`daytrade` `inducement_ob` 09:24:48Z) 不発、発火後の 30 / 40 / 50 本目 (`daytrade_gbpusd` / `daytrade_gbpusd` / `scalp_5m_gbp`) 不発 (04:56Z 時点 54 本、次の境界 60 本目)。

🔑 **対照 = mode 厳密一致の証拠**: 前周期 12-02 02:48:42Z (22 例目) → 12-03 07:11:54Z の決済 66 本で 10 の倍数は 10 `daytrade` / **20 `scalp_5m_eur` `three_bar_reversal` 08:52:30Z** / 30 `daytrade_eur` / 40 `daytrade` / 50 `daytrade_audjpy` / 60 `daytrade_gbpjpy` → 全て不発 (blacklist `[]` のまま 23 例目へ)。`scalp_5m_eur` は `scalp` と別 mode で `evaluate(mode=…)` に本戦略の統計が無い (adjustments 30 件 = `entry_type_blacklist_add` × `scalp` 23 / `confidence_threshold` × `scalp_5m` 7)。12-01 03:55:50Z → 12-02 02:48:42Z の 83 本も 10 の倍数 8 本に `scalp` なし → 不発 ✓ (12-02 run の「56 / 64 / 65 / 66 / 67 本目」と整合)。

code (`modules/demo_trader.py`): `_trade_count_since_learn` は in-memory (1136、再起動で 0)、SLTP checker (4173: SL_HIT / TP_HIT / TIME_DECAY_EXIT / WEEKEND_CLOSE / horizon / MAX_HOLD_TIME) と SIGNAL_REVERSE 経路 (8962) で +1、`learn_every_n` 10 で `_trigger_learning(current_mode=mode)` → 入口で **カウンタ 0 リセット** (8971)、`_LEARNING_DEDUP_SEC` 60 s 内は評価せず return (飲み込み、本窓 0 件)、`modes_to_learn = [current_mode]`。「全決済」以外のフィルタ (TIME_DECAY 除外 / MAX_HOLD 除外) では 12-03 の 20 本目が 12:22:06Z `scalp_eur` にずれ秒一致しない = フィルタ同定。⇒ **(a'') 発火条件 = 再起動 (または前回発火) からの全決済の 10 の倍数番目の決済の `mode` が厳密に `scalp`** — 4/4 発火と 3 周期 20 本の非発火を全て説明 (記述級、p 値なし)。反証可能な予測: `scalp` 以外の mode の 10 の倍数番目で blacklist が付けば反証、`scalp` の 10 の倍数番目で付かなければ反証 (60 s dedup を除く)。blacklist は次の再起動 (autopilot 12-04 の registry PR deploy が有力) で 7 周期目の消失が予測。

実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized 34 / −24.2 / WR 26.5% 不変、`blacklisted: true` 1/100。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow **9 本 −75.9 (W1) = 3 窓連続で最大損失源**、R2 12-03 06:13Z で GBP_JPY **N 32 / −8.403 CRITICAL 継続**、EUR_JPY N 29 / −3.552 WARN (窓抜け)。詳細 [[2026-12-04]] learner 節 / [[daily-observations-2026-12]] O-2026-12-04-1。

## 🔴 2026-12-04 wiki-daily 11:50Z 再実行: `entry_type_blacklist` **`[]` = 消失 7 周期目** (12-04 05:22:37Z 再起動 = PR #399 deploy、id 104 存命 12-03 12:09:16Z → 12-04 05:22:37Z = **0.72 d = 記録上最短**)、id 105 未発火 — (a'') mode 厳密一致説は **1 run 目 消極的通過**

- 04:19Z 節の予測 (g')「autopilot 12-04 の deploy で blacklist が `[]` (7 周期目)」✅。存命の推移: id 102 5.3 d → 5 周期目 4.59 d → id 103 3.50 d → id 104 **0.72 d** = autopilot の日次 deploy (12-01 / 02 / 03 / 04 連日) が learner 調整の寿命を 1 日未満に押し下げた (記述級、原因は [[storm-guard-design-2026-09-22]] 追補 7.13 と同一 = in-memory 状態の deploy 消失、永続化 未決 19 は user 決裁待ち)
- (a'') 検証: 再起動 05:22:37Z 後の全モード決済 **18 本** (05:30:17Z〜11:27:17Z、exit_time 順) に `scalp` mode は **0 本**、10 本目 = `daytrade_gbpusd` `orb_trap` GBP_USD `TP_HIT` +12.6 **08:55:07Z** → 不発 ✓ (`adjustments[0]` id 104 のまま)。次の境界 = 20 本目 (05:22Z 再起動でカウンタ 0 リセットのため、04:19Z 節の「60 本目」起点は失効)。予測 (a''') 次 run: 20 / 30 … 本目が `scalp` のときのみ id 105 が付く、`scalp` 以外で付けば反証
- 実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized **34 / −24.2 / WR 26.5% 不変**、`strategy_status` `blacklisted: false` 100/100 (`[]` 化で 04:19Z の 1/100 → 0)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 決済 0 だが R2 12-04 07:31Z で **EUR_JPY N 30 / −2.887 CRITICAL 再入り** + GBP_JPY N 34 / −9.003 継続。詳細 [[2026-12-04]] 11:50Z 節 / [[daily-observations-2026-12]] O-2026-12-04-2

## 🔴 2026-12-07 wiki-daily 14:42Z: `entry_type_blacklist` **`[]` 継続 = 消失 7 周期目のまま 3.39 d** (12-04 05:22:37Z 消失 → 14:42Z、再起動 4 回 = 25〜28 例目を `[]` のまま通過)、`adjustments[0]` id 104 (12-03 12:09:16Z) 不変、(a''') **2 run 目 消極的通過** (3 周期 9 境界に `scalp` 0 / 発火 0)

- 周期別の境界 (全モード決済、exit_time 順、`modules/demo_trader.py` の in-memory カウンタは再起動で 0): 12-04 05:22:37Z → 12-05 06:56:15Z **54 本** = 10 `daytrade_gbpusd` `orb_trap` 08:55:07Z / 20 `rnb_usdjpy` `rnb_support_bounce` 13:19:20Z / 30 `daytrade` `vix_carry_unwind` 14:03:16Z / 40 `daytrade` `xs_momentum_rsi` 15:43:46Z / 50 `daytrade` `xs_momentum_rsi` 19:31:10Z → 不発 ✓。12-05 06:56Z → 12-06 05:00Z → 12-06 12:15Z → 12-07 01:27Z = 決済 0 / 0 / 5 本 (週末、境界なし)。12-07 01:27:03Z → 16:03:16Z **41 本** = 10 `daytrade_eur` `dt_bb_rsi_mr` EUR_USD 08:04:03Z / 20 `daytrade` `vix_carry_unwind` USD_JPY 10:22:22Z / 30 `daytrade` `sr_break_retest` USD_JPY 13:31:17Z / 40 `daytrade` `streak_reversal` USD_JPY 15:54:23Z → 不発 ✓、`scalp` 決済 8 本は 23 / 28 / 29 / 35 本目。次の境界 = 50 本目 (再起動がなければ)
- 記述級の含意: autopilot の日次 deploy (12 月 7 日連続、12-06 は 2 回) がカウンタを毎日 0 に戻すため、1 周期 (≤ 1 日、決済 40〜60 本) あたりの境界は 4〜6 回。`scalp` 決済の比率 ≈ 8/41 = 20% なら境界が `scalp` に当たる確率は周期あたり 1 − 0.8^5 ≈ 67% だが、本窓 3 周期 9 境界で 0 (p 値計算なし、記録のみ)。復帰しても次の deploy で消える (id 104 存命 0.72 d) = blacklist の実効は日次 deploy 構造の下では期待できない
- 実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized **34 / −24.2 / WR 26.5% 不変**、`strategy_status` `blacklisted: false` 100/100。本戦略は R2 registry の既存 demote セルとして `[R2_SHADOW_DEMOTE] blocked` が app log に多数 (autopilot 12-07 Phase 2 (ii)) = learner blacklist とは独立の封鎖が効いている。兄弟 [[dt-sr-channel-reversal]] は R2 batch 3 (autopilot 12-05、live 12-05 06:56:15Z) で EUR_JPY + GBP_JPY が shadow demote、R2 12-07 06:15Z で GBP_JPY N 29 / −8.969 WARN (窓抜け) / EUR_JPY N 26 / −1.954 WARN
- 予測 (a''''): 次の発火は 12-07 01:27:03Z (または次の再起動) からの全決済 50 / 60 … 本目が `scalp` のときに限る。詳細 [[2026-12-07]] / [[daily-observations-2026-12]] O-2026-12-07-1

## 🔴 2026-12-08 wiki-daily 20:57Z: `entry_type_blacklist` **`[]` 継続 = 消失 7 周期目のまま 4.65 d** (12-04 05:22:37Z 消失 → 20:57Z、再起動 5 回 = 25〜29 例目を `[]` のまま通過)、`adjustments[0]` id 104 (12-03 12:09:16Z) 不変、(a'''') **3 run 目 消極的通過** — 🔑 10 の倍数番目が `scalp_5m` / `scalp_5m_gbp` で不発 = mode 厳密一致 (a'') の対照 2・3 例目 (累計 3/3)

- 周期別の境界 (全モード決済、exit_time 順): 12-07 01:27:03Z → 12-08 03:50:33Z (PR #408 deploy = 29 例目) **55 本** = 10 / 20 / 30 / 40 本目は 12-07 節のとおり (`daytrade_eur` / `daytrade` ×3)、**50 本目 = `scalp_5m` `mtf_trend_follow_scalp` USD_JPY 12-07 20:54:05Z → 不発 ✓**、`scalp` 決済 23 / 28 / 29 / 35 本目、周期最終決済 12-08 02:01:13Z。12-08 03:50:33Z → 20:57:55Z **54 本** (初決済 04:38:39Z) = 10 `daytrade_eur` `trendline_sweep` EUR_USD 08:56:39Z / 20 `daytrade_gbpusd` `gbp_deep_pullback` GBP_USD 11:48:32Z / 30 `daytrade_eur` `session_time_bias` EUR_USD 13:43:23Z / 40 `daytrade_eur` `trendline_sweep` EUR_USD 15:07:32Z / **50 `scalp_5m_gbp` `macdh_reversal` GBP_USD 17:50:25Z → 不発 ✓**、`scalp` 決済は 28 / 35 本目 (境界外)。次の境界 = 60 本目 (再起動がなければ)
- 🔑 対照の蓄積 (記述級、p 値なし): 10 の倍数番目の mode が `scalp` 以外の scalp 変種 (`scalp_5m_eur` 12-03 08:52Z / `scalp_5m` 12-07 20:54Z / `scalp_5m_gbp` 12-08 17:50Z) のとき不発 **3/3**、`scalp` のとき発火 4/4 (id 101〜104)、`daytrade*` / `rnb_*` のとき不発 23/23 ⇒ 12-04 04:19Z 節の (a'')「`evaluate(mode=…)` に本戦略の統計があるのは `scalp` だけ」が 30 境界すべてを説明。12-04 05:22Z 以降の累計 **5 周期 15 境界 / `scalp` 0 / 発火 0**
- 実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized **34 / −24.2 / WR 26.5% 不変**、`strategy_status` `blacklisted: false` 100/100。R2 registry の demote セルとしての発火前 block は継続 (`block_counts` `scalp:r2_shadow_demoted_cell` 1,230 = 03:50Z 再起動以降の per-tick 累積、絶対値のみ・diff しない = autopilot 12-08 PR #408 が trade_monitor の同型誤読 (恒真 detector) を修理)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 3 本 −9.1 (W0、EUR_GBP ×2 / EUR_USD = 非 demote cell)、R2 12-08 17:39Z で GBP_JPY N 29 / EUR_JPY N 26 WARN 不変 (demote 済で新規行 0)
- 予測 (a'''''): 次の発火は 12-08 03:50:33Z (または次の再起動) からの全決済 60 / 70 … 本目が `scalp` のときに限る、`scalp_*` 変種の境界では付かない。詳細 [[2026-12-08]] / [[daily-observations-2026-12]] O-2026-12-08-1

### 2026-12-09 wiki-daily 12:01Z (12-08 20:57Z から 0.63 d) — learner blacklist `[]` **7 周期目 継続 5.28 d** (再起動 6 回 = 25〜30 例目を `[]` で通過)、(a''''') **1 run 目 消極的通過** (60 本目 `daytrade_1h_nzdjpy` 不発)
- `adjustments[0]` id 104 (12-03 12:09:16Z) 不変 = 6.0 d 新規調整 0。周期 12-08 03:50:33Z → 12-09 08:38:29Z (PR #410 deploy で終了) の全モード決済 **66 本**: 10 / 20 / 30 / 40 / 50 = 12-08 既報、**60 = `daytrade_1h_nzdjpy` `donchian_momentum_breakout` NZD_JPY 01:00:15Z −8.3 → 不発 ✓**、`scalp` は 28 / 35 本目のみ、周期最終決済 08:01:18Z。新周期 08:38:29Z〜12:01Z は 8 本 (初決済 08:55:26Z、`scalp` 0)、次の境界 = 10 本目
- 🔑 対照の蓄積: 10 の倍数番目が `scalp` 以外で不発 **27/27** (`daytrade*` / `rnb_*` 23 + `scalp_*` 変種 3 + 🆕 `daytrade_1h_*` 1)、`scalp` で発火 4/4 (101〜104) ⇒ 12-04 04:19Z 節の (a'')「`evaluate(mode=…)` に本戦略の統計があるのは `scalp` だけ」が 31 境界すべてを説明。12-04 05:22Z 以降の累計 **6 周期 16 境界 / `scalp` 0 / 発火 0**
- 実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized **34 / −24.2 / WR 26.5% 不変**。R2 registry の demote セルとしての発火前 block は継続 (`block_counts` `scalp:r2_shadow_demoted_cell` **168** = 08:38Z 再起動以降の per-tick 累積、前 run の 1,230 は 03:50Z 起点 = 絶対値のみ・pull 間で diff しない)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 0 本 / 新規 audit 行 0、R2 12-09 03:13Z で GBP_JPY N 29 / EUR_JPY N 26 / EUR_GBP N 14 WARN 不変
- 予測 (a''''''): 次の発火は 12-09 08:38:29Z (または次の再起動) からの全決済 10 / 20 … 本目が `scalp` のときに限る、`scalp_*` 変種 / `daytrade_1h_*` の境界では付かない。詳細 [[2026-12-09]] / [[daily-observations-2026-12]] O-2026-12-09-1

### 2026-12-13 wiki-daily 20:20Z (12-09 12:01Z から 4.35 d、日曜) — 🟢🔑 **learner id 105 が 12-09 14:27:43Z に発火** = (a'''''') **積極的通過** (`scalp` 発火 5/5)、🔴 だが 12-10 07:32:57Z 再起動で消失 = **存命 0.71 d = 記録上最短 更新、消失 8 周期目** 継続 3.53 d
- `adjustments[0]` **id 105** (12-09 14:27:43Z、mode `scalp`、`entry_type_blacklist_add` `sr_channel_reversal: WR 25.0%, EV -0.98 → 除外`、sample 190 / WR 39.5 / EV −0.27 = id 101〜104 と同一統計) = 12-09 08:38:29Z 再起動後の全モード決済 **20 本目 = `scalp` `trend_rebound` USD_JPY `TP_HIT` +5.0 14:27:43Z と秒一致** ✓。同周期 (61 本、12-10 07:32:57Z 再起動で終了) の他の境界 10 `daytrade_eur` 12:11:57Z / 30 `scalp_5m` 15:26:29Z / 40 `scalp_5m_eur` 19:27:16Z / 50 `daytrade_gbpusd` / 60 `daytrade_audjpy` は全て不発 (`scalp_*` 変種 対照 4・5 例目)
- 🔴 `current_params.entry_type_blacklist` **`[]`**: id 105 は 12-10 07:32:57Z 再起動 (PR #412 deploy = 状態消失 31 例目) で消失 = 発火から **17.1 h = 0.71 d** (id 104 の 0.72 d を更新 = 記録上最短)。以後 12-11 07:50:17Z 再起動 (32 例目) を `[]` のまま通過、20:20Z まで 3.53 d。周期 12-10 07:32Z (47 本) = 10 / 20 / 30 `daytrade` / `daytrade_audjpy` / `daytrade`、40 `daytrade_1h` 22:20:58Z (`daytrade_1h_*` 対照 2 例目) 全 ✗ (`scalp` は 28 / 36 本目)。周期 12-11 07:50Z (34 本、週末で停止) = 10 / 20 / 30 `daytrade_gbpusd` / `daytrade_eurgbp` / `daytrade_gbpusd` ✗ (`scalp` は 28 本目)、次の境界 = 40 本目 (月曜)
- 🔑 対照の累計: 非 `scalp` 境界の不発 **39/39** (`daytrade*` / `rnb_*` 32 + `scalp_*` 変種 5 + `daytrade_1h_*` 2)、`scalp` 発火 **5/5** (101〜105、全て秒一致) ⇒ (a'')「`evaluate(mode=…)` に本戦略の統計があるのは `scalp` だけ」が 44 境界すべてを説明。12-04 05:22Z 以降 **9 周期 29 境界 / `scalp` 1 / 発火 1**。日次 deploy 下の調整寿命は「発火 → 次の autopilot deploy」の時間で決まる (0.72 d → 0.71 d)、永続化 (未決 19) は user 決裁待ち
- 実害 0 継続: 本戦略 shadow 発火 本窓 0 / audit 行 0、realized **34 / −24.2 / WR 26.5% 不変**。R2 registry の demote セルとしての発火前 block は継続 (月曜 04:26〜04:27Z `demo/logs` に `[R2_SHADOW_DEMOTE] blocked shadow-tracking cell sr_channel_reversal x USD_JPY` ×3、`block_counts` `scalp:r2_shadow_demoted_cell` **630** = 12-11 07:50Z 再起動以降の per-tick 累積、絶対値のみ・diff しない)。兄弟 [[dt-sr-channel-reversal]] は本窓 shadow 4 本 +17.6 (demote 2 cell 以外)、R2 12-14 03:14Z で GBP_JPY N 22 / EUR_JPY N 19 / EUR_GBP N 10 WARN
- 周辺: 🔴 OANDA API 401 (12-12 15:38Z〜、本戦略には無関係 = shadow のみ)。予測 (a'''''''): 次の発火は 12-11 07:50:17Z (または次の再起動) からの全決済 10 の倍数本目が `scalp` のときに限る。詳細 [[2026-12-13]] / [[daily-observations-2026-12]] O-2026-12-13-1

### 2026-12-14 wiki-daily 20:01Z (12-13 20:20Z から 0.93 d、月曜) — learner **発火なし** (`adjustments[0]` id 105 不変、blacklist `[]` 4.52 d)、境界 6 本 全て非 `scalp` ⇒ 不発 **45/45** vs `scalp` 発火 5/5 = (a''''''') ✅、再起動 2 回 (33・34 例目) を `[]` のまま通過 (消失対象なし = 9 周期目には未到達)

- 境界 (全モード決済 10 の倍数本目、exit_time 順): 周期 12-11 07:50:17Z → 12-14 05:00:24Z 43 本 = **40 本目 `daytrade_audjpy` `dual_sr_bounce` 03:31:21Z ✗**。周期 05:00:24Z → 05:19:11Z 0 本。周期 05:19:11Z → 20:01Z 50 本 = 10 `daytrade_gbpjpy` ✗ / 20 `daytrade_audjpy` ✗ / 30 `daytrade` (`xs_momentum_rsi`) ✗ / **40 `scalp_5m_eur` ✗ (変種 対照 6 例目)** / 50 `daytrade` (`streak_reversal`) 20:01:23Z ✗ (補助取得の 23 s 前)。次の境界 = 60 本目
- 本戦略 shadow 発火 0 / audit 行 0 / realized 34 / −24.2 不変。R2 registry の demote セルとして発火前 block 継続 (`demo/logs` 18:31〜18:33Z に `[R2_SHADOW_DEMOTE]` は `ema_trend_scalp`×EUR_USD / `bb_rsi_reversion`×USD_JPY、`block_counts` `scalp:r2_shadow_demoted_cell` **817** = 05:19Z 起点の per-tick 累積)。実害 0 継続
- 周辺: 🔴 OANDA 401 2 日目 (本戦略には無関係 = shadow のみ)。予測 (a'''''''') : 次の発火は 12-14 05:19:11Z (または次の再起動) からの全決済 10 の倍数本目が `scalp` のときに限る (50 本目まで不発、次 = 60 本目)。詳細 [[2026-12-14]] / [[daily-observations-2026-12]] O-2026-12-14-1

### 2026-12-15 wiki-daily 12:01Z (12-14 20:01Z から 0.67 d、火曜) — learner **発火なし** (`adjustments[0]` id 105 不変 5.9 d、blacklist `[]` 5.19 d)、境界 3 本 全て非 `scalp` ⇒ 不発 **48/48** vs `scalp` 発火 5/5 = (a'''''''') ✅、再起動 1 回 (35 例目) を `[]` のまま通過 (消失対象なし)

- 境界 (全モード決済 10 の倍数本目、exit_time 順): 周期 12-14 05:19:11Z → 12-15 04:03:32Z 68 本 = **60 本目 `daytrade` `gotobi_fix` USD_JPY 00:58:07Z ✗** (12-14 予告「次 = 60 本目」の判定)。周期 04:03:32Z (PR #419 deploy) → 12:01Z 21 本 = **10 本目 `daytrade_gbpusd` `wick_imbalance_reversion` GBP_USD 08:26:23Z ✗ / 20 本目 `daytrade_audjpy` `sr_break_retest` AUD_JPY 11:34:15Z ✗**。次の境界 = 30 本目
- 本戦略 shadow 発火 0 / audit 行 0 / realized 34 / −24.2 不変。R2 registry の demote セルとして発火前 block 継続 (`demo/logs` 12:00〜12:01Z に `[R2_SHADOW_DEMOTE] blocked shadow-tracking cell sr_channel_reversal x USD_JPY` 1 行 + `engulfing_bb`×EUR_USD・GBP_USD / `sr_break_retest`×GBP_JPY / `ema_trend_scalp`×USD_JPY / `xs_momentum`×GBP_USD、`block_counts` `scalp:r2_shadow_demoted_cell` **347** = 04:03Z 起点の per-tick 累積、絶対値のみ)。実害 0 継続
- R2 12-15 00:32Z 119/101/17/1: 本戦略は demote 済で表外 (不変)。兄弟 [[dt-sr-channel-reversal]] 3 cell WARN 据え置き
- 周辺: 🔴 OANDA 401 3 日目 (本戦略には無関係 = shadow のみ)。🟢 本カードの 12-13 までの節は autopilot carrier (PR #419) で origin 到達、12-14 節は local のみ。予測 (a''''''''') : 次の発火は 12-15 04:03:32Z (または次の再起動) からの全決済 10 の倍数本目が `scalp` のときに限る (20 本目まで不発、次 = 30 本目)。詳細 [[2026-12-15]] / [[daily-observations-2026-12]] O-2026-12-15-1
