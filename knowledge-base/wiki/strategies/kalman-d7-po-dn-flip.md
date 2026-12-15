# Kalman D7 PO-DN Flip (v17)

## Overview
- **Entry Type**: `kalman_d7_po_dn_flip`
- **Category**: TF (Trend Following)
- **Timeframe**: DT 15m
- **Status**: 🔻 **LIVE 停止 (R2、2026-10-30)** — pre-reg LOCK 09-01 §R2「LIVE N≥10 ∧ EV<0 → live 停止」成立 (prefix 合算 N=12、demo EV −1.71p / broker ≈ −3.0p、両基準負)。code pin `_KALMAN_D7_R2_LIVE_STOP=True` で `_kalman_d7_live_eligible` を閉鎖、shadow (UNIVERSAL_SENTINEL) 蓄積は継続。再 live 化 = R1 ([[kalman-d7-r2-live-stop-2026-10-30]])。旧: SHADOW by default; LIVE via `KALMAN_D7_LIVE_ENABLE=1` env var (rule:R1 例外, 2026-05-20 → 09-01 LOCK 1000u carve-out)
- **Active Pairs**: USDJPY only

## BT Performance (TV Pine, 10.5mo M15)
- **N**: 46
- **WR**: 23.91%
- **PF**: 3.866
- **Net P&L**: +997.28 JPY (+1.00%)
- **Max DD**: 0.11%
- **Avg Win**: 122 JPY / **Avg Loss**: 9.94 JPY
- **W/L ratio**: 12.30×
- **Avg bars in winners**: 458 (~115h)

⚠️ BT 期間 = USDJPY uptrend (2025-07-01 → 2026-05-19)。Regime-bound edge。

## Signal Logic
Perfect Order UP (close > EMA25 > EMA75 > EMA200) の **transition (start)** で LONG。
Entry filters (v16 forensic 導出):
- DIST(close-ema200)/ATR < 3.0
- GAP(ema25-ema200)/ATR < 3.0
- ATR Q2-Q4 (P20 ≤ ATR < P80)
- RSI < 70
- Session ∈ {ASN, LDN, NY} UTC (OVL/DEAD除外)

## Exit Logic
- **TP**: 5.0×ATR (PO-DN regime flip approximation, hold for max winner ride)
- **SL**: 1.5×ATR
- **Max hold**: 480 bars (~120h) — ⚠️ **live 未同期**: `daytrade` mode の 8h cap + 金曜 21:45Z クローズが優先 (2026-09-25 確定、下記 09-24 節)

## Current Configuration
- Lot Boost: default (1.0x)
- Mode: enabled, evaluated by DaytradeEngine
- Live promotion: depends on tier system

## Risk Notes
- **Regime-bound**: USDJPY uptrend continuation 前提
- **Strategy 間相関**: 同 entry の v18f / v18e と高相関 (3 spec 同時 entry 多)
- **Post-hoc selection bias**: v16 forensic で 35 cells から選択 (m=35 補正未実施)
- **Single sample bias**: 10.5ヶ月 single period

## Emergency stops
- USDJPY close < D1 EMA200 → entry 停止検討
- Aggregate (3 spec) DD > 5% → 全停止
- PF < 0.8 over N≥30 → 該当 spec 単独停止

## Related
- [[kalman-d7-ema75-break]] — sibling (v18f variant)
- [[kalman-d7-trail-atr]] — sibling (v18e variant)
- [[index]] — Tier classification
- [[roadmap-v2.1]] — Portfolio strategy

---

## LIVE 実測 (wiki-daily-update, 2026-09-14 更新)

### 初 LIVE fill — #859468
| 項目 | 実測 |
|---|---|
| entry | 2026-09-10T17:00:51Z / USD_JPY BUY 1,000u |
| bracket (ON_FILL) | SL **154.115** |
| exit | 2026-09-10T21:04:55Z `STOP_LOSS_ORDER` @154.344 |
| hold | **4h04m** (宣言 max 480 bars ≈ 120h に対し 3.4%) |
| broker realized | **+¥91.00 = +9.1 pip** |
| demo 記録 | **+8.2 pip** ⇒ 差 **0.9p** (原因未判定: 丸め or 推定器) |
| demo 累計 | **N=1 / WR 100% / PnL +8.2 / EV +8.2** |

⚠️ **N=1。`promo_wr` 100% / `promo_ev` +8.2 を根拠に何も判断してはいけない。** BT WR は 23.91% (PF 3.866 = 少数の大勝ち依存) で、**この 1 本は BT のペイオフ形状と真逆の「小さい勝ち」**。BT の edge は winner を 458 bars (~115h) 保持することに依存しているが、実走は **4h で SL 決済** ⇒ **BT の前提 (long hold で trend を取り切る) が実行側で成立していない**可能性。N 蓄積まで保留。

### 🔴🔴🔴 本建玉は **4 度目の runaway loop (storm 4) を引き起こした** — 本戦略が storm を出した初の非 `carry_dip` 戦略
- trail が SL を **16,837 回** replacement (tx **859471→893145 = 33,675 tx**)、**2h51m @ 3.28 tx/s**、broker エラー **0 件**
- storm 開始は entry **+1h13m** (18:13:55Z)。それ以前の 15 回は ~5 分間隔 = 正常な trail
- **直接 PnL ¥0** (replacement は無料)。深刻さは broker 側 = OANDA Japan **Gold status → REST アクセス**
- 🔑 **これにより「storm は `carry_dip` 固有」という 3 storm 分の絞り込みが破棄された** ⇒ 欠陥は戦略実装ではなく**戦略間で共有される trail / bracket 管理層**にある
- 🔑 機構は「同一価格の再発行」ではなく **(a) dead-band 不在** (SL が `154.349⇄154.350` と 1/10 pip 単位で秒間数回振動 ⇒ 等値ガードでは止まらない) **+ (b) trailing 単調性違反** (`154.350 → 154.270` = BUY の SL が 8 pip 下へ = 緩む方向、risk-increasing の独立欠陥)
- ⚠️ **本戦略の SL は宣言 1.5×ATR だが、実走の trail 挙動は宣言に存在しない** — exit 仕様の実装監査が必要

詳細: [[2026-09-11]] / [[project_weekend_market_halted_retry_storm_2026_09_07]]

### 🔑 2026-09-14 更新: storm 4 の終わり方が**別戦略の建玉で再現され、停止機構が特定された**

`usdjpy_carry_dip_accumulator` の **#893161** (09-11T11:02:36Z fill) の全数トレースで、storm 4 の終端と**同型の事象が 3 cycle だけ**観測された:
- replacement 3 回が **12:30:03→12:30:04 の約 1 秒**に収まる (154.243 → 154.260 → **154.248**) ⇒ **瞬間レートは storm 4 の 3.28 tx/s (≈1.64 cycle/s) と同じ帯**
- **3 回目の SL がその場で自己約定** ⇒ storm 4 の「最終 replacement (893145 @21:04:54) → SL 約定 (893146 @21:04:55) が **1 秒差**」と完全に同型

🔑 **⇒ storm の停止機構が確定した: 振動する trail 目標が市場を追い越し、SL が自分を撃ち抜いた時に終わる。** 本頁が 09-11 に「storm 開始は entry +1h13m」と記録した通り**開始条件**は別問題だが、**終了はガードでも目標の凍結でもない**。09-10 log の「決済の 7–11 分前に止まる = 別の停止条件がある」説はこれで最終的に破棄。

