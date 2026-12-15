# Cell deepdive audit — 7 target strategies — 2026-12-06 (weekly)

- Source: `/api/demo/trades` PROD, 21,783 rows fetched (closed 21,783 in 2 pages + open 0; completeness + membership proven, drift 0, as_of 2026-12-06T03:30Z). Window 365d (entry_time 2025-12-07 → 2026-12-07); target clean data span 2026-04-28 → 2026-12-03.
- Tool: `tools/cell_deepdive_audit.py` (in-repo, `--fetch-to` → audit flow). The scheduled-task prompt's flags (`--strategies/--window/--regime-source`) do not exist in the tool.
- Filters: XAU excluded, dedup_violation excluded, outcome ∈ {WIN, LOSS}, min_n 20. m_global v2=9 / v3=2 / family union 11.
- Target rows raw 930 → dedup excluded 432 → non-win/loss 22 → clean_N **398** (locked rows routed out 84).

## PAIR_PROMOTED candidates: **0** (12th consecutive weekly NULL)

## Per-strategy (clean_N, 11-24 → 12-06)
| strategy | raw | clean_N | WR | Wilson lo | EV_net | PF | u30 | u/wk (90d) | last unique fire |
|---|---|---|---|---|---|---|---|---|---|
| sr_anti_hunt_bounce | 515→523 | 230→230 | 0.522 | 0.457 | −2.70 | 0.54 | 21 | 5.83 | 2026-12-03 |
| sr_liquidity_grab | 4 | 2 | 1.00 | 0.342 | +1.95 | — | 0 | 0.00 | 2026-08-07 |
| cpd_divergence | 0 | 0 | — | — | — | — | 0 | 0.00 | never |
| vdr_jpy | 54 | 34 | 0.676 | 0.508 | +2.39 | 1.38 | 1 | 0.62 | 2026-11-13 |
| vsg_jpy_reversal | 91→93 | 62→63 | 0.619 | 0.496 | −0.63 | 0.88 | 4 | 1.40 | 2026-12-01 |
| rsk_gbpjpy_reversion | 166→168 | 61→63 | 0.540 | 0.418 | −3.54 | 0.52 | 4 | 1.32 | 2026-12-02 |
| mqe_gbpusd_fix | 88 | 6 | 0.667 | 0.300 | +5.85 | 2.53 | 0 | 0.00 | 2026-08-28 |

Accrual: +12 raw target rows in 12 days (11-25..12-06) of which +3 reached the open (non-LOCK) clean pool (vsg +1, rsk +2) and **+8 sr_anti_hunt_bounce rows were routed into pre-reg LOCK populations** (locked_rows_routed_out 76 → 84; the remaining 1 row is BREAKEVEN / non-win-loss). PROD overall is not quiet: 483 rows entered 11-25..12-04 (46–78 per trading day); only 12 belong to the 7 targets. sr_anti_hunt_bounce u/wk continues to decay 7.5 → 6.5 → 6.1 → 5.8 over four runs. cpd_divergence still 0 in 365d; sr_liquidity_grab / mqe last fire Aug 2026; vdr_jpy no fire since 11-13.

## Pre-reg LOCK populations (counts only, outcome redacted — P-10)
| registry_id | cell | n_lock_population 11-24 → 12-06 | n_decide | status |
|---|---|---|---|---|
| `ws3-t11-anti-hunt-usdjpy-recheck` | sr_anti_hunt_bounce × USD_JPY | 28 → **33** | 30 | **crossed n_decide this run** (first time); one-shot OOS screen per 2026-07-11 diagnosis is now due. Deadline 2027-01-31. |
| `sr-anti-hunt-eurjpy-buy-forward-confirm` | sr_anti_hunt_bounce × EUR_JPY × BUY | 48 → **51** | 40 | already TRIGGERED 2026-10-29 (N=42); R1 verdict still waiting on user decision `sr-anti-hunt-eurjpy-count-basis-declaration`. Deadline 2027-02-28. |

Watcher divergence: none (n_lock_population == watcher count for both). 13 cells redacted (v2 3 / v3 10).

## Open-pool cells (non-LOCK) — none promoted
- v2 near-miss positive (6): best remains `sr_anti_hunt_bounce|EUR_JPY|BUY` lock-complement view (n=39, Wilson_lo 0.562, p_bonf 0.071 — partial view, not cell statistics). `vsg_jpy_reversal|EUR_JPY|SELL` n=25, Wilson_lo 0.524, EV +0.54, p_bonf 0.306, wf_stable False. Others n<20 or wf_stable False.
- v3 near-miss positive: 0. v3 eligible: `sr_anti_hunt_bounce|GBP_JPY|London|BUY` n=22, Wilson_lo 0.566, p_bonf 0.116, wf_stable True — unchanged since 11-16 (no new rows).
- No cell passes Wilson_lo ≥ 0.50 ∧ p_bonf < 0.05 ∧ wf_stable simultaneously → no PAIR_PROMOTED.

## 🔴 Procedural disclosure (P-10)
During accrual inspection this run, the operating session listed the 12 new target rows **with their outcome column**, which included rows belonging to both LOCKed cells (USD_JPY × BUY and EUR_JPY × BUY). That is a look at LOCKed outcomes outside the one-shot readout (3rd recurrence of the pattern recorded in `feedback_cell_deepdive_lock_count_no_outcome`). The outcomes are **not** reproduced in this file or in `_summary.json`; only counts are reported. Route to the exposure record under `sr-anti-hunt-eurjpy-lock-validity-disposition`. Next run: inspect accrual with `entry_type/instrument/direction/entry_time/dedup_violation` only — never `outcome`.

## Verdict
依然 N 不足、shadow 蓄積継続中。Open pool は +3/12 日で最遅ペースの継続。実質的な進展は LOCK 側: USD_JPY recheck が n_decide 30 を初めて超過 (33) ⇒ pre-reg の一回限り OOS スクリーンを起票する段階。EUR_JPY は 10-29 から user 決裁待ちのまま。
