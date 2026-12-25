# WS3 T11 — sr_anti_hunt_bounce × USD_JPY 1 回限り OOS スクリーン verdict (rule:R1、2026-12-25)

**起案**: 2026-12-25 autopilot (金曜、祝日 Tokyo 午後、固定日ゼロの run)。**Status**: §1 事前宣言 2026-12-25T06:32:31Z (verdict 実行前に固定) → §3 verdict。
**pre-reg (不変)**: [[ws3-t10-t11-entry-quality-diagnosis-2026-07-11]] §2-3 — 「shadow N≥30 到達で round-1/round-2 と同一の OOS スクリーン (非診断窓での ratio 再計測 + block bootstrap + BH-FDR + first-touch EV レグ + ナイフエッジ3点) の 1 回限り検証枠」。registry `ws3-t11-anti-hunt-usdjpy-recheck` (shadow_count_decision、since 2026-07-11、n_decide 30、deadline 2027-01-31)。
**関連**: [[ws3-asymmetry-oos-prereg-2026-07-09]] (round-1 判定器) / [[ws3-round2-explore-prereg-2026-07-10]] §2(ii)/§3 (EV レグ・凍結 grid) / [[ws3-stage2-barrier-ev-prereg-2026-07-09]] §5 (ナイフエッジ) / [[roadmap-v2.3-payoff-friction-repair]] T11 行 / [[sr-anti-hunt-bounce]] (SHADOW_DEMOTED 2026-04-28)。

## 0. なぜ今日か (動機の記録)

