# WS3 T11 sr_anti_hunt_bounce×USD_JPY OOS verdict (機械判定、rule:R1)

- 生成: 2026-12-25T06:32:37.596925+00:00 / 凍結: 2026-12-25T06:31:29.299227+00:00 / verdict(機械): **FAIL**
- 母集団: shadow forward since 2026-07-11 (監視器 count 38 / unique∧closed 32 / 整合済 32、recon_fail 0)
- PASS = A(ratio≥1.2 ∧ boot p≤0.10 (m=1) ∧ unique N≥30) ∧ B(凍結 grid best 3×3 近傍平均 ≥ +0.5 ∧ 隣接過半 EV>0) ∧ knife(LOFO>0 ∧ EV'≥0)。擬似反復 = 日次ブロック + lag1ρ 記録

| H | N | ratio (探索 1.71) | boot p | ratio≥1.2 | N≥30 | best EV (grid) | 近傍平均 | 隣接正 | LOFO | EV' | 判定 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| h24 | 32 | **0.4863** | 0.818718 | ✗ | ✓ | -1.862 (tp52_sl28) | -2.645 | 0/2 | -3.992 | -6.14 | **FAIL** |

horizon 表 / config 別 EV / fold / lag-1 ρ / 実現 shadow pnl / OOS-1 BT 記述値は JSON 参照。
