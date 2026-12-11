# trade_monitor.py が鮮度 SSOT を読まず LIVE 約定 stale 中に「異常なし」を出し続けた (2026-12-09、rule:R3)

## 0. 要約

- `scripts/trade_monitor.py` (GitHub Actions `trade-monitor.yml`) は `/api/demo/status` の **鮮度 SSOT `freshness_ui`** (`modules/freshness_policy.classify_freshness`、2026-08-29 SSOT 化 changelog 2026-08-29 鮮度 UI SSOT 化 + [[lesson-live-fill-estimand-shadow-conflation-2026-09-03]]) を一度も読んでいなかった。唯一の活動検出器 `check_trade_activity` は shadow 込みの `/api/demo/trades` を 4h 窓で見るだけで、**LIVE 無発火の検出器ではなかった**。
- 2026-12-09 08:09Z: SSOT は `live_fill_row` = **stale** (最終 LIVE 約定 2026-11-30 20:02:41Z、市場オープン換算 **156.1h > 閾値 120h**)。同時刻までの修理後 3 run (12-08 05:50Z / 17:17Z / 12-09 02:57Z) は全て `✅ 異常なし`。`freshness_policy` の docstring が警告する「畳むと 2026-08-26〜09-03 の 133 市場オープン時間 LIVE ゼロが正常に見える」を、この tool が再演していた。
- 修理 (R3、`scripts/` + `tests/` + KB のみ、live 経路非接触): `check_row_freshness(status)` = SSOT の `level` を relay (`stale` / `unknown` を鳴らす、`ok` / `idle` は沈黙、`freshness_ui` 不在 / 空 / 壊れも鳴らす、**閾値は発明しない**)。relay issue は `[SSOT:freshness_ui]` タグ付きで `diagnose_with_llm` に渡さない (理由は本文に決定論的に印字済み = 捏造の余地を与えない)。`check_trade_activity` の本文を「トレード行 (shadow込)」に relabel。副作用修理: perf 通知 (v8.9) を UTC 日 1 回上限に。
- 発見経路: registry `trade-monitor-block-counts-postfix-readout` (12-08 修理の読み手) を読む過程で「静かになった run」が何を見ていないかを確認した。

## 1. 構造 (なぜ盲目か)

| 層 | 実態 | 帰結 |
|---|---|---|
| `check_trade_activity` | `trades.get("trades")` の `entry_time` ≥ now−4h を数える。`/api/demo/trades` は shadow 行込み | shadow が ~30 分毎に流れる限り永久に静か。12-09 08:09Z の open_trades 2 本も `is_shadow=1` |
| `check_system_health` | `main_loop_alive` / `watchdog_alive` / `emergency_killed` / `main_loop_restarts` | engine 生存は見るが行鮮度は見ない |
| `freshness_ui` (status) | 4 family (engine_tick 15分 / candidate_row 6h / trade_row(shadow込) 24h / live_fill_row 120h、市場オープン時計) を **判定済み** で返す | 消費者は UI (JS が色を塗るだけ) と wiki-daily の人手読み。monitor は読まない |
| `check_open_positions` | `status.open_trades` の含み益 (shadow 含む) | 同族 (shadow 混入)、本 PR では未修理 (§5) |

鮮度 SSOT 化 (08-29) の設計意図は「閾値を 1 箇所に置き、読み手は level だけ読む」だった。monitor は SSOT 化以前の 4h 窓 (shadow 込み) を持ち続け、SSOT の値と**矛盾する判定** (stale vs 異常なし) を 3 run 連続で出した。

## 2. 一次証拠 (本 run)

