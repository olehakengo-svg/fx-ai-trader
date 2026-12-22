# engine SSOT 4 本 (sltp / SVK / price_shock_rev latch / strategy_status) に trade_monitor の読み手を付ける (2026-12-20、rule:R3)

**種別**: 監視の構造盲点 (write-only SSOT) の読み手新設 — scripts + tests のみ、engine / live 経路 / registry 値 非接触 ／ **同族**: [[trade-monitor-block-counts-vacuous-2026-12-08]] → [[trade-monitor-live-fill-blindness-2026-12-09]] → [[trade-monitor-perf-window-2026-12-11]] → [[trade-monitor-oanda-heartbeat-blindness-2026-12-14]] (§4 の棚卸しが本件の起票元) ／ 型: `project_c1_candidate_readout_hull_funnel_2026_08_24` (読み手の無い SSOT は write-only)

## 0. 要約

- 12-14 §4 は `/api/demo/status` top-level の**未読キー**として `strategy_status` / `status_volume_keeper` / `price_shock_rev_auto_demotions` / `sltp_checker_active` / `storm_guard` (oanda 配下) の 5 本を挙げ、別 R3 候補とした (12-14〜12-19 の session log で 6 run 繰越)。
- 本 run で grep 棚卸しをやり直した結果 (§1): **`oanda.storm_guard` は 10-19 から `scripts/anomaly_watcher.py::check_storm_guard` + `scripts/daily_report.py::_build_storm_guard_table` が読んでいる = 12-14 §4 の「未読」は誤記** (trade_monitor が読んでいないのは事実だが、alert 経路は既にある)。本 tool で重複させない。`status_volume_keeper` は `tools/nav_floor_projection.py` が telemetry (F4 資金時計) として読むが **alert 経路は無かった**。残り 3 本は読み手ゼロ。
- 修理 = `scripts/trade_monitor.py::check_engine_ssots` (4 本の relay、`[SSOT:<key>]` タグ 4 種、main では heartbeat relay の直後)。engine が既に判定した bool / 文字列を relay するだけで、閾値・経過時間上限をこの tool で発明しない (12-09 / 12-14 と同型)。pin `tests/test_trade_monitor_engine_ssots.py` 20 本。
- 本番陽性対照 (12-20 02:08Z snapshot、日曜閉場、OANDA 401 8 日目): **4 本とも静か** (sltp true / SVK running・weekend skip・month 2026-12 / latch clean / 100 戦略 blacklist 0)。既存 alert 2 本 (heartbeat ERROR / live stale 337.0 h) は不変。= 本修理は「今鳴っていない盲点」を埋める予防的読み手で、現在の 401 とは独立。

## 1. 棚卸し (grep、2026-12-20)

| key (producer) | 12-14 §4 の記載 | 実際の読み手 (本 PR 前) | 本 PR |
|---|---|---|---|
| `sltp_checker_active` (`demo_trader.get_status`: `_sltp_thread.is_alive()`) | 未読 | `/healthz` が `"sltp"` として返すだけ (判定なし) | 🆕 `false` → 🔴 (heartbeat 60 s / broker SL-TP 同期 / trailing の担い手) |
| `status_volume_keeper` (`app.py api_demo_status` ← `get_worker_status`、失敗は `{"error": …}`) | 未読 | `tools/nav_floor_projection.py` (telemetry、alert なし) | 🆕 `enabled ∧ ¬running` → 🔴 / `last_error` → ⚠️ (本文 relay、401 中の `open_failed` 恒常化を注記) / `behind_pace` (engine 判定) → ⚠️ / `month ≠ 今月` → ⚠️ / `{"error"}` → ⚠️ |
| `price_shock_rev_auto_demotions` (`demo_trader.get_status`、10-08 registry `ps-watchdog-demotion-state-unreachable` の readout) | 未読 | なし (`tools/price_shock_rev_live_watchdog.py` は state **file** を読む) | 🆕 `fail_closed` → 🔴 (永続 latch 初回 load 前に不読 = 全 ps_rev cell block) / `last_error` → ⚠️ / `persist_pending` → ⚠️ (再起動で DEMOTE が消える)。`effective` 非空は**鳴らさない** (定常状態、R2 alert cron が読み手) |
| `strategy_status` (`demo_trader._get_strategy_status_cached`) | 未読 | `tools/tier_integrity_check.py` (静的整合、alert なし) | 🆕 `blacklisted` 非空 → ⚠️ (runtime param `entry_type_blacklist_add` でだけ増える) / 空・壊れ → ⚠️。`enabled=false` は静的 config = 鳴らさない |
| `oanda.storm_guard` (`OandaBridge.get_storm_guard_status`) | 未読 | **`anomaly_watcher.check_storm_guard` (6h) + daily_report 表 (10-19、[[storm-guard-design-2026-09-22]] §3 行 216)** | 重複させない (誤記の訂正のみ) |