🔑 **⇒ storm と平常 trail を分けているのはレートではなく継続時間。** #893161 は 1 秒で自己約定して終わり、storm 4 は 2h51m 続いた。**同じループが同じ速さで回っている** ⇒ breaker は瞬間レート閾値ではなく **窓あたり累積 tx** で設計しなければならない。

🔴 **⇒ (b) trailing 単調性違反は 2/2 で戦略非依存に再現した。** 本建玉 #859468 の `154.350 → 154.270` (−8 pip) に加え、#893161 で `154.260 → 154.248` (−1.2 pip)。**そして #893161 ではその単調性違反の replacement こそが建玉を閉じた** ⇒ 09-11 に本頁が (a) dead-band を先に挙げた優先順位は**訂正が必要**: #893161 の段差は 1.7p / 1.2p で **1 pip dead-band を通過する**が、**単調性アサートなら止まる**。
**正しい順 = (1) 累積 tx breaker → (2) 単調性アサート → (3) dead-band** (2 と 3 は直交、両方必要)。

詳細: [[2026-09-14]] / [[usdjpy_carry_dip_accumulator]]

---

## 🔴 2026-09-16 訂正: **storm は 2 族あり、本頁 09-14 節の「停止機構が確定した」は族 B 限定だった**

`carry_dip` の 11 fill 全数トレースで、**同一価格を秒間 1 回前後で再発行し続けるだけの storm (族 A)** が 5 例見つかった。全数確定できた **#677402 (2026-08-14)** は **251 cycle / 502 tx をすべて価格 159.241 で回し、07:31:50 にループが自分で止まり、建玉はそのまま開いたまま、SL 約定は 13 分 29 秒後の 07:45:19** だった。