- `/api/demo/status` 2026-12-09 08:09:00Z (pid 97、import 62): `freshness_ui.families[live_fill_row]` = `{"level": "stale", "last_at": "2026-11-30 20:02:41", "market_open_hours": 156.1, "threshold_text": "120時間", "clock": "market_open"}`。他 3 family は ok (engine_tick 2 秒 / candidate_row 0.0h / trade_row 0.6h)。`last_live_fill_row_age_sec` 734,779.7 (8.5 日)。
- trade-monitor run (`gh run view --log`): 48217105648 (12-09 02:57Z) / 48116567317 (12-08 17:17Z) / 47997327861 (12-08 05:50Z) — 3 本とも `✅ 異常なし` + `📊 16件の戦略通知 → Discord送信済み`。
- 直近 40 run (11-16 03:26Z〜12-09 02:57Z) の分岐 tally: `⚠️ N件の問題を検出` 33 (うち 2 件検出 1) / `✅ 異常なし ∧ 📊 16件` 7。異常なし 7 本は全て「16 件」= perf 通知の内容は 3 週間 1 行も変わっていない (静的)。実起動は 40 run / 17 平日 = **2.35 run/平日** (cron 宣言 11 run/平日の 21% = GitHub Actions schedule の間引き)。
- 12-09 ローカル陽性対照 (修理後 module を本番 status に当てる): `check_row_freshness` → **1 issue** `🔴 **LIVE 約定 stale** [SSOT:freshness_ui] — 最終 2026-11-30 20:02:41、市場オープン換算 156.2h > 閾値 120時間`、`split_llm_issues` → `[]`。

## 3. 修理と規律

- **relay であって検出器ではない**: `check_row_freshness` は `level ∈ {stale, unknown}` の family をそのまま issue にする。閾値・時計はこの tool に持たない (SSOT の `threshold_text` / `market_open_hours` を本文に印字するだけ)。`idle` (行なし = 初期状態) は SSOT が「異常ではない」と判定済みなので鳴らさない。
- **沈黙させない**: `freshness_ui` 不在 / `families` 空 / dict でない も issue (`不在` / `空` / `壊れている` を名指し、`error` があれば併記)。「無ければ skip」は freshness_policy が 126 日 no-op の原因として記録している型。
- **LLM 診断の分離**: `split_llm_issues` が `[SSOT:freshness_ui]` を含む issue を `diagnose_with_llm` の入力から外す。SSOT relay だけの alert は `### 診断` 節なし。他 issue (main_loop 停止 / ログ ERROR / stuck gate) が同時にあればそれらだけが LLM に渡る。[[lesson-raw-json-to-llm]] の残課題 (raw status を LLM に流す型) 自体は未修理 (§5)。
- **relabel**: `check_trade_activity` の本文 `直近4時間トレード行0件 (shadow込)` + 「live 無発火の検出器ではない」。4h 窓・市場開場 gate は不変 (estimand を変えず名前を正す)。
- **副作用修理 (perf 通知 UTC 日 1 回上限)**: 12-08 の検出器修理で「異常なし」が常態化し、v8.9 の `異常なし ∧ perf_notes` 経路 (`📊 戦略パフォーマンス`、16 行固定) が毎 run Discord に流れるようになった (修理前も異常なし run 4 本で送っており新規経路ではない)。送信時に `raw/trade-logs/<date>-perf.md` へ内容を書き (workflow の `git add knowledge-base/raw/trade-logs/` が commit)、同 UTC 日にファイルがあれば skip (`本日送信済み → skip` を print)。perf 通知の**内容** (post-cutoff live cell の静的 16 行、`carry_dip` を「Shadow復帰候補」と呼ぶ等) の estimand は本修理の外。

## 4. pin (`tests/test_trade_monitor_freshness.py`、11 本)

(1) 12-09 08:09Z 実 families の陽性対照 = LIVE 約定だけ 1 issue、本文に `2026-11-30 20:02:41` / `156.1h` / `120時間` / タグ、ok 3 family は非言及 / (2) 盲目の記録 = 同 status で旧 `check_trade_activity` は shadow 行 1 本 (1h 前) で 0 issue、relay は 1 issue / (2′) relabel 本文に `shadow込` + `live 無発火の検出器ではない` / (3) 全 ok と idle は静か、unknown は detail 付きで鳴る、不在 / 空 (+error) / 壊れ はそれぞれ名指しで鳴り `発明しない` を含む、`_fetch_error` は system_health に委ねる、market_open_hours 無し (wall 時計) は `age_text` に fallback / (4) relay issue は LLM 入力から除外され他 issue は残る / (5) perf 記録 = 同 UTC 日 2 回目は sent、翌日は未送、既定 dir は `knowledge-base/raw/trade-logs`。既存 `test_trade_monitor_block_counts.py` 11 本と合わせ 22 passed。

