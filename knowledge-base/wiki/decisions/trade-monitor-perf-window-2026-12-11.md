# trade_monitor perf 通知の母集団 — 「静的 16 行」は 8 ヶ月累積を毎 run 読んでいた (2026-12-11、rule:R3)

**種別**: 構造バグ (scripts のみ、live 経路・engine 非接触) ／ **同族**: [[trade-monitor-block-counts-vacuous-2026-12-08]] (恒真 detector) → [[trade-monitor-live-fill-blindness-2026-12-09]] (SSOT 未読) → [[live-silence-decomposition-agg-kelly-gate-2026-12-10]] §4 (shadow 含み益で昇格促し) → 本件 (全期間累積 + pool を shadow と誤読)

## 0. 要約

v8.9 の「戦略パフォーマンス通知」(`check_strategy_performance`、異常なし run だけ Discord へ) は 11-16 以降 1 行も変わらない 16 行を送り続けていた (12-09 に UTC 日 1 回上限を入れたが、内容の estimand は手付かずと明記)。12-11 に中身を分解した:

| # | 欠陥 | 実測 (2026-12-11 07:0xZ 本番) | 種別 |
|---|---|---|---|
| 1 | `/api/demo/factors` を default `date_from` (Fidelity Cutoff 2026-04-08) で読む = **8 ヶ月の全期間累積** | live-only `total_n` 625 (= realized N 625 と一致)、同じ 16 行 | [[lesson-all-time-vs-post-cutoff-confusion]] の再演 (`/api/demo/stats` は 04-22 に同 lesson で default を max(cutoff, now−30d) 化済み) |
| 2 | Pattern 5「Shadow復帰候補 → PROMOTE検討」が `include_shadow=1` = **live+shadow の pool** を shadow と読む | 鳴っていたのは **LIVE セル** `usdjpy_carry_dip_accumulator×USD_JPY` (clean live N=36 / EV +5.25、pool でも n=36) | 設計 ([[auto-improvement-pipeline]]: `is_shadow=1` のみ、実装先 alpha_scan.py) からの逸脱 = 分類バグ。昇格は Rule 1 手続き、shadow セル verdict は `r2-alert-scheduled.yml` の管轄 |
| 3 | Pattern 1/4 (MFE) が `/api/demo/trades?limit=100` (shadow 込み、exit_time DESC) | 単一エンジン化 (10-04) 以降 shadow ≈58 行/日 → 100 行 ≈ 直近 2 日の shadow、`is_shadow=0 ∧ LOSS` は構造的に ≈0 | 死んだ検出器 (行数窓 × shadow 優勢ストリーム = [[lesson-live-fill-estimand-shadow-conflation-2026-09-03]] 族) |
| 4 | `except Exception: pass` | 取得失敗 = 「通知 0 件」に折り畳み | 12-06 同族 ([[r2-alert-apply-demote-reader-vacuous-2026-12-06]]) |

## 1. 修理 (PR、`scripts/trade_monitor.py` + `tests/`)

- 母集団 = **30d rolling** (`PERF_WINDOW_DAYS = 30`、`perf_window_from(now)` → `date_from=YYYY-MM-DD` を factors 2 本 + trades 1 本の全 fetch に渡す)。30d は発明でなく roadmap v2.3 KPI (「30d rolling, clean live, dedup除外, XAU除外」) と `/api/demo/stats` default に揃えた値。
- Pattern 1/4 の行は `status=closed&date_from=…&limit=5000` (30d の shadow 込み ≈1,750 行を切らない) から **`is_shadow=0 ∧ oanda_trade_id 非空`** だけ数える。
- Pattern 5 削除 (設計上の実装先は alpha_scan.py。本 tool に戻す場合は shadow-only の集計を endpoint 側に要する = app.py)。
- 取得失敗は `⚠️ perf: 取得失敗 (…)` を stdout に印字して `[]`。母集団は毎 run `perf: window_from=… live_n=N cells(min_n=5)=K` で印字 (0 件が「窓内に実績なし」か「読めなかった」かを区別する)。
- 閾値 (N / EV / Kelly / WR / 率) と文言は不変。Pattern 2 の「時間帯ブロック検討」は LIVE 側の winning-location フィルタ (4原則 #3 の非対称) に矛盾しないので据え置き。
- ⚠️ 限界: factors endpoint は `dedup_violation` を除外しない (KPI 定義との差)。修正は app.py = engine 再起動 (storm_guard 状態消失) を伴うので本修理の外、別 entry 化しない (差は 12-11 時点で 30d live 3 行中 0)。

## 2. 陽性対照

- 修理前 (本番、12-11 07:0xZ): 16 行 (🟢 2 / ⚠️ 2 / 🔴 3 / ⏰ 4 / 🕐 4 / 🔄 1) — 全て 04-08 以降の累積セル。
- 修理後 (同時刻): `perf: window_from=2026-11-11 live_n=3 cells(min_n=5)=0` → **0 件**。30d の clean live は carry_dip×USD_JPY 3 行 (WIN 2 / LOSS 1) のみ = 報告すべき実績が窓内に無い、が正しい答え。
- pin `tests/test_trade_monitor_perf_window.py` 7 本: 全 fetch に date_from / pool セルが Shadow復帰候補にならない (旧 code の counterfactual) / LIVE セル規則は不変 (好調が鳴る) / MFE は shadow 行・未送信行を数えない + limit が 30d を切らない / LIVE 行だけで Pattern 4 が鳴る / 取得失敗は印字 + 空 / 12-11 本番形状 (3 行) で静か + 母集団印字。monitor 系 4 ファイル 37 passed。

## 2b. Codex P2 (PR #414、1 巡目) 反映

- 指摘: `fetch_json` は例外を `{"_fetch_error": …}` に畳んで返すため、新設の `except` 節は到達不能で、endpoint 失敗は「空の窓」(`live_n=? cells=0`) として印字されていた。pin (5) も mock が raise する形で実ヘルパーの契約を踏んでいなかった。
- 対応: `_perf_fetch(url)` を挟み `_fetch_error` / 非 dict を raise、perf の全 fetch を経由。pin (5) を実 payload 型に書き直し、後続 fetch の失敗も鳴る pin を追加 (8 本)。本番 negative control (存在しない endpoint) = `⚠️ perf: 取得失敗 (RuntimeError: HTTP Error 404 …)` / `perf: window_from=` 行なし、positive control は不変。

## 3. 読み手

registry `trade-monitor-perf-window-postfix-readout` (期日 12-15): 修理 PR merge 後の trade-monitor run の Actions log に (a) `perf: window_from=<merge 日−30d 前後> live_n=N cells(min_n=5)=K` が出る、(b) `📊 16件の戦略通知` が出ない (件数が 16 でない、または 0 件 → 📊 行なし)、(c) `perf: 取得失敗` が出ない。2 run で resolve。

## 4. 共通則 (同族 4 件目)

**通知の母集団に窓が無ければ、その通知は時計を測っている** (block_counts の累積計数器 = uptime、perf の累積セル = 稼働月数)。読み手を作るときは「この値は 1 日で動き得るか」を先に問う。
- 同族 5 件目 (2026-12-14): [[trade-monitor-oanda-heartbeat-blindness-2026-12-14]] — `status.oanda` heartbeat SSOT 未読、OANDA 401 を 37h 誰も鳴らさず
