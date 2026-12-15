# Cell deepdive audit — 7 target strategies — 2026-12-13 (weekly)

- Source: `/api/demo/trades` PROD, 22,051 rows fetched (closed 22,051 in 2 pages + open 0; completeness + membership proven, drift 0, bracket attempt 1, snapshot taken 2026-12-13T20:20Z). Window 365d (entry_time 2025-12-14 → 2026-12-14); target clean data span 2026-04-28 → 2026-12-11.
- Tool: `tools/cell_deepdive_audit.py` (in-repo, `--fetch-to` → audit flow, `--run-date 2026-12-13`). The scheduled-task prompt's flags (`--strategies/--window/--regime-source`) do not exist in the tool; 365d / 7 targets / self-reported regime are the tool defaults. Run was delayed ~20 h past the scheduled 12-13 06:00 JST firing.
- Filters: XAU excluded, dedup_violation excluded, outcome ∈ {WIN, LOSS}, min_n 20. m_global v2=9 / v3=2 / family union 11 (unchanged).
- Target rows raw 943 → dedup excluded 432 → non-win/loss 22 → clean_N **405** (locked rows routed out 90).

## PAIR_PROMOTED candidates: **0** (13th consecutive weekly NULL)

## Per-strategy (clean_N, 12-06 → 12-13)
| strategy | raw | clean_N | WR | Wilson lo | EV_net | PF | u30 | u/wk (90d) | last unique fire |
|---|---|---|---|---|---|---|---|---|---|
| sr_anti_hunt_bounce | 523→533 | 230→234 | 0.526 | 0.462 | −2.67 | 0.54 | 21 | 6.07 | 2026-12-10 |
| sr_liquidity_grab | 4 | 2 | 1.00 | 0.342 | +1.95 | — | 0 | 0.00 | 2026-08-07 |
| cpd_divergence | 0 | 0 | — | — | — | — | 0 | 0.00 | never |
| vdr_jpy | 54 | 34 | 0.676 | 0.508 | +2.39 | 1.38 | 0 | 0.62 | 2026-11-13 |
| vsg_jpy_reversal | 93→95 | 63→65 | 0.615 | 0.494 | −0.76 | 0.86 | 5 | 1.32 | 2026-12-08 |
| rsk_gbpjpy_reversion | 168→169 | 63→64 | 0.547 | 0.426 | −3.44 | 0.52 | 3 | 1.40 | 2026-12-11 |
| mqe_gbpusd_fix | 88 | 6 | 0.667 | 0.300 | +5.85 | 2.53 | 0 | 0.00 | 2026-08-28 |

Accrual (inspected with entry_type/instrument/direction/entry_time/dedup_violation only — no outcome column, per P-10): +13 raw target rows in 7 days (12-06 03:30Z .. 12-11), all `dedup_violation=0`, all shadow. Of these **+7 reached the open (non-LOCK) clean pool** (sr_anti_hunt_bounce GBP_USD BUY ×3, EUR_USD BUY ×1; vsg_jpy_reversal EUR_JPY SELL ×2; rsk_gbpjpy_reversion GBP_JPY SELL ×1) and **+6 sr_anti_hunt_bounce rows were routed into pre-reg LOCK populations** (USD_JPY BUY ×4, EUR_JPY BUY ×2; locked_rows_routed_out 84 → 90). PROD overall: 268 rows entered in the same 7 days; 13 belong to the 7 targets (4.9%). sr_anti_hunt_bounce u/wk ticked up 5.83 → 6.07 (first rise after four declining runs). cpd_divergence still 0 in 365d; sr_liquidity_grab / mqe last fire Aug 2026; vdr_jpy no fire since 11-13 (u30 now 0).

## Pre-reg LOCK populations (counts only, outcome redacted — P-10)
| registry_id | cell | n_lock_population 12-06 → 12-13 | n_decide | status |
|---|---|---|---|---|
| `ws3-t11-anti-hunt-usdjpy-recheck` | sr_anti_hunt_bounce × USD_JPY | 33 → **37** | 30 | over n_decide for the 2nd consecutive run (+4 this week). The one-shot OOS screen flagged as due on 12-06 has **not been executed**; every week of further accrual past n_decide is optional-stopping drift away from the declared N. Deadline 2027-01-31. |
| `sr-anti-hunt-eurjpy-buy-forward-confirm` | sr_anti_hunt_bounce × EUR_JPY × BUY | 51 → **53** | 40 | TRIGGERED 2026-10-29 (N=42); R1 verdict still waiting on user decision `sr-anti-hunt-eurjpy-count-basis-declaration`. Deadline 2027-02-28. |

Watcher divergence: none (n_lock_population == watcher count for both). 13 cells redacted (v2 3 / v3 10), unchanged.

## Open-pool cells (non-LOCK) — none promoted
- v2 eligible (7 non-redacted): best remains `sr_anti_hunt_bounce|EUR_JPY|BUY` lock-complement view (n=39, Wilson_lo 0.562, EV +4.45, PF 2.44, p_bonf 0.071, wf_stable True — unchanged; partial view, not cell statistics). `vsg_jpy_reversal|EUR_JPY|SELL` n 25→27, Wilson_lo 0.524→0.515, EV +0.54→+0.15, p_bonf 0.306→0.377, wf_stable False — the +2 rows this week moved it away from the gate. `sr_anti_hunt_bounce|EUR_USD|SELL` n=29 Wilson_lo 0.508 but EV −4.15 / PF 0.37 (WR without edge). Remaining 4 cells negative.
- v3 eligible (2 non-redacted): `sr_anti_hunt_bounce|GBP_JPY|London|BUY` n=22, Wilson_lo 0.566, p_bonf 0.116, wf_stable True — unchanged since 11-16 (no new rows). `sr_anti_hunt_bounce|EUR_JPY|Tokyo|BUY` n=21, Wilson_lo 0.500, p_bonf 0.545 (lock-complement view).
- v2 near-miss positive (6): same set as 12-06; `vdr_jpy|GBP_JPY|BUY` n=9 and `vsg_jpy_reversal|GBP_JPY|BUY` n=6 remain far below min_n.
- No cell passes Wilson_lo ≥ 0.50 ∧ p_bonf < 0.05 ∧ wf_stable simultaneously → no PAIR_PROMOTED.

## Repo state note
This output directory is untracked; 12-06 output is staged but uncommitted (HEAD 2d9b0e14a unchanged since 11-27, main ahead 33 / behind 499). Nothing committed by this run.

## Verdict
依然 N 不足、shadow 蓄積継続中。Open pool は +7/7 日で前 2 run (+3/12 日) より速いが、v2 gate 通過に必要な p_bonf < 0.05 には最良 cell でも届かない (0.071、しかも lock-complement 部分ビュー)。実質的な論点は LOCK 側: USD_JPY recheck が n_decide 30 を 2 run 連続で超過 (37) のまま一回限り OOS スクリーンが未起票 ⇒ 来週以降も放置すると declared N から乖離し続ける。EUR_JPY は 10-29 から user 決裁待ち。