- registry の監視器は **12-06 に N≥30 で TRIGGERED** (cell_deepdive 12-13 §: 33 → 37、「one-shot OOS screen flagged as due on 12-06 has not been executed; every week of further accrual past n_decide is optional-stopping drift」)。12-02 session は本 entry を「user 決裁点 (R1)」に束ねたが、pre-reg の文言は **判定の執行 = 機械スクリーン (round-1/2 は claude 直接実行)** で、user 決裁は PASS 後の stage-2 型 pre-reg 起案からである ([[ws3-round2-explore-prereg-2026-07-10]] §3 分岐と同型)。= Claude 単独で執行可能な R1 verdict が 19 日間放置されていた。
- 本日は固定日ゼロ (次 12-29) で、放置を延ばすほど宣言 N (30) からの optional-stopping 乖離が増える (12-25 時点で監視器 count 38)。データ駆動 (監視器 TRIGGERED + deepdive の指摘)、感情的動機なし。
- 本 verdict は **shadow/live 構成を変えない** (4 原則 #3: shadow 蓄積は削らない。本セルは 2026-04-28 から SHADOW_DEMOTED で live 送信なし)。

## 1. 事前宣言 (2026-12-25T06:32:31Z、verdict 実行前に固定 — 以後変更禁止)

### 1.1 標本 (OOS)
- **母集団** = 本番 DB `/api/demo/trades` (監視器 `fetch_trades_window(since=2026-07-11)` と同一経路) の `entry_type=sr_anti_hunt_bounce ∧ instrument=USD_JPY ∧ is_shadow=1 ∧ closed (pnl_pips 非 null) ∧ dedup_violation≠1` = **unique N** (方向 pooled — 診断セルも pooled 13 BUY / 6 SELL)。監視器の count (全方向・dedup 込み) は contract count として併記するが判定には使わない (2026-08-18 契約: dedup 重複は独立観測でない)。
- **なぜ shadow forward か**: 探索窓 (365d baseline 2025-07-08〜2026-06-07、診断窓除外) の外側で、round-1/2 が消費した OOS-1 (2024-07-07〜2025-07-07) とも重ならない **未消費窓**。OOS-1 BT の同セルは N=8 (`ws3_mfe_scan_2026_07_oos_2024_2025.json`) で N≥30 床に届かず判定資格がない → 記述のみ (§3.4)。pre-reg が「shadow N≥30 到達で」と shadow 蓄積を trigger にしたのは、この forward 標本を判定に使う意図と読む。
- **凍結**: `tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py --freeze` が行を `raw/bt-results/ws3_t11_anti_hunt_usdjpy_oos_entries.json` に保存 (sha256 付き、判定統計ゼロ)。verdict は凍結ファイルだけを読む (sha 不一致なら判定しない)。

### 1.2 価格系列と entry bar
- Massive 15m parquet (主 checkout `data/cache/massive/USD_JPY_15m.parquet`、末尾 2026-12-24 05:15Z、12-24 refresh 済)。
- **entry bar = entry_time を含む bar** (start ≤ ts、`searchsorted(side=right)−1`)。shadow は bar 内約定なので BT の「signal bar の次バー = entry bar」に対応するのは ts を含む bar 自身。forward 窓は round-1 `forward_mfe` と同形で [pos, pos+H] の H+1 bars。感度 (記述のみ、判定不使用): entry bar を次バーに取った h24 ratio を併記。
- **ep = shadow fill 価格** (`entry_price`)。ep が entry bar の [Low−3p, High+3p] の外は feed 不整合として `recon_fail` (除外、件数を記録)。recon_fail が母集団の **10% 超なら verdict = INVALID** (判定しない、fail-loud)。

### 1.3 主 horizon
- **H = 24 bars (6h)** = 探索窓の主張「ratio 1.71 (h24-48)」が立つ horizon、round-1 の既定 primary。h6/12/48/96 は記述 (持続性の確認)。

### 1.4 判定 (全充足で PASS、1 つでも欠ければ FAIL)
- **(A) ratio レグ** (round-1 判定器 `tools/ws3_oos_verdict.py::cell_stats` を import 流用): point ratio = median(MFE_24)/median(MAE_24) **≥ 1.2** ∧ 日次ブロックブートストラップ (B=10,000、seed=20260709) p = P(ratio ≤ 1) **≤ 0.10** (BH-FDR q=0.10、**m=1** ⇒ p≤q) ∧ **unique N ≥ 30**。
- **(B) EV レグ** (round-2 §2(ii)/§3(B) と同形): grid は **探索窓 (round-1 checkpoint、同セル N=19、H=24) の分位点 {50,75,90}** で凍結 = **TP {24, 35, 52} × SL {14, 21, 28} pips** (OOS で再アンカーしない)。first-touch sim (hold = 24 bars、同一バー TP+SL = SL 優先、timeout = 最終バー close、BE/Trail なし)、摩擦 **USD_JPY 2.14p RT** (round-2 §2b と同値)。**best 構成の 3×3 近傍平均 EV ≥ +0.5 p/t ∧ 隣接 (Manhattan 距離 1) 過半 EV > 0**。
- **ナイフエッジ** (stage-2 §5): 擬似反復 = 日次ブロック設計 + lag-1 ρ 記録 / 孤立格子点 = (B) 隣接過半 / fold 集中 = best 構成の時系列 3-fold + **LOFO > 0** (gate) / **EV' (timeout pnl→0、摩擦控除維持) ≥ 0** (gate)。

### 1.5 分岐 (事前固定)
- **PASS** → stage-2 型 barrier/EV pre-reg を起案 (**その段から user LOCK 承認**、autopilot は起案まで)。shadow 構成不変。
- **FAIL / INVALID** → registry resolve (FAIL は「探索窓の非対称は OOS で再現せず = 内部母集団の最後の細い糸も切れた」として T11 クローズ。INVALID は feed 不整合の修理後 1 回だけ再判定可 — 統計は見ていないので optional stopping に当たらない)。いずれも **shadow / live 構成不変** (SHADOW_DEMOTED のまま、4 原則 #3)。
- 本 verdict は 1 回限り。N の追加蓄積を待っての再判定はしない (optional stopping)。

## 2. 凍結記録 (--freeze、判定統計ゼロ)

- 実行: 2026-12-25 autopilot、`--freeze` (初回は `entry_type`/`instrument` を落として n_verdict 0 → tool 修正 + pin 追加 → 再 freeze。統計は未計算なので look 消費なし)。
- 監視器 count **38** (12-25、全方向・dedup 込み) / dedup_violation=1 **6** 除外 / open **0** / **unique N = 32** (BUY 30 / SELL 2)、entry_time 2026-07-13T17:31Z 〜 2026-12-16T16:31Z。
- 凍結 grid: 探索窓 N=19、ratio_h24 1.7113、**TP [24, 35, 52] / SL [14, 21, 28]**。rows sha256 `481a1d5dda4aeb61fae4674cdea98be74b06f0367c74b7ed69b4d0da2867862b`。

## 3. VERDICT (2026-12-25 06:32:37Z、機械判定): ❌ **FAIL — 7 gate 中 6 不通過 (通過は N≥30 のみ)**

**執行記録**: claude 直接実行 (`--verdict --parquet-dir <主 checkout>/data/cache/massive`)、凍結 06:31:29Z → 宣言 §1 06:32:31Z → verdict 06:32:37Z。 Codex P2 対応 (INVALID 早期 return + 次バー感度の両レグ展開、判定ロジック不変) 後に 06:55:30Z 再生成 — 主判定の全数値は bit-identical (seed 固定)。rows sha256 一致、**recon_fail 0 / 32** (ep が entry bar 範囲外 0 = feed 整合、INVALID 条件に非該当)。生値: `raw/bt-results/ws3_t11_anti_hunt_usdjpy_oos_2026_12.{json,md}`。

### 3.1 レグ A — ratio (H=24、unique N=32、21 取引日)

| 標本 | N | MFE p50 | MAE p50 | **ratio** | boot p = P(ratio≤1) | boot 5% CI | 判定 |
|---|---|---|---|---|---|---|---|
| 探索窓 2025-07-08〜2026-06-07 (診断) | 19 | 24.3 | 14.2 | **1.711** | — | — | (選抜標本) |
| **OOS shadow forward 2026-07-13〜12-16** | **32** | **8.85** | **18.2** | **0.486** | **0.819** | 0.179 | ✗ ratio<1.2 / ✗ p>0.10 |

- 探索窓の 1.71 は OOS で **0.49 に反転** (母集団中央 0.88 を大きく下回り、逆行優位側)。方向性エッジの再現なし。
- horizon 持続性 (記述): h6 0.58 / h12 0.63 / h24 0.49 / h48 0.44 / **h96 0.35** — horizon を伸ばすほど悪化 (探索窓の「持続型」と逆)。p(MFE≥15p) は 0.22→0.25→0.41→0.44→0.63 と上昇するが MAE が倍速で膨らむ (h96 MAE p50 50.1p)。
- 感度 (判定不使用、Codex P2 #1 対応で両レグに展開): entry bar を次バーに取る (= pre-fill 価格を完全除外) と h24 ratio **0.445** (結論不変)。pre-fill 露出の実測: entry_time − bar start は p50 **84.8 s** / p90 114.7 s / max **137.7 s** (32 件中 31 件が 120 s 以内) — shadow は closed-bar 評価直後に約定するため、entry bar 内の pre-fill 区間は 15 分 bar の ≤ 15%。
- lag-1 ρ (mfe−mae、entry 順) = −0.10 — 擬似反復による p の過小評価は示唆されない (そもそも p は 0.82)。

### 3.2 レグ B — 凍結 grid first-touch EV (hold 24 bars、摩擦 2.14p RT)

| config | tp24 | tp35 | tp52 |
|---|---|---|---|
| **sl14** | −4.64 | −2.96 | −2.87 |
| **sl21** | −5.48 | −3.46 | −3.06 |
| **sl28** | −4.90 | −2.19 | **−1.86** (best) |

- **9 構成中 正 0**。best tp52_sl28 = −1.86 p/t (TP 12.5% / SL 37.5% / timeout 50.0%)、3×3 近傍平均 **−2.65** (床 +0.5 ✗)、隣接正 **0/2** ✗。
- fold EV (時系列 3-fold、best 構成): **[+2.21, −5.69, −2.13]** → LOFO (最良 fold 除外) **−3.99** ✗。EV' (timeout pnl→0) **−6.14** ✗。pnl lag-1 ρ −0.09。
- 感度 (判定不使用): 次バー起点 (pre-fill 除外) の first-touch EV = **9 構成全負** (best tp52_sl28 −1.37、tp24 行 −4.8〜−5.5) — 両レグとも pre-fill 価格の有無で符号・gate 判定は動かない。

### 3.3 ナイフエッジ 3 点 (FAIL の質的確認)
1. **擬似反復**: 日次ブロック設計 (21 日) + lag-1 ρ 負〜ゼロ — クラスタ補正で p が下がる余地なし。
2. **孤立格子点**: 正の格子点が存在しない (0/9) — 探索窓分位点 grid のどこにも EV 化できる場所がない (lfr 型「ratio は再現するが EV 化不能」以前の段階 = ratio 自体が崩壊)。
3. **fold 集中**: 唯一の正 fold は第 1 fold (2026-07-13〜08 月前半、探索窓直後の 11 件) で +2.21、以降 2 fold は負 — 探索窓で見えた非対称が **時間的に減衰した** 形状 (optional stopping で早期に判定していれば偽 PASS の危険があった標本)。

### 3.4 記述 (判定不使用)
- **OOS-1 BT (2024-07-07〜2025-07-07) 同セル**: N=8 (<30、判定資格なし)、h24 MFE p50 29.9 / MAE p50 43.5 = **ratio 0.69** — 別窓でも 1.2 未満で、探索窓の 1.71 が例外だった側を支持。
- **実現 shadow pnl** (同 32 件、本番 exit スタック込み): **EV −2.43 p/t、WR 43.8%、累計 −77.6p** — R2 alert (30d N=10 EV −1.65) と符号整合。
- 監視器 count 38 ↔ unique 32 の差 = dedup_violation=1 の 6 行 (同 bar 重複コピー、独立観測でない)。

## 4. 解釈 (クオンツ判断)

- 探索窓の ratio 1.71 (N=19) は **選択バイアス + 小標本の上澄み**だった。母集団 63 セルの p90 が 1.19 の分布で N=19 の点推定 1.71 を拾う確率は小さくないし、round-2 の 5 セルも探索窓 EV スクリーンを通過した上で OOS で 4/5 が ratio 崩壊した ([[ws3-round2-explore-prereg-2026-07-10]] §8.3) — 本セルはその 6 例目で、同型の失敗。
- 本 verdict で **「現行シグナル母集団からの供給は尽きた」** ([[ws3-t10-t11-entry-quality-diagnosis-2026-07-11]] §3、round-2 OOS 0/5、[[friction-adjusted-ev-map-2026-07-07]]) は **四重に一致**。内部母集団に残っていた最後の「蓄積待ちの細い糸」が切れた = 供給ラインは外部仮説 (E1 / ECG / 第 9 次スキャン) のみ、という現行路線 ([[external-hypothesis-scan-2026-07-13]]) に反証なし。
- live 影響: ゼロ (本セルは 2026-04-28 から SHADOW_DEMOTED、live 送信なし、OANDA 401 中)。shadow 構成も不変 (4 原則 #3)。
- **測定の限界 (Codex P2 #1、記録)**: 主判定の entry bar は約定 bar 自身で、bar 内の pre-fill 区間 (≤ 137.7 s) の High/Low を含む = 厳密な post-entry 計測ではない (1m 足で bar 残部を再構成すれば厳密化できるが、ローカル 1m cache は 2026-05 で停止)。§1.2 で事前宣言した選択であり、次バー起点の感度 (ratio 0.445 / EV 全負) で両レグとも結論不変なので、事後に主判定を差し替えない (差し替えは post-hoc)。将来の shadow forward スクリーンは **次バー起点を主判定として宣言する**のが筋 (pre-fill を構造的に排除、post-entry 15 分を失うだけ)。
- **プロセス教訓** (lesson 化はしない、本文書 §0 に記録): registry の TRIGGERED 行を「R1 = user 決裁」と一括りにすると、**user 決裁は昇格段にしか無い pre-reg の verdict 執行まで止まる**。TRIGGERED の読み方: `shadow_count_decision` の「EV 判定を実施せよ」は Claude の機械判定 (round-1/2 と同じ)、user 決裁は PASS 後の LOCK 起案。12-02〜12-25 の 19 日放置はこの誤読。

## 5. 処分 (§1.5 の固定分岐 = FAIL)

- registry `ws3-t11-anti-hunt-usdjpy-recheck` → **resolved 2026-12-25** (`active: false`、resolution = 本文書 §3)。
- roadmap v2.3 T11 行に verdict を追記 (T11 = **クローズ**、5 ペア全て close)。[[sr-anti-hunt-bounce]] カードに 12-25 節。
- 再挑戦条件: 本セルの再検証はしない (1 回限り枠を消費)。sr_anti_hunt_bounce の別 estimand (例: EUR_JPY BUY forward-confirm、別 registry) は本 verdict の対象外で影響しない。
- shadow / live / tier / lot / Kelly / env: **変更なし**。

## 6. estimand 宣言

- 「unique N」= `entry_type=sr_anti_hunt_bounce ∧ instrument=USD_JPY ∧ is_shadow=1 ∧ pnl_pips 非 null ∧ dedup_violation≠1` の行数 (本番 `/api/demo/trades`、since 2026-07-11、監視器と同一取得経路)。「監視器 count」= 同条件から dedup / closed 条件を外した行数。
- 「ratio」= median(MFE_H)/median(MAE_H)、MFE/MAE は entry bar (ts を含む 15m bar) から H+1 bars の High/Low と shadow fill 価格 ep の差 (pips)。「boot p」= 日次ブロック (entry 日) を復元抽出 B=10,000 で ratio≤1 となる割合 ((1+k)/(B+1))。
- 「EV」= first-touch pnl (pips) の平均 − 2.14。「fold」= entry 順 3 等分。「LOFO」= 最良 fold を除いた残り pooled EV。「EV'」= timeout 行の price pnl を 0 に置換 (摩擦控除維持)。
- 「探索窓 ratio 1.71」= round-1 checkpoint (`.ws3_mfe_scan_checkpoint.json`) の同セル 19 行、h24。

## 7. 再現

```
python3 tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py --freeze     # 本番 API (judgement なし)
python3 tools/ws3_t11_anti_hunt_usdjpy_oos_verdict.py --verdict --parquet-dir <主 checkout>/data/cache/massive
python3 -m pytest tests/test_ws3_t11_anti_hunt_usdjpy_oos_verdict.py -q   # pin 10 本
```
凍結 entries / verdict JSON は `knowledge-base/raw/bt-results/ws3_t11_anti_hunt_usdjpy_oos_*.json`。
