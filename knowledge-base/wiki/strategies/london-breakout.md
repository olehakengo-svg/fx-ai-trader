# London Breakout

## Overview
- **Entry Type**: `london_breakout`
- **Category**: Session / Breakout
- **Timeframe**: DT 15m
- **Status**: SHADOW; **USD_CHF セルは R2 shadow demote (2026-07-02)**
- **Active Pairs**: Shadow on all pairs except USD_CHF

## BT Performance (365d, 15m)
BT data not available for this entry_type

## Live Performance (post-cutoff)
Live data accumulating

## Signal Logic
London session open breakout strategy. Identifies the Asian session range and enters on the breakout of that range at London open (UTC 07:00-08:00). Directional bias from Asian session close position relative to range midpoint.

## Current Configuration
- Lot Boost: default (1.0x)
- PAIR_DEMOTED: none
- PAIR_PROMOTED: none
- SHADOW_DEMOTED_CELLS: USD_CHF (2026-07-02, rule:R2)

## 2026-07-02 R2: USD_CHF セル Shadow demote

daytrade_1h_usdchf モード監査 (本番API実測): clean N=37 WR=29.7% Wilson_lo=17.5%
sum=-88.6p (BUY -49.1p / SELL -39.5p — 両方向負)。R2 alert 13:55Z の WARN
(EV=-1.485, PF=0.30) と整合。モード内最大の現役 bleeder だったため per-cell 停止。
他ペアは非影響。再昇格は R1 のみ。詳細: [[usdchf-1h-cell-demotions-2026-07-02]]

## Related
- [[index]] — Tier classification
- [[roadmap-v2.1]] — Portfolio strategy

## 2026-12-05 R2 shadow demote batch 3 — EUR_USD セルは保留 (符号 flip 型、rule:R2)
- R2 alert 系列: CRITICAL 11-18 → 11-26 01:33 (EV −0.83 → −0.015 へ縮小) → **OK 13 alert** 11-26 16:23 → 12-04 07:31 (EV +0.010 / +0.434 / +0.068、N 30-47) → CRITICAL 12-04 20:18 / 12-05 06:01 (N 50 / EV −0.198 / WR 44.0% > BEV 39.7% / PF 0.91、間隔 ~10h)。[[r2-shadow-demote-2026-08-05]] §3 の保留型 = 執行せず。
- 次 cycle 規則 (凍結): 12-05 20:18Z 以降の alert で CRITICAL 維持なら batch 4 で demote、EV 正復帰なら解除。registry `r2-shadow-demote-batch3-deferred-london-eurusd` (deadline 12-06) が催促。詳細: [[r2-shadow-demote-2026-12-05]] §3。

## 2026-12-06 R2 shadow demote batch 4 — EUR_USD セル執行 (次 cycle 規則 (a)、rule:R2)
- 12-05 保留の凍結規則「12-04 20:18Z から 24h 以上後の alert で CRITICAL 維持 → 執行」に、12-06 05:50Z cron alert (33.5h 後) が該当: CRITICAL、N 50 (22W / 28L) / EV −0.198 / WR 44.0% / Wilson 31.2%–57.7% / PF 0.91 — 12-04 20:18 以降 4 alert bit-identical (週末、新規決済 0 = 時間持続のみ、開示のうえ規則どおり執行)。
- `modules/shadow_demote_registry.py` に `("london_breakout", "EUR_USD")` 追加 (33 → 34)。本戦略の demote 済みセル = USD_CHF (07-02) / GBP_USD (08-05) / EUR_USD (12-06)。USD_JPY (OK、N 5) は emission 継続 = 戦略停止ではない。live 経路なし。再 shadow 化 / live 化は R1 のみ。詳細: [[r2-shadow-demote-2026-12-05]] §3.1 / [[2026-12-06-session]]