4 本共通: 不在 / 壊れ / 空 は state 名付きで ⚠️、`_fetch_error` は []、全行 `[SSOT:` 接頭辞で `split_llm_issues` が LLM 診断から除外。

## 2. estimand 宣言

- 「読み手が付いた」= 上表の各 flag を立てた snapshot で該当 1 行が返り、そのまま Discord 本文 (`main` の issues) に乗ること。**鳴る条件は engine の bool / 文字列そのもの** (`running` / `last_error` / `behind_pace` / `fail_closed` / `persist_pending` / `blacklisted`)、autopilot が新たに決めた数値閾値は `month ≠ 今月` の等号比較だけ (SVK `_load_state` / cycle が月初で `_default_state(month)` に繰り越す設計の裏返し)。
- 「現状 quiet」= 12-20 02:08Z の本番 payload で `check_engine_ssots` が `[]` (pin (1) + 本 run の実 payload 実行で確認)。
- 本修理は **検出器の追加のみ**。gate / lot / セル / live 経路 / 凍結 pre-reg に変更なし。誤発火率は registry readout で観測する (§3)。

## 3. 読み手 (registry)

- 🆕 `trade-monitor-engine-ssot-readers-postfix-readout` (deadline 2026-12-22): merge 後の平日 trade-monitor run 2 本 (12-21 / 12-22) で (a) `[SSOT:sltp_checker_active]` / `[SSOT:status_volume_keeper]` / `[SSOT:price_shock_rev_auto_demotions]` / `[SSOT:strategy_status]` の行が**出ない** (本番 4 本 quiet の持続 = 誤発火 0) ∧ (b) 既存 alert (heartbeat ERROR / live stale) が消えていない ∧ (c) `### 診断` 節に新タグ由来の推測が無い。鳴った場合は本文 (engine 値の relay) を本 doc §4 に貼り、engine 側 R3 の起票可否を判定する。
- 2027-01 の初営業日以降は SVK `last_error = open_failed: … 401 …` が恒常化する見込み (12-14 §3 の予測どおり) — それは誤発火ではなく 401 の第 3 の読み手 (heartbeat / cc-g0-rt cron に続く)。

## 4. 本番観測ログ

- 2026-12-20 02:08Z (本 PR、deploy 前の実 payload をローカルで実行): `check_engine_ssots` = `[]`、`check_oanda_heartbeat` = 🔴 1 (401 同文、`nav_at` null = PR #416 以降の dict 初期化)、`check_row_freshness` = 🔴 live stale 337.0 市場 h、`check_system_health` = []。

- 2026-12-22 03:5xZ (postfix readout、autopilot 12-22、registry `trade-monitor-engine-ssot-readers-postfix-readout` **resolve ✅**): PR #429 merge (12-20 02:41Z) 後の平日 schedule run 2 本 = 12-21 11:55Z (run 50795110620) / 21:07Z (50899364338) — 新 cron 分 23 ([[actions-cron-liveness-2026-12-21]]) の初 2 run、12-18 21:21Z 以来。成果物 `raw/trade-logs/2026-12-21-monitor.md` (11:56 / 21:08 UTC 節): (a) `[SSOT:sltp_checker_active]` / `[SSOT:status_volume_keeper]` / `[SSOT:price_shock_rev_auto_demotions]` / `[SSOT:strategy_status]` の行 **0** (4 本 quiet 持続、12-20 02:08Z の陽性対照と同じ) (b) 既存 alert 2 本不変 = 🔴 OANDA heartbeat ERROR `[SSOT:oanda.heartbeat]` (401 同文、recent_errors 5) + 🔴 LIVE 約定 stale `[SSOT:freshness_ui]` (351.9 h → 361.1 h) (c) `### 診断` 節なし (検出 2 件とも SSOT relay = PR #417 の分離規律で LLM 診断 0 行)。本番 `/api/demo/status` 03:45Z: `sltp_checker_active` true / strategy_status blacklist 0 (読み手は引き続き quiet)。次に鳴る見込み = 2027-01 初営業日の SVK `last_error=open_failed` (401 継続時、`oanda-api-401-token-restore` の第 3 の読み手、誤発火ではない)。

## 5. 関連

- [[2026-12-20-session]] / [[trade-monitor-oanda-heartbeat-blindness-2026-12-14]] §4 (訂正追記) / [[storm-guard-design-2026-09-22]] §3 / [[live-silence-decomposition-agg-kelly-gate-2026-12-10]] / [[nav-floor-f4-estimator-decomposition-2026-09-22]]
- `scripts/trade_monitor.py` (`check_engine_ssots`、`SLTP_SSOT_TAG` 他 3 定数) / `tests/test_trade_monitor_engine_ssots.py` / `modules/demo_trader.py` (`get_status`、`_refresh_price_shock_rev_in_process_demotions`) / `modules/status_volume_keeper.py` (`get_status`) / `app.py` (`api_demo_status` SVK wrapper)
