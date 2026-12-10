# Post-Tokyo Report: 2026-12-10

## Analyst Report
# Post-Tokyo Report — 2026-12-10 06:00 UTC (JST 15:00)

---

## 1. 東京セッション結果

**東京セッション: トレードなし**

| 項目 | 値 |
|---|---|
| セッション期間 | UTC 00:00–06:00 |
| トレード数 | 0 |
| PnL | ¥0 |
| 勝率 | N/A |

---

## 2. What Worked

**該当なし** — セッション内約定ゼロにより評価対象なし。

---

## 3. What Didn't Work

**該当なし** — 同上。ただし「取引機会の損失」という観点では以下が主因：

| ブロック要因（東京時間に主に発生） | 件数 |
|---|---|
| `scalp:r2_shadow_demoted_cell` | 1,132 |
| `scalp_eur:r2_shadow_demoted_cell` | 855 |
| `daytrade_eur:order_bar_dedup` | 529 |
| `daytrade:order_bar_dedup` | 477 |
| `scalp_5m_gbp:r2_shadow_demoted_cell` | 446 |

**主因**: `r2_shadow_demoted_cell` によるScalp系統の全面遮断と、`order_bar_dedup` によるDaytrade系統の重複排除が東京セッション不発の構造的要因。シグナルは存在したが、R2降格セルが大量に積み上がっており、実行層に到達しなかった。

---

## 4. 戦略調整判断

**NO — パラメータ変更不要**

| 判断根拠 | 詳細 |
|---|---|
| DD防御 `0.2x` 発動中 | Lot Mult 20%、EQ Peak ¥359,288 → Current ¥323,366（DD 10.0%、¥35,922） |
| Sentinel N 蓄積不足 | OANDA転送率 0%（SENT 0 / 50 total）、判断に耐える統計量なし |
| `r2_shadow_demoted_cell` | これはパラメータでなくR2評価セルの降格結果 — 設定変更では解消しない |
| レジーム混在 | EUR/USD・GBP/USD = TRENDING_DOWN、JPY系 = RANGING — 戦略適合性が分散 |

---

## 5. ロンドンセッション準備（UTC 06:00–12:00）

### ATR/レジーム変化予測

| 観点 | 現状 → ロンドン予測 |
|---|---|
| EUR_USD | TRENDING_DOWN(ATR 57%ile)、ロンドン開場でボラ拡大リスク — Scalp不利、Daytrade DT追随型は条件次第 |
| GBP_USD | 同上、TRENDING_DOWN(57%ile) — GBP系はロンドン時間に流動性最大化 |
| USD_JPY | RANGING(47%ile)、SMA20 Slope+0.00347 — 緩やかな上昇バイアスだが方向性薄い |
| EUR_JPY / GBP_JPY | RANGING(52–55%ile) — レンジ相場でのDT系は`order_bar_dedup`連打リスク継続 |

**全体予測**: ロンドン開場でEUR/GBP系のスプレッド縮小 → Scalp系ブロック率がわずかに緩和する可能性はあるが、`r2_shadow_demoted_cell`起因のブロックはレジーム変化に左右されないため、構造的遮断は継続見込み。

### 推奨戦略配分

**NO ACTION推奨**

| 推奨根拠 |
|---|
| ① DD防御 10.0% 発動中（Lot 0.2x）— 積極的配分拡大は守備モードに反する |
| ② OANDA SENT 0件（Live Rate 0%）— 本番口座への転送実績ゼロ、戦略の実効性未検証 |
| ③ Scalp系は `r2_shadow_demoted_cell` により全滅状態 — ロンドン時間でも即座の改善は見込めない |
| ④ TRENDING_DOWNレジーム下でのScalp30%spread_guard閾値との整合性未確認 |
| ⑤ N≥30達成戦略のOANDA昇格実績なし（SENT 0継続）— 判断材料が揃っていない |

---

## 6. クオンツ見解

### 最重要シグナル

**OANDA Live Rate 0% の構造的固着**

累計50件のトレードが全てDEMO止まり（SENT=0）。OANDA Blockの内訳は `shadow_tracking` 18件 + `pair_demoted` 1件 + `shadow_emit_no_lot` 1件であり、プロモーション経路が実質機能停止している。DD防御10.0%・Lot 0.2xが発動中という状況下では、たとえシグナルが通過しても本番口座への転送条件を満たせない可能性が高い。M3ミッション（+2〜3%/月複利）達成の前提となる「Sentinel N蓄積 → OANDA昇格」のパイプライン全体が、現在デッドロック状態に近い。**今すぐ確認すべき唯一の問いは「DD防御解除の条件（EQ回復水準）をいつ達成できるか」であり、それが決まるまでロンドン以降も静観が最適解である。**

---
*Report generated: 2026-12-10 06:00 UTC | Fidelity Cutoff: 2026-04-08T00:00:00Z | Data source: 本番API 6/6取得成功*

## SL replacement storm guard（決定的出力 — LLM 非経由、読み方: storm-guard-design-2026-09-22 §3）
### SL replacement storm guard
| enforce | max_tx/h | max_tx/day | deadband | evaluated | sent | failed | breaker_trips | detected (brk/idem/mono/dead/ser) | skipped (brk/idem/mono/dead/ser) |
|---|---|---|---|---|---|---|---|---|---|
| ON | 50 | 200 | 1.0p | 0 | 0 | 0 | 0 | 0/0/0/0/0 | 0/0/0/0/0 |

(guard 登録建玉なし)