## 5. 読み手 (実効確認) と残課題

- registry `trade-monitor-freshness-relay-postfix-readout` (期日 12-11): 修理後 run で (a) LIVE fill 未再開なら `🔴 **LIVE 約定 stale** [SSOT:freshness_ui] — 最終 2026-11-30 20:02:41、市場オープン換算 >120h` が Actions log + `*-monitor.md` に出る (再開していれば SSOT level ok と alert 無しの一致で代替確認)、(b) `### 診断` 節なし、(c) `*-perf.md` は UTC 日 1 件以下。
- alert の反復: stale が続く限り実起動 run 毎 (2.35/平日) に 🚨 + `*-monitor.md` 追記。runner は stateless で遷移検知は持たない — 反復は「鳴った実績」として検出器評価の材料 ([[trade-monitor-block-counts-vacuous-2026-12-08]] §5 の共通則)。
- 2026-12-10 追記: readout 1/2 run ✅ — merge 後 1 run 目 48361657908 (12-09 17:26Z) で `🔴 **LIVE 約定 stale** [SSOT:freshness_ui] — 最終 2026-11-30 20:02:41、市場オープン換算 165.4h > 閾値 120時間` (Actions log + `raw/trade-logs/2026-12-09-monitor.md`)、`### 診断` 節なし、`2026-12-09-perf.md` 0 件。2 run 目は 12-11 run が読む。残課題のうち `check_open_positions` の shadow 混入は同日 PR で修理 ([[live-silence-decomposition-agg-kelly-gate-2026-12-10]] §4)。
- 2026-12-11 追記: **readout 2/2 以上 ✅ → registry resolve** — 12-10 07:10Z (48493451472) / 12-11 00:46Z (48684552204) も (a) stale alert (179.1h / 196.7h、SSOT 値) (b) 診断節なし (c) perf 0 件。12-11 run は PR #412 deploy 後の初 run で open live 0 / shadow 1 の下で含み益通知なし (= #412 実効)。残課題のうち perf 通知の内容 estimand は同日 R3 で修理 ([[trade-monitor-perf-window-2026-12-11]]: 8 ヶ月累積 + pool を shadow と誤読 + 死んだ MFE 窓 + except: pass)。
- 残課題 (本 PR 外): `check_open_positions` は `status.open_trades` の shadow を含めて含み益を通知する (同族、shadow 混入) / `diagnose_with_llm` の raw status → LLM 型は他 issue で alert が出れば再発 / perf 通知の内容 estimand (静的 16 行) / schedule 間引き (21%) は GitHub 側の性質で、読み手の分母は常に `gh run list` の実起動で取る。
- 同族 (SSOT を読まない消費者): [[dd-ledger-broker-close-booking-r3-2026-11-04]] (lot lever の消費者が台帳を読まない) / 本件 (monitor が鮮度 SSOT を読まない)。共通則: **SSOT を作ったら、既存の全消費者が SSOT を読んでいるかを grep で棚卸しする** (作った側の意図は消費者に伝播しない)。

## 6. 関連

- [[2026-12-09-session]] / [[trade-monitor-block-counts-vacuous-2026-12-08]] (前日の同 tool 修理、読み手 resolve 12-09) / changelog 2026-08-29 鮮度 UI SSOT 化 + [[lesson-live-fill-estimand-shadow-conflation-2026-09-03]] / [[candidate-stagnation-threshold-verdict-2026-09-01]] / [[lesson-validity-check-pins-proxy-2026-09-02]]
- `modules/freshness_policy.py` (SSOT、`LEVEL_OK / STALE / IDLE / UNKNOWN`) / `scripts/trade_monitor.py` / `.github/workflows/trade-monitor.yml`