⇒ 🔑 **自己約定は族 B (目標が振動する型 = 本建玉 #859468 と #893161) の終了機構であり、普遍則ではない。** 09-14 に本頁が「09-10 log の『決済の 7–11 分前に止まる = 別の停止条件がある』説はこれで最終的に破棄」と書いたのは誤りで、**族 A については 09-10 の説が正しい** — 別の停止条件が実在する。破棄を撤回し、**族 A の停止条件の同定**を未着手項目として立てる。

⇒ 🔴 **ガード優先順位も再訂正。** 族 A (観測 5/7) は **同一価格の再発行**なので、09-11 に「storm 4 型を防げない」として格下げした**冪等ガードが単独で完全に止める**。本頁 09-14 節の「正しい順 = (1) 累積 tx breaker → (2) 単調性アサート → (3) dead-band」は、**冪等ガードを落としている点で不完全**。
**正しいセット = (1) 累積 tx breaker → (2) 冪等ガード (族 A、5/7) → (3) 単調性アサート (族 B の risk-increasing step、2/7) → (4) dead-band (#859468 の 0.001 単位微振動、1/7)** — 4 つすべて直交。

⚪ 本戦略の live 実績は 09-10 の #859468 以降 **fill 0 本** (システム全体で最終 live fill は 09-11 の #893161 = **5.03 日前**)。`promo_n` **1** / EV +8.2 / `enabled: true` で不変。

詳細: [[2026-09-16]] / [[usdjpy_carry_dip_accumulator]]


## 🔴 2026-09-24 更新: **LIVE fill #2・#3 — 11.37 日の途絶を破って 2 本、いずれも負け、demo = broker 0.0p 差**

| # | oanda tradeID | entry (UTC) | 価格 | ON_FILL bracket | exit | broker realized | demo 記録 | hold |
|---|---|---|---|---|---|---|---|---|
| 2 | **#893181** | 09-22 19:59:19 USD_JPY BUY 1,000u | 157.425 | TP 157.986 (+56.1p) / SL 157.254 (−17.1p) | 09-22 20:53:29 `MARKET_ORDER_TRADE_CLOSE` @157.380 | **−¥45 = −4.5p** | **−4.5** `SIGNAL_REVERSE` | 54m10s |
| 3 | **#893189** | 09-24 03:37:22 USD_JPY BUY 1,000u | 158.092 | TP 158.595 (+50.3p) / SL 157.892 (−20.0p) | 09-24 04:35:28 `STOP_LOSS_ORDER` @157.892 (slippage 0) | **−¥200 = −20.0p** | **−20.0** `SL_HIT` | 58m06s |

- **demo 累計: N=3 / 1W-2L / WR 33.3% / PnL −16.3 / EV −5.43** (`strategy_status.promo_ev` −5.43 と一致、`promotion: pending`)
- ✅ 2 本とも demo と broker が完全一致 (09-10 の #859468 は 0.9p 差) ⇒ 本戦略の `daytrade` モード推定器は汚染なし。tx 893180〜893193 に `REPLACEMENT` 0 本 = **storm なし** (09-11 節の storm 4 は再発せず)。`storm_guard` (detect-only、[[storm-guard-design-2026-09-22]]) は `evaluated` 0 — `modify_sl` が呼ばれていないので整合
- 🔴 **3 本すべて BT の前提に到達せず決済**: BT WR 23.91% / PF 3.866 は winner を ~458 bars (~115h) 保持することで成立するが、実走 hold は **4h04m / 54m / 58m**。#2 は SL 距離の 26% で `SIGNAL_REVERSE` 自主撤退、#3 は SL タッチ。~~N=3 で edge 判定は不可、ただし「長く持てない」は 3/3~~ → **09-25 訂正 (PR #299 review P1)**: 「長く持てない」は標本の問題ではなく**決定論的な live⇄BT 設定不一致** (下記)。また 3 本のうち 2 本は負け (早期 SL は BT でも想定内の経路) なので「3/3 保持不能」の証拠にならない — 保持上限を試されるのは**勝ち側**だけで、その勝ち側の観測は #1 (+8.2p、4h SL 決済) の 1 本のみ。⚠️ SL 距離 17.1p / 20.0p、TP 56.1p / 50.3p (R:R 2.5–3.3) — ~~宣言値との突合は未実施~~ → **09-25 (PR #299 review 7 巡目) 判明: 宣言 SL 1.5×ATR / TP 5×ATR は entry 時に書き換えられている** (下記 4.)
- 🔴🔑 **DD ledger は #3 の −¥200 だけを計上し #2 の −¥45 を取りこぼした** (`dd_jpy` +¥200 / broker −¥245) ⇒ [[2026-09-24]] 発見 2。`SIGNAL_REVERSE` 経路の決済が ledger に載らない仮説 (N=1)
- 🔴🔑 **2026-09-25 確定 (rule:R3、PR #299 review P1 4100250627): live は宣言 max hold 480 bars (~120h) を構造的に再現できない — 2 つの決定論的上限**
  1. **`MAX_HOLD_SEC["daytrade"] = 28800` (8h)** — `modules/demo_trader.py` の保持上限辞書に `kalman_d7_po_dn_flip` の `_ENTRY_TYPE_MAX_HOLD` override が**存在しない** (override があるのは vwap_mean_reversion / price_shock_rev_* / sweep_reversion_eurgbp_late / hull_donchian_fade / weekend_gap_fade のみ)。8h 超の建玉は `MAX_HOLD_TIME` で強制決済 ⇒ BT の winner ride (~115h) は **live で発生し得ない**。~~負け側は 8h 以内に決着するので影響なし = 片側 censoring~~ → **09-25 3 巡目訂正**: C5 (下記 3.) が **含み損の建玉を 4h で強制決済**するので負け側も打ち切られる。**どちら側がどれだけ削られるかは制約付き BT が winner / loser 別の hold・exit 分布を出すまで不明** (観測 2 敗が 1h 以内に決着したことは「BT の全 loser が 8h 内に SL に達する」ことを示さない)。確定しているのは「live の exit 分布は BT と別物」であって、劣化の向き・大きさではない
  2. **金曜 21:45Z 全建玉クローズ** (`_is_pre_weekend`、全戦略共通) — BT は bar 連続で週末を跨いで保持するが live は跨げない。480 bars@15m ≈ 5 営業日なので**上限 1 を外しても** 週内エントリの大半が金曜に打ち切られる
  4. **entry 時点で宣言 SL/TP そのものが書き換えられる** (PR #299 review 7 巡目): 本戦略は `_1H_PRESERVE_SLTP` に無いため **SL は SR ベース (nearest_support − margin、RR≥1.0 なら優先) か ATR×1.0 に置換** (宣言 1.5×ATR は捨てられる)、`_QUICK_HARVEST_EXEMPT` に無いため **OANDA へ送る TP は 85% に短縮** (demo 側 TP は宣言値のまま = demo⇄broker で TP が異なる)。 さらに `_15m_tactical_bias` が strong で entry 方向と一致すると **C0b の前に TP 距離が ×1.3** されるため、broker TP は一致時 ≈5.525×ATR / 不一致時 ≈4.25×ATR の 2 値 (PR #299 review 9 巡目)。観測 R:R 2.5–3.3 (宣言 3.33) のズレの正体はこれ。⇒ live は「保持上限 + overlay 4」の前に **entry 時点で別の SL/TP を持つ戦略**として走っている。制約付き BT は C0 (走 0′) を土台にする / 決裁肢 (a) には両 exempt 集合への登録を含める
  3. **さらに live には BT に無い exit overlay が 4 つ重なる** (PR #299 review P1 2 巡目): ATR×0.8 到達で BE (SL→建値) / ATR×1.5 到達後 ATR×0.5 幅の trail / **hold 4h 超で含み損なら `TIME_DECAY_EXIT`** (8h cap の半分時点、kalman は免除リストに無い) / 反対シグナル conf ≥ threshold+10 で `SIGNAL_REVERSE` (#893181 はこれで決済)。BT の exit は TP 5.0×ATR / SL 1.5×ATR のみなので、**live の exit 分布は 6 経路の合成で、BT とは別物**。制約付き BT はこの 6 経路を全部入れる (Codex queue 参照)
  - ⇒ **N=10 の監視計画では BT の保持仮説は検証できない** (エンジンが産めない結果を測る計画だった)。09-17 packet 6. の「exit 実装監査 (別タスク)」はこれで**結論が出た**: 不一致は実装バグではなく **BT (TV Pine、hold 無制限) ⇄ live (8h + 金曜) の仕様非同期** (CLAUDE.md「本番⇄BT 同期必須」違反)
  - **処置 (registry `kalman-d7-live-exit-spec-mismatch-disposition`、期日 2026-10-08、3 巡目改訂)**: 制約付き BT (Codex queue `20260925-0300-kalman-d7-live-constrained-bt`、C1〜C5 累積 = ルール忠実・intrabar 順序は近似 (M15 OHLC は bid/ask 0.5s 評価の BE/trail vs SL/TP 順序を決められない、順序仮定 2 方向で感度走) / C6 は近似参考値) は**診断** — どの overlay が edge を削るか・winner/loser 別の hold・exit 分布・8h 内完結 winner 比率 を出す。**C6 (SIGNAL_REVERSE) は同 mode 全戦略の signal stream + conf/score/ADX>20/含み益 ATR×0.3 保護の合成で BT 再現不能**なので、BT 単独では keep/demote を決めない (早期合成 exit は EV を上げも下げもする — 下限にならない)。期日に **user 決裁 packet**: (a) live exit を宣言仕様に合わせる (max hold を **市場 bar 数 480 本 / 市場オープン時間ベース**で実装 — 現行 L3708-3724 は wall-clock 秒なので「120h」だと週末の ~48h 休場を消費し 480 bars に届かない、休場・祝日込みで数える + 週末保持 + C3〜C6 免除 (BE / trail も宣言 BT に無い overlay なので外す) + C0 免除 = `_1H_PRESERVE_SLTP` / `_QUICK_HARVEST_EXEMPT` への登録 **+ 下流 SL 調整 (低流動性時間 +0.2×ATR / fast-SL 拡幅 / ラウンドナンバー nudge、共有経路で exempt 集合ではスキップされない。カウンタートレンド +0.25×ATR は mean-reversion 5 戦略限定で本戦略には掛からない) の免除フラグ新設 + MTF TP ×1.3 の対象外化** = **Rule 1**、週末ギャップ露出) (b) 現状維持 (BT の無い戦略と認識して執行 QA 継続) (c) shadow 降格。autopilot 単独で取れるのは通常の live 損失停止 (Rule 2、realized N ベース) のみ。~~前版「full stack EV≤0 → R2 降格」~~ は撤回
  - 分岐が出るまで: **live carve-out は維持** (原則 1、1,000u × SL ~20p = ¥200/敗 で資金時計への影響は小さい) が、**この間の fill を BT 検証の N に数えない** (estimand が違う)
- 📋 次: 毎 fill で hold 時間・exit 種別・demo↔broker 差を本節に追記 (**保持仮説の検証としてではなく執行 QA として**)。Kelly `agg_kelly` は 2 敗を受け −0.329→−0.340
- ✅ **2026-09-26 follow-up 計装 (branch `feat/sltp-construct-marker-r3-2026-09-26`、rule:R3 record-only)**: PR #299 review 11 巡目の「C0 の live 実測率 (SR 採用率 / C0c 発動率 / MTF 一致率) は分岐が永続化されていないため導出不能」を閉じる — 以降の fill 行 reasons に `[SLTP_CONSTRUCT] sl=<preserve|sr|atr_nosr|atr_rrlow> clamp=<none|min|max> lowliq fastsl ct rn mtf_tp=<1.0|1.3> range_tp decl_sl_p sl_p decl_tp_p tp_p` と、promoted 送信経路で `[BROKER_TP] basis=<qh|…> mult=0.85 tp_p=…` が永続する。読み手 `tools/sltp_construct_readout.py` (件数・距離のみ)。**09-26 デプロイ前の fill #1〜#3 には付かない** — 制約付き BT (Codex queue `20260925-0300`) の C0 感度を live 実測率に差し替えるのは marker 付き live N が溜まってから。計装は値・gate に触れない (決裁肢 (a) の C0 免除フラグとは別物)

詳細: [[2026-09-24]] 発見 1・2

## 🟠 2026-09-27 更新: **live 制約付き BT (Python port) 実行 — harness 未検証、かつ「宣言 TP 5×ATR は canon の exit ではない可能性が高い」(aggregate payoff の算術 = 強い示唆、確定は TV 再走)**

- 実行: Codex queue `20260925-0300` を Claude が Python port (`tools/kalman_d7_live_constrained_bt.py`) で実行 (PR #302)。TV は CDP 接続不可・v17 canon Pine はリポジトリ不在 (TV slot 2026-05-21 上書き)。詳細 [[kalman-d7-live-constrained-bt-2026-09-27]]
- 🟠 **§0 (aggregate payoff の算術)**: 本頁 BT (WR 23.91% / PF 3.866 / Avg Win 122 vs Avg Loss 9.94 JPY) は aggregate payoff **12.3×** を要求する。各トレードの ATR が同じで全 loser が stop まで走るなら固定 TP 5×ATR / SL 1.5×ATR の上限は 3.33×。⚠️ **PR #302 review P1: ATR の entry 間異質性 (本 window の signal ATR は p80/p20 1.33、max/min 2.34) と 480 bars cap の早期クローズ loser があれば 3.33× を超え得るので「canon exit = flip」は確定ではない** — 12.3× を ATR 差だけで出すには winner/loser ATR 比 ≈3.7 (観測帯の外)、cap 経路なら loser 平均損失が stop の ≈36% (Massive tp5 走では CAP 決済 0 本) が要り、加えて本頁「winner 平均 458 bars」は 5×ATR TP の到達時間 (tp5 走 37 bars) と不整合 ⇒ **示唆は強いが、確定は TV 再走で winner ごとの entry ATR / exit 種別を読んでから** (queue `20260927-0300`)
- 🔴 **harness FAIL** (TV コスト基準): 走 0 の flip 変種 (N 60 / WR 18.3% / PF 1.99 / winner 373 bars) も tp5 変種 (N 74 / PF 1.49 / winner 37 bars) も canon を ±10% で再現しない (flip 定義 5 候補も全て ❌)。**走 0′〜5 の数値は引用禁止 — packet に載せるのは分解の順位・向き・exit 構造のみ**
- 順位 (両順序仮定・全 C0 what-if で不変): **C3/C4 (BE 0.8×ATR → trail 1.5/0.5) が edge を最も削る** (単独 -4.1 / -6.3、winner hold 中央値 25 → 6 bars、winner の 95% / 92% が壁時計 8h 内) ≫ C0 (SL 1.5→1.0×ATR / broker TP 0.85 / lowliq、Δ -3.8) > C6 近似 (参考)。**C1 (8h cap) は tp5 exit 上では正の寄与** (+1.8、切られた 10 本の大半が後で SL に落ちる) だが、**flip 形状の winner は壁時計 8h 内完結 0% (11 本の hold 65–168h) = flip edge は 8h cap・金曜クローズと両立しない**。C2 は小さく符号は積み方で変わる (累積 -0.4 / 単独 +0.7、C2 帰属は日曜 open fill 1 + 金曜 21:45 1 件のギャップ運、性質ではない — 夏時間は 21:00Z 閉場で 21:45Z クローズが日曜 open に deferred、日曜 open がギャップで stop を割れば SL_HIT に帰属)。C5 は連続パス近似で単独 +1.5 だが「SL 先」仮定では負 = **符号は順序仮定依存**、累積では BE/trail の後ろで 0 本
- 決裁 packet (10-08) への含意: **(a) は宣言 (tp5) が canon exit かを TV 再走で確定してから定義する**。flip なら (a) = flip exit + SL 1.5×ATR + 市場 bar 480 本 + **BE/trail 免除が最重要**、次に C0 免除、8h/金曜は外す (週末ギャップ露出・1 建玉 5 営業日拘束。夏時間の金曜クローズは元々日曜 open fill = ギャップ露出済み) / (b) = 「BT の無い戦略」として執行 QA 継続 / (c) は本 BT を根拠にしない。**harness を閉じる唯一の経路 = TV で v17 canon 再走 (user 操作の TV desktop 起動が前提)**
- 執行 QA: 09-26 デプロイ以降 LIVE fill 0 (週末)。`[SLTP_CONSTRUCT]` marker 付き fill が溜まったら C0 感度の live 実測率を差し替え

## 🔴🔴 2026-10-02 更新 (wiki-daily): **LIVE fill #4 #950042 — 本戦略 2 度目の storm、今回は族 A (同一価格 3,571 回)、+¥6 で決済**

| 項目 | 実測 (broker tx 950041〜957187、全数) |
|---|---|
| entry | 10-02 **00:20:10Z** USD_JPY BUY 1,000u @**158.018** (demo 158.016、slippage −0.2) |
| ON_FILL bracket | SL **157.865** (−15.3p) / TP **158.309** (+29.1p) ⇒ R:R 1.90。demo TP 158.360 (+34.4p) ⇒ broker TP = ×0.85 quick-harvest (09-25 節 4. の通り) |
| 平常 | 00:20→00:54 の 34 分は replacement 0 本 |
| storm | **00:54:46→01:57:46Z (63 分)**、`REPLACEMENT` **3,571** (+ `ORDER_CANCEL` 3,571 = **7,142 tx**)、間隔 median **0.790 s** (≈1.27 cycle/s)。**3,533 本 (98.9%) が 158.024** = entry +0.6p = BE |
| 2-writer 往復 | 01:22:10→01:22:52 の **42 秒**だけ 158.142–158.151 ⇄ 158.024 を 7 往復 (価格変化点 23 回)。158.151→158.024 は BUY の SL が **12.7p 下** = 単調性違反。自己約定はせず BE ループへ復帰 |
| exit | 最終 replacement の **6m39s 後**、02:04:25 `STOP_LOSS_ORDER` @158.024 = **+¥6.00** / demo **+0.8** `OANDA_SL_TP`、hold **1h44m** |
| MAFE | favorable **19.8p** / adverse 11.4p — +19.8p まで伸びた建玉を BE で返した (TP 29.1p 未達) |
| demo 累計 | **N=4 / 2W-2L / WR 50.0% / PnL −15.5 / EV −3.88** (`promo_ev` −3.88 一致、`promotion: pending`、`enabled: true`)、wf_h1 +1.85 / wf_h2 −9.6 |

- 🔑 **族 A が `daytrade` モードで出た** — 09-16 時点で族 A の観測 5 例は全て `usdjpy_carry_dip_accumulator` だった。本件で族 A も戦略非依存が確定し、09-11 節の「欠陥は戦略間で共有される trail / bracket 管理層にある」が族 A についても成立。純族 A の全数確定は #677402 (251 cycle) / #948647 (672) / **本件 (3,571、最大)** の 3 例
- 🔑 **終わり方は族 A 型** (ループが止まり、建玉は開いたまま、6m39s 後に SL タッチ) で、09-14 節で確定した族 B の自己約定とは別。族 A の停止条件 (09-16 節で未着手) は本件でも**同定できていない** — 01:57:46 に止まった理由を示す tx は無い
- 🔴🔑 **`storm_guard` は本件を 0 計上、かつ本建玉は `storm_guard.trades` に一度も登録されていない**。同じ map に 10-01 14:49 fill の EUR_GBP #950030 が 21:29Z 時点でも残っている ⇒ 状態は消えていない ⇒ **`daytrade` モードの SL 書き換えが guard の `modify_sl` 経路を通っていない (バイパス)** が最有力。09-30 の「deploy で guard 状態が消える」説は本件の説明にならない。**`STORM_GUARD_ENFORCE=1` にしても本件型は 1 本も止まらない**
- 🔑 **42 秒の往復は未決「SL 目標の 2-writer 競合 (trail vs BE)」の初の秒単位証拠**。trail が 158.14x を書き、BE writer が 158.024 を書き戻す。09-25 節 3. の overlay (ATR×0.8 で BE / ATR×1.5 後 ATR×0.5 trail) が同時に走った形と整合
- ⚪ 執行 QA (09-25 節「毎 fill で hold 時間・exit 種別・demo↔broker 差を追記」): hold 1h44m / `OANDA_SL_TP` (BE) / demo↔broker 差 0.2p (slippage 由来)。4 本の hold は 4h04m / 54m / 58m / **1h44m** — 全て 8h cap 内、BT の winner ride (~115h) はやはり発生していない。**本 fill も BT 検証の N には数えない** (estimand が違う)
- 🔴 **DD ledger は本件の +0.8 を計上せず** (`OANDA_SL_TP` 経路の欠落 4 例目) — [[2026-10-02]] 発見 4
- 🔑 **09-26 計装 `[SLTP_CONSTRUCT]` の本戦略 初 live 読み出し** (demo 行 `reasons`): `sl=atr_rrlow clamp=none lowliq=1 fastsl=0 ct=0 rn=0 mtf_tp=1.0 range_tp=0 decl_sl_p=19.0 sl_p=15.1 decl_tp_p=34.2 tp_p=34.4 entry_drift_p=0.2` + `[BROKER_TP] basis=qh mult=0.85 tp_p=29.3` ⇒ 09-25 節 4. の C0 分岐が実測で確定: **SR ベース SL は RR<1.0 で棄却され ATR×1.0 にフォールバック (`atr_rrlow`)、低流動性 +0.2×ATR (`lowliq=1`、0 UTC entry) が掛かり、宣言 SL 19.0p → 置かれた SL 15.1p**、MTF TP ×1.3 は非発動 (`mtf_tp=1.0`)、broker TP は quick-harvest ×0.85 で 29.3p (broker 実測 +29.1p と一致)。N=1 の分岐観測であり C0 感度の「率」はまだ出せない (marker 付き live N が溜まってから)

詳細: [[2026-10-02]] 発見 1 / [[usdjpy_carry_dip_accumulator]] / [[project_weekend_market_halted_retry_storm_2026_09_07]]

## 🔴 2026-10-05 更新 (wiki-daily): **LIVE fill #5 #1027829 — 本戦略 3 度目の storm (族 A 主体、5,198 回 / 1h27m)、BE +¥6 で決済。`storm_guard` に初登録 (捕捉率 63.5%) ⇒ 10-02 節の「`daytrade` writer はバイパス」を訂正**

| 項目 | 実測 (broker tx 1027828〜1056482、全数) |
|---|---|
| entry | 10-05 **03:01:58Z** USD_JPY BUY 1,000u @**157.960** (demo 157.961、slippage −1.0)。宣言 SL = entry − 1.5×ATR = 157.779 / TP = entry + 5.0×ATR = 158.610 |
| ON_FILL bracket | SL **157.761** (−19.9p) / TP **158.514** (+55.4p)。broker TP = demo 158.610 × 0.85 |
| 平常 | 03:01→03:44 の 42 分は replacement 0 本 |
| storm | **03:44:03→05:11:07Z (87 分)**、`REPLACEMENT` **5,198** (10,396 tx)、median **0.881 s**。**1,897 本連続 + 計 2,434 本 (46.8%) が 157.969** = entry+0.9 = BE (族 A)、04:18 以降 trail が 158.067〜**158.137** を往復 (価格 103 種、変化点 1,304、up 693 / down 611、BE への reset 2 回) |
| exit | ループ停止 (05:11:07) の **3m35s 後**、05:14:42 `STOP_LOSS_ORDER` @157.966 = **+¥6.00** / demo **+0.5** `OANDA_SL_TP` BE、hold **2h13m** |
| MAFE | favorable **21.1p** / adverse 0.0 — +21.1 まで伸びた建玉を BE で返した (10-02 #950042 の 19.8p と同型、TP 55.4p 未達) |
| 並行 | 同時刻に `usdjpy_carry_dip_accumulator` #1022861 も storm 中 (02:17→05:56)。**両建玉の trail 上限が 158.137 で一致** ⇒ trail 目標は USD_JPY の共有価格系列 (高値 − 固定オフセット) |
| demo 累計 | **N=5 / 2W-2L-1BE / WR 40.0% / PnL −15.0 / EV −3.0** (`promo_ev` −3.0、`promotion: pending`、`enabled: true`)、wf_h1 +1.85 / wf_h2 −6.23 |

- 🔴🔑 **10-02 節の訂正**: 本建玉は `storm_guard.trades` に `6f513c08-d21` として登録され (`sent_total` 3,301 / breaker 3,251 / deadband 10 / idempotent 33 / monotonic 6 / `tripped: true` / `confirmed_sl` 157.969)、`daytrade` モードの SL writer も guard 経路を**通っている**。10-02 の #950042 が未登録だったのは「バイパス」ではなく、guard が本件まで何も計上していなかった (`totals.evaluated` 0 → 10,041、`engine_pid` 130 不変) ため。ただし捕捉率は **63.5%** (5,198 中 3,301) で残り 36.5% は別 writer ⇒ **2-writer 競合の初の定量化**。`enforce: false` のため block 0
- ⚪ 執行 QA (09-25 節): hold 2h13m / `OANDA_SL_TP` (BE) / demo↔broker 0.1p 差。5 本の hold は 4h04m / 54m / 58m / 1h44m / **2h13m** — 全て 8h cap 内、BT の winner ride (~115h) は依然未発生。本 fill も BT 検証の N には数えない
- 🔴 DD ledger は +0.5 を**未計上** (`OANDA_SL_TP` 欠落 6 例目) — [[2026-10-05]] 発見 5
- ⚪ 同日、本戦略が primary で勝った bar の secondary emit `kalman_d7_ema75_break` が初 LIVE fill #957198 (10-02 19:09Z) で**週末 `MARKET_HALTED` リトライ storm** (32,821 回 / 47h) を起こし、demo +3.0 ↔ broker −¥147 の符号反転 — [[kalman-d7-ema75-break]] / [[2026-10-05]] 発見 1

詳細: [[2026-10-05]] 発見 2 / [[usdjpy_carry_dip_accumulator]] / [[project_weekend_market_halted_retry_storm_2026_09_07]]

## 📋 2026-10-07 更新: **disposition packet 起票 (registry 10-08 期日の成果物) — [[kalman-d7-live-exit-disposition-packet-2026-10-07]]**

- harness FAIL のため数値はゼロ、順位のみ (C3/C4 ≫ C0 > C6 近似 > C5 ≈ C2、C1 は canon exit 形状に依存)。決裁肢 (a) 宣言復元 [TV canon 再走で exit 種別確定が先、Rule 1] / **(b) 現状維持 + 執行 QA + R2 [推奨・既定]** / (c) shadow 降格 [実現損失根拠なし]。
- live fill 3 variant **6 本** (po_dn_flip 5 / ema75_break 1、09-10〜10-05) = R2 6/10。winner ride 形状の fill 0 (8h cap で構造的に不可能)。
- user 返答期限 11-30 (統合パケット D7 と同時)。registry: `kalman-d7-live-exit-spec-mismatch-disposition` resolved → 後継 `kalman-d7-live-exit-disposition-user-decision` (11-29)。
## 🔴🔴 2026-10-13 更新 (wiki-daily 12:01Z、10-08〜10-13 を一括): **LIVE fill #6〜#8 — #1211263 が本戦略最大の storm (20,948 回 / 7.6h、族 A 主体) の末 `MAX_HOLD_TIME` +¥56、#1208876 は 25 分で SL_HIT −¥201、#1098462 は純族 A 349 回で BE +¥8。N=8、EV −3.64**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#1098462** | 10-08 07:01:57 | 158.206 (signal 158.199) | 157.981 (−22.5p) / 158.456 (+25.0p) | 10-08 10:20:04 `STOP_LOSS_ORDER` @158.214 (BE+0.8) | **+¥8** | +0.8 `OANDA_SL_TP` | 3h18m |
| **#1208876** | 10-09 08:31:43 | 158.313 | 158.113 (−20.0p) / 158.500 (+18.7p) | 10-09 08:57:20 `STOP_LOSS_ORDER` @158.112 | **−¥201** | −20.0 `SL_HIT` | **25m** |
| **#1211263** | 10-09 09:16:17 | 158.182 (signal 158.175) | 158.104 (**−7.8p**) / 158.571 (+38.9p) | 10-09 17:16:16 `MARKET_ORDER_TRADE_CLOSE` @158.238 | **+¥56** | +5.1 `MAX_HOLD_TIME` | 8h00m |

- 🔴🔴 **storm 4・5 度目 (本戦略)**: #1098462 は 07:01→10:07Z に **349 回全て 158.214** = 純族 A (10-02 #950042 型)。#1211263 は 09:16→17:15Z に **20,948 回** — 158.195 (BE+1.3) に **11,903 回**、最長同値 run **3,705**、上 1,604 / 下 1,598 (反転 922)、84 価格 = 族 A 主体に B 往復が混じる。終端は 8h hold cap の market close (自己約定なし)。#1208876 は storm なし (25 分で SL)
- 🔴 `storm_guard` 0 計上 (deploy 2 回で状態消失、[[2026-10-13]] 発見 1)。`MARKET_ORDER_REJECT` (`TRADE_DOESNT_EXIST`) 10-09 08:57:21 = #1208876 の broker SL 約定 1 秒後に demo が close を送った競合 (無害)
- 🆕 **ON_FILL SL 幅が 7.8 / 20.0 / 22.5p と散る** (#1211263 は −7.8p で他の 1/3) — carry_dip と同じ「SL のみボラ連動」型かは N=8 で未判定、記録のみ。TP も +18.7 / +25.0 / +38.9p で可変
- ⚪ 執行 QA: hold 3h18m / 25m / **8h00m (cap 到達、本戦略初)**。MAFE favorable 9.2 / 0.7 / **23.9p** — #1211263 は +23.9 まで伸びて +5.1 で返した (10-02 19.8p / 10-05 21.1p と同型、TP 38.9p 未達)。demo↔broker 3/3 符号一致、差 ≤0.5p
- 🔴 DD ledger: #1098462 `OANDA_SL_TP` +0.8 **未計上** (欠落 7 例目)、#1208876 −20.0 / #1211263 +5.1 は計上
- **累計**: demo **N=8 / 4W / WR 50.0% / PnL −29.1 / EV −3.64** (`promo_ev` −3.64 一致、`promotion: pending`、`enabled: true`)、wf_h1 −3.88 / wf_h2 −3.40、Wilson 21.5 / BF 12.1。本窓 broker −¥137 (+8 −201 +56)。registry `t9-kalman-d7-live-n10-ev-check` (期日 12-09) の N≥10 まで **あと 2 fill**、現状 EV<0。`kalman-d7-live-exit-spec-mismatch-disposition` は期日 10-08 経過 (cloud の kalman live exit disposition packet での処理有無は未確認)
- 詳細 [[2026-10-13]] 発見 1 / 発見 2


## 🟢🔑 2026-10-15 更新 (wiki-daily 06:36Z): **LIVE fill #9 #1254177 — trail が勝ちを確保した本戦略初例 (+¥157 / demo +15.6、MAFE favorable 27.2p)、storm は 11 秒 15 回 (族 B 小規模)、`storm_guard` 15/15 捕捉 + 決済後の失敗送信 125。N=9、EV −1.5 — `t9-kalman-d7-live-n10-ev-check` まであと 1 fill**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1254177** | 10-14 10:01:29 | 158.468 (signal 158.467) | 158.269 (−19.9p) / 158.730 (+26.2p) | 10-14 12:30:16 trail `STOP_LOSS_ORDER` @158.625 | **+¥157** | +15.6 `OANDA_SL_TP` | 2h29m | **27.2** / 6.7 |

- 🟢 **trail が勝ちを確保**: MAFE favorable 27.2p のうち 15.6 を確保 (宣言 TP 158.777 = +30.8p / broker TP 158.730 は未達)。従来 5 本の決済形は BE+0.5〜1.3 へ返す (#950042 / #1027829 / #1098462) か `MAX_HOLD_TIME` (#1211263) か SL_HIT (#1208876) で、**+10p 超の trail 決済は本戦略初**
- 🔑 **storm (本戦略 6 度目、最小)**: 12:30:05→12:30:16Z の **11 秒に `REPLACEMENT` 15 回**、価格 12 種 (158.603〜158.646)、上 8 / 下 6 = 族 B の trail⇄BE 往復 (非単調 6)、直後 12:30:16.6 に SL 約定 @158.625。`storm_guard.trades["f0974f77-89c"]` = `sent_total` **140** / `failed_total` **125** / `breaker` 90 / `deadband` 10 / `monotonic` 18 / `idempotent` 2 / `tripped` true、`confirmed_sl` 158.628 ⇒ 成功 15 = broker 15 (**捕捉率 100%**)、失敗 125 は SL 約定後も writer が modify を送り続けた分 (broker に対応 tx なし = HTTP エラー、推定)。10-05 #1027829 の 63.5% と対照 ([[2026-10-15]] 発見 1)
- ON_FILL SL −19.9p (本戦略 4 本で 7.8 / 19.9 / 20.0 / 22.5p)、TP +26.2p (18.7〜38.9p)。demo↔broker 符号一致、差 0.1p (entry 158.469 / exit 158.625)
- 🔴 DD ledger: `OANDA_SL_TP` +15.6 **未計上** (欠落 11 例目)
- **累計**: demo **N 9 / 5W / WR 55.6% / PnL −13.5 / EV −1.5** (`promo_ev` −1.5 一致、`promotion: pending`、`enabled: true`)、wf_h1 −3.88 / wf_h2 +0.40、Wilson 26.7 / BF 15.7。本窓 broker +¥157。registry `t9-kalman-d7-live-n10-ev-check` (期日 12-09) の N≥10 まで **あと 1 fill**、現状 EV<0 — 判定時の estimand (demo EV / broker EV) を事前固定すること (未決 15)。`kalman-d7-live-exit-disposition-user-decision` (11-29) は origin 版カードの 10-07 節に記載 (ローカル未反映)
- 詳細 [[2026-10-15]] 発見 1 / 発見 2


## 🟢🔴 2026-10-29 更新 (wiki-daily 12:00Z 再実行 — 座礁救出 9 例目、autopilot 11-03 が移植): **LIVE fill #10 #1346976 — BE+1.1 で +¥11 / demo +0.8、`REPLACEMENT` 1 回 / storm 0 = PR #346 後の live trail 2 例目 (本戦略初)、`storm_guard` 1:1。N=10 到達、EV −1.27 < 0 ⇒ `t9-kalman-d7-live-n10-ev-check` の pre-reg 条件 (N≥10 ∧ EV<0 → 0.1x 降格 R2) が成立、執行は autopilot / user**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1346976** | 10-29 10:16:13 | 157.975 (signal 157.95、demo 157.978、slippage 2.8p) | 157.778 (−19.7p) / 158.274 (+29.9p) | 10-29 11:02:10 `STOP_LOSS_ORDER` @157.986 (BE+1.1、10:34:58 に 1 回置換) | **+¥11** | +0.8 `SL_HIT` | 46m | 7.0 / 1.6 |

- 🟢 **storm なし**: broker tx は `CLIENT_REQUEST_REPLACED` + `STOP_LOSS_ORDER REPLACEMENT` の 1 組 (10:34:58.066Z、fill の 18m45s 後) だけ。本戦略の過去の BE 返し / trail は全て storm 下 (3,571 / 5,198 / 349 / 20,948 / 15 回) だった ⇒ **PR #346 (LIVE SL の DB persist、10-21 deploy) の修復が carry_dip 以外でも効いた初証拠** (10-23 carry_dip #1346967 と合わせ N=2、[[2026-10-29]] 12:00Z 発見 1、O-2026-10-29-2 の予測を満たす 1 例目)
- 🔑 `storm_guard` totals evaluated 1 / sent 1 / failed 0 / idempotent 0 / monotonic 0 = broker 1:1 (全数捕捉 5 例目)。05:14Z (PR #354 registry JSON deploy) の状態消失 6 例目の**後**に登録された新状態。DB `sl` 157.986 == broker、`sl_initial` 157.778 = ON_FILL SL (本戦略で初めて新列が入った LIVE 行)、demo exit = broker 0.0p
- 🆕 **SL 構築**: `[SLTP_CONSTRUCT] sl=sr clamp=max decl_sl_p=11.5 sl_p=20.0 decl_tp_p=38.2 tp_p=35.4 entry_drift_p=2.8` — 宣言 1.5×ATR = 11.5p (157.835) が SR basis 157.791 で **20.0p へ拡張** (carry_dip の「宣言 150p → 切り詰め」と逆向き)。`[BROKER_TP] basis=qh mult=0.85 tp_p=29.6` ↔ broker TP 158.274 整合。ON_FILL SL 幅は 5 本で 7.8 / 19.9 / 20.0 / 20.0 / 22.5p
- ⚪ 決済後レース: broker SL 約定の 0.41 s 後に demo `TRADE_CLOSE` → `MARKET_ORDER_REJECT` `TRADE_DOESNT_EXIST` (本戦略 2 例目、10-09 #1208876 の 1 s と同型、無害)。regime `RANGE` / hmm ranging 0.672 agree、mtf `range_tight` / `squeeze`、`[LIVE_PROMOTE_EMIT] score=4.00 (primary=dt_bb_rsi_mr won)`
- 🔴 DD ledger: `SL_HIT` +0.8 は**計上** (`dd_pips` 1334.5 → 1333.7、「SL_HIT のみ計上」規則 16 例目)
- **累計**: demo **N 10 / 6W / WR 60.0% / PnL −12.7 / EV −1.27** (`promo_ev` −1.27 一致、`promotion: pending`、`enabled: true`)、wf_h1 −3.0 / wf_h2 +0.46、Wilson 31.3 / BF 19.1。risk `strategy_kelly` `insufficient` (n 7)、DSR 0.1519 (n 7)。本窓 broker +¥11、10 本の broker 合計 −¥202 (#893181/89 −245、#950042 +6、#1027829 +6、#1098462 +8、#1208876 −201、#1211263 +56、#1254177 +157、#1346976 +11; storm 4 の #859468 は別表)。🔴 **registry `t9-kalman-d7-live-n10-ev-check` (`live_count_decision`、`n_decide` 10、prefix `kalman_d7`、期日 12-09): N≥10 到達、EV<0** (po_dn 単独 N 10 / −1.27、prefix 合算 N 11 / −0.88、broker 基準も負) ⇒ 約束された「Live N≥10 時点で EV<0 なら 0.1x へ降格 (R2)」の執行判断は autopilot / user、estimand (demo / broker) の事前固定は未決 15 のまま。本 run は記録のみ
- 詳細 [[2026-10-29]] 12:00Z 再実行 発見 1

## 🔻 2026-10-30 更新 (autopilot、rule:R2): **LIVE fill #11 #1346985 (10-29 18:52Z、ON_FILL SL 157.862 で 20:01Z `SL_HIT` −10.8 / −¥105、hold 1h09m、`REPLACEMENT` 0) で po_dn 単独 N=11 / prefix N=12 — pre-reg R2 ゲート成立 → live 停止を執行**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold |
|---|---|---|---|---|---|---|---|
| **#1346985** | 10-29 18:52:48 | 157.966 | 157.862 (−10.4p) / 158.098 (+13.2p) | 10-29 20:01:39 `STOP_LOSS_ORDER` @157.861 (ON_FILL SL、置換 0) | **−¥105** | −10.8 `SL_HIT` | 1h09m |

- 決済後 0.6 s に demo `TRADE_CLOSE` → `MARKET_ORDER_REJECT` (本戦略 3 例目、無害 race)。ON_FILL SL 幅 −10.4p は 6 本で 7.8 / 10.4 / 19.9 / 20.0 / 20.0 / 22.5p。`storm_guard` は本 fill で evaluated 0 (置換なし)
- **累計 (clean live、prefix kalman_d7 × USD_JPY、since 08-09)**: demo **N 12 / 8W / WR 66.7% / Σ −20.5p / EV −1.71p** (po_dn 単独 N 11 / Σ −23.5 / EV −2.14)、broker realized **Σ −¥363 ≈ −3.0p/fill** (po_dn 単独 −¥216)。4 基準全て負 = estimand 不変 → registry `t9-kalman-d7-live-n10-ev-check` **resolved 10-30**、LOCK 09-01 §R2 の「live 停止」を code pin で執行 (env は autopilot から変更不可のため)。詳細・敵対的検査・再 live 化条件: [[kalman-d7-r2-live-stop-2026-10-30]]
- 停止の原因仮説 = exit 仕様非同期 (BT WR 23.9% / W/L 12.3× の payoff 型 ↔ live WR 66.7% / payoff 0.32 の BE 返し型、12 本中 宣言 TP 到達 0)。user 決裁 `kalman-d7-live-exit-disposition-user-decision` (11-29) は「再 live 化 R1 + exit 仕様」として読む

## 🔻🔴 2026-11-02 更新 (wiki-daily 12:33Z — 座礁救出 9 例目、autopilot 11-03 が移植、10-29 12:00Z 以降を一括): **LIVE fill #11 #1346985 — ON_FILL SL −10.4p に 1h09m で到達 (−¥105 / demo −10.8 `SL_HIT`、`REPLACEMENT` 0 = trail 未起動)。N=11 / EV −2.14 ⇒ autopilot 10-30 が PR #357 で LOCK 09-01 §R2 の live 停止を code pin `_KALMAN_D7_R2_LIVE_STOP = True` で執行 (registry `t9-kalman-d7-live-n10-ev-check` resolved 10-30)。gate 成立 (10-29 11:02Z) → 本 fill (18:52Z) → 停止 deploy (10-30 03:24Z) の latency で 1 fill 通過**

| fill | entry (UTC) | entry | ON_FILL SL / TP | exit | broker | demo | hold | MAFE fav / adv |
|---|---|---|---|---|---|---|---|---|
| **#1346985** | 10-29 18:52:48 | 157.966 (signal 157.952、slippage 1.4p、spread 0.8) | 157.862 (**−10.4p**) / 158.098 (+13.2p = demo tp 158.124 × 0.85) | 10-29 20:01:39 `STOP_LOSS_ORDER` @157.861 (ON_FILL SL、置換 0) | **−¥105** | −10.8 `SL_HIT` (`LOSS`、R −1.04) | 1h09m | 1.6 / 10.8 |

- 🔻 **trail / BE writer は未起動** (fav 1.6p で逆行)。`sl` == `sl_initial` 157.862、`storm_guard` evaluated 0 = 整合。exit 型は「ON_FILL SL 到達 (置換 0)」= 本戦略 #1208876 (10-09) に続く 2 例目。demo exit 157.858 vs broker 157.861 = 0.3p
- ⚪ 決済後レース 4 例目 (本戦略 3 例目): broker SL 約定 0.36 s 後に demo 自前監視が close、0.41 s 後に `MARKET_ORDER_REJECT` `TRADE_DOESNT_EXIST` (#1346990)。無害
- 🆕 ON_FILL SL 幅は 6 本で 7.8 / **10.4** / 19.9 / 20.0 / 20.0 / 22.5p、TP 13.2 / 18.7 / 25.0 / 26.2 / 29.9 / 38.9p。`[SLTP_CONSTRUCT]` marker は `/api/demo/logs` 窓外で未読。regime `RANGE` ADX **10.8** / hmm ranging 0.650、`close_analysis` に「⛔ ADX11<12 レンジ相場 (シグナル減衰)」= 減衰条件下で LIVE 送信 (score 減衰は LIVE gate に効かない可能性、`LIVE_EXCEPTION_BYPASS` 所属、記録のみ — 未決 25)
- 🔑 **R2 live 停止 (PR #357、autopilot 10-30、rule:R2)**: 根拠 = clean live prefix `kalman_d7` × USD_JPY (since 08-09) **N 12 / demo Σ −20.5p / EV −1.71p**、broker realized **Σ −¥363**、po_dn 単独 N 11 / Σ −23.5 / EV −2.14 (4 基準全て負 = estimand 不変、未決 15 の事前固定問題は結果に影響せず)。撤退経路 env `KALMAN_D7_LIVE_ENABLE=0` は autopilot から変更不可 (classifier) のため `_kalman_d7_live_override_applies()` を code で False 固定 (`tests/test_kalman_d7_r2_live_stop_2026_10_30.py`)。shadow 蓄積は継続 (原則 3)。`strategy_status` は `enabled: true` / `promotion: pending` のまま (pin は表示に出ない)。詳細 (origin): [[kalman-d7-r2-live-stop-2026-10-30]] / 再 live 化 = R1 user 決裁 `kalman-d7-live-exit-disposition-user-decision` (11-29、「再 live 化 R1 + exit 仕様」として読む)。停止の原因仮説 = exit 仕様非同期 (BT WR 23.9% / payoff 12.3× ↔ live WR 66.7% / payoff 0.32、宣言 TP 到達 0/12)
- 🔑 **gate → 執行 latency** (O-2026-11-02-2、[[daily-observations-2026-11]]): 条件成立 10-29 11:02Z → 本 fill 18:52Z (7h50m) → 停止 live 10-30 03:24Z (8h32m) = 16h22m の窓で 1 fill (−¥105)。engine 内 latch (`price_shock_rev_auto_demotions` 型) が本戦略には無い
- 🔴 DD ledger: `SL_HIT` −10.8 は**計上** (`dd_pips` 1333.7 → 1344.5、規則 17 例目)
- **累計**: demo **N 11 / 6W / WR 54.5% / PnL −23.5 / EV −2.14** (`promo_ev` −2.14 一致)、wf_h1 −3.0 / wf_h2 −1.42、BF 17.2。risk 30d n 7 / Sharpe −0.100 / DSR 0.0 / `strategy_kelly` insufficient。本窓 broker −¥105。本 card の 10-29 節ベースの po_dn 11 本合計 **−¥307** (autopilot card の −¥216 / prefix −¥363 とは集計範囲が異なる、照合未実施)。**live は停止中** — 以後の本 card 更新は shadow 側 N のみ
- 詳細 [[2026-11-02]] 発見 1

## 2026-11-30 wiki-daily 12:00Z — risk 30d 窓から live 2 本が窓抜け (n 7 → 5、本戦略 0 本残存)、shadow 3 本 +17.6 (記録のみ、live 停止中)
- risk `effective_date_from` 10-27T12:49:01 → **10-31T12:00:29**: 本 card の **#1346976 (10-29 10:16Z fill) / #1346985 (10-29 18:52Z fill) が 11-28 に窓抜け** (出 2 / 入 0) ⇒ 30d risk 集計は carry_dip 5 本のみ (`by_instrument` USD_JPY、`correlation.strategy_names` に本戦略なし)。全体 Kelly half 0.0802 → 0.1349 / DSR 0.527 の変化は本戦略 2 本 (−¥105 等) の窓抜けによる artefact。realized **N 11 / −23.5 / EV −2.14 不変** (promo_ev −2.14)
- shadow (R2 live 停止 PR #357 以降の shadow 簿): 本窓 **3 本 +17.6 (3W)** = `daytrade` USD_JPY BUY 11-27 05:00Z → 07:19Z +0.8 / 11-30 05:06Z → 05:50Z +0.2 / 06:01Z → 06:33Z **+16.6** (全て `SL_HIT` = trail)、audit skipped `shadow_tracking` 3 行 (id 20957 / 21018 / 21019)。outcome は live 再開判定に使わない (記録のみ)
- registry **`kalman-d7-live-exit-disposition-user-decision` 期日 11-29 到来** (user 無回答 = D7 (b) 現状維持が既定)、origin registry では active のまま (autopilot 沈黙 3.3 d、11-30 時点で未 resolve = [[2026-11-30]] 未決 48)。詳細 [[2026-11-30]] LIVE 節

## 2026-12-02 wiki-daily 01:58Z — registry `kalman-d7-live-exit-disposition-user-decision` を autopilot 12-01 が **既定 (b′) 停止継続で resolve** (PR #393)、shadow 2 本 −8.1 (記録のみ、live 停止中)
- autopilot 12-01 03:39〜03:57Z (PR #393、rule:R3 記録のみ): user 返答は 10-29〜12-01 の KB / PR / origin に無し → packet §7 に **(b′) 停止継続** (10-30 R2 執行済、N=12 凍結) を記録、resolved。同 PR で `integrated-decision-packet-d1-d12-user-response` も無回答既定 (D7 (b′)) で確定、`hourblock-class-exempt-r2-rollback` は live N=8 < 10 で stale review (8 行 = carry_dip 4 / 本戦略 3 / ema75_break 1、kalman は 10-30 停止で以後到達不能 → 残経路 carry_dip のみ、deadline 2027-03-01)、Codex queue `kalman-d7-v17-canon-tv-harness` SLA waiver → 2027-02-28 ((a′) 再 live 化 R1 の先行条件)。前 run 未決 48 は ✅ 解消
- shadow (R2 live 停止 PR #357 以降の shadow 簿): 本窓 **2 本 −8.1 (0W)** = `daytrade` USD_JPY BUY 11-30 19:02Z **−7.8 `SL_HIT`** / 12-01 11:04Z −0.3 `SIGNAL_REVERSE`、audit skipped 2 行 (21050 / 21090)。realized **N 11 / −23.5 / EV −2.14 不変**。risk 30d 窓 (11-02〜) に本戦略 0 本 (11-28 窓抜け済)。outcome は live 再開判定に使わない
- 周辺: 状態消失 21 例目 (PR #393 deploy 12-01 03:55:50Z、[[storm-guard-design-2026-09-22]] 追補 7.11)、同 deploy で learner blacklist `[]` 6 周期目。詳細 [[2026-12-02]] LIVE 節
